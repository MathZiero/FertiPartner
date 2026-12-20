# Plano: Eliminação Completa de Dados Mock e Correção da Pipeline de Coleta/Leitura

## Objetivo

Garantir que o **FertiPartner** exiba exclusivamente dados reais provenientes do Supabase e do Google News RSS — substituindo qualquer ausência de dados por mensagens explícitas de **dados insuficientes** — e corrigir todos os erros lógicos na detecção de gaps, coleta, persistência 4NF e leitura paginada que comprometiam o preenchimento do banco pelo cron job diário.

## Decisões Alinhadas com o Usuário

1. **Benchmarks estáticos e Micronutrientes:** Remover `PRODUCTION_BENCHMARKS` de todo fluxo automático (UI e coletores/cron FAOSTAT). Na página de Micronutrientes (`v_micronutrients.py`), remover todos os números e gráficos de mercado hardcoded, exibindo aviso de dados insuficientes e mantendo apenas a ficha técnica agronômica textual.
2. **Notícias e Catálogo Técnico:** Remover todas as notícias mock (`MOCK_FERTILIZER_NEWS` / `get_fallback_news`), exibindo aviso de dados insuficientes quando o RSS falhar. Manter apenas os metadados técnicos fixos do catálogo (`FERTILIZERS_CATALOG`: fórmula, CAS, manejo), com todos os dados de mercado lidos exclusivamente do Supabase.
3. **Fontes estruturais (`FAOSTAT PP` e `FRED`):** Desativar `faostat_prices` do cron padrão (`--source all`). Corrigir o `FREDCollector` e o schema/view de preços para gravar unidade e frequência corretas (`INDEX_PTS` mensal para índices PPI, `MMBTU` diário para Henry Hub) sem misturar com `USD/MT`, removendo completamente as séries sintéticas de KCl e MAP.
4. **Cron job (`smart_collect`):** Priorizar anos mais recentes primeiro, aplicar paginação completa no `GapDetector`, filtrar `period_type`/`source_id` na query SQL, respeitar teto seguro de requisições por execução (cota UN Comtrade e tempo máximo < 90 min) e manter a coleta de `consumption_records` e `country_indicators` (World Bank) para uso futuro.

## Escopo Implementado

1. **Serviços de Leitura e Views (`src/app/presentation/streamlit/`)**:
   - `services/data_service.py`: removidos todos os `MOCK_*`, `_build_fallback_production_rankings`, séries sintéticas de KCl/MAP, fallbacks hardcoded e fórmula fictícia `records * 100000.0`; paginação determinística em todas as views/tabelas; filtro por `fertilizer_id` e `regex=False`; volume real por UF via `brazil_trade_details` + `trade_records(standard_quantity_mt)`.
   - `services/news_service.py`: removidos `_generate_mock_news`, `MOCK_FERTILIZER_NEWS` e `get_fallback_news`.
   - `views/`: removidos números/deltas hardcoded em `v01_market_overview.py`, corrigidos contadores com emoji em `v02_fertilizers_catalog.py`, removidos números/gráficos hardcoded em `v_micronutrients.py`, implementada separação de unidades em `v06_price_benchmarks.py`, `v08_comparative_analytics.py` e `v_fertilizer_detail.py`, e adicionadas mensagens explícitas de "Dados insuficientes" em todas as views.
   - `application/use_cases/ai/tool_executor.py`: preservação de unidade real (`unit`, `value`, `price_usd_per_mt`) nas respostas de preço.
2. **Coletores e Migração 4NF (`src/app/infrastructure/collectors/` + `infrastructure/supabase/`)**:
   - `comex_stat_collector.py`: mapa ampliado (>110 países/aliases MDIC) com `WARNING` para não resolvidos; casamento de `brazil_trade_details` pela chave natural do registro e seleção da UF dominante por volume (`metricKG`).
   - `comtrade_collector.py`: filtros `partner2Code=0`, `motCode=0`, `customsCode=C00`; agregação por soma de linhas da mesma chave natural (inclusive múltiplos HS6 por fertilizante); eliminação de códigos `iso2` colidentes `"X1".."X9"`; controle de orçamento `max_requests` e métrica `requests_made`.
   - `fred_collector.py` + `infrastructure/supabase/migrations/20261219_000001_fred_units_and_price_view.sql` + `schema.sql`: unidades `INDEX_PTS` e `MMBTU`, mercados dedicados (9..12), `standard_price_usd_per_mt` nullable para séries não-USD/MT, `frequency="DAILY"` para `DHHNGSP`, upsert em lotes de 500 e `v_price_benchmark_trends` particionada por `(fertilizer_id, benchmark_id, price_type, original_unit_code)`.
   - `faostat_collector.py`, `scripts/collect_fertilizer_all_sources.py` e `scripts/collect_faostat_production.py`: timeout 35s e remoção do fallback automático para `run_offline_benchmarks`.
   - `worldbank_collector.py`: filtragem de observações válidas antes de gravar `raw_data`.
3. **Cron (`scripts/smart_collect.py` e `.github/workflows/smart_collect.yml`)**:
   - `faostat_prices` com `enabled_by_default=False`.
   - `GapDetector` 100% paginado com filtros SQL (`period_type`, `source_id`).
   - Priorização dos anos mais recentes primeiro, janela exata de meses no Comex, consolidação por intervalo no World Bank, orçamentos `--max-comtrade-requests 400` e `--max-runtime-minutes 70`, `exit code 1` quando 100% das coletas tentadas falharem, e `cleanup_raw_data.py` em passo dedicado com `if: always()`.

## Etapas

- [x] Alinhamento de objetivo e requisitos com o usuário (sem inferências)
- [x] Criação do plano em `plans/active/`
- [x] TDD RED: 38 novos testes unitários escritos e validados falhando pelo motivo esperado
- [x] TDD GREEN (1): correções em `FertiDataService`, `GoogleNewsService`, `ToolExecutor` e views Streamlit
- [x] TDD GREEN (2): correções em coletores (`Comex`, `Comtrade`, `FRED`, `FAOSTAT`, `WorldBank`) e migração SQL 4NF
- [x] TDD GREEN (3): correções em `smart_collect.py`, `collect_fertilizer_all_sources.py`, `collect_faostat_production.py` e `.github/workflows/smart_collect.yml`
- [x] Validação completa: `428 passed` na suíte unitária (`429 passed` em `pytest -m "not integration"`) e `0 errors` no `pyright` para todos os coletores e scripts alterados
- [x] Movimentação do plano para `plans/completed/`

## Progresso

Iniciado em: 2026-12-19
Concluído em: 2026-12-19
