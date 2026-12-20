"""Análise Comparativa NPK: apenas renderização (cálculos delegados para domain/analytics/comparative)."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from app.domain.analytics.comparative import (
    build_unit_price_pivot,
    compute_correlation_and_volatility,
    compute_hhi_concentration,
    compute_parity_ratio,
    compute_price_base_100,
    compute_price_summary_stats,
    filter_prices_by_criteria,
)
from app.presentation.streamlit.components.ui import render_header
from app.presentation.streamlit.services.data_service import FertiDataService
from app.presentation.streamlit.theme import (
    FERTI_COLORS,
    apply_ferti_theme,
    get_default_plotly_config,
)


def render_view() -> None:
    render_header(
        title="Análises & Comparações NPK",
        subtitle="Séries de preços, paridades, dependência externa, concentração HHI, distribuição UF e correlação.",
        badge_text="Inteligência de Mercado",
        badge_type="purple",
    )

    df_prices = FertiDataService.get_price_benchmark_trends()
    df_dependency = FertiDataService.get_brazil_external_dependency()
    df_production = FertiDataService.get_global_production_rankings()
    df_uf = FertiDataService.get_brazil_uf_distribution()

    # 1. Comparador de Preços / Índices
    st.markdown("### 1. Comparador de Preços e Índices")

    df_prices_valid = (
        df_prices.dropna(subset=["metric_value", "price_date"]).copy()
        if not df_prices.empty and "metric_value" in df_prices.columns
        else pd.DataFrame()
    )

    selected_unit: str | None = None

    if df_prices_valid.empty:
        st.info("Dados insuficientes: nenhuma série real de preços ou índices registrada.")
    else:
        col_fil_unit, col_fil_nut, col_fil_win, col_fil_mode = st.columns([1.2, 1.4, 1.1, 1.3])
        unit_options = sorted(df_prices_valid["unit_label"].dropna().unique().tolist())

        with col_fil_unit:
            selected_unit = st.selectbox("Unidade:", options=unit_options, index=0, key="comp_unit_filter")
        with col_fil_nut:
            nut_filter = st.selectbox(
                "Nutriente:",
                options=["Todos os Nutrientes (N, P, K)", "Nitrogenados (N)", "Fosfatados (P)", "Potássicos (K)"],
                key="comp_nut_filter",
            )
        with col_fil_win:
            time_window = st.selectbox(
                "Janela:",
                options=["1 Ano", "2 Anos", "3 Anos", "Histórico Completo"],
                index=3,
                key="comp_time_window",
            )
        with col_fil_mode:
            view_mode = st.radio(
                "Exibição:",
                options=["Valor Nominal", "Índice Base 100"],
                horizontal=True,
                key="comp_view_mode",
            )

        df_p_filtered = filter_prices_by_criteria(
            df_prices_valid,
            unit_label=selected_unit,
            nutrient_filter=nut_filter,
            time_window=time_window,
        )

        if not df_p_filtered.empty:
            y_col = "metric_value"
            y_title = f"Valor ({selected_unit})"
            if view_mode == "Índice Base 100":
                df_p_filtered = compute_price_base_100(df_p_filtered)
                y_col = "price_base_100"
                y_title = "Índice Base 100"

            fig_price_comp = px.line(
                df_p_filtered,
                x="price_date",
                y=y_col,
                color="benchmark_name",
                markers=True,
                labels={"price_date": "Data", y_col: y_title, "benchmark_name": "Série"},
            )
            apply_ferti_theme(fig_price_comp, height=420)
            fig_price_comp.update_layout(
                hovermode="x unified",
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
            )
            st.plotly_chart(fig_price_comp, width="stretch", config=get_default_plotly_config())

            df_sum = compute_price_summary_stats(df_p_filtered, selected_unit)
            if not df_sum.empty:
                st.dataframe(
                    df_sum,
                    column_config={
                        "Valor Atual": st.column_config.NumberColumn(format="%.2f"),
                        "Mínimo Período": st.column_config.NumberColumn(format="%.2f"),
                        "Máximo Período": st.column_config.NumberColumn(format="%.2f"),
                        "Média Histórica": st.column_config.NumberColumn(format="%.2f"),
                        "Variação no Período (%)": st.column_config.NumberColumn(format="%.2f%%"),
                    },
                    width="stretch",
                    hide_index=True,
                )
        else:
            st.info("Dados insuficientes para os filtros selecionados.")

    st.divider()

    # 2. Paridades & Ratios
    st.markdown("### 2. Paridades & Ratios Históricos")
    pivoted_prices = build_unit_price_pivot(df_prices_valid, selected_unit)

    if not pivoted_prices.empty and len(pivoted_prices.columns) >= 2 and selected_unit is not None:
        available_price_ferts = list(pivoted_prices.columns)
        col_sel_a, col_sel_b = st.columns(2)
        with col_sel_a:
            def_a_idx = next((i for i, name in enumerate(available_price_ferts) if "DAP" in name or "MAP" in name), 0)
            fert_a = st.selectbox("Numerador (A):", options=available_price_ferts, index=def_a_idx, key="comp_ratio_fert_a")
        with col_sel_b:
            def_b_idx = next(
                (i for i, name in enumerate(available_price_ferts) if "Ureia" in name),
                1 if len(available_price_ferts) > 1 else 0,
            )
            fert_b = st.selectbox("Denominador (B):", options=available_price_ferts, index=def_b_idx, key="comp_ratio_fert_b")

        parity = compute_parity_ratio(pivoted_prices, fert_a, fert_b, selected_unit)
        if parity is not None:
            ratio_series = parity["ratio_series"]
            st.markdown(
                f"""
                <div style="background: #F8FAF9; border: 1px solid #E2E8F0; border-radius: 12px; padding: 1rem 1.25rem; margin: 0.5rem 0 1rem 0;">
                    <div style="font-size: 0.78rem; font-weight: 700; color: #52796F; text-transform: uppercase;">Paridade ({selected_unit})</div>
                    <div style="font-size: 1.3rem; font-weight: 800; color: #1B4332; margin: 0.3rem 0;">
                        {parity['curr_ratio']:.2f}x
                        <span style="font-size: 0.86rem; font-weight: 500; color: #6B7280;">(Média: {parity['avg_ratio']:.2f}x | ±1σ: {parity['lower_bound']:.2f}x — {parity['upper_bound']:.2f}x)</span>
                    </div>
                    <span class="fp-badge {parity['badge_class']}">{parity['status_text']}</span>
                </div>
                """,
                unsafe_allow_html=True,
            )

            fig_ratio = go.Figure()
            fig_ratio.add_trace(go.Scatter(
                x=ratio_series.index,
                y=[parity["upper_bound"]] * len(ratio_series),
                mode="lines",
                line=dict(color="rgba(180, 83, 9, 0.4)", dash="dot", width=1.2),
                name=f"+1σ ({parity['upper_bound']:.2f}x)",
            ))
            fig_ratio.add_trace(go.Scatter(
                x=ratio_series.index,
                y=[parity["lower_bound"]] * len(ratio_series),
                mode="lines",
                line=dict(color="rgba(180, 83, 9, 0.4)", dash="dot", width=1.2),
                fill="tonexty",
                fillcolor="rgba(245, 158, 11, 0.08)",
                name=f"-1σ ({parity['lower_bound']:.2f}x)",
            ))
            fig_ratio.add_trace(go.Scatter(
                x=ratio_series.index,
                y=[parity["avg_ratio"]] * len(ratio_series),
                mode="lines",
                line=dict(color="#6B7280", dash="dash", width=1.5),
                name=f"Média ({parity['avg_ratio']:.2f}x)",
            ))
            fig_ratio.add_trace(go.Scatter(
                x=ratio_series.index,
                y=ratio_series.values,
                mode="lines+markers",
                line=dict(color=FERTI_COLORS[0], width=2.5),
                marker=dict(size=5),
                name=parity["ratio_label"],
            ))
            apply_ferti_theme(fig_ratio, height=360)
            fig_ratio.update_layout(
                yaxis_title=f"{fert_a} ÷ {fert_b} (x)",
                hovermode="x unified",
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
            )
            st.plotly_chart(fig_ratio, width="stretch", config=get_default_plotly_config())
        else:
            st.info("Dados insuficientes: sem datas em comum para os produtos selecionados.")
    else:
        st.info("Dados insuficientes para cálculo de paridades na unidade selecionada.")

    st.divider()

    # 3. Balanço Nacional & Dependência Externa
    st.markdown("### 3. Balanço Nacional & Dependência Externa")
    if not df_dependency.empty and "ref_year" in df_dependency.columns:
        years_dep = sorted(df_dependency["ref_year"].dropna().unique().astype(int).tolist(), reverse=True)
        if years_dep:
            selected_dep_year = st.selectbox("Ano:", years_dep, index=0, key="comp_dep_year")
            df_dep_y = df_dependency[df_dependency["ref_year"] == selected_dep_year].copy()

            c_dep_chart, c_dep_table = st.columns([1.8, 1.2])
            with c_dep_chart:
                df_dep_melt = df_dep_y.melt(
                    id_vars=["fertilizer_name"],
                    value_vars=["national_production_mt", "total_imports_mt"],
                    var_name="Tipo",
                    value_name="Quantidade (MT)",
                )
                df_dep_melt["Tipo"] = df_dep_melt["Tipo"].map({
                    "national_production_mt": "Produção Nacional",
                    "total_imports_mt": "Importações",
                })
                fig_dep = px.bar(
                    df_dep_melt,
                    x="Quantidade (MT)",
                    y="fertilizer_name",
                    color="Tipo",
                    orientation="h",
                    barmode="stack",
                    color_discrete_map={"Produção Nacional": "#2D6A4F", "Importações": "#3B82F6"},
                    labels={"fertilizer_name": "Fertilizante", "Quantidade (MT)": "Volume (MT)"},
                )
                apply_ferti_theme(fig_dep, height=340)
                fig_dep.update_layout(legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1))
                st.plotly_chart(fig_dep, width="stretch", config=get_default_plotly_config())

            with c_dep_table:
                st.dataframe(
                    df_dep_y[["fertilizer_name", "apparent_consumption_mt", "external_dependency_pct"]].rename(columns={
                        "fertilizer_name": "Produto",
                        "apparent_consumption_mt": "Consumo (MT)",
                        "external_dependency_pct": "Dependência (%)",
                    }),
                    column_config={
                        "Consumo (MT)": st.column_config.NumberColumn(format="%d MT"),
                        "Dependência (%)": st.column_config.ProgressColumn(format="%.1f%%", min_value=0.0, max_value=100.0),
                    },
                    width="stretch",
                    hide_index=True,
                )
        else:
            st.info("Dados insuficientes de balanço nacional.")
    else:
        st.info("Dados insuficientes de balanço nacional.")

    st.divider()

    # 4. Concentração Global (HHI)
    st.markdown("### 4. Concentração Global (Índice HHI)")
    if not df_production.empty:
        ferts_prod = sorted(df_production["fertilizer_name"].dropna().unique().tolist())
        sel_fert_hhi = st.selectbox("Produto:", ferts_prod, index=0, key="comp_hhi_fert")
        hhi = compute_hhi_concentration(df_production, sel_fert_hhi)
        if hhi is not None:
            c_hhi_kpi, c_hhi_donut = st.columns([1.2, 1.8])
            with c_hhi_kpi:
                st.markdown(
                    f"""
                    <div style="background: #F8FAF9; border: 1px solid #E2E8F0; border-radius: 12px; padding: 1.25rem; margin-top: 1rem;">
                        <div style="font-size: 0.78rem; font-weight: 700; color: #52796F; text-transform: uppercase;">HHI ({hhi['latest_year']})</div>
                        <div style="font-size: 2.1rem; font-weight: 800; color: #1B4332; margin: 0.25rem 0;">{hhi['hhi_score']:,.0f} pts</div>
                        <span class="fp-badge fp-badge-{hhi['hhi_color']}">{hhi['hhi_class']}</span>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with c_hhi_donut:
                fig_donut = px.pie(
                    hhi["top5_df"],
                    names="country_name",
                    values="standard_quantity_mt",
                    hole=0.45,
                    color_discrete_sequence=px.colors.sequential.Aggrnyl_r,
                )
                apply_ferti_theme(fig_donut, height=320)
                st.plotly_chart(fig_donut, width="stretch", config=get_default_plotly_config())
    else:
        st.info("Dados insuficientes de produção global.")

    st.divider()

    # 5. Distribuição por UF
    st.markdown("### 5. Distribuição por Estado (UF)")
    if not df_uf.empty:
        c_uf_chart, c_uf_tbl = st.columns([1.8, 1.2])
        with c_uf_chart:
            df_uf_sorted = df_uf.sort_values("share_pct", ascending=True)
            fig_uf = px.bar(
                df_uf_sorted,
                x="share_pct",
                y="state_name",
                orientation="h",
                text="share_pct",
                color="share_pct",
                color_continuous_scale="Greens",
                labels={"share_pct": "Participação (%)", "state_name": "Estado"},
            )
            fig_uf.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
            apply_ferti_theme(fig_uf, height=380)
            fig_uf.update_layout(coloraxis_showscale=False)
            st.plotly_chart(fig_uf, width="stretch", config=get_default_plotly_config())

        with c_uf_tbl:
            has_qty = "quantity_mt" in df_uf.columns and df_uf["quantity_mt"].notna().any()
            cols_uf = ["uf", "state_name", "share_pct", "quantity_mt"] if has_qty else ["uf", "state_name", "share_pct", "records"]
            avail_uf = [c for c in cols_uf if c in df_uf.columns]
            st.dataframe(
                df_uf[avail_uf].rename(columns={
                    "uf": "UF",
                    "state_name": "Estado",
                    "share_pct": "Participação (%)",
                    "quantity_mt": "Volume (MT)",
                    "records": "Registros",
                }),
                width="stretch",
                hide_index=True,
            )
    else:
        st.info("Dados insuficientes por UF.")

    st.divider()

    # 6. Matriz de Correlação & Volatilidade
    st.markdown("### 6. Correlação & Volatilidade")
    if pivoted_prices.empty or len(pivoted_prices.columns) < 2 or selected_unit is None:
        st.info("Dados insuficientes: são necessárias ao menos 2 séries reais na mesma unidade.")
    else:
        stats = compute_correlation_and_volatility(pivoted_prices, selected_unit)
        all_names = stats["all_names"]
        z_corr = stats["z_corr"]
        n_total = len(all_names)
        z_base = [[0 for _ in range(n_total)] for _ in range(n_total)]
        annotations = []
        for i in range(n_total):
            for j in range(n_total):
                val = z_corr[i][j]
                txt = "N/D" if val is None else (f"{val:+.2f}" if val != 1.0 else "1.00")
                txt_color = "#94A3B8" if val is None else ("#FFFFFF" if abs(val) > 0.65 else "#1E293B")
                annotations.append(dict(x=all_names[j], y=all_names[i], text=txt, showarrow=False, font=dict(color=txt_color, size=9)))

        c_corr_heat, c_vol_tbl = st.columns([1.8, 1.2])
        with c_corr_heat:
            fig_corr = go.Figure()
            fig_corr.add_trace(go.Heatmap(x=all_names, y=all_names, z=z_base, colorscale=[[0, "#F1F5F9"], [1, "#F1F5F9"]], showscale=False, hoverinfo="skip", xgap=2, ygap=2))
            fig_corr.add_trace(go.Heatmap(
                x=all_names,
                y=all_names,
                z=z_corr,
                colorscale="RdBu_r",
                zmin=-1.0,
                zmax=1.0,
                xgap=2,
                ygap=2,
                colorbar=dict(title="r", thickness=14, len=0.85),
                hovertemplate="%{y} vs %{x}<br>r: %{z:.2f}<extra></extra>",
            ))
            apply_ferti_theme(fig_corr, height=500)
            fig_corr.update_layout(annotations=annotations, xaxis=dict(tickangle=-45, side="bottom"), yaxis=dict(autorange="reversed"))
            st.plotly_chart(fig_corr, width="stretch", config=get_default_plotly_config())

        with c_vol_tbl:
            df_vol = stats["volatility_df"]
            if not df_vol.empty:
                st.dataframe(
                    df_vol,
                    column_config={
                        "Média": st.column_config.NumberColumn(format="%.2f"),
                        "Desvio Padrão": st.column_config.NumberColumn(format="%.2f"),
                        "Volatilidade (CV %)": st.column_config.ProgressColumn(format="%.1f%%", min_value=0.0, max_value=100.0),
                    },
                    width="stretch",
                    hide_index=True,
                )
            else:
                st.info("Dados insuficientes para volatilidade.")


if __name__ == "__main__":
    render_view()
