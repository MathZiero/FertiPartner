# FertiPartner

Plataforma de inteligência de mercado, análise de dados reais e suporte analítico por IA para a cadeia produtiva e comercial de fertilizantes agrícolas (Macronutrientes Primários N-P-K, Secundários e Micronutrientes).

Este documento concentra **toda a documentação conceitual, regras metodológicas, glossário de unidades, arquitetura de software e políticas operacionais** do FertiPartner, mantendo a interface do aplicativo limpa e focada em dados reais.

---

## Proposta de Valor

### Perspectiva de Agronegócio
O Brasil é o quarto maior consumidor global de fertilizantes e depende fortemente de importações para suprir a demanda das safras. O FertiPartner centraliza dados oficiais para apoiar decisões de:
- **Mitigação de Risco de Suprimento:** monitoramento de volumes aduaneiros, origens exportadoras e concentração global de oferta (HHI).
- **Acompanhamento de Preços e Paridades:** séries reais de cotações, índices de preços ao produtor (FRED PPI), insumos energéticos (Henry Hub) e paridades relativas com bandas estatísticas (`±1σ`).
- **Logística e Distribuição no Brasil:** fluxos bilaterais, balanço físico nacional (produção doméstica vs. importações) e distribuição por Unidade Federativa (UF).
- **Referência Agronômica:** fichas técnicas com fórmulas químicas, garantias nutricionais, limites de higroscopicidade (PCUR) e códigos fiscais (NCM/HS/CAS).

### Princípio de Dados Reais
A aplicação opera **exclusivamente com dados reais** persistidos no Supabase (PostgreSQL) e feeds RSS públicos. Quando não há dados coletados para um período, produto ou tabela, a interface exibe explicitamente **"Dados insuficientes"** em vez de valores fictícios ou interpolados.

---

## Arquitetura do Software (Clean Architecture)

O projeto segue rigorosamente a **Clean Architecture** com fluxo unidirecional de dependências:

```text
Presentation (Streamlit Views & Cache Adapters)
      │ chama
      ▼
Application (Use Cases, Query Services, AI Orchestrator & ToolRegistry)
      │ coordena                      ▲ implementa (Ports/Protocols)
      ▼                               │
Domain (Regras Puras, Analytics,     Infrastructure (Supabase 4NF, Collectors,
        Sentiment, Guardrails,        Google News RSS, GeminiClient, AI Store)
        Credentials, Ports)
```

### Estrutura de Diretórios

```text
FertiPartner/
├── docs/                                # Documentação de arquitetura, ADRs e engenharia
├── infrastructure/supabase/             # Schema 4NF, views analíticas, RLS e migrações SQL
├── plans/                               # Planos ativos e concluídos de engenharia
├── scripts/                             # Coletores CLI, smart_collect e manutenção
├── src/
│   ├── domain/                          # Catálogo agronômico canônico e especificações fixas
│   └── app/
│       ├── domain/
│       │   ├── ai/                      # Entidades, Ports (Protocols), Credentials (SecretApiKey),
│       │   │                            # Tools Schema, Prompts e AIGuardrails multi-turno
│       │   ├── analytics/               # Regras puras de mercado, comparativos (HHI, ±1σ, CV%)
│       │   │                            # e métricas de observabilidade
│       │   └── news/                    # Categorização e cálculo léxico de sentimento
│       ├── application/
│       │   └── use_cases/
│       │       ├── ai/                  # FertiPartnerAIOrchestrator, ToolRegistry,
│       │       │                        # ProductDiagnosticUseCase, ExecutiveBriefingUseCase,
│       │       │                        # SessionRateLimiter
│       │       ├── market/              # MarketQueryService (compartilhado por UI e IA)
│       │       └── news/                # NewsQueryService (compartilhado por UI e IA)
│       ├── infrastructure/
│       │   ├── ai/                      # GeminiClient (header auth, circuit breaker, SSE),
│       │   │                            # SupabaseAIStore (cache persistente + telemetria)
│       │   ├── collectors/              # MDIC Comex Stat, UN Comtrade, FAOSTAT, FRED, World Bank
│       │   ├── http/                    # Cliente HTTP resiliente com backoff exponencial e jitter
│       │   ├── news/                    # GoogleNewsRssClient
│       │   └── supabase/                # SupabaseClientManager, SupabaseMarketRepository
│       └── presentation/streamlit/
│           ├── components/              # Componentes visuais puros (sem lógica de negócio)
│           ├── pages/                   # Pontos de entrada de rotas
│           ├── services/                # Adaptadores finos de cache (@st.cache_data / @st.cache_resource)
│           └── views/                   # Vistas limpas de apresentação
└── tests/                               # Suíte automatizada TDD (450+ testes unitários)
```

