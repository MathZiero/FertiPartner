"""Testes unitários (TDD) para P2 de IA: header auth, circuit breaker, streaming, cache, structured outputs e telemetria."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch
import pandas as pd
import pytest

from app.domain.ai.entities import AIResponse, AITelemetryEvent, ChatMessage, ChatRole, ToolCall
from app.infrastructure.ai.gemini_client import GeminiClient, ModelCircuitBreaker
from app.infrastructure.ai.supabase_ai_store import InMemoryAIStore, SupabaseAIStore
from app.application.use_cases.ai.copilot_orchestrator import FertiPartnerAIOrchestrator
from app.application.use_cases.ai.product_diagnostic_use_case import ProductDiagnosticUseCase
from app.application.use_cases.ai.executive_briefing_use_case import ExecutiveBriefingUseCase
from app.application.use_cases.ai.tool_registry import ToolRegistry


class TestGeminiClientSecurityAndP2:
    def test_gemini_client_sends_key_in_header_never_in_url(self):
        secret = "AIzaSyHeaderOnlyTestKey1234567890"
        client = GeminiClient(api_key=secret, model_name="gemini-3.5-flash-lite")

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "OK"}]}, "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": 42, "candidatesTokenCount": 18},
        }

        with patch.object(client._http_client, "post", return_value=mock_resp) as mock_post:
            res = client.generate_content([ChatMessage(role=ChatRole.USER, content="Teste")])

        assert res.is_success
        assert res.tokens_in == 42
        assert res.tokens_out == 18
        called_url = mock_post.call_args[0][0]
        called_headers = mock_post.call_args[1]["headers"]
        assert "?key=" not in called_url
        assert secret not in called_url
        assert called_headers["x-goog-api-key"] == secret

    def test_list_available_models_uses_header_not_query_string(self):
        secret = "AIzaSyListHeaderKey1234567890"
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "models": [{"name": "models/gemini-3.6-flash", "supportedGenerationMethods": ["generateContent"]}]
        }
        with patch("httpx.Client.get", return_value=mock_resp) as mock_get:
            models = GeminiClient.list_available_models(secret)
        assert "gemini-3.6-flash" in models
        called_url = mock_get.call_args[0][0]
        called_headers = mock_get.call_args[1]["headers"]
        assert "?key=" not in called_url
        assert called_headers["x-goog-api-key"] == secret

    def test_gemini_client_has_no_streamlit_import(self):
        src = Path(__file__).resolve().parents[2] / "src" / "app" / "infrastructure" / "ai" / "gemini_client.py"
        text = src.read_text(encoding="utf-8")
        assert "import streamlit" not in text

    def test_circuit_breaker_skips_cooled_down_model(self):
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
            "candidates": [{"content": {"parts": [{"text": "Resposta OK"}]}, "finishReason": "STOP"}]
        }

        with patch.object(client._http_client, "post", side_effect=[resp_429, resp_200]) as mock_post1:
            res1 = client.generate_content([ChatMessage(role=ChatRole.USER, content="Pergunta 1")])
            assert res1.is_success
            assert res1.model_used == "gemini-3.8-flash"
            assert res1.fallback_triggered is True
            assert mock_post1.call_count == 2

        # Segunda chamada deve pular gemini-3.6-flash (em cooldown) e ir direto ao 3.8
        with patch.object(client._http_client, "post", return_value=resp_200) as mock_post2:
            res2 = client.generate_content([ChatMessage(role=ChatRole.USER, content="Pergunta 2")])
            assert res2.is_success
            assert mock_post2.call_count == 1
            assert "gemini-3.8-flash" in mock_post2.call_args[0][0]

    def test_gemini_client_supports_response_schema_and_streaming(self):
        client = GeminiClient(api_key="AIzaSyStreamSchemaKey1234567890", model_name="gemini-3.6-flash")
        mock_resp = MagicMock(status_code=200)
        mock_resp.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": '{"risk_level":"ALTO"}'}]}, "finishReason": "STOP"}]
        }
        with patch.object(client._http_client, "post", return_value=mock_resp) as mock_post:
            res = client.generate_content(
                [ChatMessage(role=ChatRole.USER, content="Diag")],
                response_schema={"type": "object", "properties": {"risk_level": {"type": "string"}}},
            )
        assert res.is_success
        gen_cfg = mock_post.call_args[1]["json"]["generationConfig"]
        assert gen_cfg["responseMimeType"] == "application/json"
        assert "responseSchema" in gen_cfg

        # Streaming SSE
        sse_lines = [
            'data: {"candidates":[{"content":{"parts":[{"text":"Ureia "}]}}]}',
            'data: {"candidates":[{"content":{"parts":[{"text":"46% N."}]}}]}',
            "",
        ]
        stream_ctx = MagicMock()
        stream_resp = MagicMock(status_code=200)
        stream_resp.iter_lines.return_value = iter(sse_lines)
        stream_ctx.__enter__.return_value = stream_resp
        with patch.object(client._http_client, "stream", return_value=stream_ctx):
            chunks = list(client.stream_content([ChatMessage(role=ChatRole.USER, content="Ureia")]))
        assert "".join(chunks) == "Ureia 46% N."


class TestOrchestratorP2AndTelemetry:
    def test_orchestrator_forces_final_synthesis_after_max_tool_turns_and_logs_telemetry(self):
        mock_gateway = MagicMock()
        mock_gateway.is_configured.return_value = True

        tool_resp = AIResponse(
            content="",
            is_success=True,
            tool_calls=[ToolCall(name="get_fertilizer_technical_spec", args={"fertilizer_name": "Ureia"})],
            model_used="gemini-3.5-flash-lite",
        )
        final_synth = AIResponse(
            content="Síntese final consolidada sobre a Ureia.",
            is_success=True,
            tool_calls=[],
            model_used="gemini-3.5-flash-lite",
        )
        # 4 turnos pedindo tools + 1 turno final de síntese sem tools
        mock_gateway.generate_content.side_effect = [tool_resp, tool_resp, tool_resp, tool_resp, final_synth]

        store = InMemoryAIStore()
        statuses: list[str] = []
        orch = FertiPartnerAIOrchestrator(
            llm_gateway=mock_gateway,
            telemetry_port=store,
        )
        resp, history = orch.ask(
            history=[],
            user_prompt="Qual a ficha da Ureia?",
            status_callback=statuses.append,
        )

        assert resp.is_success
        assert "Síntese final consolidada" in resp.content
        assert len(statuses) >= 1
        # Última chamada deve ter sido sem tools_declarations para forçar resposta
        last_call_kwargs = mock_gateway.generate_content.call_args_list[-1][1]
        assert last_call_kwargs.get("tools_declarations") is None
        # Histórico persiste metadados na última mensagem do modelo
        assert history[-1].role == ChatRole.MODEL
        assert "get_fertilizer_technical_spec" in history[-1].tools_used
        # Telemetria registrada
        summary = store.get_summary()
        assert summary["total_calls"] == 1
        assert summary["success_rate_pct"] == pytest.approx(100.0)


class TestStructuredUseCasesAndCache:
    def test_product_diagnostic_uses_structured_json_and_cache(self):
        payload = {
            "risk_level": "ALTO",
            "price_outlook": "Índice PPI em estabilidade moderada.",
            "supply_dependency": "Dependência externa acima de 80%.",
            "agronomic_logistics_alert": "Risco de volatilização em solo úmido.",
            "data_gaps": ["Produção 2024 pendente"],
            "sources_used": ["FRED", "Comex Stat"],
        }
        mock_gateway = MagicMock()
        mock_gateway.is_configured.return_value = True
        mock_gateway.generate_content.return_value = AIResponse(
            content=json.dumps(payload, ensure_ascii=False),
            is_success=True,
            model_used="gemini-3.5-flash-lite",
        )
        store = InMemoryAIStore()

        stub_registry = MagicMock(spec=ToolRegistry)
        stub_registry.execute.side_effect = lambda name, args: (
            {"status": "success", "fertilizer_name": "Ureia"}
            if name == "get_fertilizer_technical_spec"
            else {"status": "success", "last_run_at": "2026-12-19T08:00:00Z"}
        )

        uc = ProductDiagnosticUseCase(
            llm_gateway=mock_gateway,
            tool_registry=stub_registry,
            cache_port=store,
            telemetry_port=store,
        )

        resp1 = uc.execute("Ureia")
        assert resp1.is_success
        assert resp1.cache_hit is False
        assert resp1.structured_data is not None
        assert resp1.structured_data["risk_level"] == "ALTO"
        assert mock_gateway.generate_content.call_count == 1

        # Segunda chamada deve servir do cache sem chamar o LLM novamente
        resp2 = uc.execute("Ureia")
        assert resp2.is_success
        assert resp2.cache_hit is True
        assert mock_gateway.generate_content.call_count == 1

    def test_executive_briefing_uses_7d_window_and_cache(self):
        payload = {
            "past_week_summary": "Semana marcada por ajustes logísticos.",
            "logistics_highlight": "Paranaguá com filas estáveis.",
            "prices_demand_highlight": "Demanda cautelosa na safrinha.",
            "geopolitics_highlight": "Cotas de exportação monitoradas.",
            "next_week_outlook": "Tendência lateral para nitrogenados.",
            "actionable_watchpoints": ["Monitorar câmbio"],
            "data_gaps": [],
        }
        mock_gateway = MagicMock()
        mock_gateway.is_configured.return_value = True
        mock_gateway.generate_content.return_value = AIResponse(
            content=json.dumps(payload, ensure_ascii=False),
            is_success=True,
            model_used="gemini-3.5-flash-lite",
        )
        store = InMemoryAIStore()
        calls_log: list[tuple[str, dict]] = []

        stub_registry = MagicMock(spec=ToolRegistry)
        def _fake_exec(name, args):
            calls_log.append((name, args))
            if name == "get_data_coverage":
                return {"status": "success", "last_run_at": "2026-12-19T08:00:00Z"}
            return {"status": "success", "recent_articles": [{"title": "Teste"}]}
        stub_registry.execute.side_effect = _fake_exec

        uc = ExecutiveBriefingUseCase(
            llm_gateway=mock_gateway,
            tool_registry=stub_registry,
            cache_port=store,
            telemetry_port=store,
        )

        resp1 = uc.execute()
        assert resp1.is_success
        assert resp1.structured_data["past_week_summary"] == "Semana marcada por ajustes logísticos."
        # Garante que chamou notícias com janela real de 7 dias
        news_calls = [args for name, args in calls_log if name == "get_recent_news_7d"]
        assert any(a.get("days") == 7 for a in news_calls)

        resp2 = uc.execute()
        assert resp2.cache_hit is True
        assert mock_gateway.generate_content.call_count == 1
