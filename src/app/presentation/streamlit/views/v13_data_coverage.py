"""Cobertura & Qualidade do Banco: volume real por tabela e heatmap temporal."""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from app.domain.analytics.observability_rules import (
    CONSISTENCY_STATUS_LABELS,
    build_consistency_heatmap_matrix,
)
from app.presentation.streamlit.components.ui import render_header, render_kpi_card
from app.presentation.streamlit.services.data_service import FertiDataService
from app.presentation.streamlit.theme import apply_ferti_theme, get_default_plotly_config


def render_view() -> None:
    render_header(
        title="Cobertura & Qualidade do Banco",
        subtitle="Volume real de registros por tabela e mapa visual de completude por fertilizante e ano.",
        badge_text="Infraestrutura",
        badge_type="blue",
    )

    coverage = FertiDataService.get_database_coverage_summary()
    df_matrix = FertiDataService.get_database_consistency_matrix()

    st.write("")
    st.markdown("### Volume Real por Tabela")
    st.write("")

    tables = coverage.get("tables") or []
    if not coverage.get("connected") or not tables:
        st.info("Dados insuficientes: banco Supabase indisponível para leitura de cobertura.")
    else:
        cols_per_row = 4
        for i in range(0, len(tables), cols_per_row):
            chunk = tables[i : i + cols_per_row]
            cols = st.columns(len(chunk), gap="medium")
            for col, tbl in zip(cols, chunk):
                rows = tbl.get("rows")
                with col:
                    render_kpi_card(
                        title=str(tbl.get("label", tbl.get("table"))),
                        value=f"{rows:,}" if rows is not None else "N/D",
                        delta=str(tbl.get("table")),
                        delta_positive=(rows is not None and rows > 0),
                    )
            st.write("")

    st.divider()
    st.write("")

    st.markdown("### Mapa de Completude Temporal (Fertilizante × Ano)")
    st.write("")

    if df_matrix.empty:
        st.info("Dados insuficientes: matriz de consistência indisponível no banco de dados.")
        return

    hm = build_consistency_heatmap_matrix(df_matrix)
    summary = hm["summary"]

    s1, s2, s3, s4 = st.columns(4, gap="medium")
    with s1:
        render_kpi_card("Séries Completas (3/3)", str(summary["synced_count"]), "Comércio + Produção + Preço", True)
    with s2:
        render_kpi_card("Sem Produção", str(summary["pending_prod_count"]), "Aguardando censo anual", None)
    with s3:
        render_kpi_card("Sem Comércio", str(summary["pending_trade_count"]), "Aduana pendente", None)
    with s4:
        render_kpi_card("Parciais", str(summary["partial_count"]), "Cobertura parcial", None)

    st.write("")

    fig = go.Figure(
        data=go.Heatmap(
            x=[str(y) for y in hm["years"]],
            y=hm["fertilizers"],
            z=hm["z_scores"],
            text=hm["hover_texts"],
            hovertemplate="%{text}<extra></extra>",
            colorscale=[
                [0.0, "#F1F5F9"],
                [0.33, "#FDE68A"],
                [0.66, "#93C5FD"],
                [1.0, "#10B981"],
            ],
            zmin=0,
            zmax=3,
            xgap=3,
            ygap=3,
            colorbar=dict(
                title="Fontes",
                tickvals=[0, 1, 2, 3],
                ticktext=["0", "1", "2", "3 (Completo)"],
                thickness=14,
            ),
        )
    )
    chart_height = max(360, 34 * len(hm["fertilizers"]) + 100)
    apply_ferti_theme(fig, height=chart_height)
    fig.update_layout(
        xaxis=dict(title="Ano", type="category"),
        yaxis=dict(title="", autorange="reversed"),
        margin=dict(l=20, r=20, t=20, b=40),
    )
    st.plotly_chart(fig, width="stretch", config=get_default_plotly_config())

    st.write("")
    with st.expander("Tabela Detalhada da Matriz de Consistência", expanded=False):
        c_fy, c_fs = st.columns(2, gap="medium")
        years_opt = ["Todos"] + [str(y) for y in sorted(df_matrix["ref_year"].dropna().astype(int).unique().tolist(), reverse=True)]
        with c_fy:
            sel_year = st.selectbox("Ano:", years_opt, index=0, key="cov_mat_year")
        with c_fs:
            sel_st = st.selectbox(
                "Status:",
                ["Todos", "FULLY_SYNCHRONIZED", "AWAITING_PRODUCTION_SURVEY", "AWAITING_TRADE_DATA", "PARTIAL_DATA"],
                index=0,
                key="cov_mat_status",
            )

        df_view = df_matrix.copy()
        if sel_year != "Todos":
            df_view = df_view[df_view["ref_year"] == int(sel_year)]
        if sel_st != "Todos":
            df_view = df_view[df_view["synchronization_status"] == sel_st]

        if df_view.empty:
            st.info("Nenhum registro encontrado para os filtros aplicados.")
        else:
            df_view["Status"] = df_view["synchronization_status"].map(CONSISTENCY_STATUS_LABELS).fillna(df_view["synchronization_status"])
            st.dataframe(
                df_view.rename(columns={
                    "ref_year": "Ano",
                    "fertilizer_name": "Fertilizante",
                    "trade_records_count": "Comércio",
                    "prod_records_count": "Produção",
                    "producing_countries_count": "Países Prod.",
                    "price_points_count": "Preços",
                })[["Ano", "Fertilizante", "Comércio", "Produção", "Países Prod.", "Preços", "Status"]],
                width="stretch",
                hide_index=True,
            )


if __name__ == "__main__":
    render_view()
