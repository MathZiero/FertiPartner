"""Testes unitários rigorosos para os casos de uso executivos do FertiPartner.AI."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

from app.application.use_cases.ai.executive_briefing_use_case import ExecutiveBriefingUseCase
from app.application.use_cases.ai.product_diagnostic_use_case import ProductDiagnosticUseCase
from app.application.use_cases.ai.tool_registry import ToolRegistry
from app.domain.ai.entities import AIResponse
from app.infrastructure.ai.supabase_ai_store import InMemoryAIStore


class TestUseCasesStrict:
    """Validações de contrato, Structured Outputs, cache e resiliência dos casos de uso de IA."""

    def test_product_diagnostic_unconfigured_client(self):
        client = MagicMock()
        client.is_configured.return_value = False
        mock_registry = MagicMock(spec=ToolRegistry)
        use_case = ProductDiagnosticUseCase(client, tool_registry=mock_registry)

        resp = use_case.execute("Ureia")
        assert resp.is_success is False
        assert "não configurada" in (resp.error_message or "")
        client.generate_content.assert_not_called()

    def test_product_diagnostic_structured_output_cache_hit_and_force_refresh(self):
        payload = {
            "risk_level": "ALTO",
            "price_outlook": "Índice PPI em estabilidade moderada.",
            "supply_dependency": "Dependência externa acima de 80%.",
            "agronomic_logistics_alert": "Risco de volatilização em solo úmido.",
            "data_gaps": ["Produção 2024 pendente"],
            "sources_used": ["FRED", "Comex Stat"],
        }
        client = MagicMock()
        client.is_configured.return_value = True
        client.generate_content.return_value = AIResponse(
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
            llm_gateway=client,
            tool_registry=stub_registry,
            cache_port=store,
            telemetry_port=store,
        )

        resp1 = uc.execute("Ureia")
        assert resp1.is_success is True
        assert resp1.cache_hit is False
        assert resp1.structured_data is not None
        assert resp1.structured_data["risk_level"] == "ALTO"
        assert client.generate_content.call_count == 1
        assert stub_registry.execute.call_count == 6

        # Cache hit na segunda chamada com mesma data_version
        resp2 = uc.execute("Ureia")
        assert resp2.is_success is True
        assert resp2.cache_hit is True
        assert client.generate_content.call_count == 1

        # force_refresh=True invalida cache e consulta o LLM novamente
        resp3 = uc.execute("Ureia", force_refresh=True)
        assert resp3.is_success is True
        assert resp3.cache_hit is False
        assert client.generate_content.call_count == 2

    def test_product_diagnostic_handles_plain_text_fallback_when_json_invalid(self):
        client = MagicMock()
        client.is_configured.return_value = True
        client.generate_content.return_value = AIResponse(
            content="Diagnóstico Ureia em texto livre sem JSON.",
            is_success=True,
        )
        mock_registry = MagicMock(spec=ToolRegistry)
        mock_registry.execute.return_value = {"status": "success"}

        uc = ProductDiagnosticUseCase(client, tool_registry=mock_registry)
        resp = uc.execute("Ureia")
        assert resp.is_success is True
        assert "Diagnóstico Ureia" in resp.content

    def test_executive_briefing_unconfigured_client(self):
        client = MagicMock()
        client.is_configured.return_value = False
        mock_registry = MagicMock(spec=ToolRegistry)
        use_case = ExecutiveBriefingUseCase(client, tool_registry=mock_registry)

        resp = use_case.execute()
        assert resp.is_success is False
        assert "não configurada" in (resp.error_message or "")
        client.generate_content.assert_not_called()

    def test_executive_briefing_uses_7d_window_cache_and_force_refresh(self):
        payload = {
            "past_week_summary": "Semana marcada por ajustes logísticos.",
            "logistics_highlight": "Paranaguá com filas estáveis.",
            "prices_demand_highlight": "Demanda cautelosa na safrinha.",
            "geopolitics_highlight": "Cotas de exportação monitoradas.",
            "next_week_outlook": "Tendência lateral para nitrogenados.",
            "actionable_watchpoints": ["Monitorar câmbio"],
            "data_gaps": [],
        }
        client = MagicMock()
        client.is_configured.return_value = True
        client.generate_content.return_value = AIResponse(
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
            llm_gateway=client,
            tool_registry=stub_registry,
            cache_port=store,
            telemetry_port=store,
        )

        resp1 = uc.execute()
        assert resp1.is_success is True
        assert resp1.structured_data is not None
        assert resp1.structured_data["past_week_summary"] == "Semana marcada por ajustes logísticos."
        news_calls = [args for name, args in calls_log if name == "get_recent_news_7d"]
        assert any(a.get("days") == 7 for a in news_calls)

        resp2 = uc.execute()
        assert resp2.cache_hit is True
        assert client.generate_content.call_count == 1

        resp3 = uc.execute(force_refresh=True)
        assert resp3.cache_hit is False
        assert client.generate_content.call_count == 2
