"""Saúde dos Pipelines & Fontes: monitoramento limpo e espaçado das coletas."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app.domain.analytics.observability_rules import (
    compute_pipeline_health_kpis,
    filter_audit_runs,
    normalize_status_label,
)
from app.infrastructure.supabase.market_repository import SupabaseMarketRepository
from app.presentation.streamlit.components.ui import render_header, render_kpi_card
from app.presentation.streamlit.secrets_bridge import diagnose_supabase_env
from app.presentation.streamlit.services.data_service import FertiDataService


def _format_ts_br(raw_val: object) -> str:
    if not raw_val or str(raw_val) in ("Sem execução registrada", "Pendente de execução", "None", "nan"):
        return "Sem execução"
    try:
        return pd.to_datetime(str(raw_val)).strftime("%d/%m/%Y %H:%M")
    except Exception:
        return str(raw_val)


def render_view() -> None:
    render_header(
        title="Saúde dos Pipelines & Fontes",
        subtitle="Status das integrações oficiais e histórico recente das rotinas de coleta.",
        badge_text="Infraestrutura",
        badge_type="emerald",
    )

    is_connected = FertiDataService.check_connection()
    df_runs = FertiDataService.get_audit_runs()
    df_sources = FertiDataService.get_sources_status()
    kpis = compute_pipeline_health_kpis(df_runs, df_sources)

    _, c_btn = st.columns([9, 3])
    with c_btn:
        if st.button("Atualizar dados", icon=":material/refresh:", width="stretch"):
            SupabaseMarketRepository.reset_verified_client_cache()
            st.cache_data.clear()
            st.rerun()

    if not is_connected:
        env_diag = diagnose_supabase_env()
        last_err = SupabaseMarketRepository.get_last_connection_error()
        if not env_diag["configured"]:
            missing_str = ", ".join(env_diag["missing"])
            st.warning(f"Configuração do Supabase ausente no ambiente/Secrets: {missing_str}.")
        elif last_err:
            st.warning(f"Falha ao conectar ao Supabase com as credenciais configuradas ({last_err}).")

    st.write("")

    # 1. Resumo Operacional
    c1, c2, c3, c4 = st.columns(4, gap="medium")
    with c1:
        render_kpi_card(
            title="Banco de Dados",
            value="Online" if is_connected else "Indisponível",
            delta="Supabase PostgreSQL",
            delta_positive=is_connected,
        )
    with c2:
        render_kpi_card(
            title="Fontes Monitoradas",
            value=f"{kpis['active_sources']}" if kpis["active_sources"] > 0 else "Dados insuficientes",
            delta="Conectores cadastrados",
            delta_positive=kpis["active_sources"] > 0,
        )
    with c3:
        sr = kpis["success_rate_pct"]
        render_kpi_card(
            title="Taxa de Sucesso",
            value=f"{sr:.1f}%" if sr is not None else "Dados insuficientes",
            delta=f"{kpis['failed_runs']} falhas nas últimas {kpis['total_runs']}" if kpis["total_runs"] > 0 else None,
            delta_positive=(sr >= 80.0) if sr is not None else None,
        )
    with c4:
        render_kpi_card(
            title="Última Coleta",
            value=_format_ts_br(kpis["last_run_at"]),
            delta=f"{kpis['total_runs']} execuções recentes" if kpis["total_runs"] > 0 else "Sem registros",
            delta_positive=kpis["last_run_at"] is not None,
        )

    st.write("")
    st.divider()
    st.write("")

    # 2. Grade Visual de Cards por Fonte
    st.markdown("### Status por Fonte de Dados")
    st.write("")

    if df_sources.empty:
        st.info("Dados insuficientes: nenhuma fonte cadastrada retornada pelo banco de dados.")
    else:
        rows_list = df_sources.to_dict(orient="records")
        cols_per_row = 3
        for i in range(0, len(rows_list), cols_per_row):
            chunk = rows_list[i : i + cols_per_row]
            cols = st.columns(cols_per_row, gap="medium")
            for col, src in zip(cols, chunk):
                label, badge_color = normalize_status_label(src.get("last_status"))
                last_ts = _format_ts_br(src.get("last_ingestion"))
                records_in = int(src.get("records_inserted") or 0)
                freq = str(src.get("frequency") or "MENSAL").title()
                scope = str(src.get("requested_data") or "Sem execução registrada")

                with col:
                    with st.container(border=True):
                        st.markdown(
                            f"""
                            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.6rem;">
                                <div style="font-size:0.98rem; font-weight:700; color:#1B4332;">{src.get('source_name', 'Fonte')}</div>
                                <span class="fp-badge fp-badge-{badge_color}" style="font-size:0.72rem;">{label}</span>
                            </div>
                            <div style="font-size:0.82rem; color:#4B5563; line-height:1.7;">
                                <div><b>Frequência:</b> {freq}</div>
                                <div><b>Última execução:</b> {last_ts}</div>
                                <div><b>Inseridos na última rodada:</b> {records_in:,}</div>
                                <div style="color:#6B7280; margin-top:0.25rem;">{scope}</div>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )
            st.write("")

    st.divider()
    st.write("")

    # 3. Histórico de Execuções com Filtros Limpos
    st.markdown("### Histórico de Execuções")
    st.write("")

    if df_runs.empty:
        st.info("Dados insuficientes: nenhum log de execução encontrado em data_collection_runs.")
        return

    f1, f2, f3 = st.columns([4, 3, 2], gap="medium")
    source_options = ["Todas"] + sorted(df_runs["source_name"].dropna().astype(str).unique().tolist())
    with f1:
        sel_source = st.selectbox("Fonte:", source_options, index=0, key="obs_runs_source")
    with f2:
        sel_status = st.selectbox("Status:", ["Todos", "SUCCESS", "PARTIAL_SUCCESS", "FAILED"], index=0, key="obs_runs_status")
    with f3:
        sel_limit = st.selectbox("Exibir:", [10, 25, 50], index=0, key="obs_runs_limit")

    st.write("")

    df_filtered, df_errors = filter_audit_runs(
        df_runs,
        source_filter=sel_source,
        status_filter=sel_status,
        limit=int(sel_limit),
    )

    if df_filtered.empty:
        st.info("Nenhuma execução encontrada para os filtros selecionados.")
        return

    df_disp = df_filtered.copy()
    if "started_at" in df_disp.columns:
        df_disp["started_at"] = df_disp["started_at"].apply(_format_ts_br)

    display_cols = ["started_at", "source_name", "status_label", "records_count", "execution_time_sec", "requested_data"]
    existing_cols = [c for c in display_cols if c in df_disp.columns]

    st.dataframe(
        df_disp[existing_cols].rename(columns={
            "started_at": "Início",
            "source_name": "Fonte",
            "status_label": "Status",
            "records_count": "Inseridos",
            "execution_time_sec": "Duração (s)",
            "requested_data": "Escopo",
        }),
        column_config={
            "Inseridos": st.column_config.NumberColumn(format="%d"),
            "Duração (s)": st.column_config.NumberColumn(format="%.1f s"),
        },
        width="stretch",
        hide_index=True,
    )

    if not df_errors.empty:
        st.write("")
        with st.expander(f"Detalhes de falhas registradas ({len(df_errors)})", expanded=False):
            for _, err_row in df_errors.iterrows():
                ts = _format_ts_br(err_row.get("started_at"))
                st.markdown(f"**{err_row.get('source_name', 'Fonte')}** ({ts}): `{err_row.get('error_message')}`")


if __name__ == "__main__":
    render_view()
