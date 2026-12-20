"""Testes unitários rigorosos para regras puras de negócio (domain/analytics)."""

from __future__ import annotations

import pandas as pd
import pytest

from app.domain.analytics.comparative import (
    build_unit_price_pivot,
    compute_correlation_and_volatility,
    compute_hhi_concentration,
    compute_parity_ratio,
    compute_price_base_100,
    compute_price_summary_stats,
    compute_price_window_and_kpis,
    compute_sankey_routes,
    compute_top_trade_partners,
    filter_prices_by_criteria,
)
from app.domain.analytics.market_rules import (
    apply_temporal_asymmetry_guard,
    build_sources_status,
    classify_nutrient_from_name,
    compute_brazil_supply_kpis,
    compute_consistency_matrix,
    compute_global_map_trade,
    compute_uf_distribution,
    enrich_price_metrics,
    filter_by_fertilizer,
    find_fertilizer_in_catalog,
    format_collection_run_records,
)


class TestMarketRules:
    def test_find_fertilizer_in_catalog_by_id_slug_name_synonym_and_edge_cases(self):
        assert find_fertilizer_in_catalog(1)["slug"] == "ureia"
        assert find_fertilizer_in_catalog("1")["slug"] == "ureia"
        assert find_fertilizer_in_catalog(999) is None
        assert find_fertilizer_in_catalog("") is None
        assert find_fertilizer_in_catalog("   ") is None
        assert find_fertilizer_in_catalog(None) is None  # type: ignore[arg-type]
        assert find_fertilizer_in_catalog("cloreto-de-potassio")["slug"] == "cloreto-de-potassio"
        assert find_fertilizer_in_catalog("Fosfato Monoamônico (MAP)")["slug"] == "map"
        assert find_fertilizer_in_catalog("fosfato monoamonico (map)")["slug"] == "map"
        assert find_fertilizer_in_catalog("kcl")["slug"] == "cloreto-de-potassio"
        assert find_fertilizer_in_catalog("superfosfato simples")["slug"] == "ssp"
        assert find_fertilizer_in_catalog("fertilizante-inexistente-xyz") is None

    def test_filter_by_fertilizer_handles_empty_todos_parentheses_and_id_priority(self):
        assert filter_by_fertilizer(pd.DataFrame(), fertilizer_name="Ureia").empty

        df = pd.DataFrame([
            {"fertilizer_id": 1, "fertilizer_name": "Ureia"},
            {"fertilizer_id": 2, "fertilizer_name": "Fosfato Monoamônico (MAP)"},
        ])
        assert len(filter_by_fertilizer(df, fertilizer_name="Todos")) == 2

        res_by_id = filter_by_fertilizer(df, fertilizer_name="Ureia", fertilizer_id=2)
        assert len(res_by_id) == 1
        assert int(res_by_id.iloc[0]["fertilizer_id"]) == 2

        res_by_name = filter_by_fertilizer(df, fertilizer_name="Fosfato Monoamônico (MAP)")
        assert len(res_by_name) == 1
        assert int(res_by_name.iloc[0]["fertilizer_id"]) == 2

    def test_apply_temporal_asymmetry_guard_inferred_and_explicit_status(self):
        assert apply_temporal_asymmetry_guard(pd.DataFrame()).empty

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
        assert out.iloc[1]["external_dependency_pct"] == pytest.approx(100.0)

        df_explicit = pd.DataFrame([
            {
                "fertilizer_id": 1,
                "ref_year": 2025,
                "data_status": "PENDING_PRODUCTION",
                "apparent_consumption_mt": 1234.0,
                "external_dependency_pct": 99.0,
            }
        ])
        out_exp = apply_temporal_asymmetry_guard(df_explicit)
        assert bool(out_exp.iloc[0]["is_consolidated"]) is False
        assert pd.isna(out_exp.iloc[0]["apparent_consumption_mt"])

    def test_compute_brazil_supply_kpis_empty_missing_and_consolidated(self):
        empty_kpis = compute_brazil_supply_kpis(pd.DataFrame())
        assert all(v is None for v in empty_kpis.values())

        df_missing = pd.DataFrame([
            {"total_imports_mt": 4000.0, "national_production_mt": None, "total_exports_mt": 0.0}
        ])
        kpis = compute_brazil_supply_kpis(df_missing)
        assert kpis["total_imports_mt"] == pytest.approx(4000.0)
        assert kpis["national_production_mt"] is None
        assert kpis["apparent_consumption_mt"] is None
        assert kpis["external_dependency_pct"] is None
        assert kpis["is_high_dependency_alert"] is None

        df_full = pd.DataFrame([
            {"total_imports_mt": 8000.0, "national_production_mt": 2000.0, "total_exports_mt": 0.0}
        ])
        kpis2 = compute_brazil_supply_kpis(df_full)
        assert kpis2["apparent_consumption_mt"] == pytest.approx(10000.0)
        assert kpis2["external_dependency_pct"] == pytest.approx(80.0)
        assert kpis2["production_share_pct"] == pytest.approx(20.0)
        assert kpis2["is_high_dependency_alert"] is True

        df_low_dep = pd.DataFrame([
            {"total_imports_mt": 2000.0, "national_production_mt": 8000.0, "total_exports_mt": 0.0}
        ])
        assert compute_brazil_supply_kpis(df_low_dep)["is_high_dependency_alert"] is False

    def test_classify_nutrient_and_enrich_price_metrics_preserves_units(self):
        assert classify_nutrient_from_name("Ureia", "Nitrogenados") == "Nitrogenados"
        assert classify_nutrient_from_name("Enxofre Elementar") == "Secundários"
        assert classify_nutrient_from_name(" Composto Desconhecido ") == "Outros"
        assert enrich_price_metrics(pd.DataFrame()).empty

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

        df_minimal = pd.DataFrame([{"fertilizer_name": "DAP", "standard_price_usd_per_mt": 580.0}])
        out_min = enrich_price_metrics(df_minimal)
        assert out_min.iloc[0]["unit_label"] == "USD/MT"
        assert out_min.iloc[0]["metric_value"] == pytest.approx(580.0)
        assert out_min.iloc[0]["nutrient_type"] == "Fosfatados"

    def test_compute_consistency_matrix_all_four_synchronization_states(self):
        raw_t = [
            {"fertilizer_id": 1, "period_start_date": "2023-01-01"},
            {"fertilizer_id": 2, "period_start_date": "2023-01-01"},
        ]
        raw_p = [
            {"fertilizer_id": 1, "period_start_date": "2023-01-01", "country_id": 10},
            {"fertilizer_id": 3, "period_start_date": "2023-01-01", "country_id": 20},
        ]
        raw_pr = [
            {"fertilizer_id": 1, "price_date": "2023-06-01"},
            {"fertilizer_id": 4, "price_date": "2023-06-01"},
        ]
        fert_map = {1: "Ureia", 2: "MAP", 3: "DAP", 4: "KCl", 5: "SemDados"}
        df = compute_consistency_matrix(raw_t, raw_p, raw_pr, fert_map)

        by_id = {int(r["fertilizer_id"]): r["synchronization_status"] for _, r in df.iterrows()}
        assert by_id == {
            1: "FULLY_SYNCHRONIZED",
            2: "AWAITING_PRODUCTION_SURVEY",
            3: "AWAITING_TRADE_DATA",
            4: "PARTIAL_DATA",
        }

    def test_compute_uf_distribution_volumes_and_record_count_fallback(self):
        assert compute_uf_distribution([]).empty
        assert compute_uf_distribution([{"brazilian_state_uf": ""}]).empty

        uf_rows = [
            {"brazilian_state_uf": "MT", "trade_records": {"standard_quantity_mt": 300.0}},
            {"brazilian_state_uf": "PR", "trade_records": [{"standard_quantity_mt": 100.0}]},
        ]
        df_uf = compute_uf_distribution(uf_rows)
        assert list(df_uf["uf"]) == ["MT", "PR"]
        assert df_uf.iloc[0]["share_pct"] == pytest.approx(75.0)
        assert df_uf.iloc[0]["state_name"] == "Mato Grosso"

        # Fallback por contagem de registros quando volumes estão ausentes/inválidos
        uf_no_vol = [
            {"brazilian_state_uf": "RS", "trade_records": {"standard_quantity_mt": "invalido"}},
            {"brazilian_state_uf": "RS", "trade_records": None},
            {"brazilian_state_uf": "GO", "trade_records": [{"standard_quantity_mt": "nan_str"}]},
        ]
        df_fallback = compute_uf_distribution(uf_no_vol)
        assert df_fallback.iloc[0]["uf"] == "RS"
        assert df_fallback.iloc[0]["share_pct"] == pytest.approx(200.0 / 3.0)
        assert df_fallback.iloc[0]["quantity_mt"] is None

    def test_compute_global_map_trade_export_import_and_invalid_flow(self):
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
                "importer_country": "Índia",
                "importer_iso3": "IND",
                "trade_year": 2023,
                "total_quantity_mt": 400.0,
                "total_value_usd": 120000.0,
            },
        ])
        assert compute_global_map_trade(pd.DataFrame(), "Exportação").empty
        assert compute_global_map_trade(df_trade, "FluxoInvalido").empty

        df_exp = compute_global_map_trade(df_trade, flow_type="Exportação", year=2023)
        assert df_exp.iloc[0]["country_name"] == "Rússia"
        assert df_exp.iloc[0]["global_market_share_pct"] == pytest.approx(60.0)
        assert int(df_exp.iloc[0]["rank_position"]) == 1

        df_imp = compute_global_map_trade(df_trade, flow_type="Importação", year=2023)
        assert df_imp.iloc[0]["country_name"] == "Brasil"
        assert df_imp.iloc[0]["country_iso3"] == "BRA"

    def test_format_collection_runs_and_sources_status_edge_cases(self):
        assert format_collection_run_records([]).empty
        assert build_sources_status([], []).empty

        runs_raw = [
            {
                "source_id": 1,
                "data_sources": [{"name": "UN Comtrade", "code": "COMTRADE"}],
                "status": "SUCCESS",
                "records_inserted": 50,
                "records_fetched": 50,
                "started_at": "2024-05-01T10:00:00Z",
                "finished_at": "2024-05-01T10:00:12Z",
                "metadata": {"year": 2023, "top_n": 10, "commodities": ["310210"], "reporters": [76, 840]},
            }
        ]
        df_runs = format_collection_run_records(runs_raw)
        assert df_runs.iloc[0]["execution_time_sec"] == pytest.approx(12.0)
        assert "Ano: 2023" in df_runs.iloc[0]["requested_data"]
        assert "Top 10" in df_runs.iloc[0]["requested_data"]
        assert "1 códigos HS" in df_runs.iloc[0]["requested_data"]
        assert "2 declarantes" in df_runs.iloc[0]["requested_data"]

        sources_raw = [
            {"id": 1, "code": "COMTRADE", "name": "UN Comtrade", "update_frequency": "ANUAL", "is_active": True},
            {"id": 2, "code": "LEGACY", "name": "Fonte Inativa", "update_frequency": "ANUAL", "is_active": False},
        ]
        df_src = build_sources_status(sources_raw, runs_raw)
        assert df_src.iloc[0]["last_status"] == "SUCCESS"
        assert df_src.iloc[1]["last_status"] == "Inativo"
        assert df_src.iloc[1]["requested_data"] == "Sem execução registrada"


