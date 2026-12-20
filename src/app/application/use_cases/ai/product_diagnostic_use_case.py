"""Caso de uso para geração de diagnóstico estratégico estruturado e cacheado por fertilizante."""

from __future__ import annotations

import json
import time
from typing import Any

from app.application.use_cases.ai.tool_registry import ToolRegistry
from app.domain.ai.entities import AIResponse, AITelemetryEvent, ChatMessage, ChatRole
from app.domain.ai.ports import AICachePort, AITelemetryPort, LLMGateway
from app.domain.ai.prompts import (
    PRODUCT_DIAGNOSTIC_PROMPT_TEMPLATE,
    PRODUCT_DIAGNOSTIC_RESPONSE_SCHEMA,
    SYSTEM_PROMPT_FERTIPARTNER_AI,
)


def _format_structured_diagnostic_markdown(data: dict[str, Any]) -> str:
    """Converte o JSON estruturado em Markdown executivo limpo e auditável."""
    parts = [
        f"**Nível de Risco de Suprimento:** {data.get('risk_level', 'MODERADO')}",
        "",
        f"1. **Cenário de Preço e Mercado:** {data.get('price_outlook', 'Dados insuficientes.')}",
        f"2. **Suprimento e Dependência Externa:** {data.get('supply_dependency', 'Dados insuficientes.')}",
        f"3. **Ponto de Atenção Agronômico/Logístico:** {data.get('agronomic_logistics_alert', 'Sem alertas críticos.')}",
    ]
    gaps = data.get("data_gaps") or []
    if gaps:
        parts.append("")
        parts.append(f"**Lacunas de Dados:** {'; '.join(str(g) for g in gaps)}")
    sources = data.get("sources_used") or []
    if sources:
        parts.append(f"**Fontes:** {', '.join(str(s) for s in sources)}")
    return "\n".join(parts)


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


class ProductDiagnosticUseCase:
    """Gera diagnóstico analítico estruturado com cache vinculado à versão real dos dados."""

    CACHE_TTL_SECONDS = 86400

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

    def execute(self, fertilizer_name: str, force_refresh: bool = False) -> AIResponse:
        """Coleta contexto real do fertilizante, consulta cache e gera diagnóstico estruturado."""
        t0 = time.monotonic()
        if not self.client.is_configured():
            return AIResponse(
                content="",
                is_success=False,
                error_message="Chave de API não configurada.",
            )

        spec = self.tools.execute("get_fertilizer_technical_spec", {"fertilizer_name": fertilizer_name})
        if spec.get("status") == "not_found":
            return AIResponse(
                content=spec.get("message", "Fertilizante não encontrado no catálogo oficial."),
                is_success=False,
                error_message=spec.get("message"),
            )

        coverage = self.tools.execute("get_data_coverage", {})
        data_version = str(coverage.get("last_run_at") or "v1")
        cache_key = f"product_diagnostic:{fertilizer_name.strip().lower()}"

        if self.cache is not None and not force_refresh:
            cached = self.cache.get(cache_key, expected_data_version=data_version)
            if cached and cached.get("content"):
                latency_ms = (time.monotonic() - t0) * 1000.0
                self._record(
                    AITelemetryEvent(
                        operation="product_diagnostic",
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

        prices = self.tools.execute("get_price_trends", {"fertilizer_name": fertilizer_name})
        flows = self.tools.execute("get_trade_and_import_flows", {"fertilizer_name": fertilizer_name})
        balance = self.tools.execute("get_brazil_supply_balance", {"fertilizer_name": fertilizer_name})
        production = self.tools.execute("get_global_production_rankings", {"fertilizer_name": fertilizer_name})

        product_context = json.dumps(
            {
                "especificacao": spec,
                "cotacoes_recentes": prices,
                "fluxos_importacao": flows,
                "balanco_nacional": balance,
                "producao_global_hhi": production,
            },
            ensure_ascii=False,
            indent=2,
        )

        user_prompt = PRODUCT_DIAGNOSTIC_PROMPT_TEMPLATE.format(
            fertilizer_name=fertilizer_name,
            product_context=product_context,
        )
        messages = [ChatMessage(role=ChatRole.USER, content=user_prompt)]

        resp = self.client.generate_content(
            messages=messages,
            system_instruction=SYSTEM_PROMPT_FERTIPARTNER_AI,
            temperature=0.2,
            response_schema=PRODUCT_DIAGNOSTIC_RESPONSE_SCHEMA,
        )

        if resp.is_success:
            parsed = _parse_json_object(resp.content)
            if parsed is not None:
                resp.structured_data = parsed
                resp.content = _format_structured_diagnostic_markdown(parsed)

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
                operation="product_diagnostic",
                is_success=resp.is_success,
                model_used=resp.model_used,
                fallback_triggered=resp.fallback_triggered,
                cache_hit=False,
                tools_used=[
                    "get_fertilizer_technical_spec",
                    "get_price_trends",
                    "get_trade_and_import_flows",
                    "get_brazil_supply_balance",
                    "get_global_production_rankings",
                ],
                latency_ms=(time.monotonic() - t0) * 1000.0,
                tokens_in=resp.tokens_in,
                tokens_out=resp.tokens_out,
                error_type=resp.error_message[:100] if not resp.is_success and resp.error_message else None,
            )
        )
        return resp
