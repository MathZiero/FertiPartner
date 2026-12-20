# Visão Geral da Arquitetura — FertiPartner

O **FertiPartner** é uma plataforma web de inteligência de mercado de fertilizantes publicada em [https://fertipartner.streamlit.app](https://fertipartner.streamlit.app), construída sob **Clean Architecture**, **Quarta Forma Normal (4NF)** no Supabase (PostgreSQL) e um subsistema de IA agnóstico de provedor (`FertiPartner.AI`).

---

## 1. Fluxo End-to-End de Dados e Inteligência

```text
FONTES OFICIAIS & RSS (Comex Stat, UN Comtrade, FAOSTAT, FRED, World Bank, Google News)
        │
        ▼
COLETORES RESILIENTES (scripts/smart_collect.py • GitHub Actions diário 08:00 UTC)
        │
        ▼
CAMADA RAW SANITIZADA (public.raw_data • SHA-256 + upsert por source_id/endpoint_url)
        │
        ▼
VALIDAÇÃO, PADRONIZAÇÃO & 4NF (Supabase PostgreSQL + RLS)
        ├── Tabelas de Fatos (trade_records, production_records, price_records,
        │                     brazil_trade_details, consumption_records, country_indicators)
        ├── Views Analíticas (v_fertilizer_profiles, v_global_production_rankings,
        │                     v_bilateral_trade_flows, v_brazil_external_dependency,
        │                     v_price_benchmark_trends, v_data_consistency_matrix)
        └── Governança & IA (data_collection_runs, ai_insights_cache, ai_telemetry_logs)
        │
        ▼
DOMÍNIO & APLICAÇÃO (domain/analytics, domain/news, domain/ai,
                     MarketQueryService, NewsQueryService, FertiPartnerAIOrchestrator)
        │
        ▼
APRESENTAÇÃO STREAMLIT (Visão Geral, Catálogo de 13 Fertilizantes, Inteligência e Infraestrutura)
```

---

## 2. Organização em Clean Architecture

- **`src/app/domain/`**: entidades, catálogo agronômico, regras puras de mercado/comparativos (`analytics/`), categorização e sentimento de notícias (`news/`), credenciais seguras (`SecretApiKey`), `AIGuardrails` multi-turno e `Ports` (`Protocols`). Sem dependências de infraestrutura ou UI.
- **`src/app/application/`**: casos de uso e serviços compartilhados (`MarketQueryService`, `NewsQueryService`, `FertiPartnerAIOrchestrator`, `ToolRegistry`, `ProductDiagnosticUseCase`, `ExecutiveBriefingUseCase`, `SessionRateLimiter`). Depende exclusivamente de `domain/`.
- **`src/app/infrastructure/`**: coletores externos (`collectors/`), cliente HTTP resiliente (`http/`), acesso Supabase paginado (`supabase/market_repository.py`), cliente RSS (`news/google_news_rss_client.py`), adaptador LLM (`ai/gemini_client.py`) e armazenamento de cache/telemetria (`ai/supabase_ai_store.py`).
- **`src/app/presentation/streamlit/`**: views limpas, ponte de secrets (`secrets_bridge.py`) e adaptadores finos de cache (`@st.cache_data` / `@st.cache_resource`), sem regras de negócio no front-end.

---

## 3. Política de Dados Reais

A plataforma opera **exclusivamente com dados reais** persistidos no Supabase e feeds RSS ativos. Quando não há cobertura real para determinado produto, período ou tabela, a interface e as ferramentas de IA informam explicitamente **"Dados insuficientes"**, sem recorrer a dados sintéticos ou interpolados.

---

## 4. Documentos Relacionados

- [Arquitetura Detalhada e Fontes Integradas](./architecture.md)
- [Modelo de Dados Relacional (4NF)](./data-model.md)
- [Diretrizes e Boas Práticas de APIs Externas](./external-apis-best-practices.md)
- [ADR-0001 — Arquitetura de Dados 4NF no Supabase](./decisions/0001-supabase-4nf-data-architecture.md)
