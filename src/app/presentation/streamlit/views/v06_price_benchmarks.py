"""Tendências de Preços e Índices Internacionais (somente dados reais com separação de unidades)."""

import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
import pandas as pd

from app.presentation.streamlit.services.data_service import FertiDataService
from app.presentation.streamlit.components.ui import (
    render_header,
    render_kpi_card,
    render_source_badge,
    render_download_csv_button,
    render_units_legend,
)
from app.presentation.streamlit.theme import (
    apply_ferti_theme,
    get_default_plotly_config,
    FERTI_COLORS,
)


def _format_value_by_unit(val: float, unit_label: str) -> str:
    if unit_label == "USD/MT":
        return f"$ {val:,.2f} / MT"
    if unit_label == "USD/MMBtu":
        return f"$ {val:,.2f} / MMBtu"
    return f"{val:,.2f} ({unit_label})"


def render_view() -> None:
    render_header(
        title="Preços & Benchmarks Internacionais",
        subtitle="Séries históricas reais de cotações FOB/CFR, índices PPI e insumos energéticos, respeitando estritamente a unidade de medida de cada fonte.",
        badge_text="FRED & Benchmarks Reais",
        badge_type="amber",
    )

    df_prices = FertiDataService.get_price_benchmark_trends()

    if df_prices.empty or "metric_value" not in df_prices.columns:
        st.info("Dados insuficientes: ainda não há séries históricas reais de preços ou índices disponíveis no banco de dados.")
        return

    df_prices = df_prices.dropna(subset=["metric_value", "price_date"]).copy()
    if df_prices.empty:
        st.info("Dados insuficientes: nenhuma observação válida de preço ou índice registrada no banco de dados.")
        return

    # Filtro obrigatório por unidade compatível (RN03 — Comparabilidade)
    unit_options = sorted(df_prices["unit_label"].dropna().unique().tolist())
    c_unit, c_fert, c_bench, c_time = st.columns([3, 3, 4, 2])
    with c_unit:
        selected_unit = st.selectbox("Unidade da Série:", unit_options, index=0, key="v06_unit")

    df_unit = df_prices[df_prices["unit_label"] == selected_unit].copy()

    with c_fert:
        fert_options = ["Todos"] + sorted(df_unit["fertilizer_name"].dropna().unique().tolist())
        selected_fert = st.selectbox("Fertilizante:", fert_options, key="v06_fert")

    with c_bench:
        bench_df = df_unit if selected_fert == "Todos" else df_unit[df_unit["fertilizer_name"] == selected_fert]
        bench_options = ["Todos"] + sorted(bench_df["benchmark_name"].dropna().unique().tolist())
        selected_bench = st.selectbox("Benchmark / Série:", bench_options, key="v06_bench")

    with c_time:
        time_window = st.segmented_control("Janela", ["1A", "3A", "5A", "Tudo"], default="Tudo", key="v06_win")
        if not time_window:
            time_window = "Tudo"

    filtered = df_unit.copy()
    if selected_fert != "Todos":
        filtered = filtered[filtered["fertilizer_name"] == selected_fert]
    if selected_bench != "Todos":
        filtered = filtered[filtered["benchmark_name"] == selected_bench]

    if filtered.empty:
        st.info("Dados insuficientes para esta combinação de filtros.")
        return

    filtered = filtered.sort_values(by="price_date")
    if time_window != "Tudo":
        max_date = filtered["price_date"].max()
        years_back = int(time_window.replace("A", ""))
        min_date = max_date - pd.DateOffset(years=years_back)
        filtered = filtered[filtered["price_date"] >= min_date]

    if filtered.empty:
        st.info("Dados insuficientes para a janela temporal selecionada.")
        return

    latest_row = filtered.iloc[-1]
    latest_val = float(latest_row["metric_value"])
    mom_change = latest_row.get("month_over_month_pct_change")
    moving_avg = latest_row.get("moving_avg_3m_usd")
    hub_name = latest_row.get("hub_port_name", "Mercado Global")

    k1, k2, k3 = st.columns(3)
    with k1:
        render_kpi_card(
            title="Último Registro",
            value=_format_value_by_unit(latest_val, selected_unit),
            delta=f"{mom_change:+.2f}% MoM" if pd.notnull(mom_change) else None,
            delta_positive=(mom_change >= 0) if pd.notnull(mom_change) else None,
            help_text=f"Referência: {hub_name} • Unidade: {selected_unit}",
        )
    with k2:
        render_kpi_card(
            title="Média Móvel (3 Períodos)",
            value=_format_value_by_unit(float(moving_avg), selected_unit) if pd.notnull(moving_avg) else "N/D",
            delta="Tendência Suavizada",
            delta_positive=None,
            help_text=f"Média móvel dos últimos 3 registros em {selected_unit}",
        )
    with k3:
        min_v = float(filtered["metric_value"].min())
        max_v = float(filtered["metric_value"].max())
        spread = max_v - min_v
        render_kpi_card(
            title="Amplitude no Período (Spread)",
            value=_format_value_by_unit(spread, selected_unit),
            delta=f"Mín: {min_v:,.2f} | Máx: {max_v:,.2f}",
            delta_positive=None,
            help_text=f"Variação máx - mín no período ({selected_unit})",
        )

    st.markdown("<div style='height: 1.2rem;'></div>", unsafe_allow_html=True)

    st.markdown(f"##### Evolução Histórica ({selected_unit})")
    fig_line = go.Figure()

    for idx, (b_name, grp) in enumerate(filtered.groupby("benchmark_name")):
        color = FERTI_COLORS[idx % len(FERTI_COLORS)]
        fig_line.add_trace(
            go.Scatter(
                x=grp["price_date"],
                y=grp["metric_value"],
                name=f"{b_name}",
                mode="lines+markers",
                line=dict(color=color, width=2.5),
                hovertemplate=f"<b>%{{x|%b %Y}}</b><br>Valor: %{{y:,.2f}} {selected_unit}<extra></extra>",
            )
        )
        if "moving_avg_3m_usd" in grp.columns and grp["moving_avg_3m_usd"].notnull().any():
            fig_line.add_trace(
                go.Scatter(
                    x=grp["price_date"],
                    y=grp["moving_avg_3m_usd"],
                    name=f"{b_name} (Média 3M)",
                    mode="lines",
                    line=dict(color=color, width=1.5, dash="dot"),
                    opacity=0.6,
                    hovertemplate=f"<b>%{{x|%b %Y}}</b><br>Média 3M: %{{y:,.2f}} {selected_unit}<extra></extra>",
                )
            )

    apply_ferti_theme(fig_line, height=420, x_title="Data", y_title=selected_unit)
    st.plotly_chart(fig_line, width="stretch", config=get_default_plotly_config())

    st.divider()

    st.markdown("##### Variação Percentual entre Períodos (%)")
    valid_mom = filtered.dropna(subset=["month_over_month_pct_change"])
    if not valid_mom.empty:
        fig_mom = px.bar(
            valid_mom,
            x="price_date",
            y="month_over_month_pct_change",
            color="month_over_month_pct_change",
            color_continuous_scale=["#F43F5E", "#64748B", "#10B981"],
            color_continuous_midpoint=0,
            labels={"price_date": "Data", "month_over_month_pct_change": "Variação (%)"},
        )
        fig_mom.update_traces(texttemplate="%{y:+.1f}%", textposition="outside")
        apply_ferti_theme(fig_mom, height=280, show_legend=False)
        st.plotly_chart(fig_mom, width="stretch", config=get_default_plotly_config())
    else:
        st.info("Dados insuficientes para cálculo de variação percentual.")

    st.divider()

    st.markdown("##### Histórico Numérico Registrado")
    display_cols = [
        "price_date",
        "fertilizer_name",
        "benchmark_name",
        "hub_port_name",
        "unit_label",
        "metric_value",
        "month_over_month_pct_change",
        "moving_avg_3m_usd",
    ]
    available = [c for c in display_cols if c in filtered.columns]
    st.dataframe(
        filtered[available].sort_values(by="price_date", ascending=False).rename(columns={
            "price_date": "Data",
            "fertilizer_name": "Fertilizante",
            "benchmark_name": "Benchmark / Série",
            "hub_port_name": "Porto / Hub",
            "unit_label": "Unidade",
            "metric_value": f"Valor ({selected_unit})",
            "month_over_month_pct_change": "Var. (%)",
            "moving_avg_3m_usd": "Média 3M",
        }),
        width="stretch",
        hide_index=True,
    )
    render_download_csv_button(filtered, filename="historico_precos.csv")

    st.divider()
    render_units_legend()
    render_source_badge("FRED (Federal Reserve) • Séries Reais Auditadas", "Mensal / Diário")


if __name__ == "__main__":
    render_view()
