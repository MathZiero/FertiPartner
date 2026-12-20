"""Delegação para a documentação oficial (README.md), fonte única de especificações técnicas."""

from app.presentation.streamlit.views.v02_documentacao_readme import render_view as render_readme_view


def render_view() -> None:
    """Renderiza o README oficial para evitar duplicação de documentação técnica no front-end."""
    render_readme_view()


if __name__ == "__main__":
    render_view()
