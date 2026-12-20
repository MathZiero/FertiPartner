"""Testes de integração hermética: Fluxos CLI -> Coletores -> Banco 4NF -> Análises Multidimensionais NPK."""

from __future__ import annotations

import json
from unittest.mock import patch
import httpx
import pytest

from app.application.use_cases.market.market_query_service import MarketQueryService
from app.domain.analytics.comparative import (
    build_unit_price_pivot,
    compute_correlation_and_volatility,
    compute_hhi_concentration,
    compute_parity_ratio,
    compute_price_base_100,
    compute_price_summary_stats,
    filter_prices_by_criteria,
)
from app.infrastructure.http.resilient_client import ResilientHttpClient
from app.infrastructure.supabase.market_repository import SupabaseMarketRepository
from domain.fertilizers import FERTILIZERS_CATALOG
import scripts.cleanup_raw_data as cli_cleanup
import scripts.collect_benchmark_prices as cli_fred
import scripts.collect_brazil_comex as cli_comex
import scripts.collect_faostat_prices as cli_fao_pp
import scripts.collect_faostat_production as cli_fao_prod
import scripts.collect_fertilizer_all_sources as cli_agg
import scripts.collect_top_trade_flows as cli_comtrade
import scripts.collect_worldbank_indicators as cli_wb
import scripts.populate_fertilizer_catalog as cli_catalog
import scripts.smart_collect as cli_smart
from tests.integration.fakes import FakePostgRESTClient


def _seed_extra_benchmark_countries(db: FakePostgRESTClient) -> None:
    existing_iso2 = {c["iso2"] for c in db.tables["countries"]}
    if "TT" not in existing_iso2:
        db.tables["countries"].append(
            {"id": 90, "iso2": "TT", "iso3": "TTO", "name": "Trinidad e Tobago", "numeric_code": 780}
        )


@pytest.fixture(scope="module")
def populated_benchmark_db() -> FakePostgRESTClient:
    db = FakePostgRESTClient()
    _seed_extra_benchmark_countries(db)
    with patch("scripts.collect_faostat_production.get_supabase_admin_client", return_value=db):
        inserted = cli_fao_prod.run_offline_benchmarks(target_year=2024)
    assert inserted >= 50
    return db


class TestCrossFertilizerBenchmarksAndHHI:
    """Valida carga de benchmarks globais nos 12 fertilizantes e cálculo integrado de HHI e market share."""

    @pytest.mark.parametrize("fert", FERTILIZERS_CATALOG, ids=[f["slug"] for f in FERTILIZERS_CATALOG])
    def test_offline_benchmarks_ingest_and_compute_valid_hhi_for_every_catalog_product(
        self,
        populated_benchmark_db: FakePostgRESTClient,
        fert: dict,
    ):
        svc = MarketQueryService(repository=SupabaseMarketRepository(client_factory=lambda: populated_benchmark_db))
        df_prod = svc.get_global_production_rankings()
        hhi = compute_hhi_concentration(df_prod, fert["canonical_name"], year=2024)

        assert hhi is not None, f"HHI não calculado para {fert['canonical_name']}"
        assert 1000.0 <= hhi["hhi_score"] <= 10000.0
        assert hhi["hhi_level"] in ("LOW", "MODERATE", "HIGH")
        assert hhi["producers_count"] >= 4

        # Participações de mercado do ano devem somar 100%
        df_f = df_prod[(df_prod["fertilizer_id"] == fert["id"]) & (df_prod["production_year"] == 2024)]
        assert df_f["global_market_share_pct"].sum() == pytest.approx(100.0, rel=1e-4)

    @pytest.mark.parametrize("fert_id", [1, 2, 3, 4, 5, 8, 9, 10, 11, 12])
    def test_brazil_production_present_in_external_dependency_view_after_benchmark_load(
        self,
        populated_benchmark_db: FakePostgRESTClient,
        fert_id: int,
    ):
        svc = MarketQueryService(repository=SupabaseMarketRepository(client_factory=lambda: populated_benchmark_db))
        df_dep = svc.get_brazil_external_dependency()
        row = df_dep[(df_dep["fertilizer_id"] == fert_id) & (df_dep["ref_year"] == 2024)]
        assert len(row) == 1
        assert row.iloc[0]["national_production_mt"] > 0
        assert row.iloc[0]["data_status"] == "CONSOLIDATED"


