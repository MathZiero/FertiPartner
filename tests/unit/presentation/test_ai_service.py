"""Testes unitários rigorosos para FertiAIService (BYOK seguro, rate limiting, precedência e fábricas)."""

from __future__ import annotations

import os
from unittest.mock import MagicMock, patch

from app.application.use_cases.ai.rate_limiter import SessionRateLimiter
from app.infrastructure.ai.supabase_ai_store import InMemoryAIStore
from app.presentation.streamlit.services.ai_service import FertiAIService


class TestFertiAIServiceUnit:
    def test_session_id_generation_and_persistence(self):
        state: dict[str, object] = {}
        with patch("app.presentation.streamlit.services.ai_service.st.session_state", state):
            sid1 = FertiAIService.get_session_id()
            sid2 = FertiAIService.get_session_id()
            assert sid1 == sid2
            assert len(sid1) == 32

    def test_key_precedence_user_session_over_secrets_over_env_and_status_labels(self):
        valid_user = "AIzaSyUserPersonalKey1234567890"
        valid_secret = "AIzaSyStreamlitSecretKey12345678"
        valid_env = "AIzaSyEnvironmentDefaultKey12345"

        # 1. Sem nenhuma chave -> "Chave necessária"
        with patch.dict(os.environ, {}, clear=True), \
             patch("app.presentation.streamlit.services.ai_service.st.session_state", {}), \
             patch("app.presentation.streamlit.services.ai_service.st.secrets", {}), \
             patch("app.presentation.streamlit.services.ai_service.sync_streamlit_secrets_to_env"):
            assert FertiAIService.get_api_key() == ""
            assert FertiAIService.has_default_key() is False
            assert FertiAIService.is_using_user_key() is False
            assert FertiAIService.get_key_status_label() == "Chave necessária"
            assert FertiAIService.get_masked_active_key() == "None"

        # 2. Chave no ambiente -> "Serviço ativo" (sem expor caracteres da chave do servidor!)
        with patch.dict(os.environ, {"GEMINI_API": valid_env}, clear=True), \
             patch("app.presentation.streamlit.services.ai_service.st.session_state", {}), \
             patch("app.presentation.streamlit.services.ai_service.st.secrets", {}), \
             patch("app.presentation.streamlit.services.ai_service.sync_streamlit_secrets_to_env"):
            assert FertiAIService.get_api_key() == valid_env
            assert FertiAIService.has_default_key() is True
            assert FertiAIService.get_key_status_label() == "Serviço ativo"

        # 3. Chave em st.secrets -> sobrepõe ambiente
        with patch.dict(os.environ, {"GEMINI_API": valid_env}, clear=True), \
             patch("app.presentation.streamlit.services.ai_service.st.session_state", {}), \
             patch("app.presentation.streamlit.services.ai_service.st.secrets", {"GEMINI_API_KEY": valid_secret}), \
             patch("app.presentation.streamlit.services.ai_service.sync_streamlit_secrets_to_env"):
            assert FertiAIService.get_system_default_key() == valid_secret

        # 4. BYOK na sessão -> sobrepõe tudo e pode ser limpa imediatamente
        state: dict[str, str] = {}
        with patch.dict(os.environ, {"GEMINI_API": valid_env}, clear=True), \
             patch("app.presentation.streamlit.services.ai_service.st.session_state", state), \
             patch("app.presentation.streamlit.services.ai_service.st.secrets", {}):
            ok_bad, err_bad = FertiAIService.set_user_key("curta")
            assert ok_bad is False and err_bad is not None

            ok_good, err_good = FertiAIService.set_user_key(f' "{valid_user}" ')
            assert ok_good is True and err_good is None
            assert FertiAIService.is_using_user_key() is True
            assert FertiAIService.get_api_key() == valid_user
            assert FertiAIService.get_key_status_label() == "Chave pessoal ativa (sessão)"

            FertiAIService.clear_user_key()
            assert FertiAIService.is_using_user_key() is False
            assert FertiAIService.get_api_key() == valid_env

    def test_rate_limit_model_selection_factories_and_telemetry(self):
        limiter = SessionRateLimiter(max_requests=1, window_seconds=60)
        mem_store = InMemoryAIStore()
        state: dict[str, object] = {"_ai_session_id": "s1"}

        with patch("app.presentation.streamlit.services.ai_service.st.session_state", state), \
             patch("app.presentation.streamlit.services.ai_service._get_shared_rate_limiter", return_value=limiter), \
             patch("app.presentation.streamlit.services.ai_service._get_shared_ai_store", return_value=mem_store), \
             patch("app.presentation.streamlit.services.ai_service._get_shared_http_client", return_value=MagicMock()), \
             patch("app.presentation.streamlit.services.ai_service._get_shared_circuit_breaker", return_value=MagicMock()):
            assert FertiAIService.check_rate_limit()[0] is True
            assert FertiAIService.check_rate_limit()[0] is False  # 2ª chamada bloqueada na chave compartilhada

            FertiAIService.set_selected_model("gemini-3.8-flash")
            assert FertiAIService.get_selected_model() == "gemini-3.8-flash"
            assert "gemini-3.5-flash-lite" in FertiAIService.get_available_models()

            client = FertiAIService.get_client()
            assert client.model_name == "gemini-3.8-flash"
            assert FertiAIService.get_orchestrator() is not None
            assert FertiAIService.get_product_diagnostic_use_case() is not None
            assert FertiAIService.get_executive_briefing_use_case() is not None
            assert FertiAIService.get_telemetry_summary()["total_calls"] == 0
            assert FertiAIService.get_recent_telemetry_events() == []