### Regras de Dependência
- **`domain/`**: zero dependências de infraestrutura ou apresentação.
- **`application/`**: depende exclusivamente de `domain/` e abstrações (`Protocols`).
- **`infrastructure/`**: implementa contratos de persistência, APIs externas e LLM.
- **`presentation/`**: apenas renderização visual e cache fino de sessão/UI — **nenhuma regra de negócio** reside no front-end.

---

## Modelagem de Dados (4NF no Supabase / PostgreSQL)

O banco adota **Quarta Forma Normal (4NF)** com Row Level Security (RLS) ativo (leitura pública via `anon`, escrita restrita à `service_role`):

- **Tabelas de Fatos:**
  - `trade_records`: fluxos bilaterais de comércio exterior (volume padronizado em MT, valor USD, `period_start_date`, `period_type`).
  - `brazil_trade_details`: detalhamento aduaneiro brasileiro por UF.
  - `production_records`: volumes anuais de produção industrial por país e fertilizante.
  - `price_records`: séries históricas de preços e índices com preservação de unidade original (`MT`, `INDEX_PTS`, `MMBTU`).
  - `consumption_records`: balanço e consumo agrícola.
  - `country_indicators`: indicadores macroeconômicos e agrícolas por país.
- **Governança, Auditoria e IA:**
  - `data_sources` e `data_collection_runs`: cadastro de provedores e trilha de auditoria das coletas.
  - `raw_data`: payloads brutos sanitizados com idempotência por `payload_hash` (SHA-256) e upsert por `(source_id, endpoint_url)`.
  - `ai_insights_cache`: cache persistente de diagnósticos e briefings vinculado à versão da última coleta.
  - `ai_telemetry_logs`: telemetria operacional de latência, taxa de sucesso, fallback, cache hit, guardrails e tokens.

---

## Fontes de Dados & Políticas Operacionais (SLAs)

- **MDIC Comex Stat:** atualização mensal consolidada da balança comercial brasileira por NCM e UF (geralmente até o 10º dia útil do mês subsequente).
- **UN Comtrade:** matrizes bilaterais anuais e mensais globais por código HS (6 dígitos).
- **FAOSTAT:** censo anual de produção industrial e indicadores agrícolas globais (defasagem estrutural típica de 1 a 2 anos).
- **FRED (Federal Reserve Economic Data):** séries mensais de índices PPI de fertilizantes (Base 100) e Gás Natural Henry Hub (`USD/MMBtu`).
- **World Bank:** indicadores agrícolas e econômicos por país.
- **Google News RSS:** captura sob demanda de publicações setoriais em português com corte temporal de até 180 dias (e recorte de 7 dias para o Briefing Semanal).
- **Proteção contra Assimetria Temporal:** quando há registros de importação para um ano mas a produção nacional ainda não foi publicada pelo censo, o balanço brasileiro é marcado como `PENDING_PRODUCTION` e os campos de consumo aparente e dependência externa permanecem `null` (`Dados insuficientes`), evitando falsas taxas de 0% ou 100%.

---

## Arquitetura do FertiPartner.AI

### Desacoplamento (Ports & Adapters)
- Os casos de uso (`FertiPartnerAIOrchestrator`, `ProductDiagnosticUseCase`, `ExecutiveBriefingUseCase`) dependem exclusivamente dos protocols `LLMGateway`, `MarketDataPort`, `NewsDataPort`, `AICachePort` e `AITelemetryPort`.
- Todas as consultas a dados passam pelo `ToolRegistry`, compartilhando os mesmos serviços de aplicação da interface (`MarketQueryService` e `NewsQueryService`).

