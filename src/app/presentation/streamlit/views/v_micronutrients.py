"""Visão Técnica Agronômica de Micronutrientes (apenas apresentação; especificações em domain/)."""

import streamlit as st

from app.presentation.streamlit.components.ui import render_header
from domain.fertilizers import MICRONUTRIENTS_TECHNICAL_SPECS


def render_micronutrients_page() -> None:
    """Renderiza a página limpa de Micronutrientes com aviso de dados insuficientes e ficha agronômica."""
    render_header(
        title="Micronutrientes na Agricultura",
        subtitle="Ficha agronômica de Zinco, Boro, Cobre, Manganês, Molibdênio e Cobalto.",
        badge_text="Micronutrientes",
        badge_type="purple",
    )

    st.markdown("### 1. Indicadores de Mercado")
    st.info(
        "Dados insuficientes: ainda não há coleta automatizada de produção, comércio ou cotações "
        "para micronutrientes no banco de dados."
    )

    st.divider()

    st.markdown("### 2. Ficha Técnica Agronômica")
    for item in MICRONUTRIENTS_TECHNICAL_SPECS:
        with st.expander(f"{item['element']}", expanded=False, icon=":material/biotech:"):
            st.markdown(f"**Função Fisiológica:** {item['role']}")
            st.markdown(f"**Dinâmica no Solo:** {item['deficiency_cerrado']}")
            st.markdown(f"**Fontes Químicas:** {item['sources']}")


def render_page() -> None:
    render_micronutrients_page()


if __name__ == "__main__":
    render_page()
