# Plano de Engenharia: Revisão Completa da Suíte de Testes e Pirâmide 80/15/5

## 1. Objetivo

Auditar, higienizar, reescrever e expandir toda a suíte de testes automatizados do **FertiPartner**, eliminando testes falsos ("escritos apenas para passar"), asserções superficiais contra mocks, duplicações entre arquivos e vazamentos de credenciais locais (`.env`), estabelecendo:

1. **Pirâmide 80 / 15 / 5** como referência estrutural (~80% Unitários, ~15% Integração hermética entre camadas, ~5% Jornadas Críticas E2E).
2. **80–90%+ de cobertura real de linhas na lógica de negócio** (`src/app/domain/`, `src/domain/`, `src/app/application/`, `src/app/infrastructure/`) e cobertura transversal em toda a aplicação ativa (`presentation/` e `scripts/`), sem inflar métricas com testes artificiais.
3. **Cobertura funcional completa e determinística** para integrações multi-camada e jornadas críticas de usuário, executáveis localmente e na CI sem depender do banco de produção nem travar aguardando navegador externo.

---

## 2. Escopo

- **Configuração & Isolamento:** `pyproject.toml`, `uv.lock`, `tests/conftest.py`, `.github/workflows/ci.yml`.
- **Camada Unitária (`tests/unit/`):** `domain/`, `application/`, `infrastructure/`, `presentation/` e `scripts/`.
- **Camada de Integração (`tests/integration/`):** `FakePostgRESTClient` 4NF em memória + `httpx.MockTransport` cobrindo pipelines completos entre camadas reais, mantendo sondas ao vivo isoladas sob `@pytest.mark.live`.
- **Camada E2E de Jornadas Críticas (`tests/e2e/`):** jornadas críticas completas via `streamlit.testing.v1.AppTest`, mantendo sondas externas de WebDriver isoladas sob `@pytest.mark.selenium`.
- **Documentação:** `docs/engineering/testing.md` e `README.md`.

---

## 3. Problemas Encontrados e Corrigidos

1. **Testes falsos ou "escritos para passar" removidos/reescritos:**
   - Excluído `tests/unit/test_smoke.py` (`assert True`).
   - Reescrito `test_faostat_prices_collector_filters_fertilizer` (que filtrava 1 item e assertava `records_inserted == 2` por retorno fixo do mock) e reescritos os testes de `test_collectors.py` para validar os payloads 4NF reais enviados ao `upsert`.
   - Substituídas asserções frouxas (`badge_class in (...)` em paridade e `rejection_reason in (...)` em guardrails) por verificações determinísticas de cada regime.
   - Adicionadas validações reais de invariantes de domínio para `PRODUCTION_BENCHMARKS` e `MICRONUTRIENTS_TECHNICAL_SPECS`.
   - Corrigida rota inexistente `"software"` em `tests/e2e/test_e2e_interactive_modules.py`.
2. **Vazamento de `.env` e rede externa em testes locais corrigido:**
   - Removido `load_dotenv()` global de `tests/conftest.py` e do topo dos módulos `tests/integration/test_*.py`.
   - Adicionado bloqueio automático de sockets TCP não-loopback em `tests/conftest.py`, eliminando chamadas silenciosas ao Supabase/Google News durante testes unitários (reduzindo o tempo da suíte unitária e zerando os 18 avisos de `SyncPostgrestClient`).
   - **Defeito real de segurança corrigido em `src/app/domain/ai/credentials.py`:** `scrub_secret()` não mascarava tokens `Bearer <jwt>` quando chamada sem o parâmetro `secret` (como em `SupabaseMarketRepository.default_get_client()`); adicionada redação automática de `Bearer` e limite superior de tamanho em `validate_api_key_format()`.
