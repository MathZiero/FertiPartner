"""Armazenamento persistente (Supabase) com fallback em memória para cache e telemetria de IA."""

from __future__ import annotations

from collections import Counter, deque
from datetime import datetime, timedelta, timezone
import logging
from typing import Any, Callable, cast

from app.domain.ai.entities import AITelemetryEvent
from app.infrastructure.supabase.client import SupabaseClientManager

logger = logging.getLogger(__name__)


class InMemoryAIStore:
    """Implementação leve em memória de AICachePort e AITelemetryPort para testes e fallback."""

    def __init__(self, max_events: int = 500) -> None:
        self._cache: dict[str, dict[str, Any]] = {}
        self._events: deque[dict[str, Any]] = deque(maxlen=max_events)

    def get(self, cache_key: str, expected_data_version: str | None = None) -> dict[str, Any] | None:
        entry = self._cache.get(cache_key)
        if not entry:
            return None
        expires_at: datetime = entry["expires_at"]
        if datetime.now(timezone.utc) >= expires_at:
            self._cache.pop(cache_key, None)
            return None
        if expected_data_version and entry.get("data_version") != expected_data_version:
            return None
        return entry["payload"]

    def set(
        self,
        cache_key: str,
        payload: dict[str, Any],
        ttl_seconds: int = 86400,
        data_version: str | None = None,
    ) -> None:
        self._cache[cache_key] = {
            "payload": payload,
            "data_version": data_version,
            "expires_at": datetime.now(timezone.utc) + timedelta(seconds=max(1, ttl_seconds)),
        }

    def delete(self, cache_key: str) -> None:
        self._cache.pop(cache_key, None)

    def record(self, event: AITelemetryEvent) -> None:
        self._events.appendleft({
            "operation": event.operation,
            "is_success": event.is_success,
            "model_used": event.model_used,
            "fallback_triggered": event.fallback_triggered,
            "cache_hit": event.cache_hit,
            "guardrail_blocked": event.guardrail_blocked,
            "guardrail_reason": event.guardrail_reason,
            "tools_used": list(event.tools_used),
            "latency_ms": round(float(event.latency_ms), 2),
            "tokens_in": event.tokens_in,
            "tokens_out": event.tokens_out,
            "error_type": event.error_type,
            "created_at": event.created_at.isoformat(),
        })

    def get_recent_events(self, limit: int = 100) -> list[dict[str, Any]]:
        return list(self._events)[:limit]

    def get_summary(self) -> dict[str, Any]:
        return summarize_telemetry_events(list(self._events))


