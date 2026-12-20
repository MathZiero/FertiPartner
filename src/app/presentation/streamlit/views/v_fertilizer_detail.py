"""View modular de fertilizante individual: somente apresentação (cálculos delegados para domain/analytics)."""

from __future__ import annotations

from typing import Any
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from app.domain.analytics.comparative import (
    compute_price_window_and_kpis,
    compute_sankey_routes,
    compute_top_trade_partners,
)
from app.domain.analytics.market_rules import compute_brazil_supply_kpis
from app.presentation.streamlit.components.ui import render_header, render_kpi_card
from app.presentation.streamlit.services.ai_service import FertiAIService
from app.presentation.streamlit.services.data_service import FertiDataService
from app.presentation.streamlit.theme import (
    FERTI_COLORS,
    apply_ferti_theme,
    format_metric_tons,
    get_default_plotly_config,
)


def _format_price_by_unit(val: float, unit_label: str) -> str:
    if unit_label == "USD/MT":
        return f"$ {val:,.2f} / MT"
    if unit_label == "USD/MMBtu":
        return f"$ {val:,.2f} / MMBtu"
    return f"{val:,.2f} ({unit_label})"


def _render_sidebar_quick_jump(fert_name: str) -> None:
    with st.sidebar:
        st.markdown(f"#### {fert_name}")
        st.markdown(
            """
            <div style="font-size: 0.86rem; line-height: 1.8;">
                <a href="#producao-global" style="text-decoration: none; color: #1B4332; font-weight: 600;">1. Produção Global</a><br>
                <a href="#comercio-internacional" style="text-decoration: none; color: #1B4332; font-weight: 600;">2. Comércio & Sankey</a><br>
                <a href="#precos-benchmarks" style="text-decoration: none; color: #1B4332; font-weight: 600;">3. Preços & Índices</a><br>
                <a href="#mercado-brasileiro" style="text-decoration: none; color: #1B4332; font-weight: 600;">4. Mercado Brasileiro</a><br>
                <a href="#ficha-tecnica" style="text-decoration: none; color: #1B4332; font-weight: 600;">5. Ficha Técnica</a>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.divider()


def _render_hero_specs(fert: dict[str, Any]) -> None:
    chem = fert.get("chemical_formula", "N/D")
    cas = fert.get("cas_rn", "N/D")
    codes = fert.get("hs_ncm_codes") or []
    codes_str = " • ".join(codes) if codes else "N/D"
    nutrients = fert.get("typical_nutrients") or {}

    with st.container(border=True):
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.caption("Fórmula Química")
            st.markdown(f"<p style='font-size:1.1rem; font-weight:700; color:#1B4332; margin:0;'>{chem}</p>", unsafe_allow_html=True)
        with c2:
            st.caption("CAS RN")
            st.markdown(f"<p style='font-size:1.1rem; font-weight:700; color:#2D6A4F; margin:0;'>{cas}</p>", unsafe_allow_html=True)
        with c3:
            st.caption("NCM / HS")
            st.markdown(f"<p style='font-size:1.0rem; font-weight:600; color:#374151; margin:0;'>{codes_str}</p>", unsafe_allow_html=True)
        with c4:
            st.caption("Garantia Típica")
            if isinstance(nutrients, dict) and nutrients:
                badges = " ".join([
                    f"<span style='background:#E8F5E9; color:#166534; padding:2px 6px; border-radius:4px; font-weight:700; font-size:0.82rem;'>{k}: {v}%</span>"
                    for k, v in nutrients.items()
                ])
                st.markdown(badges, unsafe_allow_html=True)
            else:
                st.markdown("<span style='color:#9CA3AF;'>N/D</span>", unsafe_allow_html=True)


def _render_ai_product_diagnostic(fert: dict[str, Any]) -> None:
    canonical_name = fert.get("canonical_name", "Fertilizante")
    slug = fert.get("slug", "fert")
    state_key = f"ai_diag_{slug}"
    meta_key = f"ai_diag_meta_{slug}"

    with st.container(border=True):
        st.markdown(
            """
            <div style="display:flex; align-items:center; justify-content:space-between; margin-bottom:0.5rem;">
                <div style="font-size:1rem; font-weight:700; color:#1B4332;">Diagnóstico Estratégico FertiPartner.AI</div>
                <span class="fp-badge fp-badge-emerald" style="font-size:0.72rem;">Inteligência Analítica</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        if not FertiAIService.get_api_key():
            st.info("Configure uma chave de API em FertiPartner.AI para gerar diagnósticos.")
            return

        if state_key in st.session_state:
            st.markdown(st.session_state[state_key])
            if meta_key in st.session_state:
                st.caption(st.session_state[meta_key])
            if st.button("Atualizar Diagnóstico", key=f"btn_refresh_ai_{slug}"):
                with st.spinner(f"Atualizando diagnóstico de {canonical_name}..."):
                    resp = FertiAIService.get_product_diagnostic_use_case().execute(canonical_name, force_refresh=True)
                    if resp.is_success:
                        st.session_state[state_key] = resp.content
                        st.session_state[meta_key] = "Atualizado sob demanda"
                        st.rerun()
                    else:
                        st.error(resp.error_message or "Falha ao atualizar o diagnóstico.")
        else:
            if st.button(f"Gerar Diagnóstico de {canonical_name}", key=f"btn_gen_ai_{slug}", type="primary"):
                with st.spinner(f"Analisando dados reais de {canonical_name}..."):
                    resp = FertiAIService.get_product_diagnostic_use_case().execute(canonical_name)
                    if resp.is_success:
                        st.session_state[state_key] = resp.content
                        st.session_state[meta_key] = "Servido do cache" if resp.cache_hit else "Gerado agora"
                        st.rerun()
                    else:
                        st.error(resp.error_message or "Não foi possível gerar o diagnóstico.")


def _render_section_production(fert: dict[str, Any], slug: str) -> None:
    st.markdown('<div id="producao-global"></div>', unsafe_allow_html=True)
    st.markdown("### 1. Produção Global & Mapa")

    canonical_name = fert.get("canonical_name", "Fertilizante")
    fert_id = fert.get("id")

    with st.container(border=True):
        col_type, col_year = st.columns([7, 5])
        with col_type:
            flow_type = st.segmented_control(
                "Fluxo:",
                ["Produção", "Exportação", "Importação"],
                default="Produção",
                key=f"sec_map_type_{slug}",
            ) or "Produção"

        years = FertiDataService.get_years_for_flow_type(flow_type, fertilizer_name=canonical_name, fertilizer_id=fert_id)
        with col_year:
            map_year = st.selectbox("Ano:", years, index=0, key=f"sec_map_year_{slug}") if years else None

        df_map = (
            FertiDataService.get_global_map_data(
                fertilizer_name=canonical_name,
                year=map_year,
                flow_type=flow_type,
                fertilizer_id=fert_id,
            )
            if map_year is not None
            else pd.DataFrame()
        )

        if not df_map.empty and "country_iso3" in df_map.columns:
            color_scales = {"Produção": "Viridis", "Exportação": "Blues", "Importação": "Teal"}
            total_val = float(df_map["standard_quantity_mt"].sum())
            top_country = df_map.sort_values(by="standard_quantity_mt", ascending=False).iloc[0]

            k1, k2, k3 = st.columns(3)
            with k1:
                render_kpi_card(f"Total ({flow_type})", format_metric_tons(total_val), f"{map_year}", True)
            with k2:
                render_kpi_card(f"Líder ({flow_type})", str(top_country["country_name"]), f"{top_country['global_market_share_pct']:.1f}%", True)
            with k3:
                render_kpi_card("Países", str(df_map["country_name"].nunique()), "Base real", None)

            fig_map = px.choropleth(
                df_map,
                locations="country_iso3",
                color="standard_quantity_mt",
                hover_name="country_name",
                hover_data={"standard_quantity_mt": ":,.0f", "global_market_share_pct": ":.2f", "country_iso3": False},
                labels={"standard_quantity_mt": f"{flow_type} (MT)", "global_market_share_pct": "Share (%)"},
                color_continuous_scale=color_scales.get(flow_type, "Viridis"),
                projection="natural earth",
            )
            fig_map.update_geos(
                showcountries=True, countrycolor="#000000", countrywidth=0.7,
                showcoastlines=True, coastlinecolor="#000000", coastlinewidth=0.7,
                showland=True, landcolor="#F1F5F9", showocean=True, oceancolor="#F8FAFC",
                bgcolor="rgba(0,0,0,0)",
            )
            fig_map.update_layout(margin=dict(l=0, r=0, t=10, b=10), height=440, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
            st.plotly_chart(fig_map, width="stretch", config=get_default_plotly_config())
        else:
            st.info(f"Dados insuficientes de {flow_type.lower()} para {canonical_name}.")

    with st.container(border=True):
        st.markdown("##### Ranking de Produtores")
        df_prod = FertiDataService.get_global_production_rankings()
        df_p_fert = FertiDataService._filter_by_fertilizer(df_prod, fertilizer_name=canonical_name, fertilizer_id=fert_id)
        prod_years = (
            sorted(df_p_fert["production_year"].dropna().unique().astype(int).tolist(), reverse=True)
            if not df_p_fert.empty and "production_year" in df_p_fert.columns
            else []
        )

        if prod_years:
            c_ry, _ = st.columns([4, 8])
            with c_ry:
                rank_year = st.selectbox("Ano:", prod_years, index=0, key=f"sec_rank_year_{slug}")

            filtered_rank = df_p_fert[df_p_fert["production_year"] == rank_year]
            if not filtered_rank.empty:
                col_chart, col_tbl = st.columns(2)
                with col_chart:
                    sorted_prod = filtered_rank.sort_values(by="standard_quantity_mt", ascending=True)
                    fig_bar = px.bar(
                        sorted_prod,
                        x="standard_quantity_mt",
                        y="country_name",
                        orientation="h",
                        labels={"standard_quantity_mt": "Volume (MT)", "country_name": "País"},
                        color="standard_quantity_mt",
                        color_continuous_scale="Viridis",
                    )
                    fig_bar.update_traces(texttemplate="%{x:,.0f} MT", textposition="inside")
                    apply_ferti_theme(fig_bar, height=340, show_legend=False)
                    st.plotly_chart(fig_bar, width="stretch", config=get_default_plotly_config())

                with col_tbl:
                    display_tbl = filtered_rank[["rank_position", "country_name", "standard_quantity_mt", "global_market_share_pct"]].sort_values(by="rank_position")
                    st.dataframe(
                        display_tbl.rename(columns={
                            "rank_position": "#",
                            "country_name": "País",
                            "standard_quantity_mt": "Volume (MT)",
                            "global_market_share_pct": "Share (%)",
                        }),
                        column_config={
                            "Share (%)": st.column_config.ProgressColumn(format="%.2f%%", min_value=0, max_value=100),
                            "Volume (MT)": st.column_config.NumberColumn(format="%d MT"),
                        },
                        width="stretch",
                        hide_index=True,
                    )
        else:
            st.info(f"Dados insuficientes de produção global para {canonical_name}.")

    st.divider()


def _render_section_trade(fert: dict[str, Any], slug: str) -> None:
    st.markdown('<div id="comercio-internacional"></div>', unsafe_allow_html=True)
    st.markdown("### 2. Comércio Internacional & Sankey")

    canonical_name = fert.get("canonical_name", "Fertilizante")
    fert_id = fert.get("id")
    df_trade = FertiDataService.get_bilateral_trade_flows()
    df_t_fert = FertiDataService._filter_by_fertilizer(df_trade, fertilizer_name=canonical_name, fertilizer_id=fert_id).copy()

    trade_years = (
        sorted(df_t_fert["trade_year"].dropna().unique().astype(int).tolist(), reverse=True)
        if not df_t_fert.empty and "trade_year" in df_t_fert.columns
        else []
    )
    if not trade_years:
        st.info(f"Dados insuficientes de comércio internacional para {canonical_name}.")
        st.divider()
        return

    with st.container(border=True):
        c_sy, c_sm = st.columns([5, 7])
        with c_sy:
            sankey_year = st.selectbox("Ano:", trade_years, index=0, key=f"sec_sankey_year_{slug}")
        with c_sm:
            sankey_metric = st.radio("Ponderação:", ["Volume (MT)", "Valor (USD)"], horizontal=True, key=f"sec_sankey_metric_{slug}")

        routes = compute_sankey_routes(df_t_fert, year=sankey_year, metric=sankey_metric, top_n=10)
        agg_col = "total_quantity_mt" if "Volume" in sankey_metric else "total_value_usd"

        if not routes.empty:
            exporters = sorted(routes["exporter_country"].unique().tolist())
            importers = sorted(routes["importer_country"].unique().tolist())
            node_labels = exporters + importers
            node_indices = {name: i for i, name in enumerate(node_labels)}

            fig_sankey = go.Figure(data=[go.Sankey(
                node=dict(
                    pad=18,
                    thickness=20,
                    label=[f"{name} ({'Origem' if i < len(exporters) else 'Destino'})" for i, name in enumerate(node_labels)],
                    color=["#3B82F6" if i < len(exporters) else "#10B981" for i in range(len(node_labels))],
                ),
                link=dict(
                    source=[node_indices[e] for e in routes["exporter_country"]],
                    target=[node_indices[i] for i in routes["importer_country"]],
                    value=routes[agg_col].tolist(),
                    color=["rgba(59, 130, 246, 0.40)"] * len(routes),
                ),
            )])
            apply_ferti_theme(fig_sankey, title=f"Top Rotas — {canonical_name} ({sankey_year})", height=430, show_legend=False)
            st.plotly_chart(fig_sankey, width="stretch", config=get_default_plotly_config())
        else:
            st.info(f"Dados insuficientes de fluxos bilaterais para {sankey_year}.")

    with st.container(border=True):
        c_by, _ = st.columns([4, 8])
        with c_by:
            bar_year = st.selectbox("Ano (Exportadores/Importadores):", trade_years, index=0, key=f"sec_bar_trade_year_{slug}")

        exp_summary, imp_summary, filtered_trade = compute_top_trade_partners(df_t_fert, year=bar_year, top_n=8)
        if not filtered_trade.empty:
            c_exp, c_imp = st.columns(2)
            with c_exp:
                st.markdown("###### Maiores Exportadores")
                fig_exp = px.bar(exp_summary, x="total_quantity_mt", y="exporter_country", orientation="h", labels={"total_quantity_mt": "Volume (MT)", "exporter_country": "Origem"}, color="total_quantity_mt", color_continuous_scale="Blues")
                fig_exp.update_traces(texttemplate="%{x:,.0f} MT", textposition="inside")
                apply_ferti_theme(fig_exp, height=300, show_legend=False)
                st.plotly_chart(fig_exp, width="stretch", config=get_default_plotly_config())
            with c_imp:
                st.markdown("###### Maiores Importadores")
                fig_imp = px.bar(imp_summary, x="total_quantity_mt", y="importer_country", orientation="h", labels={"total_quantity_mt": "Volume (MT)", "importer_country": "Destino"}, color="total_quantity_mt", color_continuous_scale="Teal")
                fig_imp.update_traces(texttemplate="%{x:,.0f} MT", textposition="inside")
                apply_ferti_theme(fig_imp, height=300, show_legend=False)
                st.plotly_chart(fig_imp, width="stretch", config=get_default_plotly_config())

            disp_cols = [c for c in ["exporter_country", "importer_country", "total_quantity_mt", "total_value_usd", "avg_usd_per_mt"] if c in filtered_trade.columns]
            st.dataframe(
                filtered_trade[disp_cols].rename(columns={
                    "exporter_country": "Origem",
                    "importer_country": "Destino",
                    "total_quantity_mt": "Volume (MT)",
                    "total_value_usd": "Valor (USD)",
                    "avg_usd_per_mt": "USD/MT",
                }),
                width="stretch",
                hide_index=True,
            )

    st.divider()


def _render_section_prices(fert: dict[str, Any], slug: str) -> None:
    st.markdown('<div id="precos-benchmarks"></div>', unsafe_allow_html=True)
    st.markdown("### 3. Preços & Índices")

    canonical_name = fert.get("canonical_name", "Fertilizante")
    fert_id = fert.get("id")
    df_prices = FertiDataService.get_price_benchmark_trends()
    df_p_fert = FertiDataService._filter_by_fertilizer(df_prices, fertilizer_name=canonical_name, fertilizer_id=fert_id).copy()

    if not df_p_fert.empty and "metric_value" in df_p_fert.columns:
        df_p_fert = df_p_fert.dropna(subset=["metric_value", "price_date"])

    with st.container(border=True):
        if df_p_fert.empty:
            st.info(f"Dados insuficientes de séries de preços para {canonical_name}.")
        else:
            unit_options = sorted(df_p_fert["unit_label"].dropna().unique().tolist())
            c_unit, c_bench, c_time = st.columns([3, 5, 4])
            with c_unit:
                selected_unit = st.selectbox("Unidade:", unit_options, index=0, key=f"sec_price_unit_{slug}")

            df_p_unit = df_p_fert[df_p_fert["unit_label"] == selected_unit].copy()
            bench_options = ["Todos"] + sorted(df_p_unit["benchmark_name"].dropna().unique().tolist())
            with c_bench:
                selected_bench = st.selectbox("Série:", bench_options, index=0, key=f"sec_price_bench_{slug}")
            with c_time:
                time_window = st.segmented_control("Janela:", ["1A", "3A", "5A", "Tudo"], default="Tudo", key=f"sec_price_time_{slug}") or "Tudo"

            filtered_prices, kpis = compute_price_window_and_kpis(df_p_unit, benchmark=selected_bench, time_window=time_window)
            if not filtered_prices.empty and kpis is not None:
                k1, k2, k3 = st.columns(3)
                with k1:
                    mom = kpis["mom_change"]
                    render_kpi_card("Último Registro", _format_price_by_unit(kpis["latest_val"], selected_unit), f"{mom:+.2f}% MoM" if mom is not None else None, (mom >= 0) if mom is not None else None)
                with k2:
                    ma3 = kpis["moving_avg_3m"]
                    render_kpi_card("Média Móvel (3M)", _format_price_by_unit(ma3, selected_unit) if ma3 is not None else "N/D", None, None)
                with k3:
                    render_kpi_card("Amplitude", _format_price_by_unit(kpis["spread"], selected_unit), f"Mín: {kpis['min_val']:,.2f} | Máx: {kpis['max_val']:,.2f}", None)

                fig_line = go.Figure()
                for idx, (b_name, grp) in enumerate(filtered_prices.groupby("benchmark_name")):
                    color = FERTI_COLORS[idx % len(FERTI_COLORS)]
                    fig_line.add_trace(go.Scatter(x=grp["price_date"], y=grp["metric_value"], name=str(b_name), mode="lines+markers", line=dict(color=color, width=2.5)))
                    if "moving_avg_3m_usd" in grp.columns and grp["moving_avg_3m_usd"].notnull().any():
                        fig_line.add_trace(go.Scatter(x=grp["price_date"], y=grp["moving_avg_3m_usd"], name=f"{b_name} (3M)", mode="lines", line=dict(color=color, width=1.5, dash="dot"), opacity=0.6))
                apply_ferti_theme(fig_line, height=380, x_title="Data", y_title=selected_unit)
                st.plotly_chart(fig_line, width="stretch", config=get_default_plotly_config())
            else:
                st.info("Dados insuficientes para os filtros selecionados.")

    st.divider()


def _render_section_brazil(fert: dict[str, Any], slug: str) -> None:
    st.markdown('<div id="mercado-brasileiro"></div>', unsafe_allow_html=True)
    st.markdown("### 4. Mercado Brasileiro")

    canonical_name = fert.get("canonical_name", "Fertilizante")
    fert_id = fert.get("id")
    df_dep = FertiDataService.get_brazil_external_dependency()
    df_d_fert = FertiDataService._filter_by_fertilizer(df_dep, fertilizer_name=canonical_name, fertilizer_id=fert_id).copy()
    dep_years = (
        sorted(df_d_fert["ref_year"].dropna().unique().astype(int).tolist(), reverse=True)
        if not df_d_fert.empty and "ref_year" in df_d_fert.columns
        else []
    )

    with st.container(border=True):
        if not dep_years:
            st.info(f"Dados insuficientes de mercado brasileiro para {canonical_name}.")
        else:
            c_by, c_bm = st.columns(2)
            with c_by:
                br_year = st.selectbox("Ano:", dep_years, index=0, key=f"sec_br_year_{slug}")
            with c_bm:
                br_mode = st.radio("Exibição:", ["Empilhado", "Lado a Lado"], horizontal=True, key=f"sec_br_mode_{slug}")

            filtered_dep = df_d_fert[df_d_fert["ref_year"] == br_year]
            kpis = compute_brazil_supply_kpis(filtered_dep)
            if not filtered_dep.empty:
                k1, k2, k3, k4 = st.columns(4)
                with k1:
                    app_c = kpis["apparent_consumption_mt"]
                    render_kpi_card("Consumo Aparente", format_metric_tons(app_c) if app_c is not None else "Dados insuficientes", str(br_year), True if app_c is not None else None)
                with k2:
                    imp_v = kpis["total_imports_mt"]
                    imp_s = kpis["import_share_pct"]
                    render_kpi_card("Importações", format_metric_tons(imp_v) if imp_v is not None else "N/D", f"{imp_s:.1f}% da oferta" if imp_s is not None else str(br_year), False if imp_s is not None else None)
                with k3:
                    prod_v = kpis["national_production_mt"]
                    prod_s = kpis["production_share_pct"]
                    render_kpi_card("Produção Nacional", format_metric_tons(prod_v) if prod_v is not None else "Dados insuficientes", f"{prod_s:.1f}% da oferta" if prod_s is not None else "Produção pendente", True if prod_v is not None else None)
                with k4:
                    dep_r = kpis["external_dependency_pct"]
                    high_alert = kpis["is_high_dependency_alert"]
                    render_kpi_card("Dependência Externa", f"{dep_r:.1f}%" if dep_r is not None else "Dados insuficientes", ("Alerta >70%" if high_alert else "Equilibrado") if dep_r is not None else "Produção pendente", (not high_alert) if high_alert is not None else None)

                fig_bal = px.bar(
                    filtered_dep,
                    x="fertilizer_name",
                    y=["national_production_mt", "total_imports_mt"],
                    barmode="stack" if br_mode == "Empilhado" else "group",
                    labels={"value": "Volume (MT)", "fertilizer_name": "Produto", "variable": "Oferta"},
                    color_discrete_map={"national_production_mt": "#10B981", "total_imports_mt": "#3B82F6"},
                )
                fig_bal.for_each_trace(lambda t: t.update(name="Produção Nacional" if "national_production" in t.name else "Importações"))
                apply_ferti_theme(fig_bal, height=340)
                st.plotly_chart(fig_bal, width="stretch", config=get_default_plotly_config())

    st.divider()


def _render_section_technical_sheet(fert: dict[str, Any]) -> None:
    st.markdown('<div id="ficha-tecnica"></div>', unsafe_allow_html=True)
    st.markdown("### 5. Ficha Técnica Agronômica")

    with st.container(border=True):
        col_agron, col_phys = st.columns(2)
        with col_agron:
            st.markdown("##### Aplicação Agronômica & Solo")
            st.write(fert.get("agronomic_usage", "Não cadastrada."))
        with col_phys:
            st.markdown("##### Propriedades Físico-Químicas")
            st.write(fert.get("physical_properties", "Não cadastradas."))

        col_store, col_tax = st.columns(2)
        with col_store:
            st.markdown("##### Armazenagem & PCUR")
            st.write(fert.get("handling_storage", "Não cadastradas."))
        with col_tax:
            st.markdown("##### Sinônimos")
            synonyms = fert.get("synonyms") or []
            st.markdown(" • ".join([f"**{s}**" for s in synonyms]) if synonyms else "Sem sinônimos cadastrados.")


def render_fertilizer_page(slug_or_id: str | int) -> None:
    fert = FertiDataService.get_fertilizer_by_slug_or_id(slug_or_id)
    if not fert:
        st.error(f"Fertilizante '{slug_or_id}' não encontrado no catálogo.")
        return

    canonical_name = fert.get("canonical_name", "Fertilizante")
    slug = fert.get("slug", str(slug_or_id))

    render_header(
        title=canonical_name,
        subtitle=fert.get("description", ""),
        badge_text=fert.get("category_name", "Fertilizante"),
        badge_type="emerald",
    )

    _render_sidebar_quick_jump(canonical_name)
    _render_hero_specs(fert)
    _render_ai_product_diagnostic(fert)
    _render_section_production(fert, slug)
    _render_section_trade(fert, slug)
    _render_section_prices(fert, slug)
    _render_section_brazil(fert, slug)
    _render_section_technical_sheet(fert)