### Ferramentas Analíticas Reais (9 Tools)
1. `get_fertilizer_technical_spec`: ficha agronômica canônica (fórmula, NCM, CAS, garantias, PCUR).
2. `get_price_trends`: séries históricas preservando unidade real (`USD/MT`, `Índice PPI`, `USD/MMBtu`) agrupadas por benchmark.
3. `get_trade_and_import_flows`: fluxos bilaterais filtrados por `flow_type` (`IMPORT`/`EXPORT`) e ano, ordenados por volume.
4. `get_brazil_supply_balance`: consumo aparente, produção nacional, importações e dependência externa (preservando `null` quando pendente).
5. `get_global_production_rankings`: ranking de países produtores com cálculo determinístico de market share e **HHI**.
6. `get_brazil_uf_distribution`: participação real por Unidade Federativa (UF).
7. `get_data_coverage`: volume real por tabela e horário da última coleta no Supabase.
8. `get_recent_news_7d`: notícias filtradas por tópico, nutriente e janela configurável em dias (`7` no briefing semanal, até `180` no chat).
9. `get_market_sentiment_barometers`: pontuação quantitativa dos 5 barômetros setoriais.

### Segurança de API Keys (BYOK) & Guardrails
- **Credenciais endurecidas:** `SecretApiKey` valida formato e nunca expõe o segredo em `repr`/`str`; `scrub_secret()` remove qualquer vazamento acidental em mensagens de erro ou logs.
- **Cabeçalho HTTP seguro:** a chave é enviada exclusivamente via header `x-goog-api-key` (nunca via query string `?key=`).
- **BYOK em memória de sessão:** o usuário pode configurar sua própria chave no popover **Configurações** do chat; a chave fica apenas em `st.session_state`, nunca é gravada em disco/cache, e a chave padrão do servidor jamais tem prefixo ou sufixo exibido na tela.
- **Rate Limiting:** `SessionRateLimiter` protege a chave compartilhada de infraestrutura por janela móvel; usuários com BYOK utilizam a própria cota.
- **AIGuardrails Multi-Turno e Anti Indirect Prompt Injection:**
  - Bloqueio determinístico de prompt injection, jailbreak e exfiltração de instruções.
  - Suporte a perguntas de acompanhamento contextual em conversas ativas (*"E em 2023?"*, *"Compare os dois"*, *"Resuma em tabela"*).
  - Sanitização e delimitação `<untrusted_external_data>` para conteúdos externos vindos de RSS antes do envio ao LLM.

### Resiliência, Structured Outputs, Streaming & Telemetria
- **Circuit Breaker por modelo:** modelos que retornam HTTP 429 ou 404 entram em cooldown automático, evitando latência repetida.
- **Retentativa com backoff exponencial + jitter:** mitiga picos transitórios (HTTP 503).
- **Compactação de histórico e síntese obrigatória:** resultados antigos de ferramentas são compactados para controle de tokens; ao atingir `MAX_TOOL_TURNS`, o orquestrador executa uma síntese final sem ferramentas.
- **Structured Outputs + Cache Persistente:** Diagnósticos de Produto e Briefings Semanais utilizam schema JSON validado e cache em `ai_insights_cache` (com fallback em memória) invalidado automaticamente pela versão da última coleta.
- **Streaming SSE:** `GeminiClient.stream_content` suporta leitura incremental via `:streamGenerateContent?alt=sse`.
- **Observabilidade de IA:** métricas de latência, taxa de sucesso, fallback, cache hit, guardrails, tokens e ferramentas acionadas disponíveis na página **Infraestrutura > Observabilidade de IA**.

---

## Metodologia dos Indicadores Analíticos

### Análise de Sentimento de Notícias (NLP Léxico)
1. **Extração:** títulos e resumos das matérias captadas no feed RSS dos últimos 180 dias.
2. **Segmentação:** classificação em 5 eixos (`Frete & Logística`, `Produção & Indústria`, `Consumo & Demanda`, `Preços & Mercado`, `Geopolítica & Comércio`) e por grupo nutricional.
3. **Pontuação Contínua:** polaridade líquida ponderada por fator de confiança na escala de **-10.0 a +10.0 pontos**:
   - **Melhorando:** `>= +1.5 pts`
   - **Estável:** entre `-1.4` e `+1.4 pts`
   - **Piorando:** `<= -1.5 pts`

