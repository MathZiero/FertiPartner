# Planos Concluídos

Índice dos principais ciclos concluídos (documentos completos em `plans/completed/`):

1. **Modernização de IA (P0/P1/P2), Front-End Clean e Nova Observabilidade** — [plan_ai_modernization_clean_frontend_and_observability.md](./completed/plan_ai_modernization_clean_frontend_and_observability.md)
   - Remoção total de regras de negócio do front-end (`domain/analytics/`, `domain/news/`, `market_repository.py`, `market_query_service.py`, `news_service.py`).
   - Modernização completa da IA (9 tools com grounding estrito, Ports & Adapters, `SecretApiKey` + header `x-goog-api-key` + BYOK seguro, `AIGuardrails` multi-turno + anti-indirect-injection, `ModelCircuitBreaker`, Structured Outputs, streaming SSE, cache `ai_insights_cache` e telemetria `ai_telemetry_logs`).
   - Redesenho da Observabilidade em 3 páginas limpas (`Saúde dos Pipelines`, `Cobertura do Banco` com heatmap e `Observabilidade de IA`).
   - Consolidação de todas as explicações no `README.md` e ponte `secrets_bridge.py` para Streamlit Cloud.

2. **Remoção Integral de Mocks e Correções nos Pipelines de Coleta** — [plan_real_data_only_and_collection_fixes.md](./completed/plan_real_data_only_and_collection_fixes.md)
   - Eliminação de todos os dados mock/sintéticos da aplicação (exibição transparente de `"Dados insuficientes"`).
   - Paginação completa PostgREST, preservação de unidades reais FRED (`INDEX_PTS`, `MMBTU`) e correções nos coletores e `smart_collect.py`.

3. **Demais Planos Arquivados em `plans/completed/`:**
   - [frontend_redesign_and_cleanup_plan.md](./completed/frontend_redesign_and_cleanup_plan.md)
   - [new_collectors_wb_fred_faostat.md](./completed/new_collectors_wb_fred_faostat.md)
   - [plan_dashboard_refinements_and_observability.md](./completed/plan_dashboard_refinements_and_observability.md)
   - [plan_top10_dynamic_trade_collection.md](./completed/plan_top10_dynamic_trade_collection.md)
   - [plano_expansao_catalogo_e_legibilidade_unidades.md](./completed/plano_expansao_catalogo_e_legibilidade_unidades.md)
   - [plano_paginas_fertilizantes_e_catalogo_central.md](./completed/plano_paginas_fertilizantes_e_catalogo_central.md)
   - [plano_reorganizacao_ui_e_coletores_cli.md](./completed/plano_reorganizacao_ui_e_coletores_cli.md)
   - [plano_script_agregador_coleta_nutriente.md](./completed/plano_script_agregador_coleta_nutriente.md)
