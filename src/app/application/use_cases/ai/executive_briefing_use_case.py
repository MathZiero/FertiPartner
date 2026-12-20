"""Caso de uso para geração de briefing executivo semanal estruturado, protegido e cacheado."""

from __future__ import annotations

import json
import time
from typing import Any

from app.application.use_cases.ai.tool_registry import ToolRegistry
from app.domain.ai.entities import AIResponse, AITelemetryEvent, ChatMessage, ChatRole
from app.domain.ai.guardrails import AIGuardrails
from app.domain.ai.ports import AICachePort, AITelemetryPort, LLMGateway
from app.domain.ai.prompts import (
    EXECUTIVE_BRIEFING_PROMPT_TEMPLATE,
    SYSTEM_PROMPT_FERTIPARTNER_AI,
    WEEKLY_BRIEFING_RESPONSE_SCHEMA,
    get_briefing_date_ranges,
)


def _format_structured_briefing_markdown(data: dict[str, Any], dates: dict[str, str]) -> str:
    """Converte o JSON estruturado do briefing semanal em Markdown executivo."""
    lines = [
        f"#### 1. Resumo da Última Semana ({dates['past_week_range']})",
        data.get("past_week_summary", "Dados insuficientes."),
        "",
        f"- **Fretes e Logística:** {data.get('logistics_highlight', 'Sem destaques.')}",
        f"- **Preços e Demanda:** {data.get('prices_demand_highlight', 'Sem destaques.')}",
        f"- **Geopolítica e Oferta:** {data.get('geopolitics_highlight', 'Sem destaques.')}",
        "",
        f"#### 2. O que Esperar para a Próxima Semana ({dates['future_week_range']})",
        data.get("next_week_outlook", "Dados insuficientes."),
    ]
    watchpoints = data.get("actionable_watchpoints") or []
    if watchpoints:
        lines.append("")
        lines.append("**Pontos de Atenção:**")
        for wp in watchpoints:
            lines.append(f"- {wp}")
    gaps = data.get("data_gaps") or []
    if gaps:
        lines.append("")
        lines.append(f"**Lacunas de Dados:** {'; '.join(str(g) for g in gaps)}")
    return "\n".join(lines)


def _parse_json_object(raw_text: str) -> dict[str, Any] | None:
    text = (raw_text or "").strip()
    if not text:
        return None
    if text.startswith("```"):
        text = text.strip("`").removeprefix("json").strip()
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


class ExecutiveBriefingUseCase:
    """Gera Briefing Semanal com recorte real de 7 dias, blindagem contra indirect injection e cache."""

    CACHE_TTL_SECONDS = 21600  # 6 horas

    def __init__(
        self,
        llm_gateway: LLMGateway,
        tool_registry: ToolRegistry | None = None,
        cache_port: AICachePort | None = None,
        telemetry_port: AITelemetryPort | None = None,
    ) -> None:
        self.client = llm_gateway
        self.tools = tool_registry or ToolRegistry()
        self.cache = cache_port
        self.telemetry = telemetry_port

    def _record(self, event: AITelemetryEvent) -> None:
        if self.telemetry is not None:
            try:
                self.telemetry.record(event)
            except Exception:
                pass

    def execute(self, force_refresh: bool = False) -> AIResponse:
        """Coleta notícias reais de 7 dias e barômetros para síntese executiva estruturada."""
        t0 = time.monotonic()
        if not self.client.is_configured():
            return AIResponse(
                content="",
                is_success=False,
                error_message="Chave de API não configurada.",
            )

        dates = get_briefing_date_ranges()
        coverage = self.tools.execute("get_data_coverage", {})
        data_version = f"{dates['current_date']}:{coverage.get('last_run_at') or 'v1'}"
        cache_key = f"weekly_briefing:{dates['current_date']}"

        if self.cache is not None and not force_refresh:
            cached = self.cache.get(cache_key, expected_data_version=data_version)
            if cached and cached.get("content"):
                latency_ms = (time.monotonic() - t0) * 1000.0
                self._record(
                    AITelemetryEvent(
                        operation="weekly_briefing",
                        is_success=True,
                        model_used=cached.get("model_used"),
                        cache_hit=True,
                        latency_ms=latency_ms,
                    )
                )
                return AIResponse(
                    content=cached["content"],
                    structured_data=cached.get("structured_data"),
                    model_used=cached.get("model_used"),
                    is_success=True,
                    cache_hit=True,
                    latency_ms=latency_ms,
                )

        # Recorte real de 7 dias; se vazio, busca 30 dias declarando explicitamente a janela ampliada
        news = self.tools.execute("get_recent_news_7d", {"topic": "TODOS", "days": 7})
        window_note = "Últimos 7 dias"
        if not news.get("recent_articles"):
            news = self.tools.execute("get_recent_news_7d", {"topic": "TODOS", "days": 30})
            window_note = "Sem matérias nos últimos 7 dias; janela ampliada para 30 dias"

        barometers = self.tools.execute("get_market_sentiment_barometers", {})

        raw_context = json.dumps(
            {
                "janela_noticias_efetiva": window_note,
                "barometros_sentimento_180d": barometers,
                "noticias_relevantes": news,
            },
            ensure_ascii=False,
            indent=2,
        )
        safe_context = AIGuardrails.wrap_untrusted_external_data("google_news_rss", raw_context)

        user_prompt = EXECUTIVE_BRIEFING_PROMPT_TEMPLATE.format(
            current_date=dates["current_date"],
            past_week_range=dates["past_week_range"],
            future_week_range=dates["future_week_range"],
            news_context=safe_context,
        )
        messages = [ChatMessage(role=ChatRole.USER, content=user_prompt)]

        resp = self.client.generate_content(
            messages=messages,
            system_instruction=SYSTEM_PROMPT_FERTIPARTNER_AI,
            temperature=0.2,
            response_schema=WEEKLY_BRIEFING_RESPONSE_SCHEMA,
        )

        if resp.is_success:
            parsed = _parse_json_object(resp.content)
            if parsed is not None:
                resp.structured_data = parsed
                resp.content = _format_structured_briefing_markdown(parsed, dates)

            if self.cache is not None and resp.content:
                self.cache.set(
                    cache_key,
                    {
                        "content": resp.content,
                        "structured_data": resp.structured_data,
                        "model_used": resp.model_used,
                    },
                    ttl_seconds=self.CACHE_TTL_SECONDS,
                    data_version=data_version,
                )

        self._record(
            AITelemetryEvent(
                operation="weekly_briefing",
                is_success=resp.is_success,
                model_used=resp.model_used,
                fallback_triggered=resp.fallback_triggered,
                cache_hit=False,
                tools_used=["get_recent_news_7d", "get_market_sentiment_barometers", "get_data_coverage"],
                latency_ms=(time.monotonic() - t0) * 1000.0,
                tokens_in=resp.tokens_in,
                tokens_out=resp.tokens_out,
                error_type=resp.error_message[:100] if not resp.is_success and resp.error_message else None,
            )
        )
        return resp
