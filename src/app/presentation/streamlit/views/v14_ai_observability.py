"""Observabilidade de IA: latência, fallback, cache, guardrails e uso de ferramentas."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from app.presentation.streamlit.components.ui import render_header, render_kpi_card
from app.presentation.streamlit.services.ai_service import FertiAIService
from app.presentation.streamlit.theme import apply_ferti_theme, get_default_plotly_config


def render_view() -> None:
    render_header(
        title="Observabilidade de IA",
        subtitle="Desempenho operacional, taxa de cache, fallbacks, guardrails e ferramentas acionadas pelo FertiPartner.AI.",
        badge_text="Infraestrutura",
        badge_type="purple",
    )

    summary = FertiAIService.get_telemetry_summary()
    recent_events = FertiAIService.get_recent_telemetry_events(limit=50)

    st.write("")

    if summary["total_calls"] == 0:
        st.info("Dados insuficientes: ainda não há execuções de IA registradas nesta sessão ou no banco.")
        return

    # 1. Indicadores Principais
    c1, c2, c3, c4 = st.columns(4, gap="medium")
    with c1:
        render_kpi_card("Chamadas Monitoradas", str(summary["total_calls"]), "Chat, Diagnósticos e Briefings", True)
    with c2:
        sr = summary["success_rate_pct"]
        render_kpi_card("Taxa de Sucesso", f"{sr:.1f}%" if sr is not None else "N/D", None, (sr >= 90.0) if sr is not None else None)
    with c3:
        lat = summary["avg_latency_ms"]
        render_kpi_card("Latência Média", f"{lat / 1000.0:.2f} s" if lat is not None else "N/D", None, None)
    with c4:
        ch = summary["cache_hit_rate_pct"]
        render_kpi_card("Cache Hit", f"{ch:.1f}%" if ch is not None else "N/D", "Respostas reutilizadas", True if (ch or 0) > 0 else None)

    st.write("")

    c5, c6, c7, c8 = st.columns(4, gap="medium")
    with c5:
        fb = summary["fallback_rate_pct"]
        render_kpi_card("Taxa de Fallback", f"{fb:.1f}%" if fb is not None else "0.0%", "Trocas automáticas de modelo", (fb == 0.0) if fb is not None else None)
    with c6:
        render_kpi_card("Bloqueios Guardrail", str(summary["guardrail_blocks"]), "Segurança e escopo", None)
    with c7:
        render_kpi_card("Tokens Entrada", f"{summary['total_tokens_in']:,}", "Acumulado monitorado", None)
    with c8:
        render_kpi_card("Tokens Saída", f"{summary['total_tokens_out']:,}", "Acumulado monitorado", None)

    st.write("")
    st.divider()
    st.write("")

    # 2. Gráficos de Ferramentas e Modelos
    col_tools, col_models = st.columns(2, gap="large")
    with col_tools:
        st.markdown("#### Ferramentas Mais Acionadas")
        top_tools = summary.get("top_tools") or []
        if top_tools:
            df_t = pd.DataFrame(top_tools).sort_values("count", ascending=True)
            fig_t = px.bar(
                df_t,
                x="count",
                y="tool",
                orientation="h",
                labels={"count": "Execuções", "tool": "Ferramenta"},
                color_discrete_sequence=["#2D6A4F"],
            )
            apply_ferti_theme(fig_t, height=320, show_legend=False)
            st.plotly_chart(fig_t, width="stretch", config=get_default_plotly_config())
        else:
            st.info("Nenhuma ferramenta acionada ainda.")

    with col_models:
        st.markdown("#### Distribuição por Modelo")
        models_dist = summary.get("models_distribution") or []
        if models_dist:
            df_m = pd.DataFrame(models_dist).sort_values("count", ascending=True)
            fig_m = px.bar(
                df_m,
                x="count",
                y="model",
                orientation="h",
                labels={"count": "Respostas", "model": "Modelo"},
                color_discrete_sequence=["#3B82F6"],
            )
            apply_ferti_theme(fig_m, height=320, show_legend=False)
            st.plotly_chart(fig_m, width="stretch", config=get_default_plotly_config())
        else:
            st.info("Nenhum modelo registrado ainda.")

    st.write("")
    st.divider()
    st.write("")

    # 3. Histórico Recente
    st.markdown("#### Execuções Recentes de IA")
    st.write("")
    df_ev = pd.DataFrame(recent_events)
    if not df_ev.empty:
        if "created_at" in df_ev.columns:
            df_ev["created_at"] = pd.to_datetime(df_ev["created_at"], errors="coerce").dt.strftime("%d/%m/%Y %H:%M:%S")
        cols_keep = ["created_at", "operation", "model_used", "is_success", "cache_hit", "fallback_triggered", "guardrail_blocked", "latency_ms"]
        avail = [c for c in cols_keep if c in df_ev.columns]
        df_show = pd.DataFrame(df_ev[avail]).rename(columns={
            "created_at": "Data/Hora",
            "operation": "Operação",
            "model_used": "Modelo",
            "is_success": "Sucesso",
            "cache_hit": "Cache",
            "fallback_triggered": "Fallback",
            "guardrail_blocked": "Guardrail",
            "latency_ms": "Latência (ms)",
        })
        st.dataframe(
            df_show,
            column_config={"Latência (ms)": st.column_config.NumberColumn(format="%.0f ms")},
            width="stretch",
            hide_index=True,
        )


if __name__ == "__main__":
    render_view()
