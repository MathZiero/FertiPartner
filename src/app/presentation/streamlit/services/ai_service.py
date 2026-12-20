"""Adaptador fino de apresentação para FertiPartner.AI com BYOK seguro, reuso de recursos e telemetria."""

from __future__ import annotations

import uuid
from typing import Any
import httpx
import streamlit as st

from app.application.use_cases.ai.copilot_orchestrator import FertiPartnerAIOrchestrator
from app.application.use_cases.ai.executive_briefing_use_case import ExecutiveBriefingUseCase
from app.application.use_cases.ai.product_diagnostic_use_case import ProductDiagnosticUseCase
from app.application.use_cases.ai.rate_limiter import SessionRateLimiter
from app.application.use_cases.ai.tool_registry import ToolRegistry
from app.domain.ai.credentials import mask_secret, validate_api_key_format
from app.infrastructure.ai.gemini_client import GeminiClient, ModelCircuitBreaker
from app.infrastructure.ai.supabase_ai_store import SupabaseAIStore
from app.presentation.streamlit.secrets_bridge import sync_streamlit_secrets_to_env


@st.cache_resource
def _get_shared_http_client() -> httpx.Client:
    return httpx.Client(timeout=httpx.Timeout(90.0, connect=20.0, read=90.0, write=30.0))


@st.cache_resource
def _get_shared_circuit_breaker() -> ModelCircuitBreaker:
    return ModelCircuitBreaker(cooldown_seconds=120.0)


@st.cache_resource
def _get_shared_ai_store() -> SupabaseAIStore:
    return SupabaseAIStore()


@st.cache_resource
def _get_shared_rate_limiter() -> SessionRateLimiter:
    return SessionRateLimiter(max_requests=25, window_seconds=300)


