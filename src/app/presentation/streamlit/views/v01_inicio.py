"""Página Inicial limpa: painel rápido de status real e acesso direto aos módulos."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app.presentation.streamlit.components.ui import render_header, render_kpi_card
from app.presentation.streamlit.services.data_service import FertiDataService
from domain.fertilizers import FERTILIZERS_CATALOG


def _format_last_run(raw_ts: str | None) -> str:
    if not raw_ts:
        return "Sem registro"
    try:
        return pd.to_datetime(raw_ts).strftime("%d/%m/%Y %H:%M")
    except Exception:
        return str(raw_ts)


def render_view() -> None:
    """Renderiza a página inicial enxuta com indicadores reais e atalhos de navegação."""
    render_header(
        title="FertiPartner",
        subtitle="Inteligência de mercado, comércio exterior e análise de fertilizantes com dados reais.",
        badge_text="Visão Executiva",
        badge_type="emerald",
    )

    coverage = FertiDataService.get_database_coverage_summary()
    is_connected = bool(coverage.get("connected"))
    tables = coverage.get("tables") or []
    total_fact_rows = sum(
        int(t.get("rows") or 0)
        for t in tables
        if t.get("table") in ("trade_records", "production_records", "price_records", "brazil_trade_details")
    )

    st.write("")
    c1, c2, c3, c4 = st.columns(4, gap="medium")
    with c1:
        render_kpi_card(
            title="Base de Dados",
            value="Online" if is_connected else "Indisponível",
            delta="Supabase PostgreSQL",
            delta_positive=is_connected,
        )
    with c2:
        render_kpi_card(
            title="Catálogo Monitorado",
            value=f"{len(FERTILIZERS_CATALOG)} Produtos",
            delta="NPK, Enxofre e Micronutrientes",
            delta_positive=True,
        )
    with c3:
        render_kpi_card(
            title="Registros Analíticos",
            value=f"{total_fact_rows:,}" if total_fact_rows > 0 else "Dados insuficientes",
            delta="Comércio, Produção e Preços",
            delta_positive=total_fact_rows > 0,
        )
    with c4:
        render_kpi_card(
            title="Última Coleta",
            value=_format_last_run(coverage.get("last_run_at")),
            delta="Pipeline automatizado",
            delta_positive=coverage.get("last_run_at") is not None,
        )

    st.write("")
    st.divider()
    st.write("")

    st.markdown("### Acesso Rápido")
    st.write("")

    r1c1, r1c2 = st.columns(2, gap="medium")
    with r1c1:
        with st.container(border=True):
            st.markdown("#### Catálogo de Fertilizantes")
            st.caption("Painéis dedicados por produto com mapas, fluxos bilaterais, preços, balanço brasileiro e ficha agronômica.")
            st.markdown("Use o menu lateral **Catálogo de Fertilizantes** para abrir o produto desejado.")
    with r1c2:
        with st.container(border=True):
            st.markdown("#### Análises & Comparações")
            st.caption("Comparador de séries, paridades históricas, concentração HHI, distribuição UF e correlação.")
            st.markdown("Disponível em **Inteligência > Análises & Comparações**.")

    st.write("")
    r2c1, r2c2 = st.columns(2, gap="medium")
    with r2c1:
        with st.container(border=True):
            st.markdown("#### Radar de Notícias & FertiPartner.AI")
            st.caption("Notícias setoriais com sentimento, briefing semanal e assistente analítico conectado aos dados reais.")
            st.markdown("Disponível em **Inteligência** na barra lateral.")
    with r2c2:
        with st.container(border=True):
            st.markdown("#### Documentação & Infraestrutura")
            st.caption("Arquitetura, metodologia, glossário de unidades e monitoramento dos pipelines e cobertura do banco.")
            st.markdown("Consulte **Documentação (README)** e **Infraestrutura** na barra lateral.")


def render_page() -> None:
    render_view()


if __name__ == "__main__":
    render_page()
