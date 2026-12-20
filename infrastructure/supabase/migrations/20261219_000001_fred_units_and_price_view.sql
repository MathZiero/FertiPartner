-- ==============================================================================
-- Migration: 20261219_000001_fred_units_and_price_view.sql
-- Description: Preservação rigorosa de unidades e frequências em price_records (FRED)
-- 1. Adiciona tipos de unidade INDEX e ENERGY e códigos INDEX_PTS / MMBTU.
-- 2. Cadastra price_markets dedicados (9..12) para índices PPI (Nitrogenados, Fosfatados, MAP, SSP).
-- 3. Permite price_type = 'PPI_INDEX' e standard_price_usd_per_mt NULL para séries não-USD/MT.
-- 4. Corrige registros históricos do FRED (source_id=7) gravados indevidamente como MT/USD.
-- 5. Atualiza v_price_benchmark_trends particionando por unidade/tipo e expondo metadados reais.
-- ==============================================================================

-- 1. Atualizar CHECK de unit_type em public.measurement_units
DO $$
DECLARE
    con_name text;
BEGIN
    FOR con_name IN
        SELECT c.conname
        FROM pg_constraint c
        JOIN pg_class t ON c.conrelid = t.oid
        JOIN pg_namespace n ON t.relnamespace = n.oid
        WHERE n.nspname = 'public'
          AND t.relname = 'measurement_units'
          AND c.contype = 'c'
          AND pg_get_constraintdef(c.oid) ILIKE '%unit_type%'
    LOOP
        EXECUTE format('ALTER TABLE public.measurement_units DROP CONSTRAINT %I', con_name);
    END LOOP;
END;
$$;

ALTER TABLE public.measurement_units
    ADD CONSTRAINT chk_measurement_units_unit_type
    CHECK (unit_type IN ('MASS', 'VOLUME', 'NUTRIENT_MASS', 'COUNT', 'INDEX', 'ENERGY'));

INSERT INTO public.measurement_units (code, name, unit_type, to_metric_tons_factor, is_standard_unit) VALUES
('INDEX_PTS', 'Índice PPI (Base 100)', 'INDEX', 0.00000000, FALSE),
('MMBTU', 'Milhão de BTU (Energia)', 'ENERGY', 0.00000000, FALSE)
ON CONFLICT (code) DO NOTHING;

-- 2. Novos benchmarks dedicados para séries PPI (evita rotular MAP/SSP como DAP FOB)
INSERT INTO public.price_markets (id, code, name, hub_port_name, incoterm) VALUES
(9, 'US_PPI_NITROGEN', 'Índice PPI EUA — Fertilizantes Nitrogenados', 'EUA (BLS/FRED)', 'FOB'),
(10, 'US_PPI_PHOSPHATE', 'Índice PPI EUA — Fertilizantes Fosfatados', 'EUA (BLS/FRED)', 'FOB'),
(11, 'US_PPI_MAP', 'Índice PPI EUA — Fosfatos de Amônio (MAP)', 'EUA (BLS/FRED)', 'FOB'),
(12, 'US_PPI_SSP', 'Índice PPI EUA — Superfosfatos (SSP/TSP)', 'EUA (BLS/FRED)', 'FOB')
ON CONFLICT (code) DO NOTHING;

SELECT setval('public.price_markets_id_seq', (SELECT COALESCE(MAX(id), 1) FROM public.price_markets));

-- 3. Atualizar constraints de public.price_records (PPI_INDEX + standard_price_usd_per_mt nullable)
DO $$
DECLARE
    con_name text;
BEGIN
    FOR con_name IN
        SELECT c.conname
        FROM pg_constraint c
        JOIN pg_class t ON c.conrelid = t.oid
        JOIN pg_namespace n ON t.relnamespace = n.oid
        WHERE n.nspname = 'public'
          AND t.relname = 'price_records'
          AND c.contype = 'c'
          AND (
              pg_get_constraintdef(c.oid) ILIKE '%price_type%'
              OR pg_get_constraintdef(c.oid) ILIKE '%standard_price_usd_per_mt%'
          )
    LOOP
        EXECUTE format('ALTER TABLE public.price_records DROP CONSTRAINT %I', con_name);
    END LOOP;
