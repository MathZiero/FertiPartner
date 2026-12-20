"""Testes unitários rigorosos para MarketQueryService (camada de aplicação)."""

from __future__ import annotations

from unittest.mock import MagicMock
import pytest

from app.application.use_cases.market.market_query_service import MarketQueryService
from domain.fertilizers import FERTILIZERS_CATALOG


def _make_repo(client_online: bool = True) -> MagicMock:
    repo = MagicMock()
    repo.get_client.return_value = MagicMock() if client_online else None
    repo.check_connection.return_value = client_online
    return repo


class TestMarketQueryService:
    def test_offline_repository_returns_catalog_profiles_and_empty_analytical_frames(self):
        repo = _make_repo(client_online=False)
        repo.fetch_audit_runs.return_value = []
        repo.fetch_sources_and_recent_runs.return_value = ([], [])
        repo.count_table_rows.return_value = None

        svc = MarketQueryService(repository=repo)
        assert svc.check_connection() is False
        assert len(svc.get_fertilizer_profiles()) == len(FERTILIZERS_CATALOG)
        assert svc.get_global_production_rankings().empty
        assert svc.get_bilateral_trade_flows().empty
        assert svc.get_brazil_external_dependency().empty
        assert svc.get_database_consistency_matrix().empty
        assert svc.get_price_benchmark_trends().empty
        assert svc.get_brazil_uf_distribution().empty
        assert svc.get_audit_runs().empty
        assert svc.get_sources_status().empty
        assert svc.get_years_for_flow_type("Produção") == []
        assert svc.get_years_for_flow_type("Exportação") == []
        assert svc.get_global_map_data(flow_type="Produção").empty
        assert svc.get_global_map_data(flow_type="Exportação").empty
        assert svc.get_global_map_data(flow_type="FluxoDesconhecido").empty

    def test_online_queries_coerce_numerics_and_apply_domain_rules(self):
        repo = _make_repo(client_online=True)

        def _fake_fetch(table_or_view, **kwargs):
            if table_or_view == "v_fertilizer_profiles":
                return [{"id": 1, "slug": "ureia", "canonical_name": "Ureia"}]
            if table_or_view == "v_global_production_rankings":
                return [
                    {
                        "fertilizer_id": "1",
                        "fertilizer_name": "Ureia",
                        "country_id": "41",
                        "country_name": "China",
                        "country_iso3": "CHN",
                        "production_year": "2023",
                        "standard_quantity_mt": "59800000",
                        "global_total_mt": "100000000",
                        "global_market_share_pct": "59.8",
                        "rank_position": "1",
                    }
                ]
            if table_or_view == "v_bilateral_trade_flows":
                return [
                    {
                        "fertilizer_id": "1",
                        "fertilizer_name": "Ureia",
                        "trade_year": "2023",
                        "flow_type": "IMPORT",
                        "exporter_id": "643",
                        "exporter_country": "Rússia",
                        "exporter_iso3": "RUS",
                        "importer_id": "76",
                        "importer_country": "Brasil",
                        "importer_iso3": "BRA",
                        "total_quantity_mt": "2500000",
                        "total_value_usd": "800000000",
                        "avg_usd_per_mt": "320.0",
                    }
                ]
            if table_or_view == "v_brazil_external_dependency":
                return [
                    {
                        "fertilizer_id": "1",
                        "fertilizer_name": "Ureia",
                        "ref_year": "2024",
                        "national_production_mt": None,
                        "total_imports_mt": "7000000",
                        "total_exports_mt": "0",
                        "apparent_consumption_mt": "7000000",
                        "external_dependency_pct": "100.0",
                    }
                ]
            if table_or_view == "v_price_benchmark_trends":
                return [
                    {
                        "fertilizer_id": "1",
                        "fertilizer_name": "Ureia",
                        "benchmark_id": "1",
                        "benchmark_name": "PPI Ureia",
                        "price_date": "2024-03-01",
                        "original_unit_code": "INDEX_PTS",
                        "original_price": "240.5",
                        "standard_price_usd_per_mt": None,
                    }
                ]
            if table_or_view == "brazil_trade_details":
                return [{"brazilian_state_uf": "MT", "trade_records": {"standard_quantity_mt": 1500.0}}]
            return []

        repo.fetch_all_paginated.side_effect = _fake_fetch
        repo.count_table_rows.side_effect = lambda tbl: 42 if tbl == "trade_records" else 10
        repo.fetch_audit_runs.return_value = [
            {"source_id": 1, "status": "SUCCESS", "started_at": "2026-12-19T12:00:00Z"}
        ]

        svc = MarketQueryService(repository=repo)

        assert len(svc.get_fertilizer_profiles()) == 1
        df_prod = svc.get_global_production_rankings()
        assert df_prod.iloc[0]["production_year"] == 2023
        assert df_prod.iloc[0]["standard_quantity_mt"] == pytest.approx(59800000.0)

        df_trade = svc.get_bilateral_trade_flows()
        assert df_trade.iloc[0]["total_quantity_mt"] == pytest.approx(2500000.0)

        df_dep = svc.get_brazil_external_dependency()
        assert df_dep.iloc[0]["data_status"] == "PENDING_PRODUCTION"
        assert df_dep["external_dependency_pct"].isna().iloc[0]

        df_prices = svc.get_price_benchmark_trends()
        assert df_prices.iloc[0]["unit_label"] == "Índice PPI (Base 100)"
        assert df_prices.iloc[0]["metric_value"] == pytest.approx(240.5)

        df_uf = svc.get_brazil_uf_distribution()
        assert df_uf.iloc[0]["uf"] == "MT"

        assert svc.get_years_for_flow_type("Produção", fertilizer_id=1) == [2023]
        assert svc.get_years_for_flow_type("Exportação", fertilizer_id=1) == [2023]

        map_prod = svc.get_global_map_data(flow_type="Produção", year=2023, fertilizer_id=1)
        assert map_prod.iloc[0]["ref_year"] == 2023

        map_exp = svc.get_global_map_data(flow_type="Exportação", year=2023, fertilizer_id=1)
        assert map_exp.iloc[0]["country_iso3"] == "RUS"

        cov = svc.get_database_coverage_summary()
        assert cov["connected"] is True
        assert cov["last_run_at"] == "2026-12-19T12:00:00Z"
        assert cov["tables"][0]["rows"] == 42
        assert svc.get_fertilizer_by_slug_or_id("ureia")["id"] == 1

    def test_consistency_matrix_uses_view_or_falls_back_to_base_tables(self):
        repo = _make_repo(client_online=True)
        # 1. View disponível
        repo.fetch_all_paginated.return_value = [
            {
                "ref_year": "2023",
                "fertilizer_id": "1",
                "fertilizer_name": "Ureia",
                "trade_records_count": "12",
                "prod_records_count": "10",
                "producing_countries_count": "8",
                "price_points_count": "12",
                "synchronization_status": "FULLY_SYNCHRONIZED",
            }
        ]
        svc = MarketQueryService(repository=repo)
        df_view = svc.get_database_consistency_matrix()
        assert int(df_view.iloc[0]["ref_year"]) == 2023

        # 2. View lança erro -> fallback dinâmico pelas tabelas base
        def _fallback_fetch(table_or_view, **kwargs):
            if table_or_view == "v_data_consistency_matrix":
                raise RuntimeError("relation v_data_consistency_matrix does not exist")
            if table_or_view == "trade_records":
                return [{"id": 1, "fertilizer_id": 1, "period_start_date": "2023-05-01"}]
            if table_or_view == "production_records":
                return [{"id": 1, "fertilizer_id": 1, "period_start_date": "2023-01-01", "country_id": 10}]
            if table_or_view == "price_records":
                return [{"id": 1, "fertilizer_id": 1, "price_date": "2023-06-01"}]
            if table_or_view == "fertilizers":
                return [{"id": 1, "canonical_name": "Ureia"}]
            return []

        repo.fetch_all_paginated.side_effect = _fallback_fetch
        df_fb = svc.get_database_consistency_matrix()
        assert not df_fb.empty
        assert df_fb.iloc[0]["synchronization_status"] == "FULLY_SYNCHRONIZED"

    def test_repository_exceptions_degrade_gracefully_to_empty_frames(self):
        repo = _make_repo(client_online=True)
        repo.fetch_all_paginated.side_effect = RuntimeError("PostgREST timeout")
        svc = MarketQueryService(repository=repo)

        assert len(svc.get_fertilizer_profiles()) == len(FERTILIZERS_CATALOG)
        assert svc.get_global_production_rankings().empty
        assert svc.get_bilateral_trade_flows().empty
        assert svc.get_brazil_external_dependency().empty
        assert svc.get_database_consistency_matrix().empty
        assert svc.get_price_benchmark_trends().empty
        assert svc.get_brazil_uf_distribution().empty
