"""Testes unitários (TDD) para regras puras de observabilidade de pipelines e cobertura de dados."""

import pandas as pd
import pytest

from app.domain.analytics.observability_rules import (
    build_consistency_heatmap_matrix,
    compute_pipeline_health_kpis,
    filter_audit_runs,
    normalize_status_label,
)


def test_compute_pipeline_health_kpis():
    df_runs = pd.DataFrame([
        {"source_name": "Comex", "status": "SUCCESS", "started_at": "2026-12-19T08:00:00Z"},
        {"source_name": "FRED", "status": "SUCCESS", "started_at": "2026-12-18T08:00:00Z"},
        {"source_name": "FAOSTAT", "status": "FAILED", "started_at": "2026-12-17T08:00:00Z"},
        {"source_name": "Comtrade", "status": "PARTIAL_SUCCESS", "started_at": "2026-12-16T08:00:00Z"},
    ])
    df_sources = pd.DataFrame([{"source_name": "Comex"}, {"source_name": "FRED"}])
    kpis = compute_pipeline_health_kpis(df_runs, df_sources)
    assert kpis["active_sources"] == 2
    assert kpis["total_runs"] == 4
    assert kpis["success_rate_pct"] == pytest.approx(75.0)
    assert kpis["failed_runs"] == 1
    assert kpis["last_run_at"] == "2026-12-19T08:00:00Z"


def test_filter_audit_runs_and_status_labels():
    assert normalize_status_label("SUCCESS")[0] == "Sucesso"
    assert normalize_status_label("FAILED")[1] == "amber"
    df_runs = pd.DataFrame([
        {"source_name": "Comex", "status": "SUCCESS", "error_message": None},
        {"source_name": "FRED", "status": "FAILED", "error_message": "HTTP 500"},
    ])
    filtered, errors = filter_audit_runs(df_runs, source_filter="FRED", status_filter="Todos", limit=10)
    assert len(filtered) == 1
    assert len(errors) == 1
    assert errors.iloc[0]["error_message"] == "HTTP 500"


def test_build_consistency_heatmap_matrix():
    df_matrix = pd.DataFrame([
        {
            "ref_year": 2023,
            "fertilizer_name": "Ureia",
            "trade_records_count": 10,
            "prod_records_count": 5,
            "producing_countries_count": 5,
            "price_points_count": 12,
            "synchronization_status": "FULLY_SYNCHRONIZED",
        },
        {
            "ref_year": 2024,
            "fertilizer_name": "Ureia",
            "trade_records_count": 10,
            "prod_records_count": 0,
            "producing_countries_count": 0,
            "price_points_count": 0,
            "synchronization_status": "AWAITING_PRODUCTION_SURVEY",
        },
    ])
    out = build_consistency_heatmap_matrix(df_matrix)
    assert out["summary"]["synced_count"] == 1
    assert out["summary"]["pending_prod_count"] == 1
    assert out["years"] == [2023, 2024]
    assert out["fertilizers"] == ["Ureia"]
    assert out["z_scores"][0] == [3, 1]
