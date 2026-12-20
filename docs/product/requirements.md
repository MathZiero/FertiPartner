# Requisitos do Sistema — FertiPartner

Este documento consolida perfis de uso, organização atual dos módulos, requisitos funcionais, requisitos não funcionais e regras de negócio do **FertiPartner**.

---

## 1. Perfis de Uso

- **Usuário Visitante:** acessa [https://fertipartner.streamlit.app](https://fertipartner.streamlit.app) para consultar o catálogo de fertilizantes, gráficos históricos, notícias setoriais e o assistente `FertiPartner.AI`.
- **Usuário Analista:** explora comparações cruzadas (Base 100, paridades `±1σ`, HHI, correlação de Pearson, volatilidade, distribuição por UF) e utiliza o copiloto analítico com perguntas multi-turno ou chave própria (BYOK).
- **Administrador / Engenharia:** acompanha os painéis de Infraestrutura (`Saúde dos Pipelines`, `Cobertura do Banco`, `Observabilidade de IA`), executa `scripts/smart_collect.py` e gerencia migrações/credenciais.

---

## 2. Organização Atual da Plataforma

```text
FertiPartner (https://fertipartner.streamlit.app)
│
├── Visão Geral
│   ├── Início (KPIs reais do banco e acesso rápido)
│   └── Documentação (README)
│
├── Catálogo de Fertilizantes (13 painéis)
│   ├── Primários: Nitrogenados (Ureia, Amônia Anidra, Nitrato de Amônio, Sulfato de Amônio)
│   ├── Primários: Fosfatados (MAP, DAP, SSP, TSP, Rocha Fosfática)
│   ├── Primários: Potássicos (Cloreto de Potássio / KCl, Sulfato de Potássio / SOP)
│   ├── Secundários (Enxofre Elementar)
│   └── Micronutrientes (Zn, B, Cu, Mn, Mo, Co)
│
├── Inteligência
│   ├── Análises & Comparações NPK
│   ├── Radar de Notícias NPK (Feed 180d, Barômetros e Briefing Semanal IA)
│   └── FertiPartner.AI (Chat analítico com 9 tools e BYOK seguro)
│
└── Infraestrutura
    ├── Saúde dos Pipelines
    ├── Cobertura do Banco (Volume por tabela e Heatmap Fertilizante × Ano)
    └── Observabilidade de IA (Latência, cache, fallbacks, guardrails e tokens)
```

---

## 3. Requisitos Funcionais (Status Atual)

| Código | Requisito | Status | Implementação Atual |
| :--- | :--- | :---: | :--- |
| **RF01 / RF02** | Catálogo e páginas individuais de perfil por fertilizante | Implementado | 13 painéis dedicados (`v_fertilizer_detail.py`, `v_micronutrients.py`) |
| **RF03** | Consulta e ranking de produção global | Implementado | Mapa coroplético + ranking + market share (`v_global_production_rankings`) |
| **RF04 / RF05 / RF06** | Importações, exportações e fluxos bilaterais (Sankey) | Implementado | Diagrama Sankey Top 10 + maiores origens/destinos (`v_bilateral_trade_flows`) |
| **RF07 / RF08** | Séries de preços e preservação de unidades originais | Implementado | `v_price_benchmark_trends` preservando `USD/MT`, `INDEX_PTS` e `MMBTU` |
| **RF09** | Visualização histórica com janelas temporais | Implementado | Filtros `1A`, `3A`, `5A`, `Tudo` e médias móveis 3M |
| **RF10** | Indicadores de sazonalidade | Parcial | Séries mensais com variação MoM e janelas; decomposição sazonal dedicada no roadmap |
| **RF11 / RF12** | Comparação entre países e entre fertilizantes | Implementado | `v08_comparative_analytics.py` (Base 100, paridades `±1σ`, HHI, Pearson, CV %) |
| **RF13 / RF14** | Mercado brasileiro e dependência externa | Implementado | `v_brazil_external_dependency` com proteção `PENDING_PRODUCTION` + distribuição UF |
| **RF15** | Participação de mercado global | Implementado | Market share por país em produção, exportação e importação + índice HHI |
| **RF16 / RF17** | Filtros interativos e rastreabilidade de fonte | Implementado | Filtros por ano/unidade/série/tópico e metadados de fonte no banco e no README |
| **RF18 / RF19 / RF20** | Coleta automatizada, auditoria e camada raw | Implementado | `smart_collect.py` (cron diário 08:00 UTC), `data_collection_runs` e `raw_data` sanitizada |
| **RF21** | Padronização de fertilizantes | Implementado | Catálogo canônico 4NF com sinônimos, NCM, HS6, CAS e `find_fertilizer_in_catalog` |
| **RF22** | Página inicial com indicadores reais | Implementado | `v01_inicio.py` com status real de conexão, volume analítico e última coleta |
| **RF23** | Inteligência setorial e insights por IA | Implementado | `FertiPartner.AI` (chat com 9 tools), Diagnóstico por Produto, Briefing Semanal e barômetros de sentimento |
| **RF24** | Exportação de dados (CSV/XLSX/JSON) | Adiado | Removido intencionalmente da UI para manter experiência limpa; avaliável em versões futuras |

---

## 4. Requisitos Não Funcionais

- **RNF01 — Qualidade dos dados:** validação de tipos, unidades, duplicidades e ausência de dados sintéticos.
- **RNF02 — Rastreabilidade:** vínculo direto entre fatos, `data_sources`, `data_collection_runs` e `raw_data` (SHA-256).
- **RNF03 — Reprodutibilidade:** pipelines idempotentes via `UPSERT`, `uv.lock` e migrações SQL versionadas.
- **RNF04 — Extensibilidade:** Clean Architecture com `Ports`/`Protocols` desacoplando coletores, banco, notícias e provedores de IA.
- **RNF05 — Desempenho:** views analíticas no PostgreSQL, paginação determinística PostgREST, `@st.cache_data`, `@st.cache_resource` e `ai_insights_cache`.
- **RNF06 — Usabilidade:** interface limpa sem paredes de texto explicativo (documentação centralizada no `README.md`) e observabilidade segmentada em 3 páginas espaçadas.
- **RNF07 — Integridade histórica:** upsert controlado com auditoria de coletas e `data_status`.
- **RNF08 — Segurança:** RLS no Supabase, credenciais mascaradas (`SecretApiKey`, `scrub_secret`), envio de chaves de IA via header `x-goog-api-key`, BYOK em memória de sessão, `SessionRateLimiter` e `AIGuardrails` multi-turno + proteção contra Indirect Prompt Injection.

---

## 5. Regras de Negócio Invioláveis

- **RN01 — Fonte obrigatória:** todos os indicadores derivam de fontes oficiais registradas ou cálculos determinísticos documentados no `README.md`.
- **RN02 — Preservação da unidade original:** séries `INDEX_PTS` e `MMBTU` nunca são convertidas artificialmente para `USD/MT`.
- **RN03 — Comparabilidade:** gráficos comparativos, paridades e correlações operam exclusivamente entre séries da mesma unidade compatível.
- **RN04 — Dados ausentes != Zero:** ausência de produção ou cotação é preservada como `null` e exibida como **"Dados insuficientes"**, nunca como `0.0`.
- **RN05 — Transparência de IA:** respostas do assistente e diagnósticos citam ferramentas/fontes consultadas e declaram lacunas de dados explicitamente.
- **RN06 — Cálculos determinísticos:** HHI, paridades `±1σ`, Base 100, dependência externa, correlação de Pearson, volatilidade CV % e sentimento residem em funções puras testadas em `src/app/domain/`.
