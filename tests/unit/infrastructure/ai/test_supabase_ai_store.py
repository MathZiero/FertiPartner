"""Testes unitários rigorosos para InMemoryAIStore e SupabaseAIStore (cache L1/L2 e telemetria)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch
import pytest

from app.domain.ai.entities import AITelemetryEvent
from app.infrastructure.ai.supabase_ai_store import (
    InMemoryAIStore,
    SupabaseAIStore,
    summarize_telemetry_events,
)


class TestInMemoryAIStoreAndSummary:
    def test_ttl_expiration_data_version_mismatch_delete_and_empty_summary(self):
        store = InMemoryAIStore()
        assert store.get("missing") is None
        assert store.get_summary()["total_calls"] == 0
        assert summarize_telemetry_events([])["avg_latency_ms"] is None

        store.set("diag:ureia", {"content": "ok"}, ttl_seconds=60, data_version="v1")
        assert store.get("diag:ureia", expected_data_version="v1") == {"content": "ok"}
        assert store.get("diag:ureia", expected_data_version="v2") is None

        # Expiração por TTL
        store._cache["diag:ureia"]["expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=1)
        assert store.get("diag:ureia") is None

        store.set("diag:map", {"content": "map"}, ttl_seconds=60)
        store.delete("diag:map")
        assert store.get("diag:map") is None

    def test_telemetry_recording_and_aggregated_metrics(self):
        store = InMemoryAIStore()
        store.record(
            AITelemetryEvent(
                operation="copilot_chat",
                is_success=True,
                model_used="gemini-3.5-flash-lite",
                fallback_triggered=False,
                cache_hit=False,
                tools_used=["get_price_trends", "get_data_coverage"],
                latency_ms=420.0,
                tokens_in=100,
                tokens_out=50,
            )
        )
        store.record(
            AITelemetryEvent(
                operation="copilot_chat",
                is_success=False,
                model_used="gemini-3.8-flash",
                fallback_triggered=True,
                cache_hit=False,
                guardrail_blocked=True,
                guardrail_reason="PROMPT_INJECTION_DETECTED",
                latency_ms=10.0,
                tokens_in=0,
                tokens_out=0,
                error_type="GUARDRAIL",
            )
        )

        events = store.get_recent_events(limit=10)
        assert len(events) == 2
        summary = store.get_summary()
        assert summary["total_calls"] == 2
        assert summary["success_rate_pct"] == pytest.approx(50.0)
        assert summary["fallback_rate_pct"] == pytest.approx(50.0)
        assert summary["guardrail_blocks"] == 1
        assert summary["avg_latency_ms"] == pytest.approx(215.0)
        assert summary["total_tokens_in"] == 100
        assert summary["total_tokens_out"] == 50
        assert len(summary["top_tools"]) == 2
        assert len(summary["models_distribution"]) == 2


class TestSupabaseAIStorePersistenceAndFallback:
    def test_default_client_falls_back_from_admin_to_public_to_none(self):
        with patch("app.infrastructure.ai.supabase_ai_store.SupabaseClientManager.get_admin_client", side_effect=RuntimeError("no admin")), \
             patch("app.infrastructure.ai.supabase_ai_store.SupabaseClientManager.get_client", return_value="pub_client"):
            assert SupabaseAIStore._default_client() == "pub_client"

        with patch("app.infrastructure.ai.supabase_ai_store.SupabaseClientManager.get_admin_client", side_effect=RuntimeError("no admin")), \
             patch("app.infrastructure.ai.supabase_ai_store.SupabaseClientManager.get_client", side_effect=RuntimeError("no public")):
            assert SupabaseAIStore._default_client() is None

    def test_l2_supabase_get_valid_expired_version_mismatch_and_db_error(self):
        mock_client = MagicMock()
        future_iso = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        past_iso = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()

        # 1. Hit no L2 Supabase -> preenche L1 em memória
        mock_client.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(
            data=[{"payload": {"content": "do_banco"}, "data_version": "v10", "expires_at": future_iso}]
        )
        store = SupabaseAIStore(client_factory=lambda: mock_client)
        assert store.get("diag:ureia", expected_data_version="v10") == {"content": "do_banco"}
        # Segundo get vem direto da memória L1 sem consultar o banco novamente
        assert mock_client.table.call_count == 1
        assert store.get("diag:ureia", expected_data_version="v10") == {"content": "do_banco"}
        assert mock_client.table.call_count == 1

        # 2. Registro expirado no L2 -> retorna None
        mock_client.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(
            data=[{"payload": {"content": "expirado"}, "data_version": "v10", "expires_at": past_iso}]
        )
        store2 = SupabaseAIStore(client_factory=lambda: mock_client)
        assert store2.get("diag:expirado") is None

        # 3. Versão divergente no L2 -> retorna None
        mock_client.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(
            data=[{"payload": {"content": "velho"}, "data_version": "v1", "expires_at": future_iso}]
        )
        assert store2.get("diag:velho", expected_data_version="v2") is None

        # 4. Exceção PostgREST -> degrada para None sem lançar erro
        mock_client.table.side_effect = RuntimeError("table ai_insights_cache missing")
        assert store2.get("diag:erro") is None

    def test_set_delete_record_and_recent_events_with_db_and_offline_fallback(self):
        mock_client = MagicMock()
        mock_client.table.return_value.select.return_value.order.return_value.limit.return_value.execute.return_value = MagicMock(
            data=[{"operation": "product_diagnostic", "is_success": True, "latency_ms": 120.0}]
        )

        store = SupabaseAIStore(client_factory=lambda: mock_client)
        store.set("product_diagnostic:ureia", {"content": "ok", "model_used": "gemini-3.5-flash-lite"}, data_version="v1")

        upsert_args = mock_client.table.return_value.upsert.call_args[0][0]
        assert upsert_args["cache_key"] == "product_diagnostic:ureia"
        assert upsert_args["insight_type"] == "product_diagnostic"
        assert upsert_args["model_used"] == "gemini-3.5-flash-lite"

        store.delete("product_diagnostic:ureia")
        assert store.get("product_diagnostic:ureia") is None

        ev = AITelemetryEvent(operation="product_diagnostic", is_success=True, latency_ms=120.0)
        store.record(ev)
        mock_client.table.return_value.insert.assert_called_once()

        assert store.get_summary()["total_calls"] == 1

        # Modo sem cliente ou erro no banco -> usa fallback em memória sem perder telemetria
        offline_store = SupabaseAIStore(client_factory=lambda: None)
        offline_store.set("briefing:weekly", {"content": "local"})
        offline_store.record(ev)
        assert offline_store.get("briefing:weekly") == {"content": "local"}
        assert len(offline_store.get_recent_events()) == 1
        offline_store.delete("briefing:weekly")
        assert offline_store.get("briefing:weekly") is None
