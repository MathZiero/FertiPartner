"""Página de Observabilidade de IA."""

from app.presentation.streamlit.views.v14_ai_observability import render_view


def render_page() -> None:
    render_view()


if __name__ == "__main__":
    render_page()
