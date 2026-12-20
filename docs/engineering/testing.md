# Estratégia e Padrões de Testes — FertiPartner

Este documento define a estratégia de testes automatizados (TDD) adotada no **FertiPartner**, alinhada à skill `skills/tdd/skill.md` e à CI em `.github/workflows/ci.yml`.

---

## 1. Pirâmide de Testes

```text
       / \
      /   \      E2E Tests (tests/e2e/ — Selenium)
     /     \     - Navegação e fluxos completos em browser
    /───────\
   /         \   Integration Tests (tests/integration/ — marcador @pytest.mark.integration)
  /           \  - Conectividade controlada com banco e coletores
 /─────────────\
/               \ Unit Tests (tests/unit/ — 479+ testes determinísticos)
───────────────── - Regras de domínio, analytics, IA, guardrails, segurança BYOK e fronteiras Clean Architecture
```

---

## 2. Cobertura Real da Suíte Unitária

A suíte unitária (`tests/unit/`, atualmente com **479 testes passando**) valida sem dependência de rede ou credenciais de produção:

- **Domínio & Analytics (`tests/unit/domain/`):** regras de mercado, proteção contra assimetria temporal, preservação de unidades reais, paridades `±1σ`, concentração HHI, correlação de Pearson, volatilidade CV %, sentimento de notícias, métricas de observabilidade, prompts, schema das 9 tools e suíte adversarial de `AIGuardrails`.
- **Aplicação & IA (`tests/unit/application/`, `tests/unit/test_ai_*.py`):** `FertiPartnerAIOrchestrator` (compactação de histórico, síntese final obrigatória, telemetria), `ToolRegistry` (grounding estrito sem vazamento entre produtos), `ProductDiagnosticUseCase` e `ExecutiveBriefingUseCase` (Structured Outputs + cache), `SessionRateLimiter`, `SecretApiKey` e `scrub_secret`.
- **Infraestrutura (`tests/unit/infrastructure/`):** `GeminiClient` (autenticação por header `x-goog-api-key`, `ModelCircuitBreaker`, streaming SSE, failover), `SupabaseConfig` (aliases + `NEW_SUPABASE_SERVICE_ROLE_KEY`), `secrets_bridge.py`, fallback do `SupabaseMarketRepository` e todos os coletores (`Comex`, `Comtrade`, `FAOSTAT`, `FRED`, `World Bank`).
- **Apresentação & Fronteiras (`tests/unit/presentation/`, `tests/unit/test_frontend_pages.py`):** integridade e compilação de todas as páginas Streamlit, ausência de dados mock/sintéticos, ausência de emojis/badges de terceiros indevidos e verificação automática de que `domain/` e `application/` nunca importam `presentation/` nem `streamlit`.
- **Scripts (`tests/unit/scripts/`):** `smart_collect.py` (`GapDetector`, `SmartCollector`, meses futuros, fontes não mapeadas) e scripts CLI.

---

## 3. Comandos Oficiais de Execução

Todos os comandos utilizam **uv** para garantir o ambiente reproduzível definido em `uv.lock`:

```bash
# Suíte completa de testes unitários (rápida e determinística)
uv run pytest tests/unit -q

# Comando oficial executado pela CI (.github/workflows/ci.yml)
uv run pytest -m "not integration"

# Verificação estática de tipos
uv run pyright

# Apenas testes de integração (requer ambiente de teste configurado)
uv run pytest tests/integration

# Apenas testes E2E (requer aplicação rodando e Chrome/WebDriver)
uv run pytest tests/e2e
```

---

## 4. Diretrizes Obrigatórias (TDD)

1. Seguir o ciclo **RED -> GREEN -> REFACTOR** antes de cada implementação.
2. Estruturar testes no padrão **AAA (Arrange, Act, Assert)** com isolamento total e independência de ordem.
3. Nunca utilizar credenciais de produção ou dados reais sensíveis em testes locais ou de CI.
4. Garantir execução verde local (`uv run pytest tests/unit -q` e `uv run pyright`) antes de qualquer commit.
