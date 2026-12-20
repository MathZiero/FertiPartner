# FertiPartner

**Acesse a plataforma em produção:** [https://fertipartner.streamlit.app](https://fertipartner.streamlit.app)

O **FertiPartner** é uma plataforma de inteligência de mercado, análise de dados reais e suporte analítico por inteligência artificial para a cadeia produtiva e comercial de fertilizantes agrícolas (Macronutrientes Primários N-P-K, Secundários e Micronutrientes).

A aplicação está disponível diretamente no navegador em **[fertipartner.streamlit.app](https://fertipartner.streamlit.app)**, sem necessidade de instalação local. Basta abrir o link e navegar pelos módulos na barra lateral.

Este README está organizado em dois blocos complementares:
1. **Visão de Produto:** proposta de valor, acesso à aplicação, capacidades reais de cada módulo, metodologia dos indicadores e glossário de unidades.
2. **Visão de Software:** tecnologias utilizadas, Clean Architecture, modelagem 4NF no Supabase, pipelines automatizados, arquitetura do `FertiPartner.AI` e qualidade/CI.

---

# Bloco 1 — Visão de Produto

## 1. Acesso à Plataforma (Deploy)

- **URL oficial:** [https://fertipartner.streamlit.app](https://fertipartner.streamlit.app)
- **Como explorar:**
  1. Abra a barra lateral esquerda para navegar entre **Visão Geral**, **Catálogo de Fertilizantes**, **Inteligência** e **Infraestrutura**.
  2. Todos os gráficos, mapas e tabelas operam **exclusivamente com dados reais** do banco Supabase e feeds RSS oficiais. Quando não houver cobertura para um produto ou ano específico, a plataforma informa explicitamente **"Dados insuficientes"** em vez de apresentar valores simulados.
  3. No assistente **FertiPartner.AI**, é possível realizar consultas imediatas usando o serviço ativo da plataforma ou configurar opcionalmente uma chave própria de API (BYOK) pelo botão **Configurações** (armazenada apenas na memória da sessão).

---

## 2. Proposta de Valor para o Agronegócio

O Brasil é um dos maiores consumidores mundiais de fertilizantes e apresenta elevada dependência estrutural de importações. O FertiPartner centraliza bases governamentais e multilaterais dispersas para apoiar produtores, distribuidores, tradings e analistas em:

- **Monitoramento de Risco de Suprimento:** mapeamento de origens exportadoras, volumes aduaneiros, dependência externa brasileira e concentração global de produção (Índice HHI).
- **Acompanhamento de Preços e Paridades:** séries históricas reais preservando cada unidade original (`USD/MT`, `Índice PPI Base 100`, `USD/MMBtu`), médias móveis trimestrais e paridades relativas entre fertilizantes com bandas estatísticas (`±1σ`).
- **Visibilidade de Mercado Brasileiro:** balanço físico nacional (produção interna vs. importações) com proteção contra assimetria temporal e distribuição interestadual por Unidade Federativa (UF).
- **Referência Técnica Agronômica:** fichas técnicas com fórmulas químicas, garantias nutricionais típicas, ponto crítico de umidade relativa (PCUR), códigos fiscais (`NCM`/`HS`/`CAS`) e recomendações de solo e armazenagem.

---

## 3. Capacidades Reais do Software

### 3.1. Visão Geral
- **Início:** painel executivo com status real da conexão com o banco, quantidade de produtos monitorados no catálogo, volume real de registros analíticos, horário da última coleta e atalhos para os módulos.
- **Documentação (README):** visualização integrada deste documento diretamente na aplicação, com opção de download em Markdown.

### 3.2. Catálogo de Fertilizantes (13 Painéis Dedicados)
Organizado por classe nutricional na barra lateral:
- **Macronutrientes Primários — Nitrogenados (N):** Ureia, Amônia Anidra, Nitrato de Amônio e Sulfato de Amônio.
- **Macronutrientes Primários — Fosfatados (P):** Fosfato Monoamônico (MAP), Fosfato Diamônico (DAP), Superfosfato Simples (SSP), Superfosfato Triplo (TSP) e Rocha Fosfática.
- **Macronutrientes Primários — Potássicos (K):** Cloreto de Potássio (KCl) e Sulfato de Potássio (SOP).
- **Macronutrientes Secundários:** Enxofre Elementar Pastilhado.
- **Micronutrientes:** ficha agronômica dedicada de Zinco (Zn), Boro (B), Cobre (Cu), Manganês (Mn), Molibdênio (Mo) e Cobalto (Co), com indicação explícita de ausência de séries de mercado até integração de coletores específicos.

Cada painel individual de macronutriente disponibiliza:
- Cabeçalho de especificações técnicas (fórmula química, `CAS RN`, códigos `NCM/HS` e garantias típicas).
- **Diagnóstico Estratégico FertiPartner.AI:** síntese estruturada sob demanda (com cache por versão da base) cobrindo cenário de preços, dependência externa e ponto de atenção agronômico/logístico.
- **Produção Global & Mapa:** mapa coroplético interativo alternável entre Produção, Exportação e Importação por ano + ranking mundial de produtores com market share.
- **Comércio Internacional & Sankey:** diagrama Sankey das Top 10 rotas bilaterais (ponderáveis por volume em MT ou valor em USD), rankings de maiores exportadores/importadores e tabela consolidada de transações.
- **Preços & Índices:** séries históricas filtráveis por unidade compatível, benchmark e janela temporal (`1A`, `3A`, `5A`, `Tudo`), com último registro, variação MoM, média móvel 3M e amplitude.
- **Mercado Brasileiro:** balanço anual (produção nacional vs. importações), consumo aparente e taxa de dependência externa (exibindo `"Dados insuficientes"` quando o censo anual de produção ainda não foi publicado).
- **Ficha Técnica Agronômica:** dinâmica de solo, propriedades físico-químicas, cuidados de armazenagem/PCUR e sinônimos comerciais.

### 3.3. Inteligência
- **Análises & Comparações NPK:**
  - Comparador dinâmico de séries em valor nominal ou normalizado em **Índice Base 100** (sempre dentro da mesma unidade compatível) + tabela resumo estatístico.
  - Calculadora de **Paridades & Ratios** (`A ÷ B`) entre fertilizantes com média histórica e bandas `±1σ`.
  - Matriz anual de **Balanço Nacional & Dependência Externa** do Brasil.
  - Indicador de **Concentração Global (Índice HHI)** com gráfico de participação dos Top 5 produtores mundiais.
  - **Distribuição por Estado (UF)** no Brasil baseada em detalhes aduaneiros reais do Comex Stat.
  - **Matriz de Correlação de Pearson (`r`)** e **Ranking de Volatilidade (`CV %`)** sobre séries reais ativas.
- **Radar de Notícias NPK:**
  - Feed real dos últimos 180 dias via Google News RSS, filtrável por tópico estratégico, nutriente e palavra-chave.
  - **5 Barômetros de Sentimento Setorial** em escala contínua de `-10.0` a `+10.0 pts` (*Frete & Logística*, *Produção & Indústria*, *Consumo & Demanda*, *Preços & Mercado* e *Geopolítica & Comércio*).
  - **Briefing Semanal FertiPartner.AI:** resumo estruturado das notícias reais dos últimos 7 dias (com transparência caso amplie a janela) e perspectivas para a semana seguinte.
- **FertiPartner.AI (Assistente Analítico):**
  - Interface de chat com sugestões clicáveis, feedback progressivo das consultas em andamento e exibição das fontes reais consultadas em cada resposta.
  - Conectado a 9 ferramentas determinísticas sobre o banco Supabase e notícias setoriais, com suporte a perguntas de acompanhamento multi-turno e bloqueio de temas fora do domínio agrícola.
  - Suporte opcional a chave pessoal de API (**BYOK**) no popover **Configurações**, mantida apenas na memória da sessão.

### 3.4. Infraestrutura (Observabilidade em 3 Páginas)
- **Saúde dos Pipelines:** KPIs de conexão e taxa de sucesso, cards individuais por fonte oficial e histórico filtrável de execuções com detalhes de falhas recolhíveis.
- **Cobertura do Banco:** contagem real de registros por tabela e mapa de calor visual (**Heatmap Fertilizante × Ano**) mostrando a completude entre Comércio, Produção e Preços.
- **Observabilidade de IA:** métricas operacionais de chamadas monitoradas, taxa de sucesso, latência média, cache hit, taxa de fallback, bloqueios de guardrail, consumo de tokens, ferramentas mais acionadas e distribuição por modelo.

---

## 4. Metodologia dos Indicadores Analíticos

- **Análise de Sentimento de Notícias (NLP Léxico):** extrai títulos e resumos do feed RSS (180 dias), segmenta nos 5 eixos estratégicos e calcula polaridade líquida ponderada por confiança entre `-10.0` e `+10.0 pts`: **Melhorando** (`>= +1.5 pts`), **Estável** (`-1.4` a `+1.4 pts`) e **Piorando** (`<= -1.5 pts`).
- **Índice Base 100:** normaliza cada série pelo primeiro valor da janela selecionada (`valor_t / valor_0 * 100`).
- **Paridade & Bandas (`±1σ`):** razão `A ÷ B` calculada apenas entre séries de mesma unidade, comparada à média histórica e ao desvio padrão (`±1σ`).
- **Índice Herfindahl-Hirschman (HHI):** soma dos quadrados das participações percentuais (`sum(share_i^2)`): `> 2.500 pts` indica alta concentração (risco geopolítico elevado); `1.500` a `2.500 pts`, concentração moderada; `< 1.500 pts`, mercado competitivo.
- **Correlação de Pearson (`r`):** correlação linear entre séries temporais reais na mesma unidade (`-1.0` a `+1.0`).
- **Volatilidade (`CV %`):** coeficiente de variação (`desvio_padrão / média * 100`).
- **Proteção contra Assimetria Temporal:** quando existem importações registradas para um ano mas a produção doméstica ainda não foi divulgada, o balanço é classificado como `PENDING_PRODUCTION` e o consumo aparente/dependência externa permanecem sem cálculo (`Dados insuficientes`), evitando falsas taxas de `0%` ou `100%`.

---

## 5. Glossário de Unidades e Termos Aduaneiros

- **MT (ou t):** Tonelada Métrica (`1.000 kg`).
- **k MT / M MT:** Milhares / Milhões de Toneladas Métricas.
- **USD/MT:** Dólares americanos por tonelada métrica de produto físico.
- **Índice PPI (Base 100):** Producer Price Index (índice de preço ao produtor dos EUA via FRED; não equivale a `USD/MT`).
- **USD/MMBtu:** Dólares por milhão de BTUs (referência de gás natural Henry Hub).
- **% p/p:** Porcentagem em massa do nutriente garantido no fertilizante (ex.: Ureia `46% N`).
- **FOB (Free On Board):** preço da mercadoria embarcada no porto de origem, sem frete marítimo internacional.
- **CFR (Cost and Freight):** preço da mercadoria incluindo frete marítimo até o porto de destino.
- **NCM (8 dígitos):** Nomenclatura Comum do Mercosul utilizada pela Receita Federal e MDIC.
- **HS Code (6 dígitos):** Sistema Harmonizado internacional utilizado no UN Comtrade.
- **CAS RN:** Chemical Abstracts Service Registry Number (identificador químico global único).
- **PCUR:** Ponto Crítico de Umidade Relativa — umidade do ar acima da qual o fertilizante absorve água e empedra.

---

# Bloco 2 — Visão de Software

## 1. Tecnologias Utilizadas

| Camada / Área | Tecnologias e Ferramentas |
| :--- | :--- |
| **Linguagem & Runtime** | Python 3.13+, gerenciamento de dependências e lockfile com **uv** (`pyproject.toml`, `uv.lock`) |
| **Interface & Visualização** | **Streamlit** (`>= 1.40`, `st.navigation`, `st.Page`, `st.popover`, `st.status`, `@st.cache_data`, `@st.cache_resource`), **Plotly** (`plotly.express`, `plotly.graph_objects` — Choropleth, Sankey, Heatmaps, Gauges), **Pandas** |
| **Banco de Dados & Backend** | **Supabase** (PostgreSQL em 4ª Forma Normal, PostgREST paginado, Views com `security_invoker = true`, Row Level Security — RLS) |
| **Comunicação HTTP & Ingestão** | **httpx** (cliente resiliente com backoff exponencial + jitter), `urllib` / `xml.etree.ElementTree` (RSS), `python-dotenv` |
| **Inteligência Artificial** | API REST **Google Gemini** (`v1beta`, família Flash 3.x) autenticada via cabeçalho `x-goog-api-key`, Function Calling determinístico, Structured Outputs JSON e Streaming SSE (`:streamGenerateContent?alt=sse`) |
| **Fontes de Dados Externas** | MDIC Comex Stat API, UN Comtrade API, FAOSTAT API (JWT Cognito), FRED API (St. Louis Fed), World Bank Indicators API (WDI v2), Google News RSS |
| **Qualidade, Testes & CI/CD** | **pytest** (479 testes unitários determinísticos), **pyright** (checagem estática de tipos), **Selenium** + `webdriver-manager` (testes E2E), **GitHub Actions** (CI em `.github/workflows/ci.yml` e coleta diária agendada em `.github/workflows/smart_collect.yml`) |
| **Deploy & Hospedagem** | **Streamlit Community Cloud** ([fertipartner.streamlit.app](https://fertipartner.streamlit.app)) com ponte segura `secrets_bridge.py` (`st.secrets` -> `os.environ`) |

---

## 2. Arquitetura do Software (Clean Architecture)

O sistema adota **Clean Architecture** com fluxo estritamente unidirecional de dependências:

```text
Presentation (Streamlit Views, Cache Adapters & Secrets Bridge)
      │ chama
      ▼
Application (Use Cases, Query Services, AI Orchestrator & ToolRegistry)
      │ coordena                      ▲ implementa (Ports / Protocols)
      ▼                               │
Domain (Regras Puras, Analytics,     Infrastructure (Supabase 4NF, Collectors,
        Sentiment, Guardrails,        Google News RSS, GeminiClient, AI Store)
        Credentials, Ports)
```

### Regras de Dependência (Validadas em Teste Automatizado)
- **`domain/`**: zero dependências de infraestrutura, apresentação ou `streamlit`.
- **`application/`**: depende exclusivamente de `domain/` e abstrações (`Protocol`).
- **`infrastructure/`**: implementa persistência, coletores externos, RSS e gateway LLM (sem `import streamlit`).
- **`presentation/`**: apenas renderização visual, ponte de secrets e cache fino — **nenhuma regra de negócio** reside no front-end.

### Estrutura de Diretórios

```text
FertiPartner/
├── .github/workflows/                   # ci.yml (testes) e smart_collect.yml (coleta diária 08:00 UTC)
├── docs/                                # Arquitetura, modelo 4NF, ADRs, boas práticas de APIs, engenharia e produto
├── infrastructure/supabase/             # schema.sql (4NF + RLS) e migrações SQL versionadas
├── plans/                               # Planos ativos e concluídos de engenharia
├── scripts/                             # smart_collect.py, coletores CLI e utilitários de manutenção
├── src/
│   ├── domain/                          # Catálogo agronômico canônico e fichas fixas de micronutrientes
│   └── app/
│       ├── domain/
│       │   ├── ai/                      # entities, ports (Protocols), credentials (SecretApiKey),
│       │   │                            # guardrails multi-turno, prompts e tools_schema
│       │   ├── analytics/               # market_rules, comparative (HHI, ±1σ, CV%) e observability_rules
│       │   └── news/                    # sentiment (categorização, filtros e polaridade léxica)
│       ├── application/
│       │   └── use_cases/
│       │       ├── ai/                  # copilot_orchestrator, tool_registry, tool_executor,
│       │       │                        # product_diagnostic_use_case, executive_briefing_use_case, rate_limiter
│       │       ├── market/              # market_query_service (compartilhado por UI e IA)
│       │       └── news/                # news_service (compartilhado por UI e IA)
│       ├── infrastructure/
│       │   ├── ai/                      # gemini_client (header auth, circuit breaker, SSE) e supabase_ai_store
│       │   ├── collectors/              # base, comex_stat, comtrade, faostat, faostat_prices, fred, worldbank
│       │   ├── faostat/                 # auth (renovação automática de JWT Cognito)
│       │   ├── http/                    # resilient_client (backoff exponencial + full jitter)
│       │   ├── news/                    # google_news_rss_client
│       │   └── supabase/                # config, client, market_repository (paginação + fallback admin->anon)
│       └── presentation/streamlit/
│           ├── components/              # Componentes visuais puros (ui.py)
│           ├── pages/                   # Pontos de entrada de rotas (01..14 + catálogo)
│           ├── secrets_bridge.py        # Ponte segura st.secrets -> os.environ (raiz e seções TOML)
│           ├── services/                # Adaptadores finos de cache (data_service, news_service, ai_service)
│           └── views/                   # Vistas limpas de apresentação (v01..v14, v_fertilizer_detail, v_micronutrients)
└── tests/                               # Suíte TDD (479 testes unitários + integração + E2E)
```

---

## 3. Modelagem de Dados (4NF no Supabase / PostgreSQL)

O banco relacional segue a **Quarta Forma Normal (4NF)** com Row Level Security (RLS) ativo e views configuradas com `security_invoker = true`:

- **Tabelas de Fatos:** `trade_records`, `brazil_trade_details`, `production_records`, `price_records` (`standard_price_usd_per_mt` nullable para preservar `INDEX_PTS` e `MMBTU`), `consumption_records` e `country_indicators`.
- **Catálogo e Dimensões:** `fertilizers`, `fertilizer_categories`, `fertilizer_nutrients`, `fertilizer_synonyms`, `fertilizer_classifications`, `countries`, `regions`, `measurement_units`, `currencies` e `price_markets`.
- **Governança e Auditoria:** `data_organizations`, `data_sources`, `data_collection_runs` e `raw_data` (sanitização de metadados voláteis + hash SHA-256 + upsert canônico por `(source_id, endpoint_url)` evitando órfãos).
- **Cache e Telemetria de IA:** `ai_insights_cache` (TTL + invalidação por `data_version`) e `ai_telemetry_logs`.
- **Views Analíticas:** `v_fertilizer_profiles`, `v_global_production_rankings`, `v_bilateral_trade_flows`, `v_brazil_external_dependency`, `v_price_benchmark_trends` e `v_data_consistency_matrix`.

---

## 4. Fontes de Dados, Pipelines e SLAs Operacionais

A ingestão automatizada é executada diariamente às `08:00 UTC` via GitHub Actions (`.github/workflows/smart_collect.yml`) com `scripts/smart_collect.py` (detecção paginada de gaps, exclusão de meses futuros do ano corrente e execução idempotente):

- **MDIC Comex Stat:** atualização mensal consolidada da balança comercial brasileira por NCM e UF.
- **UN Comtrade:** matrizes bilaterais anuais/mensais globais por código HS (6 dígitos), agrupadas para respeitar a cota de 500 req/dia.
- **FAOSTAT (`RFB`/`RFN`):** censo anual de produção industrial e balanço de nutrientes (defasagem estrutural típica de 1 a 2 anos).
- **FRED:** séries mensais de índices PPI de fertilizantes (`INDEX_PTS`) e Gás Natural Henry Hub (`MMBTU`).
- **World Bank (WDI):** intensidade de uso de fertilizantes (`kg/ha`) e indicadores macro por país.
- **Google News RSS:** captura sob demanda com corte de 180 dias (7 dias no Briefing Semanal) e cache de 10 minutos.

---

## 5. Engenharia do FertiPartner.AI

- **Ports & Adapters:** `FertiPartnerAIOrchestrator`, `ProductDiagnosticUseCase` e `ExecutiveBriefingUseCase` dependem apenas dos protocols em `src/app/domain/ai/ports.py`.
- **9 Ferramentas Determinísticas (`ToolRegistry`):**
  1. `get_fertilizer_technical_spec` — ficha agronômica canônica.
  2. `get_price_trends` — séries históricas agrupadas por benchmark com unidade real preservada.
  3. `get_trade_and_import_flows` — fluxos bilaterais filtrados por `flow_type` e `year`, ordenados por volume.
  4. `get_brazil_supply_balance` — balanço físico nacional preservando `null` em anos pendentes.
  5. `get_global_production_rankings` — ranking mundial + cálculo determinístico de HHI.
  6. `get_brazil_uf_distribution` — distribuição aduaneira real por UF.
  7. `get_data_coverage` — volume real por tabela e horário da última coleta.
  8. `get_recent_news_7d` — notícias filtradas por tópico, nutriente e janela configurável em dias.
  9. `get_market_sentiment_barometers` — barômetros quantitativos de sentimento setorial.
- **Segurança de API Keys (BYOK e Sistema):**
  - `SecretApiKey` impede vazamento em `repr`/`str`; `scrub_secret()` higieniza logs e mensagens de erro.
  - Autenticação exclusivamente via cabeçalho `x-goog-api-key` (nunca em `?key=` na URL).
  - `SessionRateLimiter` protege a chave compartilhada de infraestrutura; BYOK opera em memória de sessão com a própria cota do usuário.
- **Guardrails & Resiliência:**
  - `AIGuardrails` multi-turno + sanitização e delimitação `<untrusted_external_data>` contra *Indirect Prompt Injection* em notícias RSS.
  - `ModelCircuitBreaker` com cooldown em HTTP 429/404, backoff exponencial com jitter em 503, compactação de histórico de tools, síntese final obrigatória sem tools ao atingir `MAX_TOOL_TURNS`, Structured Outputs JSON, streaming SSE e telemetria persistente/em memória.

---

## 6. Qualidade, Testes (TDD), CI/CD e Variáveis de Deploy

- **Suíte Automatizada:** 479 testes unitários determinísticos (`uv run pytest tests/unit -q`) e checagem estática de tipos (`uv run pyright`), sem dependência de credenciais de produção.
- **CI (`.github/workflows/ci.yml`):** executa `uv sync --locked` e `uv run pytest -m "not integration"` a cada push na `main` e Pull Request.
- **Configuração de Secrets no Streamlit Cloud (`Settings > Secrets`):**
  ```toml
  SUPABASE_URL = "https://seu-projeto.supabase.co"
  SUPABASE_KEY = "sua-chave-anon-ou-publishable"
  SUPABASE_SERVICE_ROLE_KEY = "sua-chave-service-role-ou-secret"
  GEMINI_API_KEY = "sua-chave-gemini"
  ```
  O módulo `src/app/presentation/streamlit/secrets_bridge.py` aceita tanto chaves na raiz quanto seções `[supabase]` / `[gemini]` e possui fallback automático para a chave pública caso a `service_role` falhe validação.

---

## 7. Documentação Técnica Complementar

- [Visão Geral da Arquitetura](./docs/architecture/overview.md)
- [Arquitetura do Sistema e IA](./docs/architecture/architecture.md)
- [Modelo de Dados Relacional (4NF)](./docs/architecture/data-model.md)
- [Boas Práticas e Cotas das APIs Externas](./docs/architecture/external-apis-best-practices.md)
- [ADR-0001 — Arquitetura 4NF no Supabase](./docs/architecture/decisions/0001-supabase-4nf-data-architecture.md)
- [Convenções de Engenharia](./docs/engineering/conventions.md)
- [Estratégia de Testes (TDD)](./docs/engineering/testing.md)
- [Definition of Done (DoD)](./docs/engineering/definition-of-done.md)
- [Visão de Produto](./docs/product/vision.md) e [Requisitos do Sistema](./docs/product/requirements.md)
