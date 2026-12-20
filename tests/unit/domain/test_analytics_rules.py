"""Testes unitários (TDD) para regras puras de negócio extraídas do front-end (domain/analytics)."""

import pandas as pd
import pytest

from app.domain.analytics.market_rules import (
    apply_temporal_asymmetry_guard,
    build_sources_status,
    compute_brazil_supply_kpis,
    compute_consistency_matrix,
    compute_global_map_trade,
    compute_uf_distribution,
    enrich_price_metrics,
    filter_by_fertilizer,
    find_fertilizer_in_catalog,
    format_collection_run_records,
)
from app.domain.analytics.comparative import (
    compute_correlation_and_volatility,
    compute_hhi_concentration,
    compute_parity_ratio,
    compute_price_base_100,
    compute_price_summary_stats,
    compute_price_window_and_kpis,
    compute_sankey_routes,
    compute_top_trade_partners,
)


class TestMarketRules:
    def test_find_fertilizer_in_catalog_by_id_slug_name_and_synonym(self):
        assert find_fertilizer_in_catalog(1)["slug"] == "ureia"
        assert find_fertilizer_in_catalog("cloreto-de-potassio")["slug"] == "cloreto-de-potassio"
        assert find_fertilizer_in_catalog("Fosfato Monoamônico (MAP)")["slug"] == "map"
        assert find_fertilizer_in_catalog("kcl")["slug"] == "cloreto-de-potassio"
        assert find_fertilizer_in_catalog("fertilizante-inexistente-xyz") is None

    def test_filter_by_fertilizer_handles_parentheses_and_id_priority(self):
        df = pd.DataFrame([
            {"fertilizer_id": 1, "fertilizer_name": "Ureia"},
            {"fertilizer_id": 2, "fertilizer_name": "Fosfato Monoamônico (MAP)"},
        ])
        res_by_id = filter_by_fertilizer(df, fertilizer_name="Ureia", fertilizer_id=2)
        assert len(res_by_id) == 1
        assert int(res_by_id.iloc[0]["fertilizer_id"]) == 2

        res_by_name = filter_by_fertilizer(df, fertilizer_name="Fosfato Monoamônico (MAP)")
        assert len(res_by_name) == 1
        assert int(res_by_name.iloc[0]["fertilizer_id"]) == 2

    def test_apply_temporal_asymmetry_guard_nulls_incomplete_rows(self):
        df = pd.DataFrame([
            {
                "fertilizer_id": 1,
                "ref_year": 2024,
                "national_production_mt": None,
                "total_imports_mt": 5000.0,
                "total_exports_mt": 0.0,
                "apparent_consumption_mt": 5000.0,
                "external_dependency_pct": 100.0,
            },
            {
                "fertilizer_id": 4,
                "ref_year": 2023,
                "national_production_mt": 0.0,
                "total_imports_mt": 10000.0,
                "total_exports_mt": 0.0,
                "apparent_consumption_mt": 10000.0,
                "external_dependency_pct": 100.0,
            },
        ])
        out = apply_temporal_asymmetry_guard(df)
        assert out.iloc[0]["data_status"] == "PENDING_PRODUCTION"
        assert pd.isna(out.iloc[0]["apparent_consumption_mt"])
        assert pd.isna(out.iloc[0]["external_dependency_pct"])
        assert out.iloc[1]["data_status"] == "CONSOLIDATED"
        assert out.iloc[1]["external_dependency_pct"] == 100.0

    def test_enrich_price_metrics_preserves_non_mt_units_and_nutrient(self):
        df = pd.DataFrame([
            {
                "fertilizer_name": "Ureia",
                "price_date": "2024-01-01",
                "original_unit_code": "INDEX_PTS",
                "original_price": 245.5,
                "standard_price_usd_per_mt": None,
            },
            {
                "fertilizer_name": "Cloreto de Potássio (KCl)",
                "price_date": "2024-01-01",
                "original_unit_code": "MT",
                "original_price": 320.0,
                "standard_price_usd_per_mt": 320.0,
            },
        ])
        out = enrich_price_metrics(df)
        assert out.iloc[0]["metric_value"] == pytest.approx(245.5)
        assert out.iloc[0]["unit_label"] == "Índice PPI (Base 100)"
        assert out.iloc[0]["nutrient_type"] == "Nitrogenados"
        assert out.iloc[1]["unit_label"] == "USD/MT"
        assert out.iloc[1]["nutrient_type"] == "Potássicos"

    def test_compute_brazil_supply_kpis_preserves_none_when_production_missing(self):
        df_missing = pd.DataFrame([
            {"total_imports_mt": 4000.0, "national_production_mt": None, "total_exports_mt": 0.0}
        ])
        kpis = compute_brazil_supply_kpis(df_missing)
        assert kpis["total_imports_mt"] == 4000.0
        assert kpis["national_production_mt"] is None
        assert kpis["apparent_consumption_mt"] is None
        assert kpis["external_dependency_pct"] is None

        df_full = pd.DataFrame([
            {"total_imports_mt": 8000.0, "national_production_mt": 2000.0, "total_exports_mt": 0.0}
        ])
        kpis2 = compute_brazil_supply_kpis(df_full)
        assert kpis2["apparent_consumption_mt"] == 10000.0
        assert kpis2["external_dependency_pct"] == pytest.approx(80.0)
        assert kpis2["is_high_dependency_alert"] is True

    def test_compute_consistency_matrix_statuses(self):
        raw_t = [
            {"fertilizer_id": 1, "period_start_date": "2023-01-01"},
            {"fertilizer_id": 2, "period_start_date": "2024-01-01"},
        ]
        raw_p = [{"fertilizer_id": 1, "period_start_date": "2023-01-01", "country_id": 10}]
        raw_pr = [{"fertilizer_id": 1, "price_date": "2023-06-01"}]
        fert_map = {1: "Ureia", 2: "MAP"}
        df = compute_consistency_matrix(raw_t, raw_p, raw_pr, fert_map)
        row_u = df[(df["fertilizer_id"] == 1) & (df["ref_year"] == 2023)].iloc[0]
        row_m = df[(df["fertilizer_id"] == 2) & (df["ref_year"] == 2024)].iloc[0]
        assert row_u["synchronization_status"] == "FULLY_SYNCHRONIZED"
        assert row_m["synchronization_status"] == "AWAITING_PRODUCTION_SURVEY"

    def test_compute_uf_distribution_and_global_map_trade(self):
        uf_rows = [
            {"brazilian_state_uf": "MT", "trade_records": {"standard_quantity_mt": 300.0}},
            {"brazilian_state_uf": "PR", "trade_records": {"standard_quantity_mt": 100.0}},
        ]
        df_uf = compute_uf_distribution(uf_rows)
        assert list(df_uf["uf"]) == ["MT", "PR"]
        assert df_uf.iloc[0]["share_pct"] == pytest.approx(75.0)
        assert df_uf.iloc[0]["state_name"] == "Mato Grosso"

        df_trade = pd.DataFrame([
            {
                "exporter_country": "Rússia",
                "exporter_iso3": "RUS",
                "importer_country": "Brasil",
                "importer_iso3": "BRA",
                "trade_year": 2023,
                "total_quantity_mt": 600.0,
                "total_value_usd": 180000.0,
            },
            {
                "exporter_country": "Canadá",
                "exporter_iso3": "CAN",
                "importer_country": "Brasil",
                "importer_iso3": "BRA",
                "trade_year": 2023,
                "total_quantity_mt": 400.0,
                "total_value_usd": 120000.0,
            },
        ])
        df_map = compute_global_map_trade(df_trade, flow_type="Exportação", year=2023)
        assert df_map.iloc[0]["country_name"] == "Rússia"
        assert df_map.iloc[0]["global_market_share_pct"] == pytest.approx(60.0)
        assert int(df_map.iloc[0]["rank_position"]) == 1

    def test_format_collection_runs_and_sources_status(self):
        runs_raw = [
            {
                "source_id": 1,
                "data_sources": {"name": "Comex Stat", "code": "COMEX_STAT"},
                "status": "SUCCESS",
                "records_inserted": 50,
                "records_fetched": 50,
                "started_at": "2024-05-01T10:00:00Z",
                "finished_at": "2024-05-01T10:00:12Z",
                "metadata": {"period": "2024-04", "flow": "import"},
            }
        ]
        df_runs = format_collection_run_records(runs_raw)
        assert df_runs.iloc[0]["execution_time_sec"] == pytest.approx(12.0)
        assert "Período: 2024-04" in df_runs.iloc[0]["requested_data"]

        sources_raw = [{"id": 1, "code": "COMEX_STAT", "name": "Comex Stat", "update_frequency": "MENSAL", "is_active": True}]
        df_src = build_sources_status(sources_raw, runs_raw)
        assert df_src.iloc[0]["last_status"] == "SUCCESS"
        assert int(df_src.iloc[0]["records_inserted"]) == 50


