"""Regras puras de domínio para métricas de saúde dos pipelines e cobertura do banco."""

from __future__ import annotations

from typing import Any
import pandas as pd

STATUS_MAP: dict[str, tuple[str, str]] = {
    "SUCCESS": ("Sucesso", "emerald"),
    "PARTIAL_SUCCESS": ("Parcial", "blue"),
    "FAILED": ("Falha", "amber"),
    "RUNNING": ("Em execução", "blue"),
    "ATIVO": ("Ativo", "emerald"),
    "INATIVO": ("Inativo", "amber"),
}

CONSISTENCY_STATUS_LABELS: dict[str, str] = {
    "FULLY_SYNCHRONIZED": "Completo (3/3)",
    "AWAITING_PRODUCTION_SURVEY": "Sem Produção",
    "AWAITING_TRADE_DATA": "Sem Comércio",
    "PARTIAL_DATA": "Parcial",
}


def normalize_status_label(raw_status: Any) -> tuple[str, str]:
    """Retorna (rótulo legível em português, cor semântica do badge) para status operacional."""
    key = str(raw_status or "").strip().upper()
    return STATUS_MAP.get(key, (str(raw_status or "Pendente"), "blue"))


def compute_pipeline_health_kpis(
    df_runs: pd.DataFrame,
    df_sources: pd.DataFrame,
) -> dict[str, Any]:
    """Calcula KPIs consolidados de saúde operacional dos pipelines."""
    active_sources = len(df_sources) if not df_sources.empty else 0
    total_runs = len(df_runs) if not df_runs.empty else 0

    if df_runs.empty:
        return {
            "active_sources": active_sources,
            "total_runs": 0,
            "success_rate_pct": None,
            "failed_runs": 0,
            "last_run_at": None,
        }

    statuses = df_runs["status"].astype(str).str.upper()
    ok_runs = int(statuses.isin(["SUCCESS", "PARTIAL_SUCCESS"]).sum())
    failed_runs = int((statuses == "FAILED").sum())
    success_rate = round(ok_runs / total_runs * 100.0, 1) if total_runs > 0 else None
    last_run_at = str(df_runs["started_at"].iloc[0]) if "started_at" in df_runs.columns and pd.notna(df_runs["started_at"].iloc[0]) else None

    return {
        "active_sources": active_sources,
        "total_runs": total_runs,
        "success_rate_pct": success_rate,
        "failed_runs": failed_runs,
        "last_run_at": last_run_at,
    }


def filter_audit_runs(
    df_runs: pd.DataFrame,
    source_filter: str = "Todas",
    status_filter: str = "Todos",
    limit: int = 25,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Filtra histórico de execuções e separa registros com mensagem de erro para visualização limpa."""
    if df_runs.empty:
        return pd.DataFrame(), pd.DataFrame()

    df_out = df_runs.copy()
    if source_filter and source_filter != "Todas" and "source_name" in df_out.columns:
        df_out = df_out[df_out["source_name"] == source_filter]

    if status_filter and status_filter != "Todos" and "status" in df_out.columns:
        df_out = df_out[df_out["status"].astype(str).str.upper() == status_filter.upper()]

    df_out = df_out.head(max(1, int(limit))).reset_index(drop=True)
    if "status" in df_out.columns:
        df_out["status_label"] = df_out["status"].apply(lambda s: normalize_status_label(s)[0])

    if "error_message" in df_out.columns:
        errors_df = df_out[df_out["error_message"].notna() & (df_out["error_message"].astype(str).str.strip() != "")].copy()
    else:
        errors_df = pd.DataFrame()

    return df_out, errors_df


def build_consistency_heatmap_matrix(df_matrix: pd.DataFrame) -> dict[str, Any]:
    """Constrói resumo e matriz visual (Fertilizante × Ano, score 0..3) para heatmap de cobertura."""
    if df_matrix.empty:
        return {
            "summary": {
                "synced_count": 0,
                "pending_prod_count": 0,
                "pending_trade_count": 0,
                "partial_count": 0,
            },
            "years": [],
            "fertilizers": [],
            "z_scores": [],
            "hover_texts": [],
        }

    statuses = df_matrix["synchronization_status"] if "synchronization_status" in df_matrix.columns else pd.Series(dtype=str)
    summary = {
        "synced_count": int((statuses == "FULLY_SYNCHRONIZED").sum()),
        "pending_prod_count": int((statuses == "AWAITING_PRODUCTION_SURVEY").sum()),
        "pending_trade_count": int((statuses == "AWAITING_TRADE_DATA").sum()),
        "partial_count": int((statuses == "PARTIAL_DATA").sum()),
    }

    years = sorted(df_matrix["ref_year"].dropna().astype(int).unique().tolist())
    fertilizers = sorted(df_matrix["fertilizer_name"].dropna().astype(str).unique().tolist())

    lookup: dict[tuple[str, int], dict[str, Any]] = {}
    for _, row in df_matrix.iterrows():
        key = (str(row["fertilizer_name"]), int(row["ref_year"]))
        lookup[key] = row.to_dict()

    z_scores: list[list[int]] = []
    hover_texts: list[list[str]] = []

    for fert in fertilizers:
        row_scores: list[int] = []
        row_hovers: list[str] = []
        for y in years:
            rec = lookup.get((fert, y))
            if not rec:
                row_scores.append(0)
                row_hovers.append(f"<b>{fert} ({y})</b><br>Sem registros")
                continue
            t_cnt = int(rec.get("trade_records_count") or 0)
            p_cnt = int(rec.get("prod_records_count") or 0)
            pr_cnt = int(rec.get("price_points_count") or 0)
            score = (1 if t_cnt > 0 else 0) + (1 if p_cnt > 0 else 0) + (1 if pr_cnt > 0 else 0)
            label = CONSISTENCY_STATUS_LABELS.get(str(rec.get("synchronization_status", "")), "Parcial")
            row_scores.append(score)
            row_hovers.append(
                f"<b>{fert} ({y})</b><br>"
                f"Status: {label}<br>"
                f"Comércio: {t_cnt} | Produção: {p_cnt} | Preços: {pr_cnt}"
            )
        z_scores.append(row_scores)
        hover_texts.append(row_hovers)

    return {
        "summary": summary,
        "years": years,
        "fertilizers": fertilizers,
        "z_scores": z_scores,
        "hover_texts": hover_texts,
    }
