"""Adaptador fino de apresentação (cache Streamlit) delegando notícias ao NewsQueryService."""

from __future__ import annotations

from datetime import datetime
from typing import Any
import pandas as pd
import streamlit as st

from app.application.use_cases.news.news_service import NewsQueryService
from app.domain.news.sentiment import (
    NEWS_COLUMNS,
    analyze_sentiment_by_topic,
    categorize_article,
    filter_news,
    format_relative_date,
)
from app.infrastructure.news.google_news_rss_client import GoogleNewsRssClient


class GoogleNewsService:
    """Fachada fina com cache `@st.cache_data` para notícias sem lógica de negócio na UI."""

    BASE_RSS_URL = GoogleNewsRssClient.BASE_RSS_URL

    @classmethod
    def _categorize_article(cls, title: str, snippet: str) -> tuple[str, str, str]:
        return categorize_article(title, snippet)

    @classmethod
    def _format_relative_date(cls, dt: datetime | None) -> str:
        return format_relative_date(dt)

    @classmethod
    def _parse_xml_feed(cls, xml_bytes: bytes) -> list[dict[str, Any]]:
        return GoogleNewsRssClient.parse_xml_feed(xml_bytes)

    @classmethod
    @st.cache_data(ttl=600, show_spinner=False)
    def fetch_fertilizer_news(cls, search_query: str | None = None) -> pd.DataFrame:
        return NewsQueryService().fetch_fertilizer_news(search_query=search_query)

    @classmethod
    def filter_news(
        cls,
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

    @classmethod
    def analyze_sentiment_by_topic(cls, df_news: pd.DataFrame) -> list[dict[str, Any]]:
        return analyze_sentiment_by_topic(df_news)


__all__ = ["GoogleNewsService", "NEWS_COLUMNS"]
