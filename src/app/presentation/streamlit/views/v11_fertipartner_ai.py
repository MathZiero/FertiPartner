"""View principal do FertiPartner.AI: chat analítico limpo, BYOK seguro e transparência de fontes."""

from __future__ import annotations

import streamlit as st

from app.application.use_cases.ai.copilot_orchestrator import TOOL_HUMAN_LABELS
from app.domain.ai.entities import ChatRole
from app.presentation.streamlit.components.ui import render_header
from app.presentation.streamlit.services.ai_service import FertiAIService

SUGGESTED_PROMPTS: list[tuple[str, str]] = [
    ("Dependência externa da Ureia", "Qual a dependência externa e o balanço recente da Ureia no Brasil?"),
    ("Produção global e HHI do KCl", "Quais os maiores produtores globais de Cloreto de Potássio (KCl) e qual o índice HHI?"),
    ("Cobertura atual do banco", "Qual a cobertura atual de dados e última coleta registrada no FertiPartner?"),
    ("Notícias recentes de logística", "Quais os principais fatos recentes sobre frete e logística portuária de fertilizantes?"),
]


def _format_tools_caption(tools_used: list[str], model_used: str | None = None) -> str:
    parts: list[str] = []
    if tools_used:
        labels = [
            TOOL_HUMAN_LABELS.get(t, t.replace("get_", "").replace("_", " ").title()).replace("Consultando ", "").replace("Verificando ", "").capitalize()
            for t in tools_used
        ]
        parts.append(f"Fontes consultadas: {', '.join(labels)}")
    if model_used:
        parts.append(f"Modelo: {model_used}")
    return " • ".join(parts)


def _render_settings_bar() -> None:
    """Barra superior minimalista: status seguro sem vazamento de chave + popover discreto de BYOK/modelo."""
    is_user_key = FertiAIService.is_using_user_key()
    status_label = FertiAIService.get_key_status_label()
    badge_color = "blue" if is_user_key else "emerald"

    c_status, c_clear, c_cfg = st.columns([6.5, 1.8, 2.2])
    with c_status:
        st.markdown(
            f"<div style='padding-top: 0.45rem;'>"
            f"<span class='fp-badge fp-badge-{badge_color}' style='font-size: 0.76rem;'>{status_label}</span>"
            f"</div>",
            unsafe_allow_html=True,
        )

    with c_clear:
        if st.button("Limpar Chat", width="stretch"):
            st.session_state.ai_chat_history = []
            st.rerun()

    with c_cfg:
        with st.popover("Configurações", width="stretch"):
            available_models = FertiAIService.get_available_models()
            curr_model = FertiAIService.get_selected_model()
            if curr_model not in available_models:
                curr_model = available_models[0]
                FertiAIService.set_selected_model(curr_model)

            sel_model = st.selectbox(
                "Modelo preferencial",
                available_models,
                index=available_models.index(curr_model),
                key="sb_select_gemini_model",
            )
            if sel_model != curr_model:
                FertiAIService.set_selected_model(sel_model)
                st.rerun()

            st.divider()
            st.markdown("**Chave pessoal de API (opcional)**")
            st.caption("Armazenada apenas na memória desta sessão e enviada via cabeçalho seguro.")

            custom_key_in = st.text_input(
                "Chave pessoal",
                type="password",
                placeholder="Cole sua chave de API",
                key="input_user_custom_key",
                label_visibility="collapsed",
            )
            c_apply, c_remove = st.columns(2)
            with c_apply:
                if st.button("Aplicar", width="stretch", type="primary"):
                    ok, err = FertiAIService.set_user_key(custom_key_in)
                    if ok:
                        st.success("Chave pessoal ativada.")
                        st.rerun()
                    else:
                        st.error(err or "Chave inválida.")
            with c_remove:
                if st.button("Remover", width="stretch", disabled=not is_user_key):
                    FertiAIService.clear_user_key()
                    st.rerun()


def _process_prompt(prompt_text: str) -> None:
    """Executa uma consulta do usuário com rate limit seguro e feedback progressivo."""
    allowed, rate_msg = FertiAIService.check_rate_limit()
    if not allowed:
        st.warning(rate_msg or "Limite temporário de consultas atingido.")
        return

    with st.chat_message("user"):
        st.markdown(prompt_text)

    orchestrator = FertiAIService.get_orchestrator()

    with st.chat_message("assistant"):
        with st.status("Consultando dados reais...", expanded=False) as status_box:
            def _on_status(step_label: str) -> None:
                status_box.update(label=step_label)
                status_box.write(step_label)

            response, updated_history = orchestrator.ask(
                history=st.session_state.ai_chat_history,
                user_prompt=prompt_text,
                status_callback=_on_status,
            )
            status_box.update(
                label="Consulta concluída" if response.is_success else "Falha na consulta",
                state="complete" if response.is_success else "error",
            )

        if response.is_success:
            st.markdown(response.content)
            caption = _format_tools_caption(response.tools_used, response.model_used)
            if caption:
                st.caption(caption)
            st.session_state.ai_chat_history = updated_history
        else:
            st.error(response.error_message or "Não foi possível processar sua consulta.")


def render_view() -> None:
    """Renderiza a interface de chat analítico do FertiPartner.AI."""
    render_header(
        title="FertiPartner.AI",
        subtitle="Consultas em linguagem natural fundamentadas nos dados reais do banco e notícias do setor.",
        badge_text="Assistente Analítico",
        badge_type="emerald",
    )

    if not FertiAIService.get_api_key():
        FertiAIService.render_api_key_setup_card()
        return

    if "ai_chat_history" not in st.session_state:
        st.session_state.ai_chat_history = []

    _render_settings_bar()
    st.write("")

    queued_prompt: str | None = None

    if not st.session_state.ai_chat_history:
        st.markdown("##### Sugestões para começar")
        cols = st.columns(2, gap="small")
        for idx, (label, full_prompt) in enumerate(SUGGESTED_PROMPTS):
            with cols[idx % 2]:
                if st.button(label, key=f"ai_prompt_chip_{idx}", width="stretch"):
                    queued_prompt = full_prompt
        st.write("")
    else:
        for msg in st.session_state.ai_chat_history:
            if msg.role == ChatRole.USER:
                with st.chat_message("user"):
                    st.markdown(msg.content)
            elif msg.role == ChatRole.MODEL and msg.content:
                with st.chat_message("assistant"):
                    st.markdown(msg.content)
                    caption = _format_tools_caption(msg.tools_used, msg.model_used)
                    if caption:
                        st.caption(caption)

    user_input = st.chat_input("Pergunte sobre preços, rotas comerciais, produção global, balanço nacional ou notícias...")
    active_prompt = queued_prompt or user_input
    if active_prompt:
        _process_prompt(active_prompt)
        if queued_prompt:
            st.rerun()


if __name__ == "__main__":
    render_view()
