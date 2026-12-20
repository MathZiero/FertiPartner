"""Testes unitários rigorosos para GeminiClient e ModelCircuitBreaker (infraestrutura de IA)."""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import MagicMock, patch
import httpx
import pytest

from app.domain.ai.entities import ChatMessage, ChatRole, ToolCall, ToolResult
from app.infrastructure.ai.gemini_client import GeminiClient, ModelCircuitBreaker


class TestModelCircuitBreaker:
    def test_cooldown_lifecycle_expiration_and_reset(self):
        breaker = ModelCircuitBreaker(cooldown_seconds=60.0)
        assert breaker.is_open("gemini-3.6-flash") is False
        breaker.trip("gemini-3.6-flash")
        assert breaker.is_open("gemini-3.6-flash") is True

        breaker.trip("gemini-3.6-flash", cooldown_override=-1.0)
        assert breaker.is_open("gemini-3.6-flash") is False

        breaker.trip("gemini-3.8-flash")
        breaker.reset()
        assert breaker.is_open("gemini-3.8-flash") is False


class TestGeminiClientUnit:
    def test_gemini_client_has_no_streamlit_dependency(self):
        src = Path(__file__).resolve().parents[4] / "src" / "app" / "infrastructure" / "ai" / "gemini_client.py"
        assert "import streamlit" not in src.read_text(encoding="utf-8")

    def test_unconfigured_client_and_env_alias_resolution(self, monkeypatch):
        for alias in ("GEMINI_API", "GEMINI_API_KEY", "GOOGLE_API_KEY", "GEMINI_KEY"):
            monkeypatch.delenv(alias, raising=False)
        monkeypatch.setattr("app.infrastructure.ai.gemini_client.load_dotenv", None)

        client = GeminiClient(api_key="", http_client=MagicMock())
        assert client.is_configured() is False
        assert client.DEFAULT_MODEL == "gemini-3.5-flash-lite"
        resp = client.generate_content([ChatMessage(role=ChatRole.USER, content="Olá")])
        assert resp.is_success is False
        assert "não configurada" in (resp.error_message or "")

        chunks = list(client.stream_content([ChatMessage(role=ChatRole.USER, content="Olá")]))
        assert chunks == []

        monkeypatch.setenv("GEMINI_API", "AIzaSyTestAliasKeyFromEnv12345")
        client_env = GeminiClient(http_client=MagicMock())
        assert client_env.is_configured() is True
        assert client_env.api_key == "AIzaSyTestAliasKeyFromEnv12345"

    def test_header_authentication_never_exposes_key_in_url_and_extracts_tokens(self):
        secret = "AIzaSyHeaderOnlyTestKey1234567890"
        client = GeminiClient(api_key=secret, model_name="gemini-3.5-flash-lite")

        mock_resp = MagicMock(status_code=200)
        mock_resp.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "OK"}]}, "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": 42, "candidatesTokenCount": 18},
        }

        with patch.object(client._http_client, "post", return_value=mock_resp) as mock_post:
            res = client.generate_content([ChatMessage(role=ChatRole.USER, content="Teste")])

        assert res.is_success is True
        assert res.tokens_in == 42
        assert res.tokens_out == 18
        called_url = mock_post.call_args[0][0]
        called_headers = mock_post.call_args[1]["headers"]
        assert "?key=" not in called_url
        assert secret not in called_url
        assert called_headers["x-goog-api-key"] == secret

    def test_list_available_models_header_filtering_and_fallback(self):
        assert "gemini-3.5-flash-lite" in GeminiClient.list_available_models("")

        secret = "AIzaSyListHeaderKey1234567890"
        mock_payload = {
            "models": [
                {"name": "models/gemini-1.5-flash", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-3.8-flash", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-3.6-flash", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/embedding-001", "supportedGenerationMethods": ["embedContent"]},
            ]
        }
        mock_resp = MagicMock(status_code=200)
        mock_resp.json.return_value = mock_payload
        with patch("httpx.Client.get", return_value=mock_resp) as mock_get:
            models = GeminiClient.list_available_models(secret)

        assert models[0] == "gemini-3.6-flash"
        assert "gemini-3.8-flash" in models
        assert "gemini-1.5-flash" not in models
        assert "gemini-2.5-flash" not in models
        assert "embedding-001" not in models
        assert "?key=" not in mock_get.call_args[0][0]
        assert mock_get.call_args[1]["headers"]["x-goog-api-key"] == secret

    def test_generation_config_gemini3_thinking_vs_legacy_temperature_and_schema(self):
        client_g3 = GeminiClient(api_key="AIzaSyFakeKeyTest12345", model_name="gemini-3.6-flash")
        mock_resp = MagicMock(status_code=200)
        mock_resp.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": '{"risk_level":"ALTO"}'}]}, "finishReason": "STOP"}]
        }

        with patch.object(client_g3._http_client, "post", return_value=mock_resp) as mock_post:
            res = client_g3.generate_content(
                [ChatMessage(role=ChatRole.USER, content="Diag")],
                system_instruction="Instrução de sistema",
                tools_declarations=[{"name": "tool_a", "description": "desc"}],
                response_schema={"type": "object", "properties": {"risk_level": {"type": "string"}}},
            )
        assert res.is_success is True
        payload = mock_post.call_args[1]["json"]
        assert "temperature" not in payload["generationConfig"]
        assert payload["generationConfig"]["thinkingConfig"]["thinkingLevel"] == "LOW"
        assert payload["generationConfig"]["responseMimeType"] == "application/json"
        assert "responseSchema" in payload["generationConfig"]
        assert "systemInstruction" in payload or "system_instruction" in payload

    def test_tool_call_id_and_thought_signature_roundtrip(self):
        client = GeminiClient(api_key="AIzaSyFakeKeyTest12345")
        mock_parts = [
            {
                "functionCall": {"name": "get_market_sentiment_barometers", "args": {}, "id": "call_abc_123"},
                "thoughtSignature": "CgcIARDA1wIYabcdef12345",
            }
        ]
        mock_resp = MagicMock(status_code=200)
        mock_resp.json.return_value = {"candidates": [{"content": {"parts": mock_parts}, "finishReason": "STOP"}]}

        with patch.object(client._http_client, "post", return_value=mock_resp):
            res = client.generate_content([ChatMessage(role=ChatRole.USER, content="Notícias")])

        assert res.is_success is True
        assert res.tool_calls[0].id == "call_abc_123"
        assert res.tool_calls[0].thought_signature == "CgcIARDA1wIYabcdef12345"

        model_msg = ChatMessage(role=ChatRole.MODEL, content="", tool_calls=res.tool_calls, raw_parts=res.raw_parts)
        tool_msg = ChatMessage(
            role=ChatRole.TOOL,
            content="",
            tool_results=[ToolResult(name="get_market_sentiment_barometers", content={"status": "ok"}, id="call_abc_123")],
        )
        converted = client._convert_messages_to_gemini_contents([model_msg, tool_msg])
        assert converted[0]["parts"][0]["thoughtSignature"] == "CgcIARDA1wIYabcdef12345"
        assert converted[1]["parts"][0]["functionResponse"]["id"] == "call_abc_123"

    def test_429_failover_circuit_breaker_all_quota_exhausted_404_401_and_503_retries(self):
        breaker = ModelCircuitBreaker(cooldown_seconds=120)
        client = GeminiClient(
            api_key="AIzaSyCircuitTestKey1234567890",
            model_name="gemini-3.6-flash",
            fallback_models=["gemini-3.6-flash", "gemini-3.8-flash"],
            circuit_breaker=breaker,
        )

        resp_429 = MagicMock(status_code=429, text='{"error":{"message":"quota"}}')
        resp_200 = MagicMock(status_code=200)
        resp_200.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "Modelo secundário OK"}]}, "finishReason": "STOP"}]
        }

        with patch.object(client._http_client, "post", side_effect=[resp_429, resp_200]):
            res1 = client.generate_content([ChatMessage(role=ChatRole.USER, content="P1")])
            assert res1.is_success is True
            assert res1.model_used == "gemini-3.8-flash"
            assert res1.fallback_triggered is True

        # Todos com 429 -> erro amigável de cota
        with patch.object(client._http_client, "post", return_value=resp_429):
            res_all_429 = client.generate_content([ChatMessage(role=ChatRole.USER, content="P2")])
            assert res_all_429.is_success is False
            assert "cota" in (res_all_429.error_message or "").lower()

        # 401/403 -> erro imediato de chave inválida sem tentar outros modelos
        client_auth = GeminiClient(api_key="AIzaSyInvalidKey1234567890", fallback_models=["gemini-3.6-flash", "gemini-3.8-flash"])
        resp_403 = MagicMock(status_code=403, text="Forbidden")
        resp_403.json.return_value = {"error": {"message": "API key not valid"}}
        with patch.object(client_auth._http_client, "post", return_value=resp_403) as mock_403:
            res_403 = client_auth.generate_content([ChatMessage(role=ChatRole.USER, content="Teste")])
            assert res_403.is_success is False
            assert mock_403.call_count == 1

        # 404 com último modelo -> extrai mensagem detalhada
        client_404 = GeminiClient(api_key="AIzaSyValidKey1234567890", model_name="gemini-2.5-flash", fallback_models=[])
        resp_404 = MagicMock(status_code=404, text="404")
        resp_404.json.return_value = {"error": {"message": "Please update to models/gemini-3.6-flash."}}
        with patch.object(client_404._http_client, "post", return_value=resp_404):
            res_404 = client_404.generate_content([ChatMessage(role=ChatRole.USER, content="Teste")])
            assert res_404.is_success is False
            assert "gemini-3.6-flash" in (res_404.error_message or "")

        # 503 -> 3 tentativas com backoff
        client_503 = GeminiClient(api_key="AIzaSyValidKey1234567890", model_name="gemini-3.6-flash", fallback_models=[])
        resp_503 = MagicMock(status_code=503, text='{"error":{"code":503,"message":"High demand"}}')
        with patch.object(client_503._http_client, "post", return_value=resp_503) as mock_503, patch("time.sleep") as mock_sleep:
            res_503 = client_503.generate_content([ChatMessage(role=ChatRole.USER, content="Teste")])
            assert res_503.is_success is False
            assert "alta demanda" in (res_503.error_message or "").lower()
            assert mock_503.call_count == 3
            assert mock_sleep.call_count == 2

        # Timeout de rede -> scrubbing seguro
        with patch.object(client_503._http_client, "post", side_effect=httpx.TimeoutException("Read timed out")), patch("time.sleep"):
            res_to = client_503.generate_content([ChatMessage(role=ChatRole.USER, content="Teste")])
            assert res_to.is_success is False

    def test_sse_streaming_success_and_failover_on_429(self):
        client = GeminiClient(
            api_key="AIzaSyStreamKey1234567890",
            model_name="gemini-3.6-flash",
            fallback_models=["gemini-3.6-flash", "gemini-3.8-flash"],
        )

        # Primeiro modelo retorna 429 no stream; segundo modelo envia chunks SSE válidos
        ctx_429 = MagicMock()
        ctx_429.__enter__.return_value = MagicMock(status_code=429)

        ctx_200 = MagicMock()
        resp_200 = MagicMock(status_code=200)
        resp_200.iter_lines.return_value = iter([
            "",
            "event: message",
            'data: {"candidates":[{"content":{"parts":[{"text":"Ureia "}]}}]}',
            "data: {json_invalido}",
            'data: {"candidates":[{"content":{"parts":[{"text":"46% N."}]}}]}',
            "data: [DONE]",
        ])
        ctx_200.__enter__.return_value = resp_200

        with patch.object(client._http_client, "stream", side_effect=[ctx_429, ctx_200]):
            chunks = list(client.stream_content([ChatMessage(role=ChatRole.USER, content="Ureia")], system_instruction="Sys"))
        assert "".join(chunks) == "Ureia 46% N."
