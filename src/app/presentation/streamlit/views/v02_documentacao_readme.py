"""Página inicial da plataforma: renderiza o README.md oficial da codebase."""

from pathlib import Path
import streamlit as st

from app.presentation.streamlit.components.ui import render_header

ROOT_DIR = Path(__file__).resolve().parents[5]
README_PATH = ROOT_DIR / "README.md"


def render_view() -> None:
    """Renderiza o arquivo README.md diretamente como página inicial no Streamlit."""
    render_header(
        title="Início (README)",
        subtitle="Visão de produto, capacidades da plataforma e documentação técnica do FertiPartner.",
        badge_text="Início",
        badge_type="emerald",
    )

    if not README_PATH.exists():
        st.error(f"Arquivo README.md não localizado no caminho: {README_PATH}")
        return

    readme_content = README_PATH.read_text(encoding="utf-8")

    c_dl, _ = st.columns([3, 9])
    with c_dl:
        st.download_button(
            label="Baixar README.md",
            data=readme_content,
            file_name="README.md",
            mime="text/markdown",
            icon=":material/download:",
            width="stretch",
        )

    st.write("")

    with st.container(border=True):
        st.markdown(readme_content, unsafe_allow_html=True)


if __name__ == "__main__":
    render_view()
