"""Radar de Notícias NPK: apresentação limpa com briefing semanal estruturado e barômetros."""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from app.domain.news.sentiment import SENTIMENT_NEGATIVE_THRESHOLD, SENTIMENT_POSITIVE_THRESHOLD
from app.presentation.streamlit.components.ui import render_header
from app.presentation.streamlit.services.ai_service import FertiAIService
from app.presentation.streamlit.services.news_service import GoogleNewsService


def _create_gauge_indicator(score_val: float) -> go.Figure:
    if score_val >= SENTIMENT_POSITIVE_THRESHOLD:
        bar_color = "#10B981"
    elif score_val <= SENTIMENT_NEGATIVE_THRESHOLD:
        bar_color = "#EF4444"
    else:
        bar_color = "#3B82F6"

    fig = go.Figure(
        go.Indicator(
            mode="gauge+number",
            value=score_val,
            number={
                "valueformat": "+.1f" if score_val > 0 else ".1f",
                "font": {"size": 17, "color": "#1B4332", "family": "Inter, sans-serif"},
                "suffix": " pts",
            },
            gauge={
                "axis": {
                    "range": [-10, 10],
                    "tickmode": "array",
                    "tickvals": [-10, -5, 0, 5, 10],
                    "ticktext": ["-10", "-5", "0", "+5", "+10"],
                    "tickfont": {"size": 7.5, "color": "#6B7280"},
                    "tickcolor": "#9CA3AF",
                },
                "bar": {"color": bar_color, "thickness": 0.24},
                "bgcolor": "#FFFFFF",
                "borderwidth": 1,
                "bordercolor": "#E5E7EB",
                "steps": [
                    {"range": [-10, SENTIMENT_NEGATIVE_THRESHOLD], "color": "rgba(239, 68, 68, 0.15)"},
                    {"range": [SENTIMENT_NEGATIVE_THRESHOLD, SENTIMENT_POSITIVE_THRESHOLD], "color": "rgba(59, 130, 246, 0.12)"},
                    {"range": [SENTIMENT_POSITIVE_THRESHOLD, 10], "color": "rgba(16, 185, 129, 0.18)"},
                ],
                "threshold": {"line": {"color": "#111827", "width": 2.5}, "thickness": 0.8, "value": score_val},
            },
        )
    )
    fig.update_layout(height=125, margin=dict(l=8, r=8, t=8, b=4), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
    return fig


def render_view() -> None:
    render_header(
        title="Radar de Notícias NPK",
        subtitle="Feed setorial real dos últimos 180 dias, barômetros de sentimento e briefing semanal.",
        badge_text="Feed em Tempo Real",
        badge_type="emerald",
    )

    _, c_btn = st.columns([9, 3])
    with c_btn:
        if st.button("Recarregar Feed", icon=":material/refresh:", width="stretch"):
            GoogleNewsService.fetch_fertilizer_news.clear()
            st.rerun()

    df_news = GoogleNewsService.fetch_fertilizer_news()
    if df_news.empty:
        st.info("Dados insuficientes: não foi possível obter notícias reais via Google News RSS no momento.")
        return

    # Briefing Semanal FertiPartner.AI (estruturado e cacheado)
    with st.container(border=True):
        st.markdown(
            """
            <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 0.5rem;">
                <div style="font-size: 1rem; font-weight: 700; color: #1B4332;">Briefing Semanal FertiPartner.AI</div>
                <span class="fp-badge fp-badge-emerald" style="font-size: 0.72rem;">Inteligência Analítica</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        if not FertiAIService.get_api_key():
            st.info("Configure uma chave de API em FertiPartner.AI para gerar o Briefing Semanal.")
        else:
            if "ai_weekly_briefing" in st.session_state:
                st.markdown(st.session_state["ai_weekly_briefing"])
                meta_txt = st.session_state.get("ai_weekly_briefing_meta")
                if meta_txt:
                    st.caption(meta_txt)
                if st.button("Atualizar Briefing", key="btn_refresh_weekly_ai"):
                    with st.spinner("Atualizando briefing com notícias dos últimos 7 dias..."):
                        resp = FertiAIService.get_executive_briefing_use_case().execute(force_refresh=True)
                        if resp.is_success:
                            st.session_state["ai_weekly_briefing"] = resp.content
                            st.session_state["ai_weekly_briefing_meta"] = "Atualizado sob demanda"
                            st.rerun()
                        else:
                            st.error(resp.error_message or "Falha ao atualizar o briefing.")
            else:
                if st.button("Gerar Briefing Semanal", key="btn_gen_weekly_ai", type="primary"):
                    with st.spinner("Sintetizando notícias dos últimos 7 dias e barômetros..."):
                        resp = FertiAIService.get_executive_briefing_use_case().execute()
                        if resp.is_success:
                            st.session_state["ai_weekly_briefing"] = resp.content
                            st.session_state["ai_weekly_briefing_meta"] = "Servido do cache" if resp.cache_hit else "Gerado agora"
                            st.rerun()
                        else:
                            st.error(resp.error_message or "Falha ao gerar o briefing.")

    st.write("")

    # Barômetros de Sentimento
    st.markdown("#### Barômetros de Sentimento (180 dias)")
    sentiments = GoogleNewsService.analyze_sentiment_by_topic(df_news)

    cols = st.columns(len(sentiments))
    for idx, sent in enumerate(sentiments):
        with cols[idx]:
            with st.container(border=True):
                st.markdown(
                    f"""
                    <div style="font-size:0.80rem; font-weight:700; color:#1B4332; text-align:center; text-transform:uppercase; min-height:2.2rem; display:flex; align-items:center; justify-content:center;">
                        {sent['short_name']}
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                st.plotly_chart(_create_gauge_indicator(sent["score_val"]), width="stretch", config={"displayModeBar": False}, key=f"gauge_sentiment_chart_{idx}")
                st.markdown(
                    f"""
                    <div style="text-align:center; margin-top:-0.3rem; margin-bottom:0.4rem;">
                        <span class="fp-badge fp-badge-{sent['badge_color']}" style="font-size:0.70rem;">{sent['classification']}</span>
                    </div>
                    <div style="font-size:0.70rem; color:#6B7280; border-top:1px dashed #E2E8F0; padding-top:0.35rem; text-align:center;">
                        <b>{sent['news_count']}</b> matérias
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

    st.write("")
    st.divider()

    # Filtros e Feed
    c_topic, c_nut, c_search = st.columns([1.5, 1.2, 1.8])
    with c_topic:
        sel_topic = st.selectbox(
            "Tópico:",
            ["Todas as Notícias", "FRETE / LOGÍSTICA", "PRODUÇÃO", "CONSUMO / DEMANDA", "PREÇOS / MERCADO", "GEOPOLÍTICA / COMÉRCIO"],
            index=0,
            key="news_topic_sel",
        )
    with c_nut:
        sel_nut = st.selectbox(
            "Nutriente:",
            ["Todos os Nutrientes", "Nitrogenados (N)", "Fosfatados (P)", "Potássicos (K)", "Complexos NPK", "Geral"],
            index=0,
            key="news_nut_sel",
        )
    with c_search:
        search_kw = st.text_input("Buscar:", placeholder="Paranaguá, Petrobras, China...", key="news_kw_search")

    df_filtered = GoogleNewsService.filter_news(df_news, topic=sel_topic, nutrient=sel_nut, keyword=search_kw)
    st.caption(f"{len(df_filtered)} matérias encontradas")

    if df_filtered.empty:
        st.info("Nenhuma matéria encontrada para os filtros aplicados.")
        return

    col_left, col_right = st.columns(2)
    for idx, (_, row) in enumerate(df_filtered.iterrows()):
        target_col = col_left if idx % 2 == 0 else col_right
        with target_col:
            st.markdown(
                f"""
                <div style="background:#FFFFFF; border:1px solid #E2E8F0; border-radius:12px; padding:1.15rem 1.25rem; margin-bottom:1rem; min-height:210px; display:flex; flex-direction:column; justify-content:space-between;">
                    <div>
                        <div style="display:flex; gap:0.4rem; align-items:center; margin-bottom:0.55rem; flex-wrap:wrap;">
                            <span class="fp-badge fp-badge-{row.get('topic_color', 'emerald')}" style="font-size:0.70rem;">{row.get('topic', 'MERCADO GERAL')}</span>
                            <span class="fp-badge fp-badge-blue" style="font-size:0.70rem;">{row.get('nutrient', 'Geral')}</span>
                            <span style="font-size:0.73rem; color:#6B7280; margin-left:auto;">{row.get('source', '')} • {row.get('pub_date_relative', '')}</span>
                        </div>
                        <div style="font-size:1.0rem; font-weight:700; color:#1B4332; line-height:1.4; margin-bottom:0.4rem;">
                            <a href="{row.get('link', '#')}" target="_blank" style="color:#1B4332; text-decoration:none;">{row.get('title', 'Sem título')}</a>
                        </div>
                        <div style="font-size:0.84rem; color:#4B5563; line-height:1.5;">{row.get('snippet', '')}</div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )


if __name__ == "__main__":
    render_view()
