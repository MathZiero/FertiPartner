# Modelo de Dados Relacional — FertiPartner (4ª Forma Normal - 4NF)

Este documento descreve a modelagem formal do banco de dados relacional do **FertiPartner** implementado no **Supabase (PostgreSQL)**, atendendo rigorosamente à **Quarta Forma Normal (4NF)** e integrando os requisitos de dados (RD01 a RD09), rastreabilidade, preservação de unidades reais e governança de IA.

Para o histórico e justificativas formais das decisões iniciais, consulte o [ADR-0001](./decisions/0001-supabase-4nf-data-architecture.md).

---

## 1. Princípios da 4ª Forma Normal no Domínio

Uma relação está na **4ª Forma Normal (4NF)** se estiver na Forma Normal de Boyce-Codd (BCNF) e todas as Dependências Multivaloradas (MVDs) não-triviais $X \twoheadrightarrow Y$ forem tais que $X$ é uma superchave da relação.

### Decomposições de MVDs Realizadas:
1. **Composição Nutricional e Sinônimos:** isolados em `fertilizer_nutrients` e `fertilizer_synonyms`.
2. **Classificações Tarifárias (HS, NCM, CPC, FAO_ITEM):** isoladas em `fertilizer_classifications`.
3. **Mapeamento de Países por Fonte:** separados em `country_aliases` e `country_source_codes`.
4. **Comércio Internacional e Aduana Brasileira:** dimensões subnacionais brasileiras (UF, modal, URF, frete e seguro) segregadas em `brazil_trade_details`.
5. **Mercados de Referência de Preço:** hubs/séries dissociados das observações em `price_markets` e `price_records`.

---

## 2. Diagrama Entidade-Relacionamento (ERD)

```mermaid
erDiagram
    FERTILIZER_CATEGORIES ||--o{ FERTILIZERS : categorizes
    FERTILIZERS ||--o{ FERTILIZER_NUTRIENTS : contains
    FERTILIZERS ||--o{ FERTILIZER_SYNONYMS : named_as
    FERTILIZERS ||--o{ FERTILIZER_CLASSIFICATIONS : classified_by

    REGIONS ||--o{ REGIONS : contains_subregion
    REGIONS ||--o{ COUNTRIES : encompasses
    COUNTRIES ||--o{ COUNTRY_ALIASES : aliased_as
    COUNTRIES ||--o{ COUNTRY_SOURCE_CODES : mapped_to

    DATA_ORGANIZATIONS ||--o{ DATA_SOURCES : maintains
    DATA_SOURCES ||--o{ DATA_COLLECTION_RUNS : logs
    DATA_SOURCES ||--o{ RAW_DATA : ingests
    DATA_COLLECTION_RUNS ||--o{ RAW_DATA : tracks

    FERTILIZERS ||--o{ PRODUCTION_RECORDS : produced
    COUNTRIES ||--o{ PRODUCTION_RECORDS : located_in
    DATA_SOURCES ||--o{ PRODUCTION_RECORDS : sourced_from

    FERTILIZERS ||--o{ TRADE_RECORDS : traded
    COUNTRIES ||--o{ TRADE_RECORDS : exported_by
    COUNTRIES ||--o{ TRADE_RECORDS : imported_by
    DATA_SOURCES ||--o{ TRADE_RECORDS : sourced_from
    TRADE_RECORDS ||--o| BRAZIL_TRADE_DETAILS : specifies_brazil

    FERTILIZERS ||--o{ PRICE_RECORDS : priced
    PRICE_MARKETS ||--o{ PRICE_RECORDS : benchmarked_at
    DATA_SOURCES ||--o{ PRICE_RECORDS : sourced_from

    FERTILIZERS ||--o{ CONSUMPTION_RECORDS : consumed
    COUNTRIES ||--o{ CONSUMPTION_RECORDS : used_in
    DATA_SOURCES ||--o{ CONSUMPTION_RECORDS : sourced_from

    COUNTRIES ||--o{ COUNTRY_INDICATORS : measures
    DATA_SOURCES ||--o{ COUNTRY_INDICATORS : sourced_from

    AI_INSIGHTS_CACHE {
        bigint id PK
        varchar cache_key UK
        varchar insight_type
        varchar data_version
        jsonb payload
        timestamptz expires_at
    }

    AI_TELEMETRY_LOGS {
        bigint id PK
        varchar operation
        boolean is_success
        varchar model_used
        boolean fallback_triggered
        boolean cache_hit
        boolean guardrail_blocked
        numeric latency_ms
        timestamptz created_at
    }
```

---

## 3. Dicionário de Tabelas e Entidades

### 3.1. Núcleo de Fertilizantes e Composição
- **`fertilizer_categories`**: macrocategorias agronômicas (`NITROGENOUS`, `PHOSPHATIC`, `POTASSIC`, `SECONDARY`, `MICRONUTRIENT`).
- **`fertilizers`**: entidade central (`id`, `slug`, `canonical_name`, `category_id`, `cas_rn`, `chemical_formula`, `description`, `is_active`).
- **`fertilizer_nutrients`**: garantias nutricionais (`N`, `P2O5`, `K2O`, `S`, etc.) em 4NF.
- **`fertilizer_synonyms`**: sinônimos comerciais/idiomas com `UNIQUE(fertilizer_id, synonym_name)`.
- **`fertilizer_classifications`**: códigos `HS6`, `NCM8`, `CPC`, `CAS`, `FAO_ITEM` com `UNIQUE(classification_system, classification_code, fertilizer_id)`.