def summarize_telemetry_events(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Calcula métricas agregadas de observabilidade de IA a partir de eventos registrados."""
    total = len(events)
    if total == 0:
        return {
            "total_calls": 0,
            "success_rate_pct": None,
            "fallback_rate_pct": None,
            "cache_hit_rate_pct": None,
            "guardrail_blocks": 0,
            "avg_latency_ms": None,
            "total_tokens_in": 0,
            "total_tokens_out": 0,
            "top_tools": [],
            "models_distribution": [],
        }

    success_cnt = sum(1 for e in events if e.get("is_success"))
    fallback_cnt = sum(1 for e in events if e.get("fallback_triggered"))
    cache_cnt = sum(1 for e in events if e.get("cache_hit"))
    guardrail_cnt = sum(1 for e in events if e.get("guardrail_blocked"))
    latencies = [float(e.get("latency_ms", 0.0) or 0.0) for e in events if e.get("latency_ms") is not None]
    tokens_in = sum(int(e.get("tokens_in") or 0) for e in events)
    tokens_out = sum(int(e.get("tokens_out") or 0) for e in events)

    tool_counter: Counter[str] = Counter()
    model_counter: Counter[str] = Counter()
    for e in events:
        for t in (e.get("tools_used") or []):
            tool_counter[str(t)] += 1
        if e.get("model_used"):
            model_counter[str(e["model_used"])] += 1

    return {
        "total_calls": total,
        "success_rate_pct": round(success_cnt / total * 100.0, 1),
        "fallback_rate_pct": round(fallback_cnt / total * 100.0, 1),
        "cache_hit_rate_pct": round(cache_cnt / total * 100.0, 1),
        "guardrail_blocks": guardrail_cnt,
        "avg_latency_ms": round(sum(latencies) / len(latencies), 1) if latencies else None,
        "total_tokens_in": tokens_in,
        "total_tokens_out": tokens_out,
        "top_tools": [{"tool": k, "count": v} for k, v in tool_counter.most_common(10)],
        "models_distribution": [{"model": k, "count": v} for k, v in model_counter.most_common(10)],
    }


class SupabaseAIStore:
    """Persistência de cache e telemetria de IA no Supabase com fallback automático em memória."""

    def __init__(
        self,
        client_factory: Callable[[], Any] | None = None,
        fallback_store: InMemoryAIStore | None = None,
    ) -> None:
        self._client_factory = client_factory or self._default_client
        self._fallback = fallback_store or InMemoryAIStore()

    @staticmethod
    def _default_client() -> Any:
        try:
            return SupabaseClientManager.get_admin_client()
        except Exception:
            try:
                return SupabaseClientManager.get_client()
            except Exception:
                return None

    def get(self, cache_key: str, expected_data_version: str | None = None) -> dict[str, Any] | None:
        cached_mem = self._fallback.get(cache_key, expected_data_version=expected_data_version)
        if cached_mem is not None:
            return cached_mem

        client = self._client_factory()
        if not client:
            return None
        try:
            res = (
                client.table("ai_insights_cache")
                .select("payload, data_version, expires_at")
                .eq("cache_key", cache_key)
                .limit(1)
                .execute()
            )
            rows = cast(list[dict[str, Any]], res.data or [])
            if not rows:
                return None
            row = rows[0]
            expires_raw = row.get("expires_at")
            if expires_raw:
                exp_dt = datetime.fromisoformat(str(expires_raw).replace("Z", "+00:00"))
                if datetime.now(timezone.utc) >= exp_dt:
                    return None
            if expected_data_version and row.get("data_version") != expected_data_version:
                return None
            payload = row.get("payload")
            if isinstance(payload, dict):
                self._fallback.set(cache_key, payload, ttl_seconds=600, data_version=row.get("data_version"))
                return payload
        except Exception as exc:
            logger.debug("Fallback em memória para ai_insights_cache.get (%s).", exc)
        return None

    def set(
        self,
        cache_key: str,
        payload: dict[str, Any],
        ttl_seconds: int = 86400,
        data_version: str | None = None,
    ) -> None:
        self._fallback.set(cache_key, payload, ttl_seconds=ttl_seconds, data_version=data_version)
        client = self._client_factory()
        if not client:
            return
        try:
            expires_at = (datetime.now(timezone.utc) + timedelta(seconds=max(1, ttl_seconds))).isoformat()
            insight_type = cache_key.split(":", 1)[0] if ":" in cache_key else "general"
            client.table("ai_insights_cache").upsert(
                {
                    "cache_key": cache_key,
                    "insight_type": insight_type,
                    "data_version": data_version,
                    "payload": payload,
                    "model_used": payload.get("model_used"),
                    "expires_at": expires_at,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                },
                on_conflict="cache_key",
            ).execute()
        except Exception as exc:
            logger.debug("Persistência de ai_insights_cache ignorada (usando memória): %s", exc)

    def delete(self, cache_key: str) -> None:
        self._fallback.delete(cache_key)
        client = self._client_factory()
        if not client:
            return
        try:
            client.table("ai_insights_cache").delete().eq("cache_key", cache_key).execute()
        except Exception as exc:
            logger.debug("Delete em ai_insights_cache ignorado: %s", exc)

    def record(self, event: AITelemetryEvent) -> None:
        self._fallback.record(event)
        client = self._client_factory()
        if not client:
            return
        try:
            client.table("ai_telemetry_logs").insert({
                "operation": event.operation,
                "is_success": event.is_success,
                "model_used": event.model_used,
                "fallback_triggered": event.fallback_triggered,
                "cache_hit": event.cache_hit,
                "guardrail_blocked": event.guardrail_blocked,
                "guardrail_reason": event.guardrail_reason,
                "tools_used": list(event.tools_used),
                "latency_ms": round(float(event.latency_ms), 2),
                "tokens_in": event.tokens_in,
                "tokens_out": event.tokens_out,
                "error_type": event.error_type,
                "created_at": event.created_at.isoformat(),
            }).execute()
        except Exception as exc:
            logger.debug("Persistência de ai_telemetry_logs ignorada (usando memória): %s", exc)

    def get_recent_events(self, limit: int = 100) -> list[dict[str, Any]]:
        client = self._client_factory()
        if client:
            try:
                res = (
                    client.table("ai_telemetry_logs")
                    .select("*")
                    .order("created_at", desc=True)
                    .limit(limit)
                    .execute()
                )
                rows = cast(list[dict[str, Any]], res.data or [])
                if rows:
                    return rows
            except Exception as exc:
                logger.debug("Leitura de ai_telemetry_logs usou fallback em memória: %s", exc)
        return self._fallback.get_recent_events(limit=limit)

    def get_summary(self) -> dict[str, Any]:
        events = self.get_recent_events(limit=300)
        return summarize_telemetry_events(events)
