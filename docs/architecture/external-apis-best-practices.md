# Diretrizes e Boas Práticas de Requisições das Fontes de Dados

Este documento estabelece as especificações técnicas, cotas, limites de taxa (*rate limits*), estratégias de paginação e padrões de resiliência para os pipelines de ingestão e serviços externos do **FertiPartner**.

O objetivo é garantir a integridade da coleta sem estourar limites de requisição (`HTTP 429`), prevenir bloqueios de IP, evitar bloat em `raw_data` e assegurar idempotência no banco em 4NF.

---

## 1. Matriz de Limites e Especificações por Fonte

| Fonte / Serviço | Autenticação | Rate Limit Seguro | Cota / Restrição Principal | Throttling | Timeout | Estratégia Principal |
| :--- | :--- | :--- | :--- | :---: | :---: | :--- |
| **UN Comtrade (ONU)** | `Ocp-Apim-Subscription-Key` (Header) | **1 req / 2,0s** | **500 chamadas / dia** (Free Tier); até 100k registros/chamada | HTTP 429 | 30s | Consultas agrupadas por ano e código HS; evita chamadas país a país. |
| **FRED (St. Louis Fed)** | `api_key` (Query Param) | **1 req / 1,0s** (oficial: 120 req/min) | Sem cota diária explícita | HTTP 429 | 15s | Consulta única a partir do menor ano faltante (`observation_start`). Preserva `INDEX_PTS` e `MMBTU`. |
| **Comex Stat (MDIC - Brasil)** | Pública (sem token) | **1 req / 2,5s** | Bloqueio temporário por rajada/volume | HTTP 429 / msg 10s | 30s | Filtragem estrita por NCM em blocos mensais/anuais; pausa de 12s em throttling. |
| **FAOSTAT Produção (ONU)** | `Bearer <JWT>` (Cognito, 60 min) | **1 req / 2,0s** | Cloudflare / timeouts em queries amplas | HTTP 429 / 504 / 521 | 35s | Auto-renovação via `FAOSTATAuthManager`. Filtragem estrita em `RFB`/`RFN` antes de gravar `raw_data`. |
| **FAOSTAT Preços PP (ONU)** | `Bearer <JWT>` (Cognito, 60 min) | **1 req / 2,0s** | Domínio `PP` retorna culturas agrícolas gerais | HTTP 429 / 504 / 521 | 35s | Filtragem rigorosa pré-`raw_data`; ignora payloads sem itens de fertilizantes. |
| **World Bank Indicators (WDI)** | Pública (sem token) | **1 req / 1,0s** | API REST v2 aberta | HTTP 429 | 20s | Agrupamento de países por ponto-e-vírgula; executa 1x por rodada do `smart_collect`. |
| **Google News RSS** | Pública (RSS XML) | Paralelo limitado (`max_workers=8`) | Cache de 10 min na UI | Timeout 8s | 8s | Corte temporal de 180 dias (7 dias no briefing semanal) + sanitização contra indirect injection. |
| **Google Gemini API (IA)** | `x-goog-api-key` (Header) | Circuit breaker + rate limit por sessão | Quotas por modelo Flash | HTTP 429 / 503 | 90s | Header auth (nunca `?key=` na URL), cooldown por modelo em 429/404 e backoff exponencial + jitter em 503. |

---

## 2. Detalhamento por Provedor e Táticas de Engenharia

### 2.1. UN Comtrade (Comércio Bilateral Global)
- **Agrupamento:** consultar por código HS (`310210`, `310540`, `310420`, etc.) e ano, aproveitando o teto de 100.000 registros por resposta para economizar a cota diária de 500 chamadas.
- **Limpeza pré-raw:** armazenar em `raw_data` apenas os campos relevantes de comércio (removendo chaves nulas e descrições redundantes).

