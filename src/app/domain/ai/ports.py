"""Ports (Protocols) da camada de domínio para desacoplar IA de infraestrutura e UI."""

from __future__ import annotations

from typing import Any, Iterator, Protocol
import pandas as pd

from app.domain.ai.entities import AIResponse, AITelemetryEvent, ChatMessage


class LLMGateway(Protocol):
    """Contrato agnóstico de provedor para geração de texto, tool calling e streaming."""

    def is_configured(self) -> bool: ...

    def generate_content(
        self,
        messages: list[ChatMessage],
        system_instruction: str | None = None,
        tools_declarations: list[dict[str, Any]] | None = None,
        temperature: float = 0.2,
        response_schema: dict[str, Any] | None = None,
    ) -> AIResponse: ...


class StreamingLLMGateway(LLMGateway, Protocol):
    """Extensão opcional do gateway com suporte a streaming incremental de tokens."""

    def stream_content(
        self,
        messages: list[ChatMessage],
        system_instruction: str | None = None,
        temperature: float = 0.2,
    ) -> Iterator[str]: ...


class MarketDataPort(Protocol):
    """Contrato de leitura de dados reais de mercado para as ferramentas de IA."""

    def get_price_benchmark_trends(self) -> pd.DataFrame: ...

    def get_bilateral_trade_flows(self) -> pd.DataFrame: ...

    def get_brazil_external_dependency(self) -> pd.DataFrame: ...

    def get_global_production_rankings(self) -> pd.DataFrame: ...

    def get_brazil_uf_distribution(self) -> pd.DataFrame: ...

    def get_database_coverage_summary(self) -> dict[str, Any]: ...


class NewsDataPort(Protocol):
    """Contrato de leitura e sentimento de notícias setoriais para as ferramentas de IA."""

    def fetch_fertilizer_news(self, search_query: str | None = None) -> pd.DataFrame: ...

    def filter_news(
        self,
        df_news: pd.DataFrame,
        topic: str | None = None,
        nutrient: str | None = None,
        keyword: str | None = None,
        max_days: int | None = None,
    ) -> pd.DataFrame: ...

    def analyze_sentiment_by_topic(self, df_news: pd.DataFrame) -> list[dict[str, Any]]: ...


class AICachePort(Protocol):
    """Contrato de cache persistente para diagnósticos e briefings gerados por IA."""

    def get(self, cache_key: str, expected_data_version: str | None = None) -> dict[str, Any] | None: ...

    def set(
        self,
        cache_key: str,
        payload: dict[str, Any],
        ttl_seconds: int = 86400,
        data_version: str | None = None,
    ) -> None: ...

    def delete(self, cache_key: str) -> None: ...


class AITelemetryPort(Protocol):
    """Contrato de telemetria operacional para observabilidade de IA."""

    def record(self, event: AITelemetryEvent) -> None: ...

    def get_recent_events(self, limit: int = 100) -> list[dict[str, Any]]: ...

    def get_summary(self) -> dict[str, Any]: ...
