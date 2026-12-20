# Arquitetura do Sistema — FertiPartner

Este documento descreve a arquitetura operacional implementada no **FertiPartner**, cobrindo camadas de software, fontes de dados integradas, pipeline automatizado e subsistema de IA.

---

## 1. Arquitetura em Camadas (Clean Architecture)

```text
Presentation (src/app/presentation/streamlit/)
  ├── dashboard.py & pages/          # Roteamento nativo (st.navigation)
  ├── views/                         # Renderização pura (sem regras de negócio)
  ├── services/                      # Adaptadores finos de cache (@st.cache_data/@st.cache_resource)
  └── secrets_bridge.py              # Ponte segura st.secrets -> os.environ (Streamlit Cloud)
          │ chama
          ▼
Application (src/app/application/use_cases/)
  ├── market/market_query_service.py # Consultas analíticas compartilhadas (UI + IA)
  ├── news/news_service.py           # Consultas e sentimento de notícias (UI + IA)
  └── ai/                            # CopilotOrchestrator, ToolRegistry, Diagnostic, Briefing, RateLimiter
          │ coordena                          ▲ implementa (Protocols)
          ▼                                   │
Domain (src/app/domain/ + src/domain/)       Infrastructure (src/app/infrastructure/)
  ├── analytics/ (market, HHI, ±1σ, CV%)       ├── supabase/ (config, client, market_repository)
  ├── news/ (categorização e sentimento)       ├── collectors/ (Comex, Comtrade, FAOSTAT, FRED, WB)
  └── ai/ (entities, ports, credentials,       ├── http/ (resilient_client com backoff + jitter)
           guardrails, prompts, tools_schema)  ├── news/ (google_news_rss_client)
                                               └── ai/ (gemini_client, supabase_ai_store)
```

### Garantias Arquiteturais
- `domain/` não importa `application/`, `infrastructure/`, `presentation/` nem `streamlit`.
- `application/` não importa `presentation/` nem `streamlit`, e consome IA via `LLMGateway` (Protocol).
- `presentation/` não contém regras de cálculo, acesso direto a banco ou parsing de APIs.
- As fronteiras são validadas automaticamente por teste unitário (`test_clean_architecture_dependency_boundaries`).

---

## 2. Fontes de Dados Integradas e Orquestração

A coleta automatizada roda diariamente via GitHub Actions (`.github/workflows/smart_collect.yml`, cron `0 8 * * *` UTC) utilizando `scripts/smart_collect.py` com detecção de gaps temporais.

### Fontes Primárias Ativas
| Fonte | Domínio Coberto | Periodicidade | Tabela de Destino |
| :--- | :--- | :--- | :--- |
| **MDIC Comex Stat** | Comércio exterior brasileiro por NCM e UF | Mensal | `trade_records`, `brazil_trade_details` |
| **UN Comtrade** | Matriz bilateral global (HS 6 dígitos) | Anual / Mensal | `trade_records` |
| **FAOSTAT (RFB / RFN)** | Produção global e balanço de nutrientes | Anual | `production_records`, `consumption_records` |
| **FRED (St. Louis Fed)** | Índices PPI (`INDEX_PTS`) e Gás Natural Henry Hub (`MMBTU`) | Mensal | `price_records` |
| **World Bank (WDI)** | Intensidade de uso (`kg/ha`) e indicadores por país | Anual | `country_indicators` |
| **Google News RSS** | Notícias setoriais em português (últimos 180 dias / recorte 7 dias) | Tempo real (cache 10 min) | Em memória (sob demanda) |

### Fontes Avaliadas para Expansão Futura
- USDA AgTransport, IMF Data, World Bank Pink Sheet (Commodity Markets), OECD Data Explorer, USGS Mineral Commodity Summaries.

---

## 3. Subsistema de Inteligência Artificial (`FertiPartner.AI`)

- **Desacoplamento por Ports:** `LLMGateway`, `MarketDataPort`, `NewsDataPort`, `AICachePort` e `AITelemetryPort` definidos em `src/app/domain/ai/ports.py`.
- **9 Ferramentas Determinísticas (`ToolRegistry`):** ficha técnica agronômica, séries de preços/índices (com unidade preservada), fluxos bilaterais filtrados por `flow_type` e ano, balanço brasileiro (preservando `null` quando pendente), ranking global de produção com cálculo determinístico de HHI, distribuição por UF, cobertura real do banco, notícias filtradas por tópico/nutriente/janela de dias e barômetros de sentimento.
- **Segurança de API Keys (BYOK + Sistema):**
  - `SecretApiKey` com redação obrigatória em `__repr__`/`__str__` e `scrub_secret()` em logs/erros.
  - Envio exclusivo pelo cabeçalho HTTP `x-goog-api-key` (nunca em `?key=` na URL).
  - Chave pessoal BYOK mantida apenas em memória de sessão (`st.session_state`), sem expor fragmentos da chave de infraestrutura.
  - `SessionRateLimiter` aplicado à chave compartilhada do sistema (BYOK utiliza cota própria).
- **Guardrails & Resiliência:**
  - `AIGuardrails` ciente de histórico multi-turno + sanitização e delimitação `<untrusted_external_data>` contra *Indirect Prompt Injection* vinda de notícias RSS.
  - `ModelCircuitBreaker` com cooldown em HTTP 429/404, backoff exponencial com jitter em HTTP 503, compactação de histórico, síntese final obrigatória sem tools ao atingir `MAX_TOOL_TURNS` e suporte a streaming SSE.
  - Structured Outputs JSON + cache persistente em `ai_insights_cache` (com fallback em memória) + telemetria em `ai_telemetry_logs`.

---

## 4. Boas Práticas e Controle de Requisições

Para especificações detalhadas de cotas de APIs, limites de taxa, estratégias de backoff e ordem de povoamento:
- [Diretrizes e Boas Práticas de Requisições das Fontes de Dados](./external-apis-best-practices.md)
- [Modelo de Dados Relacional (4NF)](./data-model.md)
