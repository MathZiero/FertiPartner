"""Orquestrador do FertiPartner.AI desacoplado via LLMGateway, ToolRegistry, Guardrails multi-turno e telemetria."""

from __future__ import annotations

import json
import logging
import time
from typing import Any, Callable

from app.application.use_cases.ai.tool_executor import ToolExecutor
from app.application.use_cases.ai.tool_registry import ToolRegistry
from app.domain.ai.entities import AIResponse, AITelemetryEvent, ChatMessage, ChatRole, ToolResult
from app.domain.ai.guardrails import AIGuardrails
from app.domain.ai.ports import AITelemetryPort, LLMGateway
from app.domain.ai.prompts import SYSTEM_PROMPT_FERTIPARTNER_AI
from app.domain.ai.tools_schema import AI_TOOLS_DECLARATIONS

logger = logging.getLogger(__name__)

TOOL_HUMAN_LABELS: dict[str, str] = {
    "get_fertilizer_technical_spec": "Consultando ficha técnica agronômica",
    "get_price_trends": "Consultando séries históricas de preços e índices",
    "get_trade_and_import_flows": "Consultando fluxos bilaterais de comércio exterior",
    "get_brazil_supply_balance": "Consultando balanço físico nacional do Brasil",
    "get_global_production_rankings": "Consultando ranking global de produção e HHI",
    "get_brazil_uf_distribution": "Consultando distribuição aduaneira por UF",
    "get_data_coverage": "Verificando cobertura atual do banco de dados",
    "get_recent_news_7d": "Consultando notícias setoriais recentes",
    "get_market_sentiment_barometers": "Consultando barômetros de sentimento setorial",
}


