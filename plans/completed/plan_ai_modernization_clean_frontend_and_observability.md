# Plano: Modernização Arquitetural de IA (P0/P1/P2), Front-End Clean e Nova Observabilidade

## Objetivo

1. Modernizar integralmente o subsistema de IA (`FertiPartner.AI`) em três prioridades evolutivas (**P0**, **P1** e **P2**), preservando a opção de chave própria do usuário (**BYOK**) com segurança endurecida para API keys.
2. Remover toda e qualquer regra de negócio da camada de apresentação (`src/app/presentation/`), movendo cálculos analíticos, acesso a dados, parsing de notícias e sentimentos para `domain/`, `application/` e `infrastructure/`.
3. Concentrar todas as explicações conceituais, metodológicas e de arquitetura exclusivamente no `README.md`, enxugando o excesso de texto e ruído visual em todas as demais telas para um UX mais limpo.
4. Redesenhar completamente a área de **Observabilidade & Infraestrutura**, separando informações densas em páginas focadas, espaçadas e de alta legibilidade.

## Escopo

### Frente 1 — Remoção de Regras de Negócio do Front-End & UX Clean
- **`src/app/domain/analytics/market_rules.py`**: Regras puras de catálogo, filtro de fertilizante, proteção contra assimetria temporal (`CONSOLIDATED` vs `PENDING_PRODUCTION`), preservação de unidade real de preço, classificação de matriz de consistência, distribuição por UF, balanço brasileiro e formatação de auditoria.
- **`src/app/domain/analytics/comparative.py`**: Regras puras de normalização Base 100, estatísticas de resumo, paridades e bandas `±1σ`, concentração global HHI, correlação de Pearson, volatilidade (CV %), rotas Sankey e top parceiros comerciais.
- **`src/app/domain/news/sentiment.py`**: Categorização temática/nutricional, filtro/ordenação de matérias e cálculo de sentimento léxico.
- **`src/domain/fertilizers.py`**: Absorve `MICRONUTRIENTS_TECHNICAL_SPECS` (removido de `v_micronutrients.py`).
- **`src/app/infrastructure/supabase/market_repository.py`**: Acesso PostgREST/Supabase paginado e contagem de cobertura por tabela.
- **`src/app/infrastructure/news/google_news_rss_client.py`**: Cliente HTTP/XML para Google News RSS desacoplado do Streamlit.
- **`src/app/application/use_cases/market/market_query_service.py`** e **`src/app/application/use_cases/news/news_service.py`**: Casos de uso compartilhados por UI e Tools de IA.
- **`src/app/presentation/streamlit/services/data_service.py` e `news_service.py`**: Reduzidos a adaptadores finos de cache Streamlit (`@st.cache_data`).
- **`README.md` + Views**: Todas as explicações técnicas, de negócio, SLAs, metodologia NLP e glossário de unidades consolidados exclusivamente no `README.md`; telas enxutas e orientadas a dados reais.

### Frente 2 — Redesenho de Observabilidade & Páginas de Infraestrutura
- Substituir a tela única superlotada (`v09_system_health.py`) e a página redundante de prosa (`12_software.py` / `v12_software_architecture.py`) por 3 páginas dedicadas, limpas e espaçadas em `Infraestrutura`:
  1. **Saúde dos Pipelines** (`09_observabilidade.py` / `v09_system_health.py`): KPIs gerais, grade de cards visuais por provedor e histórico filtrável de execuções com erros expansíveis.
  2. **Cobertura do Banco** (`13_cobertura_banco.py` / `v13_data_coverage.py`): Contagem real por tabela do banco e heatmap visual Fertilizante × Ano de consistência temporal.
  3. **Observabilidade de IA** (`14_observabilidade_ia.py` / `v14_ai_observability.py`): Latência, taxa de sucesso/fallback, cache hits, bloqueios de guardrail, tools mais acionadas e histórico recente de chamadas.