class TestComparativeRules:
    def test_filter_prices_by_criteria_unit_nutrient_and_time_window(self):
        assert filter_prices_by_criteria(pd.DataFrame(), "USD/MT").empty

        df = pd.DataFrame([
            {
                "price_date": pd.Timestamp("2021-01-01"),
                "unit_label": "USD/MT",
                "nutrient_type": "Nitrogenados",
                "benchmark_name": "Urea FOB",
                "metric_value": 300.0,
            },
            {
                "price_date": pd.Timestamp("2024-06-01"),
                "unit_label": "USD/MT",
                "nutrient_type": "Nitrogenados",
                "benchmark_name": "Urea FOB",
                "metric_value": 350.0,
            },
            {
                "price_date": pd.Timestamp("2024-06-01"),
                "unit_label": "USD/MT",
                "nutrient_type": "Fosfatados",
                "benchmark_name": "DAP FOB",
                "metric_value": 600.0,
            },
            {
                "price_date": pd.Timestamp("2024-06-01"),
                "unit_label": "Índice PPI (Base 100)",
                "nutrient_type": "Nitrogenados",
                "benchmark_name": "FRED PPI",
                "metric_value": 210.0,
            },
        ])
        res = filter_prices_by_criteria(df, unit_label="USD/MT", nutrient_filter="Nitrogenados (N)", time_window="1 Ano")
        assert len(res) == 1
        assert res.iloc[0]["metric_value"] == pytest.approx(350.0)
        assert filter_prices_by_criteria(df, unit_label="USD/MMBtu").empty

    def test_compute_price_base_100_and_summary_stats(self):
        assert compute_price_base_100(pd.DataFrame()).empty
        assert compute_price_summary_stats(pd.DataFrame(), "USD/MT").empty

        df = pd.DataFrame([
            {"price_date": pd.Timestamp("2024-01-01"), "benchmark_name": "B1", "nutrient_type": "Nitrogenados", "metric_value": 200.0},
            {"price_date": pd.Timestamp("2024-02-01"), "benchmark_name": "B1", "nutrient_type": "Nitrogenados", "metric_value": 250.0},
        ])
        out = compute_price_base_100(df)
        assert out["price_base_100"].tolist() == [pytest.approx(100.0), pytest.approx(125.0)]

        summary = compute_price_summary_stats(df, "USD/MT")
        assert summary.iloc[0]["Variação no Período (%)"] == pytest.approx(25.0)
        assert summary.iloc[0]["Valor Atual"] == pytest.approx(250.0)
        assert summary.iloc[0]["Mínimo Período"] == pytest.approx(200.0)
        assert summary.iloc[0]["Máximo Período"] == pytest.approx(250.0)

    def test_compute_price_window_and_kpis_handles_windows_and_empty_filters(self):
        empty_df, empty_kpis = compute_price_window_and_kpis(pd.DataFrame())
        assert empty_df.empty and empty_kpis is None

        df = pd.DataFrame([
            {
                "price_date": pd.Timestamp("2021-01-01"),
                "benchmark_name": "Urea CFR",
                "metric_value": 280.0,
                "month_over_month_pct_change": None,
                "moving_avg_3m_usd": None,
                "hub_port_name": "Paranaguá",
            },
            {
                "price_date": pd.Timestamp("2024-06-01"),
                "benchmark_name": "Urea CFR",
                "metric_value": 340.0,
                "month_over_month_pct_change": 5.2,
                "moving_avg_3m_usd": 330.0,
                "hub_port_name": "Paranaguá",
            },
        ])
        _, missing_bench = compute_price_window_and_kpis(df, benchmark="Inexistente")
        assert missing_bench is None

        windowed, kpis = compute_price_window_and_kpis(df, benchmark="Urea CFR", time_window="1A")
        assert len(windowed) == 1
        assert kpis is not None
        assert kpis["latest_val"] == pytest.approx(340.0)
        assert kpis["mom_change"] == pytest.approx(5.2)
        assert kpis["moving_avg_3m"] == pytest.approx(330.0)
        assert kpis["spread"] == pytest.approx(0.0)

    def test_build_unit_price_pivot_and_parity_ratio_all_regimes(self):
        assert build_unit_price_pivot(pd.DataFrame(), "USD/MT").empty
        assert build_unit_price_pivot(pd.DataFrame([{"unit_label": "USD/MT"}]), None).empty

        df_raw = pd.DataFrame([
            {"price_date": pd.Timestamp("2024-01-01"), "unit_label": "USD/MT", "fertilizer_name": "DAP", "metric_value": 600.0},
            {"price_date": pd.Timestamp("2024-02-01"), "unit_label": "USD/MT", "fertilizer_name": "DAP", "metric_value": 600.0},
            {"price_date": pd.Timestamp("2024-03-01"), "unit_label": "USD/MT", "fertilizer_name": "DAP", "metric_value": 600.0},
            {"price_date": pd.Timestamp("2024-04-01"), "unit_label": "USD/MT", "fertilizer_name": "DAP", "metric_value": 900.0},
            {"price_date": pd.Timestamp("2024-01-01"), "unit_label": "USD/MT", "fertilizer_name": "Ureia", "metric_value": 300.0},
            {"price_date": pd.Timestamp("2024-02-01"), "unit_label": "USD/MT", "fertilizer_name": "Ureia", "metric_value": 300.0},
            {"price_date": pd.Timestamp("2024-03-01"), "unit_label": "USD/MT", "fertilizer_name": "Ureia", "metric_value": 300.0},
            {"price_date": pd.Timestamp("2024-04-01"), "unit_label": "USD/MT", "fertilizer_name": "Ureia", "metric_value": 300.0},
        ])
        pivoted = build_unit_price_pivot(df_raw, "USD/MT")
        assert compute_parity_ratio(pivoted, "DAP", "Inexistente", "USD/MT") is None

        # 1. Mesmo produto -> neutro 1.00x
        same = compute_parity_ratio(pivoted, "Ureia", "Ureia", "USD/MT")
        assert same is not None
        assert same["is_same_product"] is True
        assert same["curr_ratio"] == pytest.approx(1.0)
        assert same["badge_class"] == "fp-badge-emerald"

        # 2. Acima de +1σ ([2.0, 2.0, 2.0, 3.0] -> média 2.25, std 0.5, upper 2.75, atual 3.0 > 2.75)
        above = compute_parity_ratio(pivoted, "DAP", "Ureia", "USD/MT")
        assert above is not None
        assert above["curr_ratio"] == pytest.approx(3.0)
        assert above["badge_class"] == "fp-badge-amber"
        assert "acima de +1σ" in above["status_text"]

        # 3. Abaixo de -1σ (inverso Ureia ÷ DAP: [0.5, 0.5, 0.5, 0.3333] -> atual < lower_bound)
        below = compute_parity_ratio(pivoted, "Ureia", "DAP", "USD/MT")
        assert below is not None
        assert below["badge_class"] == "fp-badge-blue"
        assert "abaixo de -1σ" in below["status_text"]

        # 4. Em equilíbrio (±1σ) e proteção contra denominador zero
        piv_eq = pd.DataFrame(
            {"A": [200.0, 220.0, 210.0, 100.0], "B": [100.0, 100.0, 100.0, 0.0]},
            index=pd.date_range("2024-01-01", periods=4, freq="MS"),
        )
        eq = compute_parity_ratio(piv_eq, "A", "B", "USD/MT")
        assert eq is not None
        assert len(eq["ratio_series"]) == 3  # linha com B=0 descartada com segurança
        assert eq["curr_ratio"] == pytest.approx(2.1)
        assert eq["badge_class"] == "fp-badge-emerald"

    def test_compute_hhi_concentration_high_moderate_low_and_top5_others(self):
        assert compute_hhi_concentration(pd.DataFrame(), "KCl") is None

        # HIGH (> 2500)
        df_high = pd.DataFrame([
            {"fertilizer_name": "KCl", "production_year": 2023, "country_name": "Canadá", "standard_quantity_mt": 60.0, "global_market_share_pct": 60.0},
            {"fertilizer_name": "KCl", "production_year": 2023, "country_name": "Rússia", "standard_quantity_mt": 40.0, "global_market_share_pct": 40.0},
        ])
        res_high = compute_hhi_concentration(df_high, "KCl")
        assert res_high is not None and res_high["hhi_level"] == "HIGH"
        assert res_high["hhi_score"] == pytest.approx(5200.0)

        # MODERATE (1500 < HHI <= 2500): 5 produtores iguais com 20% cada -> 5 * 400 = 2000
        df_mod = pd.DataFrame([
            {"fertilizer_name": "MAP", "production_year": 2023, "country_name": f"P{i}", "standard_quantity_mt": 20.0, "global_market_share_pct": 20.0}
            for i in range(5)
        ])
        res_mod = compute_hhi_concentration(df_mod, "MAP")
        assert res_mod is not None and res_mod["hhi_level"] == "MODERATE"
        assert res_mod["hhi_score"] == pytest.approx(2000.0)

        # LOW (<= 1500) com 10 produtores iguais (10% cada -> 10 * 100 = 1000) + agregação "Demais Produtores"
        df_low = pd.DataFrame([
            {"fertilizer_name": "Ureia", "production_year": 2023, "country_name": f"C{i}", "standard_quantity_mt": 10.0, "global_market_share_pct": 10.0}
            for i in range(10)
        ])
        res_low = compute_hhi_concentration(df_low, "Ureia")
        assert res_low is not None and res_low["hhi_level"] == "LOW"
        assert res_low["hhi_score"] == pytest.approx(1000.0)
        assert res_low["producers_count"] == 10
        assert len(res_low["top5_df"]) == 6
        others_row = res_low["top5_df"].iloc[-1]
        assert others_row["country_name"] == "Demais Produtores"
        assert others_row["standard_quantity_mt"] == pytest.approx(50.0)
        assert others_row["global_market_share_pct"] == pytest.approx(50.0)

    def test_compute_correlation_and_volatility_exact_pearson_and_cv(self):
        pivoted = pd.DataFrame(
            {
                "Ureia": [300.0, 330.0, 360.0],
                "DAP": [600.0, 660.0, 720.0],
                "KCl": [500.0, 450.0, 400.0],
                "PontoUnico": [100.0, None, None],
            },
            index=pd.date_range("2024-01-01", periods=3, freq="MS"),
        )
        res = compute_correlation_and_volatility(pivoted, "USD/MT")
        names = res["all_names"]
        idx_u = names.index("Ureia")
        idx_d = names.index("DAP")
        idx_k = names.index("KCl")

        assert res["z_corr"][idx_u][idx_u] == pytest.approx(1.0)
        assert res["z_corr"][idx_u][idx_d] == pytest.approx(1.0)
        assert res["z_corr"][idx_u][idx_k] == pytest.approx(-1.0)

        df_vol = res["volatility_df"]
        assert set(df_vol["Fertilizante"]) == {"Ureia", "DAP", "KCl"}
        assert "PontoUnico" not in set(df_vol["Fertilizante"])

    def test_compute_sankey_routes_and_top_partners(self):
        assert compute_sankey_routes(pd.DataFrame(), year=2023).empty
        exp_empty, imp_empty, filt_empty = compute_top_trade_partners(pd.DataFrame(), year=2023)
        assert exp_empty.empty and imp_empty.empty and filt_empty.empty

        df_trade = pd.DataFrame([
            {"trade_year": 2023, "exporter_country": "Rússia", "importer_country": "Brasil", "total_quantity_mt": 500.0, "total_value_usd": 150000.0},
            {"trade_year": 2023, "exporter_country": "China", "importer_country": "Brasil", "total_quantity_mt": 200.0, "total_value_usd": 80000.0},
            {"trade_year": 2023, "exporter_country": "Zero", "importer_country": "Brasil", "total_quantity_mt": 0.0, "total_value_usd": 0.0},
        ])
        routes_vol = compute_sankey_routes(df_trade, year=2023, metric="Volume (MT)", top_n=10)
        assert len(routes_vol) == 2
        assert routes_vol.iloc[0]["exporter_country"] == "Rússia"

        routes_usd = compute_sankey_routes(df_trade, year=2023, metric="Valor FOB (USD)", top_n=1)
        assert len(routes_usd) == 1
        assert routes_usd.iloc[0]["total_value_usd"] == pytest.approx(150000.0)

        exp_df, imp_df, _ = compute_top_trade_partners(df_trade, year=2023, top_n=8)
        assert exp_df.iloc[-1]["exporter_country"] == "Rússia"
        assert imp_df.iloc[-1]["importer_country"] == "Brasil"
        assert compute_top_trade_partners(df_trade, year=1999)[0].empty