class FertiPartnerAIOrchestrator:
    """Orquestra diálogos analíticos com Function Calling, compactação de histórico e telemetria."""

    MAX_TOOL_TURNS = 4
    MAX_HISTORY_MESSAGES = 24
    COMPACT_KEEP_RECENT = 6

    def __init__(
        self,
        llm_gateway: LLMGateway,
        tool_registry: ToolRegistry | None = None,
        telemetry_port: AITelemetryPort | None = None,
    ) -> None:
        self.client = llm_gateway
        self._tool_registry = tool_registry
        self._telemetry = telemetry_port

    def _execute_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if self._tool_registry is not None:
            return self._tool_registry.execute(name, args)
        return ToolExecutor.execute(name, args)

    @classmethod
    def _compact_history(cls, messages: list[ChatMessage]) -> list[ChatMessage]:
        """Compacta payloads JSON antigos de ferramentas para evitar crescimento excessivo de tokens."""
        trimmed = messages[-cls.MAX_HISTORY_MESSAGES :] if len(messages) > cls.MAX_HISTORY_MESSAGES else list(messages)
        if len(trimmed) <= cls.COMPACT_KEEP_RECENT:
            return trimmed

        split_idx = len(trimmed) - cls.COMPACT_KEEP_RECENT
        compacted: list[ChatMessage] = []
        for idx, msg in enumerate(trimmed):
            if idx < split_idx and msg.role == ChatRole.TOOL and msg.tool_results:
                compact_results = []
                for tr in msg.tool_results:
                    serialized = json.dumps(tr.content, ensure_ascii=False, default=str) if not isinstance(tr.content, str) else tr.content
                    if len(serialized) > 400:
                        compact_results.append(
                            ToolResult(
                                name=tr.name,
                                id=tr.id,
                                content={"summary": f"Resultado anterior de {tr.name} compactado ({len(serialized)} caracteres)."},
                            )
                        )
                    else:
                        compact_results.append(tr)
                compacted.append(ChatMessage(role=ChatRole.TOOL, content="", tool_results=compact_results))
            else:
                compacted.append(msg)
        return compacted

    def _record_telemetry(self, event: AITelemetryEvent) -> None:
        if self._telemetry is not None:
            try:
                self._telemetry.record(event)
            except Exception:
                pass

    def ask(
        self,
        history: list[ChatMessage],
        user_prompt: str,
        status_callback: Callable[[str], None] | None = None,
    ) -> tuple[AIResponse, list[ChatMessage]]:
        """Processa a consulta do usuário com guardrails multi-turno e ciclo de ferramentas."""
        t0 = time.monotonic()

        if not self.client.is_configured():
            err_resp = AIResponse(
                content="",
                is_success=False,
                error_message="Chave de API não configurada. Informe sua chave em Configurações.",
            )
            return err_resp, history

        # 1. Validação de GuardRails ciente do histórico multi-turno
        guard_result = AIGuardrails.validate_input(user_prompt, history=history)
        if not guard_result.is_safe:
            working_history = list(history)
            working_history.append(ChatMessage(role=ChatRole.USER, content=user_prompt.strip()))
            message_text = guard_result.user_message or ""
            working_history.append(ChatMessage(role=ChatRole.MODEL, content=message_text))
            blocked_response = AIResponse(
                content=message_text,
                is_success=True,
                error_message=None,
            )
            self._record_telemetry(
                AITelemetryEvent(
                    operation="chat",
                    is_success=True,
                    guardrail_blocked=True,
                    guardrail_reason=guard_result.rejection_reason,
                    latency_ms=(time.monotonic() - t0) * 1000.0,
                )
            )
            return blocked_response, working_history

        working_history = list(history)
        working_history.append(ChatMessage(role=ChatRole.USER, content=user_prompt.strip()))

        tools_used: list[str] = []
        total_tokens_in = 0
        total_tokens_out = 0
        fallback_used = False
        last_model_used: str | None = None
        response = AIResponse(content="", is_success=True)

        for turn in range(self.MAX_TOOL_TURNS):
            logger.info("Executando turno %d do copiloto", turn + 1)
            if status_callback:
                status_callback("Analisando consulta..." if turn == 0 else "Consolidando dados coletados...")

            payload_messages = self._compact_history(working_history)
            response = self.client.generate_content(
                messages=payload_messages,
                system_instruction=SYSTEM_PROMPT_FERTIPARTNER_AI,
                tools_declarations=AI_TOOLS_DECLARATIONS,
            )

            if response.tokens_in:
                total_tokens_in += response.tokens_in
            if response.tokens_out:
                total_tokens_out += response.tokens_out
            if response.fallback_triggered:
                fallback_used = True
            if response.model_used:
                last_model_used = response.model_used

            if not response.is_success:
                self._record_telemetry(
                    AITelemetryEvent(
                        operation="chat",
                        is_success=False,
                        model_used=last_model_used,
                        fallback_triggered=fallback_used,
                        tools_used=list(dict.fromkeys(tools_used)),
                        latency_ms=(time.monotonic() - t0) * 1000.0,
                        tokens_in=total_tokens_in or None,
                        tokens_out=total_tokens_out or None,
                        error_type=response.error_message[:100] if response.error_message else "LLM_ERROR",
                    )
                )
                return response, working_history

            if response.tool_calls:
                working_history.append(
                    ChatMessage(
                        role=ChatRole.MODEL,
                        content=response.content,
                        tool_calls=response.tool_calls,
                        raw_parts=response.raw_parts,
                        provider_metadata=response.provider_metadata,
                    )
                )

                tool_results: list[ToolResult] = []
                for tc in response.tool_calls:
                    tools_used.append(tc.name)
                    if status_callback:
                        status_callback(TOOL_HUMAN_LABELS.get(tc.name, f"Consultando {tc.name}..."))
                    exec_result = self._execute_tool(tc.name, tc.args)
                    tool_results.append(ToolResult(name=tc.name, content=exec_result, id=tc.id))

                working_history.append(
                    ChatMessage(
                        role=ChatRole.TOOL,
                        content="",
                        tool_results=tool_results,
                    )
                )
                continue

            unique_tools = list(dict.fromkeys(tools_used))
            final_message = ChatMessage(
                role=ChatRole.MODEL,
                content=response.content,
                tools_used=unique_tools,
                model_used=last_model_used,
            )
            working_history.append(final_message)
            response.tools_used = unique_tools
            response.model_used = last_model_used
            response.fallback_triggered = fallback_used
            response.latency_ms = (time.monotonic() - t0) * 1000.0
            self._record_telemetry(
                AITelemetryEvent(
                    operation="chat",
                    is_success=True,
                    model_used=last_model_used,
                    fallback_triggered=fallback_used,
                    tools_used=unique_tools,
                    latency_ms=response.latency_ms,
                    tokens_in=total_tokens_in or None,
                    tokens_out=total_tokens_out or None,
                )
            )
            return response, working_history

        # Atingiu MAX_TOOL_TURNS: força síntese final sem tools usando os dados já coletados
        if status_callback:
            status_callback("Formulando síntese final com os dados coletados...")

        synthesis_messages = self._compact_history(working_history)
        synthesis_messages.append(
            ChatMessage(
                role=ChatRole.USER,
                content="Com base exclusivamente nos dados já retornados pelas ferramentas acima, apresente a síntese analítica final sem solicitar novas ferramentas.",
            )
        )
        final_resp = self.client.generate_content(
            messages=synthesis_messages,
            system_instruction=SYSTEM_PROMPT_FERTIPARTNER_AI,
            tools_declarations=None,
        )

        unique_tools = list(dict.fromkeys(tools_used))
        final_text = final_resp.content if (final_resp.is_success and final_resp.content) else (
            response.content or "Dados coletados, mas não foi possível consolidar a síntese final."
        )
        final_model = final_resp.model_used or last_model_used
        final_latency = (time.monotonic() - t0) * 1000.0

        working_history.append(
            ChatMessage(
                role=ChatRole.MODEL,
                content=final_text,
                tools_used=unique_tools,
                model_used=final_model,
            )
        )
        self._record_telemetry(
            AITelemetryEvent(
                operation="chat",
                is_success=final_resp.is_success,
                model_used=final_model,
                fallback_triggered=fallback_used or final_resp.fallback_triggered,
                tools_used=unique_tools,
                latency_ms=final_latency,
                tokens_in=(total_tokens_in + (final_resp.tokens_in or 0)) or None,
                tokens_out=(total_tokens_out + (final_resp.tokens_out or 0)) or None,
            )
        )
        return (
            AIResponse(
                content=final_text,
                is_success=True,
                tools_used=unique_tools,
                model_used=final_model,
                fallback_triggered=fallback_used or final_resp.fallback_triggered,
                latency_ms=final_latency,
            ),
            working_history,
        )
