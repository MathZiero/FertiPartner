"""Produção Global e Ranking Mundial de Produtores."""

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
from app.presentation.streamlit.theme import apply_ferti_theme, get_default_plotly_config, FERTI_COLORS


def render_view() -> None:
    render_header(
        title="Produção Global & Ranking Mundial",
        subtitle="Mapeamento geográfico da produção mundial de fertilizantes, volume de síntese/extração e concentração de mercado.",
        badge_text="FAOSTAT",
        badge_type="emerald",
    )

    df_prod = FertiDataService.get_global_production_rankings()

    if df_prod.empty:
        st.info("Dados insuficientes: ainda não há registros reais de produção global disponíveis no banco de dados.")
        return

    # Filtros na barra superior
    col_fert, col_year = st.columns([6, 6])
    with col_fert:
        fert_options = ["Todos"] + sorted(df_prod["fertilizer_name"].dropna().unique().tolist())
        selected_fert = st.selectbox("Selecione o Fertilizante:", fert_options, index=0)

    with col_year:
        years = sorted(df_prod["production_year"].dropna().unique().astype(int).tolist(), reverse=True)
        if not years:
            st.info("Dados insuficientes: nenhum ano de produção disponível.")
            return
        selected_year = st.selectbox("Ano de Referência:", years, index=0)

    # Aplicação de filtros
    filtered = df_prod[df_prod["production_year"] == selected_year]
    if selected_fert != "Todos":
        filtered = filtered[filtered["fertilizer_name"] == selected_fert]

    # KPIs de produção
    total_prod = filtered["standard_quantity_mt"].sum()
    top_producer = filtered.sort_values(by="standard_quantity_mt", ascending=False).iloc[0] if not filtered.empty else None

    c1, c2, c3 = st.columns(3)
    with c1:
        render_kpi_card(
            title="Produção Total do Segmento",
            value=f"{total_prod / 1e6:,.2f} M MT",
            delta=f"Ano Base {selected_year}",
            delta_positive=True,
            help_text="Volume físico total em Milhões de Toneladas Métricas (M MT = 1.000.000 t)",
        )
    with c2:
        top_name = top_producer["country_name"] if top_producer is not None else "N/A"
        top_share = top_producer["global_market_share_pct"] if top_producer is not None else 0.0
        render_kpi_card(
            title="Líder Global de Produção",
            value=f"{top_name}",
            delta=f"{top_share:.1f}% Market Share",
            delta_positive=True,
            help_text="Maior polo de fornecimento",
        )
    with c3:
        n_countries = filtered["country_name"].nunique()
        render_kpi_card(
            title="Polos Produtores Mapeados",
            value=f"{n_countries} Países",
            delta="Alta Concentração",
            delta_positive=False,
            help_text="Diversificação de oferta",
        )

    st.divider()

    # Nota conceitual metodológica: Produtor vs Exportador
    with st.expander("Diferença Técnica: País Produtor vs País Exportador", expanded=False, icon=":material/info:"):
        st.markdown(
            """
            - **País Produtor (FAOSTAT / IFA)**: Mede o volume físico total sintetizado industrialmente (ex: síntese de amônia pelo método Haber-Bosch) ou extraído mineralmente (ex: mineração de rocha fosfática ou silvinita) no território nacional. Países como a **China** e a **Índia** figuram no topo da produção global de fertilizantes nitrogenados e fosfatados, mas a esmagadora maioria desse volume é consumida por seus próprios mercados agrícolas internos.
            - **País Exportador (UN Comtrade / MDIC)**: Registra os fluxos que efetivamente transpõem as aduanas internacionais. Polos com excedente líquido exportador estrutural (como **Rússia**, **Canadá**, **Marrocos** e **Belarus**) lideram o fornecimento no comércio transfronteiriço global.
            """
        )

    # Mapa Mundi Coroplético com filtros de Tipo e Ano
    st.markdown("##### Mapa Global (Produção, Exportação e Importação)")
    c_mtype, c_myear = st.columns([7, 5])
    with c_mtype:
        map_flow_type = st.segmented_control(
            "Métrica do Mapa:",
            ["Produção", "Exportação", "Importação"],
            default="Produção",
            key="v03_map_flow_type",
        )
        if not map_flow_type:
            map_flow_type = "Produção"

    with c_myear:
        map_years = FertiDataService.get_years_for_flow_type(map_flow_type, selected_fert)
        map_year_sel = (
            st.selectbox(
                "Ano do Mapa:",
                map_years,
                index=0,
                key="v03_map_year_selector",
            )
            if map_years
            else None
        )

    df_map_data = (
        FertiDataService.get_global_map_data(selected_fert, map_year_sel, map_flow_type)
        if map_year_sel is not None
        else pd.DataFrame()
    )

    if not df_map_data.empty and "country_iso3" in df_map_data.columns:
        color_scales = {
            "Produção": "Viridis",
            "Exportação": "Blues",
            "Importação": "Teal",
        }
        chosen_scale = color_scales.get(map_flow_type, "Viridis")

        fig_map = px.choropleth(
            df_map_data,
            locations="country_iso3",
            color="standard_quantity_mt",
            hover_name="country_name",
            hover_data={
                "standard_quantity_mt": ":,.0f",
                "global_market_share_pct": ":.2f",
                "country_iso3": False,
            },
            labels={
                "standard_quantity_mt": f"{map_flow_type} (MT)",
                "global_market_share_pct": "Market Share (%)",
            },
            color_continuous_scale=chosen_scale,
            projection="natural earth",
        )
        fig_map.update_geos(
            showcountries=True,
            countrycolor="#000000",
            countrywidth=0.8,
            showcoastlines=True,
            coastlinecolor="#000000",
            coastlinewidth=0.8,
            showland=True,
            landcolor="#E9ECEF",
            showocean=True,
            oceancolor="#F8FAFC",
            showlakes=True,
            lakecolor="#F8FAFC",
            showframe=True,
            framecolor="#000000",
            framewidth=1.2,
            bgcolor="rgba(0,0,0,0)",
        )
        fig_map.update_layout(
            margin=dict(l=0, r=0, t=10, b=10),
            height=480,
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font=dict(color="#1B4332"),
        )
        st.plotly_chart(fig_map, width="stretch", config=get_default_plotly_config())
    else:
        st.info(f"Sem dados geográficos de {map_flow_type.lower()} para o filtro selecionado.")

    st.divider()

    # Gráfico de Barras do Ranking
    col_chart, col_tbl = st.columns([6, 6])
    with col_chart:
        st.markdown("##### Ranking dos Maiores Produtores")
        sorted_prod = filtered.sort_values(by="standard_quantity_mt", ascending=True)
        fig_bar = px.bar(
            sorted_prod,
            x="standard_quantity_mt",
            y="country_name",
            orientation="h",
            text="standard_quantity_mt",
            labels={"standard_quantity_mt": "Produção em Toneladas Métricas (MT)", "country_name": "País"},
            color="standard_quantity_mt",
            color_continuous_scale="Teal",
        )
        fig_bar.update_traces(
            texttemplate="%{x:,.0f} MT",
            textposition="inside",
        )
        apply_ferti_theme(fig_bar, height=360, show_legend=False)
        st.plotly_chart(fig_bar, width="stretch", config=get_default_plotly_config())

    with col_tbl:
        st.markdown("##### Detalhamento e Market Share (%)")
        display_tbl = filtered[["rank_position", "country_name", "standard_quantity_mt", "global_market_share_pct"]].sort_values(by="rank_position")
        st.dataframe(
            display_tbl.rename(columns={
                "rank_position": "Posição",
                "country_name": "País",
                "standard_quantity_mt": "Volume em Toneladas Métricas (MT)",
                "global_market_share_pct": "Market Share",
            }),
            column_config={
                "Market Share": st.column_config.ProgressColumn(
                    "Participação Global (%)",
                    help="Percentual do volume total",
                    format="%.2f%%",
                    min_value=0,
                    max_value=100,
                ),
                "Volume em Toneladas Métricas (MT)": st.column_config.NumberColumn(
                    "Volume (MT)",
                    format="%d MT",
                ),
            },
            width="stretch",
            hide_index=True,
        )
        render_download_csv_button(display_tbl, filename=f"producao_global_{selected_year}.csv")

    st.divider()
    render_units_legend()
    render_source_badge("FAOSTAT (Food and Agriculture Organization of the UN)", "Anual")


if __name__ == "__main__":
    render_view()
