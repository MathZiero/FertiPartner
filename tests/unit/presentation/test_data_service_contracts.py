"""Testes unitários de alta rigidez para contratos e esquemas dos DataFrames do FertiDataService (com stub Supabase)."""

import pandas as pd
import pytest
from unittest.mock import MagicMock, patch

from app.presentation.streamlit.services.data_service import FertiDataService


def _build_fake_supabase() -> MagicMock:
    """Stub determinístico de respostas reais do Supabase para validar contratos sem rede."""
    table_data = {
        "v_fertilizer_profiles": [],  # Exercita fallback apenas do catálogo técnico fixo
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
            },
            {
                "fertilizer_id": 1,
                "fertilizer_name": "Ureia",
                "country_id": 1,
                "country_name": "Brasil",
                "country_iso3": "BRA",
                "production_year": 2023,
                "standard_quantity_mt": 650000.0,
                "global_total_mt": 79100000.0,
                "global_market_share_pct": 0.82,
                "rank_position": 2,
            },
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
                "benchmark_name": "Ureia Prill/Granulada FOB Golfo dos EUA",
                "hub_port_name": "NOLA",
                "incoterm": "FOB",
                "price_date": "2024-01-01",
                "standard_price_usd_per_mt": 380.0,
                "original_price": 380.0,
                "original_unit_code": "MT",
                "month_over_month_pct_change": -2.4,
                "moving_avg_3m_usd": 395.0,
            }
        ],
        "brazil_trade_details": [
            {"trade_record_id": 1, "brazilian_state_uf": "MT", "trade_records": {"standard_quantity_mt": 4000.0}},
            {"trade_record_id": 2, "brazilian_state_uf": "PR", "trade_records": {"standard_quantity_mt": 2000.0}},
            {"trade_record_id": 3, "brazilian_state_uf": "RS", "trade_records": {"standard_quantity_mt": 1500.0}},
            {"trade_record_id": 4, "brazilian_state_uf": "GO", "trade_records": {"standard_quantity_mt": 1000.0}},
            {"trade_record_id": 5, "brazilian_state_uf": "MG", "trade_records": {"standard_quantity_mt": 700.0}},
            {"trade_record_id": 6, "brazilian_state_uf": "SP", "trade_records": {"standard_quantity_mt": 400.0}},
            {"trade_record_id": 7, "brazilian_state_uf": "MS", "trade_records": {"standard_quantity_mt": 250.0}},
            {"trade_record_id": 8, "brazilian_state_uf": "BA", "trade_records": {"standard_quantity_mt": 150.0}},
        ],
        "data_collection_runs": [
            {
                "status": "SUCCESS",
                "records_inserted": 120,
                "records_fetched": 200,
                "started_at": "2026-12-01T08:00:00Z",
                "finished_at": "2026-12-01T08:00:10Z",
                "metadata": {"year": 2024, "flow": "import"},
                "data_sources": {"name": "Comex Stat (MDIC)", "code": "COMEXSTAT_IMP"},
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
def clear_streamlit_cache():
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


class TestFertiDataServiceContracts:
    """Validações estritas de esquema, tipos e integridade para todos os métodos de dados."""

    def test_get_fertilizer_profiles_schema(self):
        with patch.object(FertiDataService, "_get_client", return_value=_build_fake_supabase()):
            df = FertiDataService.get_fertilizer_profiles()
        assert isinstance(df, pd.DataFrame)
        assert not df.empty
        assert len(df) >= 12

        required_cols = [
            "id",
            "slug",
            "canonical_name",
            "category_name",
            "chemical_formula",
            "cas_rn",
            "hs_ncm_codes",
            "typical_nutrients",
        ]
        for col in required_cols:
            assert col in df.columns
            assert df[col].notna().all()

    def test_get_global_production_rankings_schema(self):
        with patch.object(FertiDataService, "_get_client", return_value=_build_fake_supabase()):
            df = FertiDataService.get_global_production_rankings()
        assert isinstance(df, pd.DataFrame)
        assert not df.empty

        required_cols = [
            "fertilizer_name",
            "country_name",
            "country_iso3",
            "standard_quantity_mt",
            "global_market_share_pct",
            "rank_position",
        ]
        for col in required_cols:
            assert col in df.columns

        assert (df["standard_quantity_mt"] >= 0).all()
        assert (df["global_market_share_pct"] >= 0.0).all()
        assert (df["global_market_share_pct"] <= 100.0).all()
        assert (df["rank_position"] >= 1).all()

    def test_get_bilateral_trade_flows_schema(self):
        with patch.object(FertiDataService, "_get_client", return_value=_build_fake_supabase()):
            df = FertiDataService.get_bilateral_trade_flows()
        assert isinstance(df, pd.DataFrame)
        assert not df.empty

        required_cols = [
            "fertilizer_name",
            "exporter_country",
            "importer_country",
            "total_quantity_mt",
            "total_value_usd",
            "avg_usd_per_mt",
        ]
        for col in required_cols:
            assert col in df.columns

        assert (df["total_quantity_mt"].dropna() >= 0).all()
        assert (df["total_value_usd"].dropna() >= 0).all()
        assert (df["avg_usd_per_mt"].dropna() >= 0).all()

    def test_get_brazil_external_dependency_schema(self):
        with patch.object(FertiDataService, "_get_client", return_value=_build_fake_supabase()):
            df = FertiDataService.get_brazil_external_dependency()
        assert isinstance(df, pd.DataFrame)
        assert not df.empty

        required_cols = [
            "fertilizer_name",
            "ref_year",
            "national_production_mt",
            "total_imports_mt",
            "total_exports_mt",
            "apparent_consumption_mt",
            "external_dependency_pct",
        ]
        for col in required_cols:
            assert col in df.columns

        valid_deps = df["external_dependency_pct"].dropna()
        assert (valid_deps >= 0.0).all()
        assert (valid_deps <= 200.0).all()

    def test_get_price_benchmark_trends_schema(self):
        with patch.object(FertiDataService, "_get_client", return_value=_build_fake_supabase()):
            df = FertiDataService.get_price_benchmark_trends()
        assert isinstance(df, pd.DataFrame)
        assert not df.empty

        required_cols = [
            "fertilizer_id",
            "fertilizer_name",
            "nutrient_type",
            "benchmark_name",
            "price_date",
            "metric_value",
            "unit_label",
        ]
        for col in required_cols:
            assert col in df.columns
        assert (df["metric_value"] > 0).all()

    def test_get_brazil_uf_distribution_schema(self):
        with patch.object(FertiDataService, "_get_client", return_value=_build_fake_supabase()):
            df = FertiDataService.get_brazil_uf_distribution()
        assert isinstance(df, pd.DataFrame)
        assert not df.empty
        assert len(df) == 8

        required_cols = ["uf", "state_name", "share_pct", "quantity_mt"]
        for col in required_cols:
            assert col in df.columns
        assert 99.0 <= df["share_pct"].sum() <= 101.0

    def test_get_audit_runs_schema(self):
        with patch.object(FertiDataService, "_get_client", return_value=_build_fake_supabase()):
            df = FertiDataService.get_audit_runs()
        assert isinstance(df, pd.DataFrame)
        assert not df.empty
        for col in ["source_name", "source_code", "status", "records_count"]:
            assert col in df.columns

    def test_get_global_map_data_all_flow_types(self):
        with patch.object(FertiDataService, "_get_client", return_value=_build_fake_supabase()):
            for flow in ["Produção", "Exportação", "Importação"]:
                df_map = FertiDataService.get_global_map_data(fertilizer_name="Ureia", year=2023, flow_type=flow)
                assert isinstance(df_map, pd.DataFrame)
                assert not df_map.empty, f"Mapa global vazio para o fluxo: {flow}"
                assert "country_iso3" in df_map.columns
                assert "standard_quantity_mt" in df_map.columns

    def test_get_fertilizer_by_slug_or_id_strict(self):
        f1 = FertiDataService.get_fertilizer_by_slug_or_id("ureia")
        assert f1 is not None
        assert f1["id"] == 1
        assert f1["canonical_name"] == "Ureia"

        f2 = FertiDataService.get_fertilizer_by_slug_or_id(2)
        assert f2 is not None
        assert f2["slug"] == "map"

        assert FertiDataService.get_fertilizer_by_slug_or_id("inexistente_xyz") is None
        assert FertiDataService.get_fertilizer_by_slug_or_id(9999) is None