3. **Duplicações eliminadas:**
   - Removidos `tests/unit/test_ai_guardrails.py`, `tests/unit/test_frontend_services.py`, `tests/integration/infrastructure/test_supabase_integration.py`, `tests/unit/infrastructure/collectors/test_collectors_fixes.py`, `tests/unit/scripts/test_smart_collect_fixes.py` e os 4 arquivos fragmentados de IA na raiz de `tests/unit/`, consolidando todos os cenários únicos nas pastas correspondentes da Clean Architecture.

---

## 4. Etapas Concluídas

- [x] **Etapa 1:** Auditoria completa dos 51 arquivos originais em `tests/` e medição de baseline com `pytest-cov` (61% global).
- [x] **Etapa 2:** Criação do plano em `plans/active/`.
- [x] **Etapa 3:** Isolamento hermético de variáveis de ambiente, singletons e sockets externos em `tests/conftest.py` e configuração de marcadores no `pyproject.toml`.
- [x] **Etapa 4:** Deduplicação, reescrita e expansão de `tests/unit/` (459 testes, 0 avisos, ~90% de cobertura unitária na lógica de negócio).
- [x] **Etapa 5:** Construção do `FakePostgRESTClient` 4NF e implementação de 85 testes de integração multi-camada em `tests/integration/`.
- [x] **Etapa 6:** Implementação de 28 jornadas críticas E2E determinísticas com `streamlit.testing.v1.AppTest` em `tests/e2e/`.
- [x] **Etapa 7:** Validação final da pirâmide, cobertura, `pyright` nos módulos alterados, atualização de `.github/workflows/ci.yml`, `docs/engineering/testing.md` e `README.md`, e arquivamento em `plans/completed/`.

---

## 5. Resultados Finais (Pirâmide & Cobertura)

- **Distribuição Final da Pirâmide Hermética (572 testes passando):**
  - **Unitários (`tests/unit/`):** **459 testes (80,2%)** — referência 80%.
  - **Integração (`tests/integration/`):** **85 testes (14,9%)** — referência 15%.
  - **E2E Jornadas Críticas (`tests/e2e/`):** **28 testes (4,9%)** — referência 5%.
- **Cobertura de Linhas por Camada:**
  - `src/app/domain/` + `src/domain/`: **95%–100%** (`credentials.py` 100%, `entities.py` 100%, `market_rules.py` 98%, `comparative.py` 95%, `observability_rules.py` 95%, `sentiment.py` 94%, `guardrails.py` 93%).
  - `src/app/application/`: **95%+** (`market_query_service.py` 99%, `news_service.py` 100%, `copilot_orchestrator.py` 98%, `tool_executor.py` 94%, `product_diagnostic_use_case.py` 93%, `tool_registry.py` 92%, `executive_briefing_use_case.py` 90%).
  - `src/app/infrastructure/`: **88%+** (`faostat_collector.py` 99%, `faostat_prices_collector.py` 99%, `config.py` 96%, `market_repository.py` 96%, `repository.py` 96%, `supabase_ai_store.py` 94%, `client.py` 93%, `base.py` 92%, `fred_collector.py` 92%, `resilient_client.py` 90%, `worldbank_collector.py` 88%, `google_news_rss_client.py` 85%, `gemini_client.py` 82%, `comex_stat_collector.py` 81%, `comtrade_collector.py` 80%).
  - `src/app/presentation/streamlit/` (serviços, componentes e views ativas): **90%–100%** (`data_service.py` 100%, `ui.py` 100%, `theme.py` 100%, `styles.py` 100%, `v_fertilizer_detail.py` 98%, `news_service.py` 97%, `v08_comparative_analytics.py` 97%, `v13_data_coverage.py` 96%, `v14_ai_observability.py` 96%, `v02_documentacao_readme.py` 95%, `v_micronutrients.py` 94%, `v10_market_news.py` 93%, `v11_fertipartner_ai.py` 92%, `v09_system_health.py` 91%, `ai_service.py` 90%, `dashboard.py` 89%).