class TestComparativeRules:
    def test_compute_price_base_100_and_summary_stats(self):
        df = pd.DataFrame([
            {"price_date": pd.Timestamp("2024-01-01"), "benchmark_name": "B1", "nutrient_type": "Nitrogenados", "metric_value": 200.0},
            {"price_date": pd.Timestamp("2024-02-01"), "benchmark_name": "B1", "nutrient_type": "Nitrogenados", "metric_value": 250.0},
        ])
        out = compute_price_base_100(df)
        assert out["price_base_100"].tolist() == [pytest.approx(100.0), pytest.approx(125.0)]

        summary = compute_price_summary_stats(df, "USD/MT")
        assert summary.iloc[0]["Variação no Período (%)"] == pytest.approx(25.0)
        assert summary.iloc[0]["Valor Atual"] == pytest.approx(250.0)

    def test_compute_parity_ratio_and_bands(self):
        pivoted = pd.DataFrame(
            {"DAP": [600.0, 620.0, 750.0], "Ureia": [300.0, 310.0, 300.0]},
            index=pd.date_range("2024-01-01", periods=3, freq="MS"),
        )
        result = compute_parity_ratio(pivoted, "DAP", "Ureia", "USD/MT")
        assert result is not None
        assert result["curr_ratio"] == pytest.approx(2.5)
        assert result["avg_ratio"] == pytest.approx((2.0 + 2.0 + 2.5) / 3.0)
        assert result["badge_class"] in ("fp-badge-amber", "fp-badge-emerald", "fp-badge-blue")

    def test_compute_hhi_concentration_classifies_oligopoly(self):
        df_prod = pd.DataFrame([
            {"fertilizer_name": "KCl", "production_year": 2023, "country_name": "Canadá", "standard_quantity_mt": 60.0, "global_market_share_pct": 60.0},
            {"fertilizer_name": "KCl", "production_year": 2023, "country_name": "Rússia", "standard_quantity_mt": 40.0, "global_market_share_pct": 40.0},
        ])
        res = compute_hhi_concentration(df_prod, "KCl")
        assert res is not None
        assert res["hhi_score"] == pytest.approx(5200.0)
        assert res["hhi_level"] == "HIGH"
        assert res["latest_year"] == 2023

    def test_compute_correlation_and_volatility(self):
        pivoted = pd.DataFrame(
            {"Ureia": [300.0, 330.0, 360.0], "DAP": [600.0, 660.0, 720.0]},
            index=pd.date_range("2024-01-01", periods=3, freq="MS"),
        )
        res = compute_correlation_and_volatility(pivoted, "USD/MT")
        assert "all_names" in res
        assert "z_corr" in res
        df_vol = res["volatility_df"]
        assert len(df_vol) == 2
        assert df_vol.iloc[0]["Volatilidade (CV %)"] > 0

    def test_compute_sankey_routes_and_top_partners_and_price_window(self):
        df_trade = pd.DataFrame([
            {"trade_year": 2023, "exporter_country": "Rússia", "importer_country": "Brasil", "total_quantity_mt": 500.0, "total_value_usd": 150000.0},
            {"trade_year": 2023, "exporter_country": "China", "importer_country": "Brasil", "total_quantity_mt": 200.0, "total_value_usd": 60000.0},
        ])
        routes = compute_sankey_routes(df_trade, year=2023, metric="Volume (MT)", top_n=10)
        assert len(routes) == 2
        assert routes.iloc[0]["exporter_country"] == "Rússia"

        exp_df, imp_df, filtered = compute_top_trade_partners(df_trade, year=2023, top_n=8)
        assert len(exp_df) == 2
        assert len(imp_df) == 1
        assert len(filtered) == 2

        df_prices = pd.DataFrame([
            {"price_date": pd.Timestamp("2022-01-01"), "benchmark_name": "B1", "metric_value": 100.0, "month_over_month_pct_change": 0.0, "moving_avg_3m_usd": 100.0, "hub_port_name": "US"},
            {"price_date": pd.Timestamp("2024-01-01"), "benchmark_name": "B1", "metric_value": 150.0, "month_over_month_pct_change": 5.0, "moving_avg_3m_usd": 140.0, "hub_port_name": "US"},
        ])
        win_df, kpis = compute_price_window_and_kpis(df_prices, benchmark="B1", time_window="1A")
        assert len(win_df) == 1
        assert kpis["latest_val"] == pytest.approx(150.0)
