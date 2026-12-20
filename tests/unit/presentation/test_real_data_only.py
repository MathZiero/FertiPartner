"""Testes unitários rigorosos (TDD) garantindo zero dados mockados/sintéticos na aplicação."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch
import pandas as pd
import pytest

import app.presentation.streamlit.services.data_service as ds_module
import app.presentation.streamlit.services.news_service as ns_module
from app.presentation.streamlit.services.data_service import FertiDataService
from app.presentation.streamlit.services.news_service import GoogleNewsService


@pytest.fixture(autouse=True)
def clear_caches():
    for method_name in (
        "check_connection",
        "get_fertilizer_profiles",
        "get_global_production_rankings",
        "get_bilateral_trade_flows",
        "get_brazil_external_dependency",
        "get_database_consistency_matrix",
        "get_price_benchmark_trends",
        "get_brazil_uf_distribution",
        "get_audit_runs",
        "get_sources_status",
        "get_global_map_data",
    ):
        fn = getattr(FertiDataService, method_name, None)
        if fn is not None and hasattr(fn, "clear"):
            fn.clear()
    if hasattr(GoogleNewsService.fetch_fertilizer_news, "clear"):
        GoogleNewsService.fetch_fertilizer_news.clear()


class TestNoMockConstantsExist:
    """Garante remoção definitiva de constantes e geradores de dados mockados."""

    @pytest.mark.parametrize(
        "forbidden_attr",
        [
            "MOCK_FERTILIZERS",
            "MOCK_GLOBAL_PRODUCTION",
            "MOCK_BRAZIL_DEPENDENCY",
            "MOCK_TRADE_FLOWS",
            "MOCK_PRICE_TRENDS",
            "MOCK_BRAZIL_UF_DATA",
            "MOCK_AUDIT_RUNS",
        ],
    )
    def test_data_service_has_no_mock_constants(self, forbidden_attr: str):
        assert not hasattr(ds_module, forbidden_attr), f"Constante mock proibida ainda existe: {forbidden_attr}"

    def test_data_service_has_no_offline_production_benchmark_fallback(self):
        assert not hasattr(FertiDataService, "_build_fallback_production_rankings")

    @pytest.mark.parametrize("forbidden_attr", ["MOCK_FERTILIZER_NEWS", "_generate_mock_news"])
    def test_news_service_has_no_mock_constants(self, forbidden_attr: str):
        assert not hasattr(ns_module, forbidden_attr), f"Mock de notícias proibido ainda existe: {forbidden_attr}"

    def test_news_service_has_no_fallback_news_method(self):
        assert not hasattr(GoogleNewsService, "get_fallback_news")


class TestEmptyWhenSupabaseUnavailable:
    """Quando o Supabase está indisponível ou vazio, métodos de mercado devem retornar vazio (zero mocks)."""

    def test_all_market_methods_return_empty_when_client_is_none(self):
        with patch.object(FertiDataService, "_get_client", return_value=None):
            assert FertiDataService.get_global_production_rankings().empty
            assert FertiDataService.get_bilateral_trade_flows().empty
            assert FertiDataService.get_brazil_external_dependency().empty
            assert FertiDataService.get_database_consistency_matrix().empty
            assert FertiDataService.get_price_benchmark_trends().empty
            assert FertiDataService.get_brazil_uf_distribution().empty
            assert FertiDataService.get_audit_runs().empty
            assert FertiDataService.get_sources_status().empty
            assert FertiDataService.get_years_for_flow_type("Produção") == []
            assert FertiDataService.get_years_for_flow_type("Importação") == []
            assert FertiDataService.get_global_map_data("Ureia", 2024, "Produção").empty

    def test_price_trends_never_injects_synthetic_kcl_or_map(self):
        """Mesmo que o banco retorne apenas Ureia, não deve fabricar séries sintéticas de KCl ou MAP."""
        real_rows = [
            {
                "fertilizer_id": 1,
                "fertilizer_name": "Ureia",
                "benchmark_id": 2,
                "benchmark_name": "Índice PPI EUA — Ureia",
                "hub_port_name": "NOLA",
                "incoterm": "FOB",
                "price_date": "2024-01-01",
                "original_price": 320.5,
                "original_unit_code": "INDEX_PTS",
                "currency_code": "USD",
                "price_type": "PPI_INDEX",
                "frequency": "MONTHLY",
                "standard_price_usd_per_mt": None,
                "month_over_month_pct_change": 1.2,
                "moving_avg_3m_usd": 318.0,
            }
        ]
        with patch.object(FertiDataService, "_get_client", return_value=MagicMock()), \
             patch.object(FertiDataService, "_fetch_all_paginated", return_value=real_rows):
            df = FertiDataService.get_price_benchmark_trends()

        assert len(df) == 1
        assert set(df["fertilizer_id"].unique()) == {1}
        assert not df["fertilizer_name"].str.contains("Potássio|KCl|MAP", case=False, na=False).any()

    def test_brazil_uf_distribution_uses_real_trade_volumes_not_fake_multiplier(self):
        """Deve somar toneladas reais via join trade_records(standard_quantity_mt), nunca multiplicar count * 100000."""
        real_uf_rows = [
            {"trade_record_id": 1, "brazilian_state_uf": "MT", "trade_records": {"standard_quantity_mt": 2500.0}},
            {"trade_record_id": 2, "brazilian_state_uf": "MT", "trade_records": {"standard_quantity_mt": 1500.0}},
            {"trade_record_id": 3, "brazilian_state_uf": "PR", "trade_records": {"standard_quantity_mt": 1000.0}},
        ]
        with patch.object(FertiDataService, "_get_client", return_value=MagicMock()), \
             patch.object(FertiDataService, "_fetch_all_paginated", return_value=real_uf_rows):
            df = FertiDataService.get_brazil_uf_distribution()

        assert len(df) == 2
        mt_row = df[df["uf"] == "MT"].iloc[0]
        pr_row = df[df["uf"] == "PR"].iloc[0]
        assert mt_row["quantity_mt"] == pytest.approx(4000.0)
        assert pr_row["quantity_mt"] == pytest.approx(1000.0)
        assert mt_row["share_pct"] == pytest.approx(80.0)
        assert pr_row["share_pct"] == pytest.approx(20.0)

    def test_news_service_returns_empty_dataframe_when_rss_fails(self):
        with patch("urllib.request.urlopen", side_effect=OSError("Network unreachable")):
            df = GoogleNewsService.fetch_fertilizer_news()
        assert isinstance(df, pd.DataFrame)
        assert df.empty


class TestPaginationAndParenthesesFiltering:
    """Garante paginação em produção global e filtro correto para nomes com parênteses."""

    def test_global_production_rankings_uses_pagination(self):
        rows = [
            {
                "fertilizer_id": 1,
                "fertilizer_name": "Ureia",
                "country_id": i,
                "country_name": f"Pais {i}",
                "country_iso3": f"P{i:02d}",
                "production_year": 2023,
                "standard_quantity_mt": 1000.0,
                "global_total_mt": 1200000.0,
                "global_market_share_pct": 0.08,
                "rank_position": i,
            }
            for i in range(1, 1201)
        ]
        with patch.object(FertiDataService, "_get_client", return_value=MagicMock()), \
             patch.object(FertiDataService, "_fetch_all_paginated", return_value=rows) as mock_pag:
            df = FertiDataService.get_global_production_rankings()

        mock_pag.assert_called_once()
        assert len(df) == 1200

    def test_filter_matches_fertilizer_names_with_parentheses(self):
        prod_rows = [
            {
                "fertilizer_id": 2,
                "fertilizer_name": "Fosfato Monoamônico (MAP)",
                "country_id": 2,
                "country_name": "China",
                "country_iso3": "CHN",
                "production_year": 2023,
                "standard_quantity_mt": 18000000.0,
                "global_total_mt": 30000000.0,
                "global_market_share_pct": 60.0,
                "rank_position": 1,
            },
            {
                "fertilizer_id": 4,
                "fertilizer_name": "Cloreto de Potássio (KCl / MOP) Granulado",
                "country_id": 6,
                "country_name": "Canadá",
                "country_iso3": "CAN",
                "production_year": 2023,
                "standard_quantity_mt": 22000000.0,
                "global_total_mt": 60000000.0,
                "global_market_share_pct": 36.67,
                "rank_position": 1,
            },
        ]
        with patch.object(FertiDataService, "_get_client", return_value=MagicMock()), \
             patch.object(FertiDataService, "_fetch_all_paginated", return_value=prod_rows):
            df_map = FertiDataService.get_global_map_data(
                fertilizer_name="Cloreto de Potássio (KCl / MOP)",
                year=2023,
                flow_type="Produção",
            )
            assert len(df_map) == 1
            assert df_map.iloc[0]["country_iso3"] == "CAN"


class TestViewsCleanOfHardcodedMarketData:
    """Garante que views não possuem números de mercado hardcoded nem bugs de emoji."""

    def test_micronutrients_view_has_no_hardcoded_market_numbers(self):
        from app.presentation.streamlit.views import v_micronutrients

        for item in v_micronutrients.MICRONUTRIENTS_TECHNICAL_SPECS:
            assert "market_volume_mt" not in item
            assert "import_share_pct" not in item
            assert "element" in item
            assert "role" in item
            assert "sources" in item

    def test_market_overview_has_no_hardcoded_kpi_fallbacks(self):
        path = (
            Path(__file__).resolve().parents[3]
            / "src" / "app" / "presentation" / "streamlit" / "views" / "v01_market_overview.py"
        )
        src = path.read_text(encoding="utf-8")
        assert "41500000.0" not in src
        assert "184000000.0" not in src
        assert "+5.4% YoY" not in src
        assert "+1.2 p.p." not in src

    def test_catalog_view_macro_category_comparison_has_no_emoji_mismatch(self):
        path = (
            Path(__file__).resolve().parents[3]
            / "src" / "app" / "presentation" / "streamlit" / "views" / "v02_fertilizers_catalog.py"
        )
        src = path.read_text(encoding="utf-8")
        assert "🌱" not in src
        assert "🌿" not in src
