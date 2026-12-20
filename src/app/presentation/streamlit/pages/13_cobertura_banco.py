"""Página de Cobertura & Qualidade do Banco de Dados."""

from app.presentation.streamlit.views.v13_data_coverage import render_view


def render_page() -> None:
    render_view()


if __name__ == "__main__":
    render_page()