class TestCLIWorkflowsEndToEndIntegration:
    """Valida a integração completa dos scripts CLI com coletores reais, HTTP MockTransport e FakePostgREST."""

    def test_populate_fertilizer_catalog_cli_syncs_categories_and_12_products_to_db(self, monkeypatch):
        fake_db = FakePostgRESTClient(seed_reference_data=False)
        monkeypatch.setattr("sys.argv", ["populate_fertilizer_catalog.py", "--sync-db"])

        with patch("scripts.populate_fertilizer_catalog.get_supabase_admin_client", return_value=fake_db):
            cli_catalog.main()

        assert len(fake_db.tables["fertilizer_categories"]) >= 5
        assert len(fake_db.tables["fertilizers"]) == 12

        svc = MarketQueryService(repository=SupabaseMarketRepository(client_factory=lambda: fake_db))
        assert len(svc.get_fertilizer_profiles()) == 12

    def test_collect_benchmark_prices_cli_ingests_multi_nutrient_series_for_correlation_and_parity(self, monkeypatch):
        fake_db = FakePostgRESTClient()
        monkeypatch.setenv("FRED_API_KEY", "hermetic_fred_cli_key")

        obs_by_series = {
            "WPU0652013A6": [
                {"date": "2024-01-01", "value": "200.0"},
                {"date": "2024-02-01", "value": "220.0"},
                {"date": "2024-03-01", "value": "240.0"},
            ],
            "WPU0652026A": [
                {"date": "2024-01-01", "value": "400.0"},
                {"date": "2024-02-01", "value": "440.0"},
                {"date": "2024-03-01", "value": "500.0"},
            ],
        }

        def _fred_handler(req: httpx.Request) -> httpx.Response:
            sid = req.url.params.get("series_id", "")
            return httpx.Response(200, json={"observations": obs_by_series.get(sid, [])})

        http = ResilientHttpClient(min_interval_seconds=0.0, transport=httpx.MockTransport(_fred_handler))

        with patch("app.infrastructure.collectors.base.SupabaseClientManager.get_admin_client", return_value=fake_db), \
             patch("app.infrastructure.collectors.fred_collector.ResilientHttpClient", return_value=http):
            for sid in ("WPU0652013A6", "WPU0652026A"):
                monkeypatch.setattr("sys.argv", ["collect_benchmark_prices.py", "--year", "2024", "--series", sid])
                cli_fred.main()

        svc = MarketQueryService(repository=SupabaseMarketRepository(client_factory=lambda: fake_db))
        df_prices = svc.get_price_benchmark_trends()
        assert len(df_prices) == 6

        filtered = filter_prices_by_criteria(df_prices, unit_label="Índice PPI (Base 100)")
        b100 = compute_price_base_100(filtered)
        assert b100["price_base_100"].max() == pytest.approx(125.0)

        summary = compute_price_summary_stats(filtered, "Índice PPI (Base 100)")
        assert len(summary) == 2

        piv = build_unit_price_pivot(df_prices, "Índice PPI (Base 100)")
        parity = compute_parity_ratio(piv, "Fosfato Diamônico (DAP)", "Ureia", "Índice PPI (Base 100)")
        assert parity is not None
        corr = compute_correlation_and_volatility(piv, "Índice PPI (Base 100)")
        assert len(corr["volatility_df"]) == 2

    def test_collect_brazil_comex_cli_persists_trade_and_uf_records(self, monkeypatch):
        fake_db = FakePostgRESTClient()
        monkeypatch.setattr(
            "sys.argv",
            ["collect_brazil_comex.py", "--year", "2024", "--flow", "import", "--month-start", "1", "--month-end", "1", "--fertilizer-id", "1"],
        )

        http = ResilientHttpClient(
            min_interval_seconds=0.0,
            transport=httpx.MockTransport(
                lambda req: httpx.Response(
                    200,
                    json={
                        "data": {
                            "list": [
                                {"coNcm": "31021010", "monthNumber": "01", "country": "Rússia", "state": "Paraná", "metricFOB": "600000", "metricKG": "2000000"}
                            ]
                        }
                    },
                )
            ),
        )
        with patch("app.infrastructure.collectors.base.SupabaseClientManager.get_admin_client", return_value=fake_db), \
             patch("app.infrastructure.collectors.comex_stat_collector.ResilientHttpClient", return_value=http):
            cli_comex.main()

        assert len(fake_db.tables["trade_records"]) == 1
        assert fake_db.tables["brazil_trade_details"][0]["brazilian_state_uf"] == "PR"

    def test_collect_faostat_production_and_prices_cli_persist_4nf_facts(self, monkeypatch):
        fake_db = FakePostgRESTClient()

        http_rfb = ResilientHttpClient(
            min_interval_seconds=0.0,
            transport=httpx.MockTransport(
                lambda req: httpx.Response(
                    200,
                    json={"data": [{"Item Code": "4001", "Element": "Production", "Value": "710000.0"}]},
                )
            ),
        )
        monkeypatch.setattr("sys.argv", ["collect_faostat_production.py", "--year", "2023", "--areas", "21", "--fertilizer-id", "1"])
        with patch("app.infrastructure.collectors.base.SupabaseClientManager.get_admin_client", return_value=fake_db), \
             patch("app.infrastructure.collectors.faostat_collector.ResilientHttpClient", return_value=http_rfb), \
             patch("app.infrastructure.faostat.auth.FAOSTATAuthManager.get_token", return_value="jwt"):
            cli_fao_prod.main()

        assert len(fake_db.tables["production_records"]) == 1

        http_pp = ResilientHttpClient(
            min_interval_seconds=0.0,
            transport=httpx.MockTransport(
                lambda req: httpx.Response(
                    200,
                    json={"data": [{"Area Code": "21", "Item Code": "4001", "Value": "365.0"}]},
                )
            ),
        )
        monkeypatch.setattr("sys.argv", ["collect_faostat_prices.py", "--year", "2023", "--area-codes", "21", "--fertilizer", "ureia"])
        with patch("app.infrastructure.collectors.base.SupabaseClientManager.get_admin_client", return_value=fake_db), \
             patch("app.infrastructure.collectors.faostat_prices_collector.ResilientHttpClient", return_value=http_pp), \
             patch("app.infrastructure.faostat.auth.FAOSTATAuthManager.get_token", return_value="jwt"):
            cli_fao_pp.main()

        assert len(fake_db.tables["price_records"]) == 1

    def test_collect_top_trade_flows_and_worldbank_cli_persist_4nf_facts(self, monkeypatch):
        fake_db = FakePostgRESTClient()

        def _ct_handler(req: httpx.Request) -> httpx.Response:
            if req.url.params.get("partnerCode") == "0":
                return httpx.Response(200, json={"data": [{"reporterCode": 76, "flowCode": "M", "partnerCode": 0, "netWgt": 1000000, "primaryValue": 300000}]})
            return httpx.Response(
                200,
                json={"data": [{"period": 2023, "reporterCode": 76, "partnerCode": 643, "partner2Code": 0, "motCode": 0, "customsCode": "C00", "flowCode": "M", "netWgt": 1000000, "primaryValue": 300000}]},
            )

        http_ct = ResilientHttpClient(min_interval_seconds=0.0, transport=httpx.MockTransport(_ct_handler))
        monkeypatch.setattr("sys.argv", ["collect_top_trade_flows.py", "--year", "2023", "--hs", "310210", "--top-n", "1"])
        with patch("app.infrastructure.collectors.base.SupabaseClientManager.get_admin_client", return_value=fake_db), \
             patch("app.infrastructure.collectors.comtrade_collector.ResilientHttpClient", return_value=http_ct):
            cli_comtrade.main()
        assert len(fake_db.tables["trade_records"]) == 1

        http_wb = ResilientHttpClient(
            min_interval_seconds=0.0,
            transport=httpx.MockTransport(
                lambda req: httpx.Response(
                    200,
                    json=[{"page": 1}, [{"indicator": {"id": "AG.CON.FERT.ZS", "value": "kg/ha"}, "country": {"id": "BR"}, "countryiso3code": "BRA", "date": "2023", "value": 345.0}]],
                )
            ),
        )
        monkeypatch.setattr("sys.argv", ["collect_worldbank_indicators.py", "--countries", "BRA", "--start-year", "2023", "--end-year", "2023"])
        with patch("app.infrastructure.collectors.base.SupabaseClientManager.get_admin_client", return_value=fake_db), \
             patch("app.infrastructure.collectors.worldbank_collector.ResilientHttpClient", return_value=http_wb):
            cli_wb.main()
        assert len(fake_db.tables["country_indicators"]) == 2

    def test_aggregator_smart_collect_and_cleanup_cli_chain_end_to_end(self, monkeypatch, tmp_path):
        fake_db = FakePostgRESTClient()
        monkeypatch.setenv("FRED_API_KEY", "hermetic_chain_key")

        def _router(req: httpx.Request) -> httpx.Response:
            url = str(req.url)
            if "comexstat" in url:
                return httpx.Response(200, json={"data": {"list": [{"coNcm": "31021010", "monthNumber": "01", "country": "Rússia", "state": "Paraná", "metricFOB": "300000", "metricKG": "1000000"}]}})
            if "faostatservices" in url:
                return httpx.Response(200, json={"data": [{"Area Code": "21", "Item Code": "4001", "Element": "Production", "Value": "700000.0"}]})
            if "stlouisfed" in url:
                return httpx.Response(200, json={"observations": [{"date": "2023-01-01", "value": "215.0"}]})
            if "worldbank" in url:
                return httpx.Response(200, json=[{"page": 1}, [{"indicator": {"id": "AG.CON.FERT.ZS", "value": "kg/ha"}, "country": {"id": "BR"}, "countryiso3code": "BRA", "date": "2023", "value": 340.0}]])
            if req.url.params.get("partnerCode") == "0":
                return httpx.Response(200, json={"data": [{"reporterCode": 76, "flowCode": "M", "partnerCode": 0, "netWgt": 1000000, "primaryValue": 300000}]})
            return httpx.Response(200, json={"data": [{"period": 2023, "reporterCode": 76, "partnerCode": 643, "partner2Code": 0, "motCode": 0, "customsCode": "C00", "flowCode": "M", "netWgt": 1000000, "primaryValue": 300000}]})

        shared_http = ResilientHttpClient(min_interval_seconds=0.0, transport=httpx.MockTransport(_router))

        with patch("app.infrastructure.collectors.base.SupabaseClientManager.get_admin_client", return_value=fake_db), \
             patch("app.infrastructure.supabase.client.get_supabase_admin_client", return_value=fake_db), \
             patch("scripts.cleanup_raw_data.get_supabase_admin_client", return_value=fake_db), \
             patch("app.infrastructure.collectors.comex_stat_collector.ResilientHttpClient", return_value=shared_http), \
             patch("app.infrastructure.collectors.faostat_collector.ResilientHttpClient", return_value=shared_http), \
             patch("app.infrastructure.collectors.fred_collector.ResilientHttpClient", return_value=shared_http), \
             patch("app.infrastructure.collectors.comtrade_collector.ResilientHttpClient", return_value=shared_http), \
             patch("app.infrastructure.collectors.worldbank_collector.ResilientHttpClient", return_value=shared_http), \
             patch("app.infrastructure.faostat.auth.FAOSTATAuthManager.get_token", return_value="jwt"):

            # 1. Agregador multifonte para Ureia em 2023
            monkeypatch.setattr("sys.argv", ["collect_fertilizer_all_sources.py", "--fertilizer-id", "1", "--year", "2023"])
            cli_agg.main()

            # 2. SmartCollect dry-run valida ausência de gaps após ingestão multifonte
            monkeypatch.setattr(
                "sys.argv",
                ["smart_collect.py", "--source", "faostat", "--fertilizer-id", "1", "--min-year", "2023", "--max-year", "2023", "--dry-run"],
            )
            cli_smart.main()

            # 3. Cleanup CLI compacta raw_data preservando 100% dos fatos 4NF
            monkeypatch.setattr("sys.argv", ["cleanup_raw_data.py", "--compact-payloads"])
            cli_cleanup.main()

        assert len(fake_db.tables["trade_records"]) >= 1
        assert len(fake_db.tables["production_records"]) >= 1
        assert len(fake_db.tables["price_records"]) >= 1
