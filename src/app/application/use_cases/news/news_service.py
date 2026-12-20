"""Serviço de aplicação para consulta e análise de sentimento de notícias (desacoplado de UI)."""

from __future__ import annotations

from typing import Any
import pandas as pd

from app.domain.news.sentiment import (
    analyze_sentiment_by_topic,
    filter_news,
)
from app.infrastructure.news.google_news_rss_client import GoogleNewsRssClient


class NewsQueryService:
    """Coordena o adaptador RSS com as regras puras de filtragem e sentimento de notícias."""

    def __init__(self, rss_client: type[GoogleNewsRssClient] | None = None) -> None:
        self._rss_client = rss_client or GoogleNewsRssClient

    def fetch_fertilizer_news(self, search_query: str | None = None) -> pd.DataFrame:
        return self._rss_client.fetch_articles(search_query=search_query)

    def filter_news(
        self,
        df_news: pd.DataFrame,
        topic: str | None = None,
        nutrient: str | None = None,
        keyword: str | None = None,
        max_days: int | None = None,
    ) -> pd.DataFrame:
        return filter_news(
            df_news=df_news,
            topic=topic,
            nutrient=nutrient,
            keyword=keyword,
            max_days=max_days,
        )

    def analyze_sentiment_by_topic(self, df_news: pd.DataFrame) -> list[dict[str, Any]]:
        return analyze_sentiment_by_topic(df_news)
