"""Esquemas agnósticos de ferramentas analíticas (Tools / Function Calling) do FertiPartner.AI."""

from typing import Any

AI_TOOLS_DECLARATIONS: list[dict[str, Any]] = [
    {
        "name": "get_fertilizer_technical_spec",
        "description": "Obtém a ficha técnica agronômica detalhada de um fertilizante: fórmula química, NCM, teores nutricionais de garantia (N%, P2O5%, K2O%, S%), recomendações de solo, ponto crítico de umidade relativa (PCUR) e cuidados de armazenagem.",
        "parameters": {
            "type": "object",
            "properties": {
                "fertilizer_name": {
                    "type": "string",
                    "description": "Nome do fertilizante (ex: 'Ureia', 'MAP', 'DAP', 'KCl', 'Sulfato de Amônio', 'Superfosfato Triplo').",
                },
            },
            "required": ["fertilizer_name"],
        },
    },
    {
        "name": "get_price_trends",
        "description": "Obtém séries históricas reais de preços e índices registrados no Supabase (incluindo USD/MT, Índice PPI Base 100 do FRED e USD/MMBtu), preservando a unidade original de cada benchmark.",
        "parameters": {
            "type": "object",
            "properties": {
                "fertilizer_name": {
                    "type": "string",
                    "description": "Nome do fertilizante a consultar (ex: 'Ureia', 'Fosfato Monoamônico (MAP)', 'Cloreto de Potássio (KCl / MOP)').",
                },
            },
            "required": ["fertilizer_name"],
        },
    },
    {
        "name": "get_trade_and_import_flows",
        "description": "Obtém os fluxos reais de comércio bilateral internacional ordenados por volume (origens exportadoras, destinos importadores, ano, toneladas métricas e valores em USD).",
        "parameters": {
            "type": "object",
            "properties": {
                "fertilizer_name": {
                    "type": "string",
                    "description": "Nome do fertilizante (ex: 'Cloreto de Potássio (KCl / MOP)', 'Ureia', 'Fosfato Monoamônico (MAP)').",
                },
                "flow_type": {
                    "type": "string",
                    "description": "Tipo de fluxo: 'IMPORT', 'EXPORT' ou 'ALL'. Padrão é 'IMPORT'.",
                },
                "year": {
                    "type": "integer",
                    "description": "Ano específico de referência (opcional; se omitido, prioriza os anos mais recentes disponíveis).",
                },
            },
            "required": ["fertilizer_name"],
        },
    },
    {
        "name": "get_brazil_supply_balance",
        "description": "Obtém o balanço físico nacional real do Brasil: consumo aparente anual, produção doméstica, importações totais, taxa de dependência externa e status de consolidação.",
        "parameters": {
            "type": "object",
            "properties": {
                "fertilizer_name": {
                    "type": "string",
                    "description": "Nome do fertilizante (ex: 'Ureia', 'MAP', 'DAP', 'Cloreto de Potássio'). Deixe em branco para todos.",
                },
            },
        },
    },
    {
        "name": "get_global_production_rankings",
        "description": "Obtém o ranking real de países produtores mundiais para um fertilizante, incluindo participação global (market share %) e índice determinístico de concentração HHI.",
        "parameters": {
            "type": "object",
            "properties": {
                "fertilizer_name": {
                    "type": "string",
                    "description": "Nome do fertilizante a consultar no ranking global de produção.",
                },
                "year": {
                    "type": "integer",
                    "description": "Ano de referência (opcional; padrão é o ano mais recente disponível).",
                },
            },
            "required": ["fertilizer_name"],
        },
    },
    {
        "name": "get_brazil_uf_distribution",
        "description": "Obtém a distribuição real de comércio de fertilizantes por Unidade Federativa (UF) brasileira registrada nos detalhes aduaneiros do Comex Stat.",
        "parameters": {
            "type": "object",
            "properties": {
                "top_n": {
                    "type": "integer",
                    "description": "Quantidade máxima de estados retornados no ranking (padrão 10).",
                },
            },
        },
    },
    {
        "name": "get_data_coverage",
        "description": "Consulta a cobertura real atual do banco Supabase (contagem de registros por tabela, status de conexão e horário da última coleta registrada) para informar transparência e lacunas de dados.",
        "parameters": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "get_recent_news_7d",
        "description": "Obtém notícias setoriais reais coletadas via Google News RSS com filtro por tópico, nutriente e janela temporal em dias (padrão 180 dias; use 7 para recorte semanal).",
        "parameters": {
            "type": "object",
            "properties": {
                "topic": {
                    "type": "string",
                    "description": "Filtro por tópico: 'FRETE / LOGÍSTICA', 'PRODUÇÃO', 'CONSUMO / DEMANDA', 'PREÇOS / MERCADO', 'GEOPOLÍTICA / COMÉRCIO' ou 'TODOS'.",
                },
                "nutrient": {
                    "type": "string",
                    "description": "Filtro por nutriente: 'Nitrogenados (N)', 'Fosfatados (P)', 'Potássicos (K)' ou 'TODOS'.",
                },
                "days": {
                    "type": "integer",
                    "description": "Janela temporal em dias (ex: 7 para última semana, 30 ou 180).",
                },
            },
        },
    },
    {
        "name": "get_market_sentiment_barometers",
        "description": "Obtém o diagnóstico quantitativo dos 5 barômetros de análise de sentimento setorial dos últimos 180 dias (pontuação de -10.0 a +10.0 pts, classificação 'Melhorando'/'Estável'/'Piorando' e drivers de mercado).",
        "parameters": {
            "type": "object",
            "properties": {},
        },
    },
]

# Alias de retrocompatibilidade
GEMINI_TOOLS_DECLARATIONS = AI_TOOLS_DECLARATIONS
