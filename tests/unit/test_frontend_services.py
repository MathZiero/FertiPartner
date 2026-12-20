"""Testes unitários para os serviços, componentes e temas do front-end Streamlit (com stub Supabase)."""

from unittest.mock import MagicMock, patch
import pytest
import pandas as pd
import plotly.graph_objects as go

from app.presentation.streamlit.services.data_service import FertiDataService
from app.presentation.streamlit.theme import (
    apply_ferti_theme,
    format_metric_tons,
    format_currency_usd,
    get_default_plotly_config,
)
from app.presentation.streamlit.views import (
    view_market_overview,
    view_fertilizers_catalog,
    view_global_production,
    view_international_trade,
    view_trade_flows_sankey,
    view_price_benchmarks,
    view_brazil_market,
    view_comparative_analytics,
    view_system_health,
)


def _make_stub_client() -> MagicMock:
    table_data = {
        "v_fertilizer_profiles": [],
        "v_global_production_rankings": [
            {
                "fertilizer_id": 1,
                "fertilizer_name": "Ureia",
                "country_id": 2,
                "country_name": "China",
                "country_iso3": "CHN",
                "production_year": 2023,
                "standard_quantity_mt": 58200000.0,
                "global_total_mt": 79100000.0,
                "global_market_share_pct": 73.58,
                "rank_position": 1,
            }
        ],
        "v_bilateral_trade_flows": [
            {
                "fertilizer_id": 1,
                "fertilizer_name": "Ureia",
                "flow_type": "IMPORT",
                "exporter_id": 5,
                "exporter_country": "Rússia",
                "exporter_iso3": "RUS",
                "importer_id": 1,
                "importer_country": "Brasil",
                "importer_iso3": "BRA",
                "trade_year": 2023,
                "total_quantity_mt": 2450000.0,
                "total_value_usd": 955500000.0,
                "avg_usd_per_mt": 390.0,
            }
        ],
        "v_brazil_external_dependency": [
            {
                "fertilizer_id": 1,
                "fertilizer_name": "Ureia",
                "ref_year": 2023,
                "national_production_mt": 650000.0,
                "total_imports_mt": 7120000.0,
                "total_exports_mt": 12000.0,
                "apparent_consumption_mt": 7758000.0,
                "external_dependency_pct": 91.78,
                "data_status": "CONSOLIDATED",
            }
        ],
        "v_price_benchmark_trends": [
            {
                "fertilizer_id": 1,
                "fertilizer_name": "Ureia",
                "benchmark_id": 2,
                "benchmark_name": "Ureia FOB Golfo",
                "price_date": "2024-01-01",
                "standard_price_usd_per_mt": 380.0,
                "original_price": 380.0,
                "original_unit_code": "MT",
            }
        ],
        "brazil_trade_details": [
            {"trade_record_id": 1, "brazilian_state_uf": "MT", "trade_records": {"standard_quantity_mt": 5000.0}},
            {"trade_record_id": 2, "brazilian_state_uf": "PR", "trade_records": {"standard_quantity_mt": 3000.0}},
        ],
        "data_collection_runs": [
            {
                "status": "SUCCESS",
                "records_inserted": 100,
                "records_fetched": 150,
                "started_at": "2026-12-01T08:00:00Z",
                "finished_at": "2026-12-01T08:00:05Z",
                "data_sources": {"name": "Comex Stat", "code": "COMEXSTAT_IMP"},
            }
        ],
    }

    client = MagicMock()

    def _table(name: str):
        rows = table_data.get(name, [])
        q = MagicMock()
        q.select.return_value = q
        q.order.return_value = q
        q.limit.return_value = q
        q.eq.return_value = q
        q.range.side_effect = lambda start, end: MagicMock(
            execute=MagicMock(return_value=MagicMock(data=rows[start : end + 1]))
        )
        q.execute.return_value = MagicMock(data=rows)
        return q

    client.table.side_effect = _table
    return client


@pytest.fixture(autouse=True)
def _clear_data_service_caches():
    for method_name in (
        "get_fertilizer_profiles",
        "get_global_production_rankings",
        "get_bilateral_trade_flows",
        "get_brazil_external_dependency",
        "get_price_benchmark_trends",
        "get_brazil_uf_distribution",
        "get_audit_runs",
        "get_global_map_data",
    ):
        fn = getattr(FertiDataService, method_name, None)
        if fn is not None and hasattr(fn, "clear"):
            fn.clear()


def test_theme_formatters():
    assert format_metric_tons(1_500_000) == "1.50 M MT"
    assert format_metric_tons(2_500) == "2.5 k MT"
    assert format_metric_tons(450) == "450.0 MT"
    assert format_metric_tons(0) == "0 MT"

    assert format_currency_usd(1_200_000_000) == "$ 1.20 B"
    assert format_currency_usd(4_500_000) == "$ 4.50 M"
    assert format_currency_usd(2_500) == "$ 2.5 k"
    assert format_currency_usd(120.5) == "$ 120.50"
    assert format_currency_usd(0) == "$ 0,00"


