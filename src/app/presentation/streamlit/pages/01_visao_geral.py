"""Página de entrada de compatibilidade delegando para Início (README)."""

from app.presentation.streamlit.views.v02_documentacao_readme import render_view


def render_page() -> None:
    """Renderiza a página Início (README) delegando para v02_documentacao_readme."""
    render_view()


if __name__ == "__main__":
    render_page()
