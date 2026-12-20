"""Testes de integração hermética: Coletores HTTP -> Banco 4NF -> Repositório -> MarketQueryService -> Analytics."""

from __future__ import annotations

import json
import httpx
import pytest

from app.application.use_cases.market.market_query_service import MarketQueryService
from app.domain.analytics.comparative import (
    build_unit_price_pivot,
    compute_hhi_concentration,
    compute_parity_ratio,
    compute_sankey_routes,
)
from app.domain.analytics.market_rules import compute_brazil_supply_kpis
from app.domain.analytics.observability_rules import (
    build_consistency_heatmap_matrix,
    compute_pipeline_health_kpis,
)
from app.infrastructure.collectors.comex_stat_collector import ComexStatCollector
from app.infrastructure.collectors.comtrade_collector import UNComtradeCollector
from app.infrastructure.collectors.faostat_collector import FAOSTATCollector
from app.infrastructure.collectors.faostat_prices_collector import FAOSTATInputPricesCollector
from app.infrastructure.collectors.fred_collector import FREDCollector
from app.infrastructure.collectors.worldbank_collector import WorldBankCollector
from app.infrastructure.http.resilient_client import ResilientHttpClient
from app.infrastructure.supabase.market_repository import SupabaseMarketRepository
from domain.fertilizers import FERTILIZERS_CATALOG
from tests.integration.fakes import FakePostgRESTClient


def _http_client_from_handler(handler) -> ResilientHttpClient:
    return ResilientHttpClient(
        min_interval_seconds=0.0,
        max_retries=2,
        transport=httpx.MockTransport(handler),
    )