### Indicadores Estatísticos e de Mercado
- **Índice Base 100:** normalização de séries de preços pelo primeiro valor da janela selecionada (`valor_t / valor_0 * 100`).
- **Paridade & Bandas (`±1σ`):** razão `A ÷ B` exclusivamente entre séries de mesma unidade, comparada à média histórica e desvio padrão (`±1σ`).
- **Índice Herfindahl-Hirschman (HHI):** soma dos quadrados das participações percentuais (`sum(share_i^2)`):
  - `> 2.500 pts`: alta concentração (risco geopolítico elevado);
  - `1.500 a 2.500 pts`: concentração moderada;
  - `< 1.500 pts`: mercado competitivo.
- **Correlação de Pearson (`r`):** correlação linear entre séries temporais reais na mesma unidade (`-1.0` a `+1.0`).
- **Volatilidade (`CV %`):** coeficiente de variação (`desvio_padrão / média * 100`).

---

## Glossário de Unidades e Termos Aduaneiros

- **MT (ou t):** Tonelada Métrica (`1.000 kg`).
- **k MT / M MT:** Milhares / Milhões de Toneladas Métricas.
- **USD/MT:** Dólares americanos por tonelada métrica de produto físico.
- **Índice PPI (Base 100):** Producer Price Index (índice de preço ao produtor dos EUA via FRED — não equivale a USD/MT).
- **USD/MMBtu:** Dólares por milhão de BTUs (referência de gás natural Henry Hub).
- **% p/p:** Porcentagem em massa do nutriente garantido no fertilizante (ex.: Ureia `46% N`).
- **FOB (Free On Board):** preço da mercadoria embarcada no porto de origem (sem frete marítimo internacional).
- **CFR (Cost and Freight):** preço da mercadoria incluindo frete marítimo até o porto de destino.
- **NCM (8 dígitos):** Nomenclatura Comum do Mercosul utilizada pela Receita Federal e MDIC.
- **HS Code (6 dígitos):** Sistema Harmonizado internacional (UN Comtrade).
- **CAS RN:** Chemical Abstracts Service Registry Number (identificador químico único).
- **PCUR:** Ponto Crítico de Umidade Relativa — limite de umidade do ar acima do qual o fertilizante absorve água e empedra.

---

## Módulos da Interface

- **Visão Geral:** `Início` (status real e acesso rápido) e `Documentação (README)`.
- **Catálogo de Fertilizantes:** 13 painéis dedicados (Nitrogenados, Fosfatados, Potássicos, Secundários e Micronutrientes).
- **Inteligência:** `Análises & Comparações`, `Radar de Notícias NPK` e `FertiPartner.AI`.
- **Infraestrutura:**
  - `Saúde dos Pipelines`: status por provedor em cards e histórico filtrável de coletas.
  - `Cobertura do Banco`: volume real por tabela e heatmap temporal Fertilizante × Ano.
  - `Observabilidade de IA`: latência, cache hit, fallbacks, guardrails e uso de ferramentas.

---

## Primeiros Passos

### Pré-requisitos
- **Python 3.13+**
- **uv** (gerenciador de dependências)

### Instalação
```bash
git clone https://github.com/MathZiero/FertiPartner.git
cd FertiPartner
uv sync
```

### Variáveis de Ambiente (`.env`)
```dotenv
# Supabase / PostgreSQL
SUPABASE_URL="https://seu-projeto.supabase.co"
SUPABASE_KEY="sua-chave-anon-publica"
SUPABASE_SERVICE_ROLE_KEY="sua-chave-service-role-admin"

# API de IA (FertiPartner.AI — opcional se o usuário usar BYOK)
GEMINI_API_KEY="sua-chave-de-api"

# APIs Externas de Coleta
FRED_API_KEY="sua-chave-fred"
COMTRADE_API_KEY="sua-chave-comtrade"
FAOSTAT_USERNAME="seu-usuario-fao"
FAOSTAT_PASSWORD="sua-senha-fao"
```

### Execução
```bash
# Iniciar o painel Streamlit
uv run streamlit run src/app/presentation/streamlit/dashboard.py

# Coleta inteligente de gaps
uv run python scripts/smart_collect.py --mode auto

# Suíte de testes unitários (TDD)
uv run pytest tests/unit -q

# Verificação estática de tipos
uv run pyright
```

---

## Diretrizes de Engenharia
- Seguir estritamente `AGENTS.md`, `skills/tdd/skill.md` e `skills/ci-cd/skill.md`.
- Sem emojis na interface e relatórios institucionais.
- Sem credenciais em logs, URLs ou repositórios.