END;
$$;

ALTER TABLE public.price_records
    ALTER COLUMN standard_price_usd_per_mt DROP NOT NULL;

ALTER TABLE public.price_records
    ADD CONSTRAINT chk_price_records_price_type
    CHECK (price_type IN ('SPOT', 'BENCHMARK', 'CONTRACT', 'PPI_INDEX'));

ALTER TABLE public.price_records
    ADD CONSTRAINT chk_price_records_standard_price_nonneg
    CHECK (standard_price_usd_per_mt IS NULL OR standard_price_usd_per_mt >= 0);

-- 4. Reparar registros históricos do FRED gravados erroneamente como MT/USD
UPDATE public.price_records
SET
    original_unit_code = 'MMBTU',
    frequency = 'DAILY',
    standard_price_usd_per_mt = NULL
WHERE source_id = 7
  AND benchmark_id = 8
  AND original_unit_code = 'MT';

UPDATE public.price_records
SET
    original_unit_code = 'INDEX_PTS',
    standard_price_usd_per_mt = NULL
WHERE source_id = 7
  AND benchmark_id <> 8
  AND original_unit_code = 'MT';

-- 5. Recriar v_price_benchmark_trends (novas colunas ao final para compatibilidade com CREATE OR REPLACE VIEW)
CREATE OR REPLACE VIEW public.v_price_benchmark_trends
WITH (security_invoker = true) AS
SELECT
    pr.fertilizer_id,
    f.canonical_name AS fertilizer_name,
    pr.benchmark_id,
    pm.name AS benchmark_name,
    pm.hub_port_name,
    pm.incoterm,
    pr.price_date,
    pr.standard_price_usd_per_mt,
    LAG(COALESCE(pr.standard_price_usd_per_mt, pr.original_price), 1) OVER (
        PARTITION BY pr.fertilizer_id, pr.benchmark_id, pr.price_type, pr.original_unit_code
        ORDER BY pr.price_date
    ) AS prev_price_usd_per_mt,
    ROUND(
        (
            (
                COALESCE(pr.standard_price_usd_per_mt, pr.original_price)
                - LAG(COALESCE(pr.standard_price_usd_per_mt, pr.original_price), 1) OVER (
                    PARTITION BY pr.fertilizer_id, pr.benchmark_id, pr.price_type, pr.original_unit_code
                    ORDER BY pr.price_date
                )
            )
            / NULLIF(
                LAG(COALESCE(pr.standard_price_usd_per_mt, pr.original_price), 1) OVER (
                    PARTITION BY pr.fertilizer_id, pr.benchmark_id, pr.price_type, pr.original_unit_code
                    ORDER BY pr.price_date
                ),
                0
            )
        ) * 100,
        2
    ) AS month_over_month_pct_change,
    ROUND(
        AVG(COALESCE(pr.standard_price_usd_per_mt, pr.original_price)) OVER (
            PARTITION BY pr.fertilizer_id, pr.benchmark_id, pr.price_type, pr.original_unit_code
            ORDER BY pr.price_date
            ROWS BETWEEN 2 PRECEDING AND CURRENT ROW
        ),
        2
    ) AS moving_avg_3m_usd,
    pr.original_price,
    pr.currency_code,
    pr.original_unit_code,
    pr.frequency,
    pr.price_type,
    pr.source_id
FROM public.price_records pr
JOIN public.fertilizers f ON pr.fertilizer_id = f.id
JOIN public.price_markets pm ON pr.benchmark_id = pm.id;

GRANT SELECT ON public.v_price_benchmark_trends TO anon, authenticated, service_role;