### Frente 3 — P0 de IA: Grounding Real, Tools Completas & Segurança BYOK
- **`src/app/domain/ai/credentials.py`**: Value object `SecretApiKey` (`__repr__`/`__str__` sempre redigidos), validação de formato e `scrub_secret()` para higienização de logs/erros.
- **`src/app/infrastructure/ai/gemini_client.py`**: Envio de chave exclusivamente via header `x-goog-api-key` (nunca `?key=` na URL), remoção de `import streamlit` da infraestrutura, scrubbing de erros.
- **`src/app/application/use_cases/ai/rate_limiter.py`**: Limite de taxa por sessão para a chave padrão do sistema (BYOK usa cota própria do usuário).
- **`src/app/application/use_cases/ai/tool_registry.py` / `tool_executor.py`**:
  - Correção de `_find_fertilizer` (`canonical_name`), fim do vazamento silencioso `if mask.any():`, preservação de `null` vs `0.0` no balanço brasileiro.
  - Filtros reais de `flow_type` e `year` + ordenação por volume em `get_trade_and_import_flows`; filtro `nutrient` + janela configurável (`days=7` no briefing semanal) em `get_recent_news`; ordenação temporal e agrupamento por benchmark com unidade real em `get_price_trends`.
  - Novas tools: `get_global_production_rankings` (com HHI determinístico), `get_brazil_uf_distribution` e `get_data_coverage`.
- **UI Clean de IA (`v11_fertipartner_ai.py`, `v10_market_news.py`, `v_fertilizer_detail.py`)**:
  - Remoção de todos os badges `"Google Gemini"` restantes, emojis (`🟢`, `🔑`) e exposição de prefixo/sufixo da chave do servidor.
  - BYOK e seleção de modelo movidos para popover discreto de configurações; prompts sugeridos clicáveis; persistência de metadados de consulta no histórico do chat.

### Frente 4 — P1 de IA: Clean Architecture (Ports & Adapters) & Guardrails Multi-Turno
- **`src/app/domain/ai/ports.py`**: Protocols `LLMGateway`, `MarketDataPort`, `NewsDataPort`, `AICachePort`, `AITelemetryPort`.
- **`src/app/domain/ai/entities.py` e `tools_schema.py`**: Contratos agnósticos de provedor (`AI_TOOLS_DECLARATIONS`, `provider_metadata`, `StructuredDiagnostic`, `StructuredWeeklyBriefing`, `AITelemetryEvent`), mantendo aliases de retrocompatibilidade.
- **`src/app/domain/ai/guardrails.py`**:
  - `validate_input(prompt, history=None)` ciente de histórico multi-turno para follow-ups legítimos (`"E em 2023?"`, `"Compare os dois"`, `"Resuma em tabela"`).
  - Correção de falsos positivos (`"plano de ação"`, `"Google News"`, `"oma"`).
  - `sanitize_untrusted_text()` e `wrap_untrusted_external_data()` contra **Indirect Prompt Injection** vinda de feeds RSS externos.
- Eliminação completa de imports de `presentation/` e `infrastructure/` em `application/use_cases/ai/`.

### Frente 5 — P2 de IA: Cache Persistente, Structured Outputs, Streaming, Circuit Breaker & Telemetria
- **Migração SQL** (`infrastructure/supabase/migrations/20261220_000001_ai_insights_cache_and_telemetry.sql` + `schema.sql`): tabelas `ai_insights_cache` e `ai_telemetry_logs` com RLS.
- **`src/app/infrastructure/ai/supabase_ai_store.py`**: Cache persistente com TTL + `data_version` e telemetria com fallback transparente em memória se a migração ainda não tiver sido aplicada.
- **Structured Outputs**: Diagnóstico de Produto e Briefing Semanal com schema JSON tipado, short-circuit quando há dados insuficientes e renderização estruturada limpa na UI.
- **Streaming, Circuit Breaker e Compactação**:
  - `CircuitBreaker` por modelo com cooldown em 429/404, backoff exponencial com jitter real, ordem de fallback priorizando Gemini 3.x Flash, reuso de `httpx.Client` via `@st.cache_resource` e suporte a `stream_content` (SSE `:streamGenerateContent?alt=sse`).
  - `FertiPartnerAIOrchestrator` com `status_callback`, compactação de payloads antigos de tools no histórico e turno final obrigatório de síntese sem tools quando `MAX_TOOL_TURNS` é atingido.

## Abordagem