class FertiAIService:
    """Gerencia sessão, BYOK seguro e composição dos casos de uso de IA no Streamlit."""

    AVAILABLE_MODELS = list(GeminiClient.DEFAULT_FALLBACK_MODELS)

    @classmethod
    def get_session_id(cls) -> str:
        """Retorna identificador anônimo efêmero da sessão atual para rate limiting."""
        try:
            if "_ai_session_id" not in st.session_state:
                st.session_state["_ai_session_id"] = uuid.uuid4().hex
            return str(st.session_state["_ai_session_id"])
        except Exception:
            return "default"

    @classmethod
    def get_system_default_key(cls) -> str:
        """Obtém a chave padrão do sistema (st.secrets em produção ou .env/SO local)."""
        sync_streamlit_secrets_to_env()
        try:
            for alias in ("GEMINI_API", "GEMINI_API_KEY", "GOOGLE_API_KEY", "GEMINI_KEY"):
                if alias in st.secrets:
                    val = str(st.secrets[alias]).strip().strip("\"'")
                    if val and len(val) > 10:
                        return val
        except Exception:
            pass
        return GeminiClient._resolve_env_key()

    @classmethod
    def get_user_key(cls) -> str:
        """Obtém a chave pessoal mantida apenas em memória de sessão."""
        try:
            return (
                st.session_state.get("user_gemini_api_key", "").strip()
                or st.session_state.get("gemini_api_key", "").strip()
            )
        except Exception:
            return ""

    @classmethod
    def is_using_user_key(cls) -> bool:
        """Indica se a sessão está utilizando chave pessoal (BYOK)."""
        user_key = cls.get_user_key()
        return bool(user_key and len(user_key) > 10)

    @classmethod
    def has_default_key(cls) -> bool:
        """Indica se há chave de infraestrutura configurada."""
        return bool(cls.get_system_default_key())

    @classmethod
    def get_api_key(cls) -> str:
        """Resolve precedência segura: Chave pessoal da sessão > Chave de infraestrutura."""
        user_key = cls.get_user_key()
        if user_key and len(user_key) > 10:
            return user_key
        return cls.get_system_default_key()

    @classmethod
    def set_user_key(cls, api_key: str) -> tuple[bool, str | None]:
        """Valida e armazena a chave pessoal apenas na memória da sessão."""
        clean = (api_key or "").strip().strip("\"'")
        is_valid, err = validate_api_key_format(clean)
        if not is_valid:
            return False, err
        try:
            st.session_state["user_gemini_api_key"] = clean
            st.session_state["gemini_api_key"] = clean
        except Exception:
            pass
        return True, None

    @classmethod
    def clear_user_key(cls) -> None:
        """Apaga imediatamente a chave pessoal da memória da sessão."""
        try:
            st.session_state.pop("user_gemini_api_key", None)
            st.session_state.pop("gemini_api_key", None)
        except Exception:
            pass

    set_api_key = set_user_key
    clear_api_key = clear_user_key

    @classmethod
    def get_masked_active_key(cls) -> str:
        """Uso restrito a diagnósticos internos — nunca exibir chave do servidor na UI pública."""
        return mask_secret(cls.get_api_key())

    @classmethod
    def get_key_status_label(cls) -> str:
        """Retorna status seguro sem expor nenhum fragmento da chave do servidor."""
        if cls.is_using_user_key():
            return "Chave pessoal ativa (sessão)"
        if cls.has_default_key():
            return "Serviço ativo"
        return "Chave necessária"

    @classmethod
    def check_rate_limit(cls) -> tuple[bool, str | None]:
        """Aplica limite de taxa apenas na chave compartilhada do sistema (BYOK é isento)."""
        return _get_shared_rate_limiter().check_and_record(
            session_id=cls.get_session_id(),
            is_byok=cls.is_using_user_key(),
        )

    @classmethod
    def get_selected_model(cls) -> str:
        try:
            return st.session_state.get("gemini_model", GeminiClient.DEFAULT_MODEL)
        except Exception:
            return GeminiClient.DEFAULT_MODEL

    @classmethod
    def set_selected_model(cls, model_name: str) -> None:
        try:
            st.session_state["gemini_model"] = model_name
        except Exception:
            pass

    @classmethod
    def get_available_models(cls) -> list[str]:
        return list(cls.AVAILABLE_MODELS)

    @classmethod
    def get_client(cls) -> GeminiClient:
        return GeminiClient(
            api_key=cls.get_api_key(),
            model_name=cls.get_selected_model(),
            fallback_models=cls.AVAILABLE_MODELS,
            circuit_breaker=_get_shared_circuit_breaker(),
            http_client=_get_shared_http_client(),
        )

    @classmethod
    def get_orchestrator(cls) -> FertiPartnerAIOrchestrator:
        return FertiPartnerAIOrchestrator(
            llm_gateway=cls.get_client(),
            tool_registry=ToolRegistry(),
            telemetry_port=_get_shared_ai_store(),
        )

    @classmethod
    def get_product_diagnostic_use_case(cls) -> ProductDiagnosticUseCase:
        return ProductDiagnosticUseCase(
            llm_gateway=cls.get_client(),
            tool_registry=ToolRegistry(),
            cache_port=_get_shared_ai_store(),
            telemetry_port=_get_shared_ai_store(),
        )

    @classmethod
    def get_executive_briefing_use_case(cls) -> ExecutiveBriefingUseCase:
        return ExecutiveBriefingUseCase(
            llm_gateway=cls.get_client(),
            tool_registry=ToolRegistry(),
            cache_port=_get_shared_ai_store(),
            telemetry_port=_get_shared_ai_store(),
        )

    @classmethod
    def get_telemetry_summary(cls) -> dict[str, Any]:
        return _get_shared_ai_store().get_summary()

    @classmethod
    def get_recent_telemetry_events(cls, limit: int = 100) -> list[dict[str, Any]]:
        return _get_shared_ai_store().get_recent_events(limit=limit)

    @classmethod
    def render_api_key_setup_card(cls) -> None:
        """Renderiza formulário limpo de configuração BYOK quando não há chave padrão ativa."""
        with st.container(border=True):
            st.markdown("##### Configurar Chave de API")
            st.caption(
                "A chave informada permanece somente na memória desta sessão e é enviada via cabeçalho seguro. "
                "Consulte o README para instruções de obtenção e configuração em ambiente."
            )
            c_key, c_btn = st.columns([4, 1.5])
            with c_key:
                new_key = st.text_input(
                    "Chave de API",
                    type="password",
                    placeholder="Cole sua chave de API",
                    key="input_setup_gemini_key",
                    label_visibility="collapsed",
                )
            with c_btn:
                if st.button("Ativar Assistente", width="stretch", type="primary"):
                    ok, err = cls.set_user_key(new_key)
                    if ok:
                        st.success("Chave ativada nesta sessão.")
                        st.rerun()
                    else:
                        st.error(err or "Chave de API inválida.")