def test_apply_ferti_theme():
    fig = go.Figure(data=[go.Scatter(x=[1, 2], y=[10, 20])])
    themed_fig = apply_ferti_theme(fig, title="Teste Tema", height=350)
    layout = themed_fig.layout
    assert isinstance(layout, go.Layout)
    assert layout.template is not None
    assert layout.paper_bgcolor == "rgba(0,0,0,0)"
    assert layout.height == 350

    cfg = get_default_plotly_config()
    assert cfg.get("responsive") is True
    assert cfg.get("displaylogo") is False


def test_data_service_fertilizer_profiles():
    with patch.object(FertiDataService, "_get_client", return_value=_make_stub_client()):
        df = FertiDataService.get_fertilizer_profiles()
    assert isinstance(df, pd.DataFrame)
    assert not df.empty
    assert "canonical_name" in df.columns
    assert "chemical_formula" in df.columns
    assert "cas_rn" in df.columns


def test_data_service_global_production():
    with patch.object(FertiDataService, "_get_client", return_value=_make_stub_client()):
        df = FertiDataService.get_global_production_rankings()
    assert isinstance(df, pd.DataFrame)
    assert not df.empty
    assert "country_name" in df.columns
    assert "standard_quantity_mt" in df.columns
    assert "global_market_share_pct" in df.columns


def test_data_service_bilateral_trade():
    with patch.object(FertiDataService, "_get_client", return_value=_make_stub_client()):
        df = FertiDataService.get_bilateral_trade_flows()
    assert isinstance(df, pd.DataFrame)
    assert not df.empty
    assert "exporter_country" in df.columns
    assert "importer_country" in df.columns
    assert "total_quantity_mt" in df.columns


def test_data_service_brazil_dependency():
    with patch.object(FertiDataService, "_get_client", return_value=_make_stub_client()):
        df = FertiDataService.get_brazil_external_dependency()
    assert isinstance(df, pd.DataFrame)
    assert not df.empty
    assert "fertilizer_name" in df.columns
    assert "external_dependency_pct" in df.columns
    assert "apparent_consumption_mt" in df.columns


def test_data_service_price_trends():
    with patch.object(FertiDataService, "_get_client", return_value=_make_stub_client()):
        df = FertiDataService.get_price_benchmark_trends()
    assert isinstance(df, pd.DataFrame)
    assert not df.empty
    assert "metric_value" in df.columns
    assert "benchmark_name" in df.columns


def test_data_service_brazil_uf_distribution():
    with patch.object(FertiDataService, "_get_client", return_value=_make_stub_client()):
        df = FertiDataService.get_brazil_uf_distribution()
    assert isinstance(df, pd.DataFrame)
    assert not df.empty
    assert "uf" in df.columns
    assert "share_pct" in df.columns


def test_data_service_audit_runs():
    with patch.object(FertiDataService, "_get_client", return_value=_make_stub_client()):
        df = FertiDataService.get_audit_runs()
    assert isinstance(df, pd.DataFrame)
    assert not df.empty
    assert "source_name" in df.columns
    assert "source_code" in df.columns
    assert "status" in df.columns
    assert "records_count" in df.columns


def test_views_have_render_view_callable():
    views = [
        view_market_overview,
        view_fertilizers_catalog,
        view_global_production,
        view_international_trade,
        view_trade_flows_sankey,
        view_price_benchmarks,
        view_brazil_market,
        view_comparative_analytics,
        view_system_health,
    ]
    for v in views:
        assert hasattr(v, "render_view")
        assert callable(v.render_view)


def test_data_service_global_map_data_flows():
    with patch.object(FertiDataService, "_get_client", return_value=_make_stub_client()):
        df_prod = FertiDataService.get_global_map_data(fertilizer_name="Ureia", year=2023, flow_type="Produção")
        assert not df_prod.empty
        assert "country_iso3" in df_prod.columns
        assert "standard_quantity_mt" in df_prod.columns

        df_exp = FertiDataService.get_global_map_data(fertilizer_name="Ureia", year=2023, flow_type="Exportação")
        assert not df_exp.empty
        assert "country_iso3" in df_exp.columns
        assert "rank_position" in df_exp.columns

        df_imp = FertiDataService.get_global_map_data(fertilizer_name="Ureia", year=2023, flow_type="Importação")
        assert not df_imp.empty
        assert "country_iso3" in df_imp.columns
        assert "rank_position" in df_imp.columns


def test_data_service_get_fertilizer_by_slug_or_id():
    fert_urea = FertiDataService.get_fertilizer_by_slug_or_id("ureia")
    assert fert_urea is not None
    assert fert_urea["canonical_name"] == "Ureia"
    assert fert_urea["id"] == 1

    fert_map = FertiDataService.get_fertilizer_by_slug_or_id(2)
    assert fert_map is not None
    assert "MAP" in fert_map["canonical_name"]

    fert_kcl = FertiDataService.get_fertilizer_by_slug_or_id("cloreto-de-potassio")
    assert fert_kcl is not None
    assert "KCl" in fert_kcl["canonical_name"]


def test_views_fertilizer_detail_and_micronutrients_callable():
    from app.presentation.streamlit.views.v_fertilizer_detail import render_fertilizer_page
    from app.presentation.streamlit.views.v_micronutrients import render_micronutrients_page

    assert callable(render_fertilizer_page)
    assert callable(render_micronutrients_page)