1. Seguir estritamente o ciclo **TDD (RED -> GREEN -> REFACTOR)** definido em `skills/tdd/skill.md`.
2. Respeitar a regra de dependências da Clean Architecture (`domain` -> nenhuma; `application` -> `domain`; `infrastructure` -> implementa `domain`/`application`; `presentation` -> chama `application`).
3. Manter a regra de **somente dados reais** (exibir `"Dados insuficientes"` quando não houver registros reais no Supabase ou RSS).
4. Não modificar a branch `main` nem executar `git push`/`merge` sem confirmação explícita.

## Etapas

- [x] Auditoria completa das camadas de IA, front-end, observabilidade e testes existentes
- [x] Criação deste plano em `plans/active/`
- [x] **Etapa 1 (TDD):** Extrair regras de negócio para `domain/analytics/`, `domain/news/`, `infrastructure/supabase/market_repository.py`, `infrastructure/news/`, `application/use_cases/market/` e `application/use_cases/news/`, deixando `presentation/streamlit/services/` como adaptador fino de cache
- [x] **Etapa 2 (TDD — P0 & P1 IA):** Implementar `SecretApiKey`, `ports.py`, `ToolRegistry` desacoplado (com correção dos bugs de grounding + novas tools), `AIGuardrails` multi-turno + anti-indirect-injection e `SessionRateLimiter`
- [x] **Etapa 3 (TDD — P2 IA):** Implementar migração SQL (`ai_insights_cache` e `ai_telemetry_logs`), `SupabaseAIStore`, `CircuitBreaker` + header `x-goog-api-key` + streaming SSE em `GeminiClient`, compactação + síntese final em `FertiPartnerAIOrchestrator` e Structured Outputs nos casos de uso de diagnóstico/briefing
- [x] **Etapa 4 (TDD — Observabilidade):** Redesenhar `v09_system_health.py` e criar `v13_data_coverage.py` (`13_cobertura_banco.py`) e `v14_ai_observability.py` (`14_observabilidade_ia.py`) com layout limpo e espaçado
- [x] **Etapa 5 (TDD — UX Clean & README):** Consolidar todas as explicações no `README.md`, enxugar `v01_inicio.py`, `v08_comparative_analytics.py`, `v10_market_news.py`, `v11_fertipartner_ai.py`, `v_fertilizer_detail.py`, `v_micronutrients.py`, `components/ui.py` e atualizar navegação em `dashboard.py`
- [x] **Etapa 6 (Verificação):** Executar suíte completa de testes unitários (`uv run pytest tests/unit`) e verificação estática (`uv run pyright`), atualizar progresso e mover o plano para `plans/completed/`

## Decisões

- **BYOK preservado com segurança endurecida:** a opção de chave pessoal permanece disponível em um popover discreto de configurações no chat, sem exibir fragmentos da chave do servidor, sem trafegar chave em query string (`?key=`) e com redação automática em logs/erros.
- **Explicações exclusivamente no `README.md`:** removida a duplicação da página `Software` (`12_software.py`) na barra lateral; toda documentação técnica, metodologia NLP, SLAs e glossário de unidades passam a residir apenas no `README.md` (acessível em `Documentação (README)`).
- **Infraestrutura dividida em 3 páginas limpas:** `Saúde dos Pipelines`, `Cobertura do Banco` e `Observabilidade de IA`.
- **Retrocompatibilidade controlada:** `FertiDataService`, `GoogleNewsService` e `ToolExecutor` mantêm assinaturas públicas usadas pela suíte de contratos enquanto delegam 100% da lógica para `domain/` e `application/`.

## Progresso

- **2026-12-20:** Todas as etapas (P0, P1, P2, extração total de regras de negócio do front-end, limpeza de UX + consolidação no `README.md` e redesenho da Observabilidade em 3 páginas de Infraestrutura) concluídas e verificadas via TDD.
- **Validação final:** `uv run pytest tests/unit -q` -> **474 passed, 0 failed**; `uv run pyright` nos módulos de IA, repositório e views novas -> **0 errors, 0 warnings**.

## Problemas Encontrados

- 3 testes legados acoplados ao antigo `ToolExecutor` em módulos de caso de uso e ao limite antigo sem síntese final (`MAX_TOOL_TURNS`) precisaram ser atualizados para refletir a injeção limpa via `ToolRegistry` e o turno obrigatório de síntese final. Resolvido com 474/474 testes passando.
