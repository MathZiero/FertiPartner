# Estratégia e Padrões de Testes — FertiPartner

Este documento define a arquitetura de testes automatizados (TDD) do **FertiPartner**, alinhada à skill `skills/tdd/skill.md`, às regras de `AGENTS.md` e à pipeline de integração contínua em `.github/workflows/ci.yml`.

---

## 1. Pirâmide de Testes (Referência 80 / 15 / 5)

A suíte padrão executada localmente (`uv run pytest`) e na CI é **100% hermética** (sem acesso a credenciais de `.env`, sem tocar no banco de produção e com bloqueio ativo de sockets de rede externos em `tests/conftest.py`), totalizando **572 testes determinísticos**:

```text
         / \
        /   \        E2E Critical User Journeys — 28 testes (4,9% | meta ~5%)
       /     \       tests/e2e/test_critical_user_journeys_e2e.py (Streamlit AppTest)
      /───────\
     /         \     Hermetic Multi-Layer Integration — 85 testes (14,9% | meta ~15%)
    /           \    tests/integration/ (FakePostgRESTClient 4NF + httpx.MockTransport)
   /─────────────\
  /               \  Unit Tests — 459 testes (80,2% | meta ~80%)
 /                 \ tests/unit/{domain,application,infrastructure,presentation,scripts}
─────────────────────
```

Sondas opcionais que exigem infraestrutura externa ficam isoladas por marcadores desabilitados por padrão em `pyproject.toml` (`addopts = ["-m", "not live and not selenium"]`):
- `@pytest.mark.live`: sondas de homologação contra APIs externas reais (requerem `RUN_LIVE_EXTERNAL_TESTS=1`).
- `@pytest.mark.selenium`: sondas de navegador real Chrome/WebDriver contra servidor Streamlit ativo.

---

## 2. Escopo Funcional por Camada

### 2.1 Camada Unitária (`tests/unit/` — 459 testes | ~90% de cobertura na lógica de negócio)
- **Domínio (`tests/unit/domain/`):** integridade dos 12 fertilizantes canônicos, 6 fichas de micronutrientes e matriz `PRODUCTION_BENCHMARKS`; regras analíticas puras (`market_rules.py`, `comparative.py`, `observability_rules.py`), proteção contra assimetria temporal, isolamento estrito de unidades (`USD/MT`, `Índice PPI`, `USD/MMBtu`), regimes de paridade `±1σ`, concentração HHI, correlação de Pearson e volatilidade `CV %`; sentimento léxico de notícias; `SecretApiKey`, `scrub_secret` (incluindo tokens `Bearer` e `?key=`) e suíte adversarial multi-turno de `AIGuardrails`.
- **Aplicação (`tests/unit/application/`):** `MarketQueryService` (coerção numérica, fallback dinâmico da matriz de consistência e resiliência a falhas), `FertiPartnerAIOrchestrator` (compactação de histórico, síntese final obrigatória após `MAX_TOOL_TURNS` e telemetria), `ToolRegistry` (grounding estrito das 9 tools sem vazamento entre produtos), `ProductDiagnosticUseCase` e `ExecutiveBriefingUseCase` (Structured Outputs JSON, cache e `force_refresh`) e `SessionRateLimiter`.
- **Infraestrutura (`tests/unit/infrastructure/`):** `GeminiClient` (autenticação por header `x-goog-api-key`, `ModelCircuitBreaker`, failover 429, retries 503 e streaming SSE), `SupabaseAIStore` (cache L1/L2, TTL, invalidação por `data_version` e fallback offline), `SupabaseConfig` + `secrets_bridge`, `SupabaseMarketRepository` (paginação `.range()`, fallback admin -> anon) e todos os coletores 4NF (`Comex Stat`, `UN Comtrade`, `FAOSTAT RFB`, `FAOSTAT PP`, `FRED`, `World Bank`) com inspeção exata dos payloads persistidos.
- **Apresentação & Scripts (`tests/unit/presentation/`, `tests/unit/scripts/`):** `FertiAIService`, `FertiDataService`, `GoogleNewsService`, componentes visuais (`ui.py`, `theme.py`, `styles.py`), guardas de `"Dados insuficientes"` das views ativas, fronteiras Clean Architecture e scripts CLI (`smart_collect.py`, `cleanup_raw_data.py`, `collect_fertilizer_all_sources.py` e coletores individuais).

