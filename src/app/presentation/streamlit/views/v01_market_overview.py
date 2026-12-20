"""Visão Geral do Mercado de Fertilizantes (Dashboard Executivo — somente dados reais)."""

import streamlit as st
import plotly.express as px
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
    format_metric_tons,
    FERTI_COLORS,
)


def render_view() -> None:
    render_header(
        title="Visão Geral do Mercado NPK",
        subtitle="Inteligência integrada de fertilizantes: produção mundial, comércio exterior, preços e dependência estratégica do Brasil.",
        badge_text="Dados Reais",
        badge_type="emerald",
    )

    df_fert = FertiDataService.get_fertilizer_profiles()
    df_prod = FertiDataService.get_global_production_rankings()
    df_dep = FertiDataService.get_brazil_external_dependency()
    df_prices = FertiDataService.get_price_benchmark_trends()

    # KPIs calculados exclusivamente sobre dados reais do Supabase
    latest_dep_year = (
        int(df_dep["ref_year"].dropna().max())
        if not df_dep.empty and "ref_year" in df_dep.columns and df_dep["ref_year"].notna().any()
        else None
    )
    dep_latest = df_dep[df_dep["ref_year"] == latest_dep_year] if latest_dep_year is not None else pd.DataFrame()

    latest_prod_year = (
        int(df_prod["production_year"].dropna().max())
        if not df_prod.empty and "production_year" in df_prod.columns and df_prod["production_year"].notna().any()
        else None
    )
    prod_latest = (
        df_prod[df_prod["production_year"] == latest_prod_year] if latest_prod_year is not None else pd.DataFrame()
    )

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        if not dep_latest.empty and dep_latest["total_imports_mt"].notna().any():
            total_br_import = float(dep_latest["total_imports_mt"].sum())
            render_kpi_card(
                title="Importações Brasil",
                value=format_metric_tons(total_br_import),
                delta=f"Ano {latest_dep_year}",
                delta_positive=None,
                help_text="Volume total real registrado em Toneladas Métricas (MT)",
            )
        else:
            render_kpi_card(
                title="Importações Brasil",
                value="Dados insuficientes",
                delta="Sem registros no banco",
                delta_positive=None,
                help_text="Nenhum registro real de importações brasileiras disponível no Supabase",
            )

    with c2:
        valid_deps = dep_latest["external_dependency_pct"].dropna() if not dep_latest.empty else pd.Series(dtype=float)
        if not valid_deps.empty:
            avg_br_dep = float(valid_deps.mean())
            render_kpi_card(
                title="Dependência Externa (BR)",
                value=f"{avg_br_dep:.1f}%",
                delta=f"Média consolidada ({latest_dep_year})",
                delta_positive=avg_br_dep <= 70.0,
                help_text="Importações / Consumo Aparente (% de dependência nacional)",
            )
        else:
            render_kpi_card(
                title="Dependência Externa (BR)",
                value="Dados insuficientes",
                delta="Aguardando produção consolidada",
                delta_positive=None,
                help_text="Requer produção nacional e importações consolidadas para o mesmo ano",
            )

    with c3:
        if not prod_latest.empty and prod_latest["standard_quantity_mt"].notna().any():
            total_global_prod = float(prod_latest["standard_quantity_mt"].sum())
            render_kpi_card(
                title="Produção Global Auditada",
                value=format_metric_tons(total_global_prod),
                delta=f"Ano {latest_prod_year}",
                delta_positive=None,
                help_text="Volume físico real somado no banco em Toneladas Métricas (MT)",
            )
        else:
            render_kpi_card(
                title="Produção Global Auditada",
                value="Dados insuficientes",
                delta="Sem registros no banco",
                delta_positive=None,
                help_text="Nenhum registro real de produção global disponível no Supabase",
            )

    with c4:
        if not df_prices.empty:
            df_p_sorted = df_prices.dropna(subset=["metric_value"]).sort_values(by="price_date")
            if not df_p_sorted.empty:
                last_row = df_p_sorted.iloc[-1]
                val = float(last_row["metric_value"])
                u_label = str(last_row.get("unit_label", "USD/MT"))
                val_str = f"$ {val:,.2f} / MT" if u_label == "USD/MT" else f"{val:,.2f} ({u_label})"
                render_kpi_card(
                    title="Última Série Registrada",
                    value=val_str,
                    delta=str(last_row.get("fertilizer_name", "")),
                    delta_positive=None,
                    help_text=f"Referência: {last_row.get('benchmark_name', 'N/D')}",
                )
            else:
                render_kpi_card(
                    title="Última Série Registrada",
                    value="Dados insuficientes",
                    delta="Sem cotações válidas",
                    delta_positive=None,
                )
        else:
            render_kpi_card(
                title="Última Série Registrada",
                value="Dados insuficientes",
                delta="Sem registros no banco",
                delta_positive=None,
            )

    st.markdown("<div style='height: 1.5rem;'></div>", unsafe_allow_html=True)

    tab_overview, tab_prices, tab_products = st.tabs([
        "Composição & Balanço",
        "Panorama de Preços",
        "Matriz de Fertilizantes Cadastrados",
    ])

    with tab_overview:
        col_left, col_right = st.columns([6, 5])
        with col_left:
            st.markdown("##### Composição do Consumo Aparente Brasileiro (Oferta vs Dependência)")
            if not dep_latest.empty:
                fig_bar = px.bar(
                    dep_latest,
                    x="fertilizer_name",
                    y=["national_production_mt", "total_imports_mt"],
                    barmode="stack",
                    color_discrete_sequence=["#2D6A4F", "#2563EB"],
                    labels={
                        "fertilizer_name": "Fertilizante",
                        "value": "Quantidade em Toneladas Métricas (MT)",
                        "variable": "Componente da Oferta",
                    },
                )
                apply_ferti_theme(fig_bar, height=350, x_title="Fertilizante", y_title="Volume em Toneladas Métricas (MT)")
                st.plotly_chart(fig_bar, width="stretch", config=get_default_plotly_config())
            else:
                st.info("Dados insuficientes: nenhum registro real de balanço brasileiro disponível no banco de dados.")

        with col_right:
            st.markdown("##### Top Produtores Mundiais (Market Share Global %)")
            if not prod_latest.empty:
                fig_pie = px.pie(
                    prod_latest.groupby("country_name")["standard_quantity_mt"].sum().reset_index(),
                    names="country_name",
                    values="standard_quantity_mt",
                    hole=0.45,
                    color_discrete_sequence=FERTI_COLORS,
                )
                fig_pie.update_traces(textposition="inside", textinfo="percent+label")
                apply_ferti_theme(fig_pie, height=350, show_legend=False)
                st.plotly_chart(fig_pie, width="stretch", config=get_default_plotly_config())
            else:
                st.info("Dados insuficientes: nenhum registro real de produção global disponível no banco de dados.")

    with tab_prices:
        st.markdown("##### Evolução Recente de Cotações e Índices Registrados")
        if not df_prices.empty and "metric_value" in df_prices.columns:
            units = sorted(df_prices["unit_label"].dropna().unique().tolist())
            selected_unit = (
                st.selectbox("Unidade da Série:", units, index=0, key="v01_price_unit")
                if len(units) > 1
                else (units[0] if units else "USD/MT")
            )
            df_u = df_prices[df_prices["unit_label"] == selected_unit]
            if not df_u.empty:
                fig_prices = px.line(
                    df_u,
                    x="price_date",
                    y="metric_value",
                    color="benchmark_name",
                    markers=True,
                    color_discrete_sequence=FERTI_COLORS,
                    labels={
                        "price_date": "Data da Cotação",
                        "metric_value": selected_unit,
                        "benchmark_name": "Série / Benchmark",
                    },
                )
                apply_ferti_theme(fig_prices, height=400, x_title="Data da Cotação", y_title=selected_unit)
                st.plotly_chart(fig_prices, width="stretch", config=get_default_plotly_config())
            else:
                st.info("Dados insuficientes para a unidade selecionada.")
        else:
            st.info("Dados insuficientes: nenhuma série de preços ou índices disponível no banco de dados.")

    with tab_products:
        st.markdown("##### Catálogo de Fertilizantes Mapeados no Sistema")
        if not df_fert.empty:
            display_cols = ["canonical_name", "category_name", "chemical_formula", "cas_rn"]
            available_cols = [c for c in display_cols if c in df_fert.columns]
            rename_map = {
                "canonical_name": "Fertilizante",
                "category_name": "Categoria",
                "chemical_formula": "Fórmula Química",
                "cas_rn": "Registro CAS",
            }
            st.dataframe(
                df_fert[available_cols].rename(columns=rename_map),
                width="stretch",
                hide_index=True,
            )
            render_download_csv_button(df_fert, filename="catalogo_fertilizantes.csv")
        else:
            st.info("Dados insuficientes: catálogo de fertilizantes indisponível.")

    render_units_legend()
    render_source_badge("MDIC Comex Stat • UN Comtrade • FAOSTAT • FRED", "Mensal & Anual")


if __name__ == "__main__":
    render_view()
