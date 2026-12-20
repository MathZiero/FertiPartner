# Convenções de Engenharia — FertiPartner

Este documento define as diretrizes, padrões de código, segurança e boas práticas seguidas no desenvolvimento do **FertiPartner**.

---

## 1. Princípios Arquiteturais

O projeto segue estritamente **Clean Architecture** e **Domain-Driven Design (DDD)**:

- **Independência de Frameworks:** o núcleo de `domain/` e `application/` não depende de `streamlit`, bancos de dados concretos ou provedores específicos de IA.
- **Camadas delimitadas:**
  - `src/app/domain/` (e catálogo fixo em `src/domain/`): entidades, objetos de valor (`SecretApiKey`), regras puras de mercado/comparativos (`analytics/`), sentimento de notícias (`news/`), guardrails e contratos (`ports.py` com `Protocol`).
  - `src/app/application/`: casos de uso, query services (`MarketQueryService`, `NewsQueryService`), orquestração de IA (`FertiPartnerAIOrchestrator`, `ToolRegistry`, `SessionRateLimiter`).
  - `src/app/infrastructure/`: repositórios Supabase (`market_repository.py`), coletores externos (`collectors/`), cliente HTTP resiliente, cliente RSS (`google_news_rss_client.py`), adaptador LLM (`gemini_client.py`) e armazenamento de cache/telemetria (`supabase_ai_store.py`).
  - `src/app/presentation/`: exclusivamente renderização visual Streamlit, ponte de secrets (`secrets_bridge.py`) e adaptadores finos de cache (`@st.cache_data` / `@st.cache_resource`). **Nenhuma regra de negócio ou cálculo analítico deve residir no front-end.**
- **Regra de Dependência:** `presentation` -> `application` -> `domain` <- `infrastructure`. Validada continuamente em teste automatizado (`test_clean_architecture_dependency_boundaries`).

---

## 2. Padrões de Código Python

- **Versão e Gerenciador:** Python **3.13+** gerenciado com **uv** (`pyproject.toml` + `uv.lock`).
- **Tipagem Estática:** obrigatória em funções, métodos e classes, verificada com **`uv run pyright`**.
  - Preferir generics nativos (`list[str]`, `dict[str, Any]`) e uniões modernas (`str | None`).
- **Modelagem:** `dataclasses` (`frozen=True` para Value Objects) e `Protocol` para inversão de dependência.
- **Estilo:** PEP 8, módulos em `snake_case`, classes em `PascalCase`, constantes em `UPPER_SNAKE_CASE`, testes prefixados com `test_`.

---

## 3. Dados Reais, UX e Documentação

- **Somente Dados Reais:** é proibido inserir dados mockados, sintéticos ou fallbacks fictícios em produção. Ausência de registros deve ser exibida explicitamente como **"Dados insuficientes"**.
- **Sem Emojis:** não utilizar emojis na interface, relatórios, respostas de IA ou documentação institucional.
- **Explicações Exclusivas no README:** manter as telas do aplicativo limpas e orientadas a dados; explicações conceituais, metodologias, glossário de unidades e documentação de arquitetura ficam centralizadas no `README.md` (e detalhadas em `docs/`).

---

## 4. Segurança, Credenciais e Logs

- **Zero segredos expostos:** nunca gravar, imprimir ou exibir chaves de API (nem fragmentos da chave padrão do servidor na UI).
- **Credenciais de IA:** encapsular chaves com `SecretApiKey`, higienizar erros/logs via `scrub_secret()` e enviar chaves exclusivamente via cabeçalho HTTP (`x-goog-api-key`), nunca em query string (`?key=`).
- **Streamlit Cloud:** sincronizar `st.secrets` via `presentation/streamlit/secrets_bridge.py` mantendo `infrastructure/` livre de `import streamlit`.
- **Logging:** usar `logging` estruturado com níveis apropriados (`DEBUG`, `INFO`, `WARNING`, `ERROR`).