### 3.2. Geografia e Unidades
- **`regions`**, **`countries`** (ISO 3166-1 `iso2`, `iso3`, `numeric_code`), **`country_aliases`**, **`country_source_codes`**.
- **`currencies`**: `USD`, `BRL`, `EUR`, `CNY`.
- **`measurement_units`**:
  - Unidades de massa/volume: `MT` (tonelada métrica), `KG`, `SHORT_TON`, `LITER`.
  - Unidades não-MT preservadas pela migração `20261219_000001_fred_units_and_price_view.sql`:
    - `INDEX_PTS` (`unit_type = 'INDEX'`, `to_metric_tons_factor = NULL`) — Índices FRED PPI Base 100.
    - `MMBTU` (`unit_type = 'ENERGY'`, `to_metric_tons_factor = NULL`) — Gás Natural Henry Hub (`USD/MMBtu`).

### 3.3. Rastreabilidade, Camada Raw e Governança
- **`data_organizations`** e **`data_sources`**: cadastro oficial de provedores (`FAO`, `UN`, `MDIC`, `FRED`, `WORLD_BANK`, etc.).
- **`data_collection_runs`**: trilha de auditoria de cada execução (`status`, `records_fetched`, `records_inserted`, `started_at`, `finished_at`, `error_message`, `metadata`).
- **`raw_data`**: payloads brutos sanitizados (chaves voláteis removidas antes do hash SHA-256), com semântica canônica de **1 registro por `(source_id, endpoint_url)`** atualizado in-place para evitar órfãos e crescimento descontrolado de disco.

### 3.4. Tabelas de Fatos em 4NF
- **`production_records`**: produção por fertilizante, país, período (`period_start_date`, `period_type`), quantidade padronizada (`standard_quantity_mt`) e fonte.
- **`trade_records`**: fluxos bilaterais (`IMPORT`, `EXPORT`), exportador, importador, período, volume (`standard_quantity_mt`), valor (`standard_value_usd`) e incoterm.
- **`brazil_trade_details`**: extensão 1:1 de `trade_records` com `ncm_code`, `brazilian_state_uf`, `transport_mode`, `entry_exit_urf`, frete e seguro.
- **`price_markets`**: benchmarks e mercados de referência (`BALTIC_UREA_FOB`, `US_GULF_UREA_FOB`, `BRAZIL_UREA_CFR`, `US_HENRY_HUB_GAS`, `US_PPI_NITROGEN`, `US_PPI_PHOSPHATE`, `US_PPI_MAP`, `US_PPI_SSP`, etc.).
- **`price_records`**: observações temporais preservando `original_price` e `original_unit_code`. A coluna `standard_price_usd_per_mt` é **NULLABLE** (migração `20261219_000001_fred_units_and_price_view.sql`): preenchida apenas para registros fisicamente em massa (`MT`/`KG`/`SHORT_TON`) e mantida `NULL` para índices (`INDEX_PTS`) e energia (`MMBTU`), respeitando RN02 e RN03.
- **`consumption_records`**: consumo agrícola/industrial padronizado em MT.
- **`country_indicators`**: indicadores contínuos por país e ano (ex.: World Bank `AG.CON.FERT.ZS` em `KG_PER_HA` e `AG.CON.FERT.PT.ZS` em `PERCENT`).

### 3.5. Tabelas de Cache e Telemetria de IA (Migração `20261220_000001`)
- **`ai_insights_cache`**: cache persistente de diagnósticos por produto e briefings semanais (`cache_key` único, `insight_type`, `data_version` vinculada à última coleta, `payload` JSONB, `model_used`, `expires_at`).
- **`ai_telemetry_logs`**: trilha operacional de chamadas do `FertiPartner.AI` (`operation`, `is_success`, `model_used`, `fallback_triggered`, `cache_hit`, `guardrail_blocked`, `guardrail_reason`, `tools_used`, `latency_ms`, `tokens_in`, `tokens_out`, `error_type`).

---

## 4. Views Analíticas

Todas as views utilizam `WITH (security_invoker = true)`:

1. **`v_fertilizer_profiles`**: catálogo consolidado com composição nutricional, sinônimos e códigos tarifários.
2. **`v_global_production_rankings`**: produção por fertilizante/país/ano com ranking e market share global (%).
3. **`v_bilateral_trade_flows`**: fluxos bilaterais agregados por ano, produto, tipo de fluxo, exportador e importador.
4. **`v_brazil_external_dependency`**: consumo aparente e dependência externa brasileira com proteção contra assimetria temporal (`data_status`: `CONSOLIDATED`, `PENDING_PRODUCTION`, `PENDING_TRADE`, `INSUFFICIENT_DATA`; mantém `apparent_consumption_mt` e `external_dependency_pct` como `NULL` quando a produção anual está pendente).
5. **`v_price_benchmark_trends`**: séries de preços e índices preservando `original_price` e `original_unit_code`, com variação MoM (%) e média móvel 3M particionadas por `(fertilizer_id, benchmark_id, price_type, original_unit_code)` para nunca misturar unidades distintas.
6. **`v_data_consistency_matrix`**: matriz de pareamento temporal (`ref_year × fertilizer_id`) entre comércio, produção e preços para o mapa de cobertura em **Infraestrutura > Cobertura do Banco**.

---

## 5. Segurança (Row Level Security — RLS)

- **Leitura pública (`anon` e `authenticated`):** liberada em todas as tabelas de catálogo, fatos, views analíticas e tabelas `ai_insights_cache` / `ai_telemetry_logs`.
- **Leitura restrita (`authenticated` e `service_role`):** `raw_data` e `data_collection_runs`.
- **Escrita (`INSERT`/`UPDATE`/`DELETE`):** restrita exclusivamente à role `service_role`.
