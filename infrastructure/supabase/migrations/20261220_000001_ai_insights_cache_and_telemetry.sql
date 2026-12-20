-- Migration: 20261220_000001_ai_insights_cache_and_telemetry.sql
-- Tabelas de cache persistente de insights de IA e telemetria operacional (P2).

CREATE TABLE IF NOT EXISTS public.ai_insights_cache (
    id BIGSERIAL PRIMARY KEY,
    cache_key VARCHAR(255) NOT NULL UNIQUE,
    insight_type VARCHAR(60) NOT NULL,
    data_version VARCHAR(120),
    payload JSONB NOT NULL,
    model_used VARCHAR(80),
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_ai_insights_cache_expires
    ON public.ai_insights_cache (expires_at);

CREATE TABLE IF NOT EXISTS public.ai_telemetry_logs (
    id BIGSERIAL PRIMARY KEY,
    operation VARCHAR(60) NOT NULL,
    is_success BOOLEAN NOT NULL DEFAULT TRUE,
    model_used VARCHAR(80),
    fallback_triggered BOOLEAN NOT NULL DEFAULT FALSE,
    cache_hit BOOLEAN NOT NULL DEFAULT FALSE,
    guardrail_blocked BOOLEAN NOT NULL DEFAULT FALSE,
    guardrail_reason VARCHAR(80),
    tools_used JSONB NOT NULL DEFAULT '[]'::jsonb,
    latency_ms NUMERIC(12, 2) NOT NULL DEFAULT 0,
    tokens_in INTEGER,
    tokens_out INTEGER,
    error_type VARCHAR(120),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_ai_telemetry_logs_created_at
    ON public.ai_telemetry_logs (created_at DESC);

ALTER TABLE public.ai_insights_cache ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ai_telemetry_logs ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Public read ai_insights_cache" ON public.ai_insights_cache;
CREATE POLICY "Public read ai_insights_cache"
    ON public.ai_insights_cache FOR SELECT
    USING (true);

DROP POLICY IF EXISTS "Public read ai_telemetry_logs" ON public.ai_telemetry_logs;
CREATE POLICY "Public read ai_telemetry_logs"
    ON public.ai_telemetry_logs FOR SELECT
    USING (true);