### 2.2 Camada de Integração Hermética (`tests/integration/` — 85 testes)
Conecta múltiplas camadas reais sem mocks em classes internas utilizando `FakePostgRESTClient` (tabelas 4NF, validação PostgreSQL de `on_conflict` e projeção das views SQL analíticas) e `httpx.MockTransport`:
- Fluxo completo **Coletor HTTP -> `raw_data` / `data_collection_runs` -> Fatos 4NF -> Views Analíticas -> `SupabaseMarketRepository` -> `MarketQueryService` -> `domain/analytics`** para todas as fontes oficiais e os 12 fertilizantes.
- Transição real de assimetria temporal (`PENDING_PRODUCTION` -> `CONSOLIDATED` após chegada do censo FAOSTAT).
- Paginação real acima de 2.500 registros sem truncamento no limite de 1.000 linhas do PostgREST.
- Pilha completa de IA no fio HTTP (`FertiPartnerAIOrchestrator` + `ToolRegistry` + `NewsQueryService` com neutralização de *Indirect Prompt Injection* em XML RSS + `GeminiClient` + `SupabaseAIStore` com invalidação automática de cache após nova coleta).
- Fechamento real de lacunas temporais com `GapDetector` + `SmartCollector` e governança de FK/compactação com `cleanup_raw_data`.

### 2.3 Jornadas Críticas E2E (`tests/e2e/` — 28 testes via Streamlit `AppTest`)
Exercita as páginas reais roteadas em `dashboard.py` do ponto de vista do usuário final:
1. Inicialização completa do roteador `dashboard.py` e página padrão `Início (README)`.
2. Renderização das 13 páginas do Catálogo de Fertilizantes, troca interativa de fluxos geográficos, proteção contra assimetria temporal em 2024 e geração/atualização de Diagnóstico Estratégico de IA.
3. Jornada interativa em `Análises & Comparações NPK` (Índice Base 100, janelas temporais, troca de unidade, paridades, HHI e correlação).
4. Jornada em `Radar de Notícias NPK` (filtros por tópico/palavra-chave, barômetros e geração/atualização do Briefing Semanal).
5. Jornada em `FertiPartner.AI` (validação e ativação BYOK sem vazamento de segredo no DOM, isenção de rate limit no BYOK, function calling multi-turno, bloqueio por guardrail e limpeza de histórico).
6. Jornadas de Infraestrutura (`Saúde dos Pipelines` online/offline, `Cobertura do Banco` com heatmap e `Observabilidade de IA` refletindo telemetria real após consultas).

---

## 3. Comandos Oficiais de Execução

```bash
# Pirâmide hermética completa (Unit + Integration + E2E AppTest — 572 testes)
uv run pytest -q

# Execução por camada da pirâmide
uv run pytest tests/unit -q
uv run pytest tests/integration -q
uv run pytest tests/e2e -q

# Pirâmide completa com relatório de cobertura de linhas
uv run pytest --cov=src --cov-report=term-missing -q

# Sondas opcionais com navegador externo (requer servidor ativo em localhost:8501)
uv run pytest -m selenium
```

---

## 4. Diretrizes Obrigatórias de Qualidade (TDD)

1. Seguir o ciclo **RED -> GREEN -> REFACTOR** e estruturar testes no padrão **AAA (Arrange, Act, Assert)**.
2. Validar comportamentos observáveis, payloads transformados e invariantes de domínio — nunca escrever testes que apenas importam módulos ou validam o retorno fixo de um `MagicMock`.
3. Manter hermeticidade total: nenhuma credencial de `.env` ou conexão externa é permitida na suíte padrão.
