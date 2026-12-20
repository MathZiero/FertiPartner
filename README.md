# FertiPartner

**Acesse a plataforma online:** [fertipartner.streamlit.app](https://fertipartner.streamlit.app)

O **FertiPartner** é uma plataforma de inteligência de mercado voltada à cadeia de fertilizantes agrícolas (Nitrogênio, Fósforo, Potássio, Enxofre e Micronutrientes). Seu propósito é reunir em um único ambiente informações oficiais de produção mundial, comércio exterior, evolução de preços, notícias do setor e análises apoiadas por inteligência artificial.

Este documento está dividido em dois blocos:
1. **Visão de Produto:** apresentação em linguagem executiva do que a plataforma entrega para a tomada de decisão no agronegócio.
2. **Visão de Software:** tecnologias utilizadas, arquitetura técnica, modelagem de dados, pipelines automatizados e engenharia de IA.

---

# Bloco 1 — Visão de Produto

## 1. Qual problema o FertiPartner resolve

O Brasil figura entre os maiores consumidores mundiais de fertilizantes e depende fortemente de importações para abastecer suas safras. No dia a dia, acompanhar esse mercado exige consultar separadamente portais de comércio exterior, organismos internacionais, séries de preços e notícias setoriais — cada um em um formato, idioma e calendário diferente.

O FertiPartner resolve essa fragmentação reunindo tudo em um só lugar, com um compromisso claro de transparência: **a plataforma trabalha exclusivamente com dados reais e oficiais**. Sempre que ainda não houver registro publicado para um produto ou período, o sistema sinaliza claramente que há **dados insuficientes**, sem preencher lacunas com estimativas artificiais.

## 2. O que o gestor encontra na plataforma

A navegação pela barra lateral esquerda organiza a plataforma em quatro áreas:

### Início (README)
Ponto de entrada com a apresentação completa da plataforma e guia rápido de suas capacidades.

### Catálogo de Fertilizantes (13 produtos)
Páginas dedicadas aos principais insumos utilizados na agricultura brasileira, agrupados por categoria nutricional:
- **Nitrogenados:** Ureia, Amônia Anidra, Nitrato de Amônio e Sulfato de Amônio.
- **Fosfatados:** MAP, DAP, SSP, TSP e Rocha Fosfática.
- **Potássicos:** Cloreto de Potássio (KCl) e Sulfato de Potássio (SOP).
- **Secundários:** Enxofre Elementar.
- **Micronutrientes:** painel técnico de referência para Zinco, Boro, Cobre, Manganês, Molibdênio e Cobalto.

Em cada fertilizante, o gestor encontra em uma única tela:
- **Resumo Estratégico por IA:** leitura executiva sob demanda destacando comportamento de preços, dependência externa e pontos de atenção agronômicos ou logísticos.
- **Produção Global e Mapa:** quem são os maiores produtores mundiais e como a oferta está distribuída pelo globo ao longo dos anos.
- **Comércio Internacional:** mapa das principais rotas entre países exportadores e importadores, mostrando volumes e valores negociados.
- **Histórico de Preços e Índices:** acompanhamento da trajetória de preços e referências internacionais ao longo do tempo, respeitando a unidade original de cada série.
- **Mercado Brasileiro:** comparativo entre produção nacional e importações, evidenciando o consumo aparente e o grau de dependência externa do país.
- **Ficha Técnica Agronômica:** composição nutricional, comportamento no solo, cuidados de armazenagem e identificação comercial.

### Inteligência
- **Análises & Comparações:** permite colocar diferentes fertilizantes lado a lado para avaliar qual subiu ou caiu mais em um período, identificar se um produto está historicamente caro ou barato frente a outro, medir o risco de dependência de poucos países fornecedores e visualizar quais estados brasileiros concentram as importações.
- **Radar de Notícias:** reúne automaticamente notícias recentes sobre o mercado de fertilizantes, traduz o momento do setor em cinco termômetros visuais (*Frete e Logística*, *Produção*, *Consumo e Demanda*, *Preços* e *Geopolítica*) e gera um resumo executivo semanal com o que aconteceu nos últimos dias e o que monitorar na semana seguinte.
- **FertiPartner.AI (Assistente Virtual):** espaço de conversa em português comum para tirar dúvidas estratégicas ou agronômicas — como *"qual a dependência externa da ureia?"* ou *"quais os maiores produtores de potássio?"* — com respostas baseadas diretamente nos dados oficiais carregados na plataforma. O usuário também pode, se desejar, inserir uma chave própria de IA no menu **Configurações** do chat.

### Infraestrutura (Transparência da Base)
Três painéis dedicados que mostram com clareza a saúde das atualizações:
- **Saúde dos Pipelines:** status de cada fonte oficial e data da última atualização realizada.
- **Cobertura do Banco:** visão geral de quantos registros existem e quais anos e produtos já possuem histórico completo.
- **Observabilidade de IA:** acompanhamento do desempenho e da disponibilidade do assistente virtual.

## 3. Glossário Rápido de Mercado e Agronomia

- **Tonelada Métrica (MT):** unidade padrão de volume físico (`1.000 kg`).
- **FOB (Free On Board):** preço da mercadoria embarcada no porto de origem, sem frete marítimo internacional.
- **CFR (Cost and Freight):** preço da mercadoria incluindo o frete marítimo até o porto de destino.
- **NCM / HS:** códigos fiscais oficiais usados para identificar cada fertilizante na aduana brasileira (NCM) e no comércio internacional (HS).
- **PCUR:** limite de umidade do ar acima do qual o fertilizante absorve água e tende a empedrar no armazenamento.

---

# Bloco 2 — Visão de Software

## 1. Tecnologias Utilizadas

### Linguagem & Ambiente
![Python](https://img.shields.io/badge/Python_3.13+-3776AB?style=for-the-badge&logo=python&logoColor=white)
Linguagem principal de todo o back-end, coletores de dados, regras de domínio, orquestração de IA e interface.

![uv](https://img.shields.io/badge/uv-DE5FE9?style=for-the-badge&logo=uv&logoColor=white)
Gerenciador de pacotes, ambiente virtual e lockfile determinístico (`pyproject.toml` e `uv.lock`).

### Camada de Apresentação & Visualização
![Streamlit](https://img.shields.io/badge/Streamlit-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white)
Framework web multipáginas (`st.navigation`, `st.Page`, `st.popover`, `st.status`, `@st.cache_data` e `@st.cache_resource`) e plataforma de hospedagem em produção.

![Plotly](https://img.shields.io/badge/Plotly-3F4F75?style=for-the-badge&logo=plotly&logoColor=white)
Biblioteca de gráficos interativos usada nos mapas coropléticos, diagramas Sankey, séries temporais, heatmaps de cobertura e barômetros semicirculares.

![Pandas](https://img.shields.io/badge/Pandas-150458?style=for-the-badge&logo=pandas&logoColor=white)
Manipulação tabular, agregações temporais e matrizes estatísticas executadas na camada de domínio e aplicação.

### Camada de Dados & Persistência
![Supabase](https://img.shields.io/badge/Supabase-3ECF8E?style=for-the-badge&logo=supabase&logoColor=white)
Plataforma de banco gerenciado com API PostgREST paginada, políticas de Row Level Security (RLS) e views com `security_invoker = true`.

![PostgreSQL](https://img.shields.io/badge/PostgreSQL_4NF-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)
Motor relacional que persiste o schema normalizado em Quarta Forma Normal (4NF), migrações SQL versionadas, cache e telemetria de IA.

### Camada de Inteligência Artificial & Integrações HTTP
![Google Gemini](https://img.shields.io/badge/Google_Gemini_API-8E75B2?style=for-the-badge&logo=googlegemini&logoColor=white)
Motor LLM consumido via API REST (`v1beta`, série Flash 3.x) com autenticação em cabeçalho (`x-goog-api-key`), Function Calling, Structured Outputs JSON e streaming SSE.

![HTTPX](https://img.shields.io/badge/HTTPX-2C5BB4?style=for-the-badge&logo=python&logoColor=white)
Cliente HTTP síncrono com pool de conexões reutilizável, timeouts configuráveis, backoff exponencial com jitter e leitura de streams SSE.

### Qualidade, Testes & Automação (CI/CD)
![pytest](https://img.shields.io/badge/pytest-0A9EDC?style=for-the-badge&logo=pytest&logoColor=white)
Executor oficial da suíte TDD com 478 testes unitários determinísticos, testes de fronteira arquitetural e integração.

![Pyright](https://img.shields.io/badge/Pyright-3178C6?style=for-the-badge&logo=python&logoColor=white)
Verificador estático de tipos aplicado sobre as camadas de domínio, aplicação, infraestrutura e serviços.

![Selenium](https://img.shields.io/badge/Selenium-43B02A?style=for-the-badge&logo=selenium&logoColor=white)
Automação de browser para testes ponta a ponta (E2E) de navegação e renderização das rotas Streamlit.

![GitHub Actions](https://img.shields.io/badge/GitHub_Actions-2088FF?style=for-the-badge&logo=githubactions&logoColor=white)
Automação da pipeline de CI (`.github/workflows/ci.yml`) e execução diária agendada da coleta inteligente de dados (`.github/workflows/smart_collect.yml`).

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
├── infrastructure/supabase/             # schema.sql (4NF + RLS) e migrações SQL versionadas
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
│           ├── pages/                   # Pontos de entrada de rotas (02..14 + catálogo)
│           ├── secrets_bridge.py        # Ponte segura st.secrets -> os.environ (raiz e seções TOML)
│           ├── services/                # Adaptadores finos de cache (data_service, news_service, ai_service)
│           └── views/                   # Vistas limpas de apresentação (v02..v14, v_fertilizer_detail, v_micronutrients)
└── tests/                               # Suíte TDD (478 testes unitários + integração + E2E)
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
- **FRED:** séries mensais de índices PPI de fertilizantes (`INDEX_PTS`, Base 100) e Gás Natural Henry Hub (`MMBTU`, `USD/MMBtu`).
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

## 6. Metodologia Estatística, Qualidade (TDD) & Deploy

### Regras Analíticas na Camada de Domínio (`src/app/domain/`)
- **Índice Base 100:** normalização de séries compatíveis pelo primeiro valor da janela (`valor_t / valor_0 * 100`).
- **Paridade & Bandas (`±1σ`):** razão `A ÷ B` exclusivamente entre séries da mesma unidade, comparada à média histórica e desvio padrão.
- **Índice HHI:** `sum(share_i^2)` (`> 2.500` alta concentração; `1.500–2.500` moderada; `< 1.500` competitiva).
- **Correlação & Volatilidade:** correlação linear de Pearson (`r`) e coeficiente de variação (`CV % = std / mean * 100`).
- **Sentimento NLP Léxico:** polaridade ponderada por confiança entre `-10.0` e `+10.0 pts` (`>= +1.5` Melhorando; `<= -1.5` Piorando).
- **Proteção contra Assimetria Temporal:** registros sem produção anual consolidada permanecem como `PENDING_PRODUCTION` (`apparent_consumption_mt = NULL`, `external_dependency_pct = NULL`).

### Testes Automatizados, CI/CD e Secrets
- **Pirâmide TDD Hermética (80/15/5):** 572 testes automatizados sem dependência de rede externa ou credenciais de produção — 459 unitários (`tests/unit`), 85 de integração multi-camada (`tests/integration`) e 28 jornadas críticas E2E via Streamlit `AppTest` (`tests/e2e`), alcançando ~92% de cobertura na lógica de negócio ativa (`uv run pytest --cov=src`).
- **CI (`.github/workflows/ci.yml`):** executa `uv sync --locked` seguido das etapas isoladas de testes unitários, integração hermética, jornadas críticas E2E e relatório de cobertura a cada push na `main` e Pull Request.
- **Secrets no Streamlit Cloud (`Settings > Secrets`):**
  ```toml
  SUPABASE_URL = "https://seu-projeto.supabase.co"
  SUPABASE_KEY = "sua-chave-anon-ou-publishable"
  SUPABASE_SERVICE_ROLE_KEY = "sua-chave-service-role-ou-secret"
  GEMINI_API_KEY = "sua-chave-gemini"
  ```
  O módulo `src/app/presentation/streamlit/secrets_bridge.py` sincroniza chaves da raiz e de seções `[supabase]`/`[gemini]` para `os.environ`, com fallback automático para a chave pública caso a `service_role` falhe validação.
