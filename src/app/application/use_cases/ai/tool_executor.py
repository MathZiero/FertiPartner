"""Fachada de execução de ferramentas conectada à camada de aplicação (sem dependência de UI)."""

from __future__ import annotations

from typing import Any

from app.application.use_cases.ai.tool_registry import ToolRegistry
from app.application.use_cases.market.market_query_service import MarketQueryService
from app.application.use_cases.news.news_service import NewsQueryService


class ToolExecutor:
    """Fachada estática de compatibilidade que delega execuções ao ToolRegistry desacoplado."""

    @classmethod
    def _build_registry(cls) -> ToolRegistry:
        return ToolRegistry(
            market_port=MarketQueryService(),
            news_port=NewsQueryService(),
        )

    @classmethod
    def execute(cls, tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
        """Despacha a ferramenta solicitada preservando pontos de extensão em testes."""
        method = getattr(cls, f"_tool_{tool_name}", None)
        if method is not None:
            try:
                return method(args)
            except Exception as exc:
                return {"error": f"Erro na execução da ferramenta {tool_name}: {str(exc)}"}
        return cls._build_registry().execute(tool_name, args)

    @classmethod
    def _tool_get_fertilizer_technical_spec(cls, args: dict[str, Any]) -> dict[str, Any]:
        return cls._build_registry().execute("get_fertilizer_technical_spec", args)

    @classmethod
    def _tool_get_price_trends(cls, args: dict[str, Any]) -> dict[str, Any]:
        return cls._build_registry().execute("get_price_trends", args)

    @classmethod
    def _tool_get_trade_and_import_flows(cls, args: dict[str, Any]) -> dict[str, Any]:
        return cls._build_registry().execute("get_trade_and_import_flows", args)

    @classmethod
    def _tool_get_brazil_supply_balance(cls, args: dict[str, Any]) -> dict[str, Any]:
        return cls._build_registry().execute("get_brazil_supply_balance", args)

    @classmethod
    def _tool_get_global_production_rankings(cls, args: dict[str, Any]) -> dict[str, Any]:
        return cls._build_registry().execute("get_global_production_rankings", args)

    @classmethod
    def _tool_get_brazil_uf_distribution(cls, args: dict[str, Any]) -> dict[str, Any]:
        return cls._build_registry().execute("get_brazil_uf_distribution", args)

    @classmethod
    def _tool_get_data_coverage(cls, args: dict[str, Any]) -> dict[str, Any]:
        return cls._build_registry().execute("get_data_coverage", args)

    @classmethod
    def _tool_get_recent_news_7d(cls, args: dict[str, Any]) -> dict[str, Any]:
        return cls._build_registry().execute("get_recent_news_7d", args)

    _tool_get_recent_news_180d = _tool_get_recent_news_7d
    _tool_get_recent_news_30d = _tool_get_recent_news_7d
    _tool_get_recent_news = _tool_get_recent_news_7d

    @classmethod
    def _tool_get_market_sentiment_barometers(cls, args: dict[str, Any]) -> dict[str, Any]:
        return cls._build_registry().execute("get_market_sentiment_barometers", args)