class TestEndToEndDataIngestionToAnalytics:
    def test_comex_stat_ingestion_flows_into_bilateral_trade_and_uf_distribution(self):
        fake_db = FakePostgRESTClient()

        def _comex_handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content.decode("utf-8"))
            if body["flow"] == "import":
                return httpx.Response(
                    200,
                    json={
                        "data": {
                            "list": [
                                {"coNcm": "31021010", "monthNumber": "01", "country": "Rússia", "state": "Mato Grosso", "metricFOB": "900000", "metricKG": "3000000"},
                                {"coNcm": "31021010", "monthNumber": "01", "country": "Rússia", "state": "Paraná", "metricFOB": "300000", "metricKG": "1000000"},
                                {"coNcm": "31021010", "monthNumber": "02", "country": "Catar", "state": "Rio Grande do Sul", "metricFOB": "640000", "metricKG": "2000000"},
                            ]
                        }
                    },
                )
            return httpx.Response(200, json={"data": {"list": []}})

        collector = ComexStatCollector(supabase_client=fake_db, http_client=_http_client_from_handler(_comex_handler))  # type: ignore[arg-type]
        res = collector.run(year=2024, month_start=1, month_end=2, flow="import")
        assert res["status"] == "SUCCESS"
        assert res["records_inserted"] == 2

        repo = SupabaseMarketRepository(client_factory=lambda: fake_db)
        svc = MarketQueryService(repository=repo)

        df_trade = svc.get_bilateral_trade_flows()
        assert len(df_trade) == 2
        ru_row = df_trade[df_trade["exporter_iso3"] == "RUS"].iloc[0]
        assert ru_row["total_quantity_mt"] == pytest.approx(4000.0)
        assert ru_row["total_value_usd"] == pytest.approx(1200000.0)
        assert ru_row["avg_usd_per_mt"] == pytest.approx(300.0)

        df_uf = svc.get_brazil_uf_distribution()
        assert list(df_uf["uf"]) == ["MT", "RS"]
        assert df_uf.iloc[0]["share_pct"] == pytest.approx(4000.0 / 6000.0 * 100.0)

    def test_temporal_asymmetry_transitions_from_pending_production_to_consolidated(self):
        fake_db = FakePostgRESTClient()

        # 1. Ingere apenas importações brasileiras de 2024 via Comex Stat (sem produção FAOSTAT 2024)
        comex_http = _http_client_from_handler(
            lambda req: httpx.Response(
                200,
                json={
                    "data": {
                        "list": [
                            {"coNcm": "31021010", "monthNumber": "03", "country": "Rússia", "state": "Paraná", "metricFOB": "2400000", "metricKG": "8000000"}
                        ]
                    }
                },
            )
        )
        ComexStatCollector(supabase_client=fake_db, http_client=comex_http).run(year=2024, month_start=3, month_end=3, flow="import")  # type: ignore[arg-type]

        svc = MarketQueryService(repository=SupabaseMarketRepository(client_factory=lambda: fake_db))
        df_dep_pending = svc.get_brazil_external_dependency()
        assert len(df_dep_pending) == 1
        assert df_dep_pending.iloc[0]["data_status"] == "PENDING_PRODUCTION"
        assert df_dep_pending["external_dependency_pct"].isna().iloc[0]

        kpis_pending = compute_brazil_supply_kpis(df_dep_pending)
        assert kpis_pending["total_imports_mt"] == pytest.approx(8000.0)
        assert kpis_pending["national_production_mt"] is None
        assert kpis_pending["external_dependency_pct"] is None

        # 2. Ingere produção nacional de 2024 via FAOSTAT RFB (2.000 MT no Brasil)
        fao_http = _http_client_from_handler(
            lambda req: httpx.Response(
                200,
                json={"data": [{"Area Code": "21", "Item Code": "4001", "Element": "Production", "Year": 2024, "Value": "2000.0"}]},
            )
        )
        fao_collector = FAOSTATCollector(supabase_client=fake_db, http_client=fao_http)  # type: ignore[arg-type]
        fao_collector.auth_manager.get_token = lambda: "hermetic-jwt"  # type: ignore[method-assign]
        fao_collector.run(year=2024, area_codes=["21"], fertilizer_id=1)

        df_dep_consolidated = svc.get_brazil_external_dependency()
        assert df_dep_consolidated.iloc[0]["data_status"] == "CONSOLIDATED"
        assert df_dep_consolidated.iloc[0]["apparent_consumption_mt"] == pytest.approx(10000.0)
        assert df_dep_consolidated.iloc[0]["external_dependency_pct"] == pytest.approx(80.0)

        kpis_cons = compute_brazil_supply_kpis(df_dep_consolidated)
        assert kpis_cons["is_high_dependency_alert"] is True

    def test_faostat_global_production_rankings_and_hhi_concentration_integration(self):
        fake_db = FakePostgRESTClient()

        payloads_by_area = {
            "33": [{"Item Code": "4016", "Element": "Production", "Value": "24000000.0"}],  # Canadá
            "185": [{"Item Code": "4016", "Element": "Production", "Value": "10000000.0"}],  # Rússia
            "57": [{"Item Code": "4016", "Element": "Production", "Value": "9000000.0"}],   # Belarus
            "41": [{"Item Code": "4016", "Element": "Production", "Value": "7000000.0"}],   # China
        }

        def _fao_handler(req: httpx.Request) -> httpx.Response:
            area = req.url.params.get("area", "")
            return httpx.Response(200, json={"data": payloads_by_area.get(area, [])})

        fao = FAOSTATCollector(supabase_client=fake_db, http_client=_http_client_from_handler(_fao_handler))  # type: ignore[arg-type]
        fao.auth_manager.get_token = lambda: "hermetic-jwt"  # type: ignore[method-assign]
        res = fao.run(year=2023, area_codes=["33", "185", "57", "41"], fertilizer_id=4)
        assert res["records_inserted"] == 4

        svc = MarketQueryService(repository=SupabaseMarketRepository(client_factory=lambda: fake_db))
        df_prod = svc.get_global_production_rankings()
        assert len(df_prod) == 4
        leader = df_prod[df_prod["rank_position"] == 1].iloc[0]
        assert leader["country_name"] == "Canadá"
        assert leader["global_market_share_pct"] == pytest.approx(48.0)

        kcl_name = df_prod.iloc[0]["fertilizer_name"]
        hhi = compute_hhi_concentration(df_prod, kcl_name, year=2023)
        assert hhi is not None
        # Shares: 48^2 + 20^2 + 18^2 + 14^2 = 2304 + 400 + 324 + 196 = 3224 (> 2500 -> HIGH)
        assert hhi["hhi_score"] == pytest.approx(3224.0)
        assert hhi["hhi_level"] == "HIGH"

    def test_un_comtrade_discovery_and_bilateral_flows_to_sankey_routes(self):
        fake_db = FakePostgRESTClient()

        def _comtrade_handler(req: httpx.Request) -> httpx.Response:
            if "partnerAreas" in str(req.url):
                return httpx.Response(
                    200,
                    json={"results": [{"id": 792, "PartnerCode": 792, "PartnerDesc": "Turkey", "PartnerCodeIsoAlpha2": "TR", "PartnerCodeIsoAlpha3": "TUR", "isGroup": False}]},
                )
            if req.url.params.get("partnerCode") == "0":
                return httpx.Response(
                    200,
                    json={
                        "data": [
                            {"reporterCode": 76, "flowCode": "M", "partnerCode": 0, "netWgt": 5000000000, "primaryValue": 1600000000},
                            {"reporterCode": 643, "flowCode": "X", "partnerCode": 0, "netWgt": 7000000000, "primaryValue": 2100000000},
                        ]
                    },
                )
            rep = int(req.url.params.get("reporterCode", "0"))
            if rep == 76:
                return httpx.Response(
                    200,
                    json={
                        "data": [
                            {"period": 2023, "reporterCode": 76, "partnerCode": 643, "partner2Code": 0, "motCode": 0, "customsCode": "C00", "flowCode": "M", "netWgt": 3500000000, "primaryValue": 1050000000},
                            {"period": 2023, "reporterCode": 76, "partnerCode": 792, "partner2Code": 0, "motCode": 0, "customsCode": "C00", "flowCode": "M", "netWgt": 500000000, "primaryValue": 160000000},
                        ]
                    },
                )
            return httpx.Response(200, json={"data": []})

        ct = UNComtradeCollector(api_key="hermetic", supabase_client=fake_db, http_client=_http_client_from_handler(_comtrade_handler))  # type: ignore[arg-type]
        res = ct.run_auto_top_flows(period=2023, top_n=2, cmd_codes=["310210"])
        assert res["status"] == "SUCCESS"
        assert res["records_inserted"] == 2

        svc = MarketQueryService(repository=SupabaseMarketRepository(client_factory=lambda: fake_db))
        df_flows = svc.get_bilateral_trade_flows()
        sankey = compute_sankey_routes(df_flows, year=2023, metric="Volume (MT)")
        assert len(sankey) == 2
        assert sankey.iloc[0]["exporter_country"] == "Rússia"
        assert sankey.iloc[0]["importer_country"] == "Brasil"
        assert sankey.iloc[0]["total_quantity_mt"] == pytest.approx(3500000.0)

    def test_fred_and_faostat_pp_prices_preserve_unit_isolation_and_parity(self):
        fake_db = FakePostgRESTClient()

        # 1. Ingere série FRED PPI (INDEX_PTS) e Henry Hub (MMBTU)
        def _fred_handler(req: httpx.Request) -> httpx.Response:
            sid = req.url.params.get("series_id")
            if sid == "DHHNGSP":
                return httpx.Response(200, json={"observations": [{"date": "2022-12-01", "value": "5.50"}]})
            return httpx.Response(200, json={"observations": [{"date": "2022-12-01", "value": "240.0"}]})

        fred = FREDCollector(api_key="hermetic", supabase_client=fake_db, http_client=_http_client_from_handler(_fred_handler))  # type: ignore[arg-type]
        fred.run(
            series_list=[
                {"series_id": "WPU0652013A6", "fertilizer_slug": "ureia", "benchmark_id": 1, "unit_code": "INDEX_PTS", "frequency": "MONTHLY"},
                {"series_id": "DHHNGSP", "fertilizer_slug": "amonia-anidra", "benchmark_id": 8, "unit_code": "MMBTU", "frequency": "DAILY", "price_type": "SPOT"},
            ],
            start_date="2022-01-01",
        )

        # 2. Ingere preços físicos USD/MT via FAOSTAT PP para Ureia e DAP em 2 anos
        for yr, urea_p, dap_p in [(2021, 400.0, 800.0), (2022, 500.0, 1000.0)]:
            pp_http = _http_client_from_handler(
                lambda req, u=urea_p, d=dap_p: httpx.Response(
                    200,
                    json={
                        "data": [
                            {"Area Code": "231", "Item Code": "4001", "Value": str(u)},
                            {"Area Code": "231", "Item Code": "4022", "Value": str(d)},
                        ]
                    },
                )
            )
            pp = FAOSTATInputPricesCollector(supabase_client=fake_db, http_client=pp_http)  # type: ignore[arg-type]
            pp.auth_manager.get_token = lambda: "hermetic-jwt"  # type: ignore[method-assign]
            pp.run(year=yr, area_codes=["231"])

        svc = MarketQueryService(repository=SupabaseMarketRepository(client_factory=lambda: fake_db))
        df_prices = svc.get_price_benchmark_trends()
        assert set(df_prices["unit_label"]) == {"Índice PPI (Base 100)", "USD/MMBtu", "USD/MT"}

        # Matriz pivô USD/MT jamais mistura PPI nem MMBtu
        piv_mt = build_unit_price_pivot(df_prices, "USD/MT")
        assert set(piv_mt.columns) == {"Ureia", "Fosfato Diamônico (DAP)"}
        parity = compute_parity_ratio(piv_mt, "Fosfato Diamônico (DAP)", "Ureia", "USD/MT")
        assert parity is not None
        assert parity["curr_ratio"] == pytest.approx(2.0)

    def test_worldbank_idempotency_audit_runs_coverage_and_consistency_heatmap(self):
        fake_db = FakePostgRESTClient()
        payload = [
            {"page": 1, "pages": 1},
            [
                {"indicator": {"id": "AG.CON.FERT.ZS", "value": "Fert kg/ha"}, "country": {"id": "BR"}, "countryiso3code": "BRA", "date": "2022", "value": 340.0},
                {"indicator": {"id": "AG.CON.FERT.ZS", "value": "Fert kg/ha"}, "country": {"id": "US"}, "countryiso3code": "USA", "date": "2022", "value": 130.0},
            ],
        ]
        wb = WorldBankCollector(
            supabase_client=fake_db,  # type: ignore[arg-type]
            http_client=_http_client_from_handler(lambda req: httpx.Response(200, json=payload)),
        )
        wb.run(indicator_id="AG.CON.FERT.ZS", country_codes=["BRA", "USA"], start_year=2022, end_year=2022)
        # Re-execução idempotente: mesmo payload não duplica raw_data nem country_indicators
        wb.run(indicator_id="AG.CON.FERT.ZS", country_codes=["BRA", "USA"], start_year=2022, end_year=2022)

        assert len(fake_db.tables["country_indicators"]) == 2
        assert len(fake_db.tables["raw_data"]) == 1
        assert len(fake_db.tables["data_collection_runs"]) == 2

        # Se o valor mudar no mesmo endpoint, store_raw_payload atualiza o registro existente in-place
        payload_v2 = [
            {"page": 1, "pages": 1},
            [{"indicator": {"id": "AG.CON.FERT.ZS", "value": "Fert kg/ha"}, "country": {"id": "BR"}, "countryiso3code": "BRA", "date": "2022", "value": 355.0}],
        ]
        wb_v2 = WorldBankCollector(
            supabase_client=fake_db,  # type: ignore[arg-type]
            http_client=_http_client_from_handler(lambda req: httpx.Response(200, json=payload_v2)),
        )
        wb_v2.run(indicator_id="AG.CON.FERT.ZS", country_codes=["BRA", "USA"], start_year=2022, end_year=2022)
        assert len(fake_db.tables["raw_data"]) == 1
        assert len(fake_db.tables["country_indicators"]) == 2

        svc = MarketQueryService(repository=SupabaseMarketRepository(client_factory=lambda: fake_db))
        df_runs = svc.get_audit_runs()
        df_sources = svc.get_sources_status()
        health = compute_pipeline_health_kpis(df_runs, df_sources)
        assert health["total_runs"] == 3
        assert health["success_rate_pct"] == pytest.approx(100.0)

        cov = svc.get_database_coverage_summary()
        by_tbl = {t["table"]: t["rows"] for t in cov["tables"]}
        assert by_tbl["country_indicators"] == 2
        assert by_tbl["raw_data"] == 1

    def test_consistency_matrix_view_and_dynamic_fallback_produce_identical_heatmap(self):
        fake_db = FakePostgRESTClient()
        fake_db.tables["trade_records"].append({
            "id": 1,
            "fertilizer_id": 1,
            "flow_type": "IMPORT",
            "exporter_country_id": 5,
            "importer_country_id": 1,
            "period_start_date": "2023-01-01",
            "period_type": "YEAR",
            "standard_quantity_mt": 1000.0,
            "standard_value_usd": 300000.0,
            "source_id": 3,
        })
        fake_db.tables["production_records"].append({
            "id": 1,
            "fertilizer_id": 1,
            "country_id": 1,
            "period_start_date": "2023-01-01",
            "period_type": "YEAR",
            "standard_quantity_mt": 500.0,
            "source_id": 2,
        })
        fake_db.tables["price_records"].append({
            "id": 1,
            "fertilizer_id": 1,
            "benchmark_id": 2,
            "price_date": "2023-06-01",
            "original_price": 340.0,
            "original_unit_code": "MT",
            "standard_price_usd_per_mt": 340.0,
            "source_id": 9,
        })

        svc = MarketQueryService(repository=SupabaseMarketRepository(client_factory=lambda: fake_db))
        hm_view = build_consistency_heatmap_matrix(svc.get_database_consistency_matrix())

        fake_db.disabled_views.add("v_data_consistency_matrix")
        hm_fallback = build_consistency_heatmap_matrix(svc.get_database_consistency_matrix())

        assert hm_view["summary"] == hm_fallback["summary"]
        assert hm_view["summary"]["synced_count"] == 1

    @pytest.mark.parametrize("fert", FERTILIZERS_CATALOG, ids=[f["slug"] for f in FERTILIZERS_CATALOG])
    def test_catalog_product_roundtrip_across_repository_and_query_service(self, fert):
        fake_db = FakePostgRESTClient()
        svc = MarketQueryService(repository=SupabaseMarketRepository(client_factory=lambda: fake_db))

        profiles = svc.get_fertilizer_profiles()
        matched = profiles[profiles["slug"] == fert["slug"]]
        assert len(matched) == 1
        assert int(matched.iloc[0]["id"]) == fert["id"]

        resolved_by_slug = svc.get_fertilizer_by_slug_or_id(fert["slug"])
        resolved_by_id = svc.get_fertilizer_by_slug_or_id(fert["id"])
        assert resolved_by_slug is not None and resolved_by_slug["id"] == fert["id"]
        assert resolved_by_id is not None and resolved_by_id["slug"] == fert["slug"]

    def test_comex_export_flow_and_http_429_throttling_recovery_to_global_trade_maps(self):
        from unittest.mock import patch

        fake_db = FakePostgRESTClient()
        attempts = {"count": 0}

        def _throttled_comex(req: httpx.Request) -> httpx.Response:
            attempts["count"] += 1
            if attempts["count"] == 1:
                return httpx.Response(429, text="Too Many Requests")
            return httpx.Response(
                200,
                json={
                    "data": {
                        "list": [
                            {"coNcm": "31021010", "monthNumber": "04", "country": "Estados Unidos", "state": "São Paulo", "metricFOB": "500000", "metricKG": "1500000"}
                        ]
                    }
                },
            )

        http = ResilientHttpClient(
            min_interval_seconds=0.0,
            max_retries=2,
            base_backoff_seconds=0.01,
            max_backoff_seconds=0.02,
            transport=httpx.MockTransport(_throttled_comex),
        )
        with patch("time.sleep"):
            collector = ComexStatCollector(supabase_client=fake_db, http_client=http)  # type: ignore[arg-type]
            res = collector.run(year=2024, month_start=4, month_end=4, flow="export", ncms=["31021010"])

        assert attempts["count"] == 2
        assert res["records_inserted"] == 1

        svc = MarketQueryService(repository=SupabaseMarketRepository(client_factory=lambda: fake_db))
        exp_map = svc.get_global_map_data(fertilizer_id=1, year=2024, flow_type="Exportação")
        imp_map = svc.get_global_map_data(fertilizer_id=1, year=2024, flow_type="Importação")
        assert exp_map.iloc[0]["country_iso3"] == "BRA"
        assert imp_map.iloc[0]["country_iso3"] == "USA"

    def test_supabase_fertilizer_and_raw_data_repositories_crud_against_fake_postgrest(self):
        from app.infrastructure.supabase.repository import (
            SupabaseFertilizerRepository,
            SupabaseRawDataRepository,
        )

        fake_db = FakePostgRESTClient()
        fert_repo = SupabaseFertilizerRepository(client=fake_db)  # type: ignore[arg-type]
        raw_repo = SupabaseRawDataRepository(client=fake_db)  # type: ignore[arg-type]

        all_ferts = fert_repo.find_all()
        assert len(all_ferts) == 12
        urea = fert_repo.find_by_id(1)
        assert urea is not None and urea["slug"] == "ureia"

        saved_raw = raw_repo.save_raw_payload(
            source_id="4",
            collected_at="2026-12-20T10:00:00Z",
            reference_date="2026-12-01",
            raw_payload={"items": [1, 2, 3]},
        )
        assert saved_raw["id"] is not None
        fetched = raw_repo.find_by_source("4")
        assert len(fetched) == 1 and fetched[0]["raw_payload"] == {"items": [1, 2, 3]}