### 2.2. FRED (Federal Reserve Economic Data)
- **Ingestão Consolidada:** no `smart_collect.py`, o FRED é chamado uma única vez a partir do menor ano faltante (`observation_start = min_year`), evitando loops repetidos ano a ano.
- **Preservação de Unidades Reais (RN02 / RN03):**
  - Séries de índice PPI (`WPU0652013A6`, `WPU0652026A`, `PCU325311325311`, `WPU065201`, `WPU065202`, `WPU0652013A5`, `WPU06520201`, `WPU06520202`) são gravadas com `original_unit_code = 'INDEX_PTS'` e `standard_price_usd_per_mt = NULL`.
  - A série de gás natural (`DHHNGSP`, proxy de 70–80% do custo energético de amônia/ureia) é gravada com `original_unit_code = 'MMBTU'` e `standard_price_usd_per_mt = NULL`.
  - Nunca se converte índice PPI ou `USD/MMBtu` em `USD/MT`.

### 2.3. Comex Stat (MDIC — Brasil)
- Filtrar exclusivamente pelos NCMs oficiais de fertilizantes (`31021010`, `31054000`, `31042090`, etc.), gravando `trade_records` + detalhamento por UF em `brazil_trade_details`.
- Ignorar meses futuros do ano corrente na detecção de gaps.
- Em caso de aviso de limite do portal, aguardar 12 segundos antes da retentativa.

### 2.4. FAOSTAT (Produção e Balanço de Nutrientes — `RFB` / `RFN`)
- Utilizar `FAOSTATAuthManager` ([`src/app/infrastructure/faostat/auth.py`](../../src/app/infrastructure/faostat/auth.py)) para renovação automática de JWT Cognito.
- Filtrar os itens de fertilizantes **antes** de persistir em `raw_data`, descartando respostas vazias ou sem correspondência no catálogo.

### 2.5. World Bank Indicators API (WDI)
- Agrupar países em lote (`/country/BRA;USA;CHN;IND/...`) para indicadores `AG.CON.FERT.ZS` (`kg/ha`) e `AG.CON.FERT.PT.ZS` (`%`), persistidos em `country_indicators`.
- Executar apenas uma vez por rodada do `smart_collect.py` (indicador por país, independente de `fertilizer_id`).

### 2.6. FAOSTAT Input Prices (`PP`)
- Filtrar rigorosamente pelo mapa de itens de fertilizantes **antes** de gravar em `raw_data`; caso o domínio `PP` retorne apenas culturas agrícolas (sem insumos), não persistir payload inútil.

---

## 3. Padrões de Resiliência e Armazenamento

### 3.1. Exponential Backoff com Full Jitter
Para erros transitórios (`HTTP 429`, `500`, `502`, `503`, `504` ou `Timeout`):
$$\text{espera} = \text{random}(0, \min(T_{\max}, T_{\text{base}} \times 2^{\text{tentativa}}))$$

### 3.2. Idempotência e Higiene de `raw_data`
- `BaseCollector.sanitize_raw_payload()` remove metadados voláteis (`processing_time`, `elapsedTime`, `realtime_start`, `realtime_end`, `processo_info`, `dsd`, `lastupdated`) e campos vazios antes do hash SHA-256.
- `BaseCollector.store_raw_payload()` reutiliza o registro se o `payload_hash` já existir ou atualiza in-place pelo par `(source_id, endpoint_url)`, eliminando registros órfãos.
- As tabelas de fatos utilizam `UPSERT` com chaves compostas canônicas.

### 3.3. Auditoria em `data_collection_runs`
Toda execução registra início, término, status (`SUCCESS`, `PARTIAL_SUCCESS`, `FAILED`), `records_fetched`, `records_inserted`, metadados de escopo e `error_message` (visíveis em **Infraestrutura > Saúde dos Pipelines**).

---

## 4. Ordem Recomendada de Povoamento

```mermaid
graph TD
    A["1. Catálogo Base (schema.sql)"] --> B["2. FRED (Índices PPI e Gás Natural)"]
    A --> C["3. Comex Stat (Comércio Brasil + UF)"]
    B --> D["4. UN Comtrade (Fluxos Bilaterais Globais)"]
    C --> D
    D --> E["5. FAOSTAT (Produção RFB/RFN)"]
    E --> F["6. World Bank (Indicadores WDI)"]
    F --> G["7. Validação das Views e Cobertura"]
```
