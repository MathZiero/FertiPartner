"""Entidades de domínio agnósticas de provedor para o FertiPartner.AI."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class ChatRole(str, Enum):
    """Papel de cada interlocutor na conversa."""

    USER = "user"
    MODEL = "model"
    SYSTEM = "system"
    TOOL = "tool"


@dataclass
class ToolCall:
    """Intenção de chamada de função emitida pela LLM."""

    name: str
    args: dict[str, Any]
    id: str | None = None
    thought_signature: str | None = None
    provider_metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ToolResult:
    """Resultado da execução de uma ferramenta retornado para a LLM."""

    name: str
    content: dict[str, Any] | list[Any] | str
    id: str | None = None


@dataclass
class ChatMessage:
    """Mensagem individual no histórico da sessão."""

    role: ChatRole
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_results: list[ToolResult] = field(default_factory=list)
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    raw_parts: list[dict[str, Any]] = field(default_factory=list)
    provider_metadata: dict[str, Any] = field(default_factory=dict)
    tools_used: list[str] = field(default_factory=list)
    model_used: str | None = None


@dataclass
class AIResponse:
    """Resposta estruturada gerada por um gateway de IA."""

    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    is_success: bool = True
    error_message: str | None = None
    finish_reason: str | None = None
    tools_used: list[str] = field(default_factory=list)
    raw_parts: list[dict[str, Any]] = field(default_factory=list)
    provider_metadata: dict[str, Any] = field(default_factory=dict)
    model_used: str | None = None
    fallback_triggered: bool = False
    tokens_in: int | None = None
    tokens_out: int | None = None
    latency_ms: float | None = None
    cache_hit: bool = False
    structured_data: dict[str, Any] | None = None


@dataclass
class AITelemetryEvent:
    """Evento de telemetria para monitoramento de desempenho, custos e segurança de IA."""

    operation: str
    is_success: bool
    model_used: str | None = None
    fallback_triggered: bool = False
    cache_hit: bool = False
    guardrail_blocked: bool = False
    guardrail_reason: str | None = None
    tools_used: list[str] = field(default_factory=list)
    latency_ms: float = 0.0
    tokens_in: int | None = None
    tokens_out: int | None = None
    error_type: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class StructuredDiagnostic:
    """Contrato estruturado para Diagnóstico Estratégico de Fertilizante."""

    fertilizer_name: str
    risk_level: str
    price_outlook: str
    supply_dependency: str
    agronomic_logistics_alert: str
    data_gaps: list[str] = field(default_factory=list)
    sources_used: list[str] = field(default_factory=list)


@dataclass
class StructuredWeeklyBriefing:
    """Contrato estruturado para Briefing Semanal de Mercado."""

    reference_date: str
    past_week_summary: str
    logistics_highlight: str
    prices_demand_highlight: str
    geopolitics_highlight: str
    next_week_outlook: str
    actionable_watchpoints: list[str] = field(default_factory=list)
    data_gaps: list[str] = field(default_factory=list)
