"""Testes unitários (TDD) para regras puras de notícias e análise de sentimento (domain/news)."""

from datetime import datetime, timedelta, timezone
import pandas as pd

from app.domain.news.sentiment import (
    analyze_sentiment_by_topic,
    categorize_article,
    filter_news,
    format_relative_date,
)


def test_categorize_article_detects_topic_and_nutrient():
    topic, color, nutrient = categorize_article(
        "Fila de navios no porto de Paranaguá eleva frete da ureia",
        "Logística portuária impacta desembarque de nitrogenados.",
    )
    assert topic == "FRETE / LOGÍSTICA"
    assert color == "blue"
    assert nutrient == "Nitrogenados (N)"


def test_analyze_sentiment_by_topic_scores_positive_and_negative():
    df_news = pd.DataFrame([
        {
            "title": "Queda de frete e fluidez no porto de Paranaguá reduzem custos",
            "snippet": "Eficiência e ampliação ferroviária trazem alivio",
            "topic": "FRETE / LOGÍSTICA",
        },
        {
            "title": "Sanções e restrição de exportação na Rússia geram tensão geopolítica",
            "snippet": "Controle de cotas e guerra elevam risco geopolítico",
            "topic": "GEOPOLÍTICA / COMÉRCIO",
        },
    ])
    res = analyze_sentiment_by_topic(df_news)
    assert len(res) == 5
    by_topic = {r["topic"]: r for r in res}
    assert by_topic["FRETE / LOGÍSTICA"]["score_val"] > 0
    assert by_topic["GEOPOLÍTICA / COMÉRCIO"]["score_val"] < 0


def test_filter_news_supports_topic_nutrient_keyword_and_days_window():
    now = datetime.now(timezone.utc)
    df_news = pd.DataFrame([
        {
            "title": "Preço da Ureia sobe em Paranaguá",
            "snippet": "Mercado de nitrogenados reage",
            "source": "Valor",
            "topic": "PREÇOS / MERCADO",
            "nutrient": "Nitrogenados (N)",
            "published_at": (now - timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S"),
        },
        {
            "title": "Preço do KCl há 45 dias",
            "snippet": "Potássio estável",
            "source": "Globo Rural",
            "topic": "PREÇOS / MERCADO",
            "nutrient": "Potássicos (K)",
            "published_at": (now - timedelta(days=45)).strftime("%Y-%m-%d %H:%M:%S"),
        },
    ])
    recent_7d = filter_news(df_news, max_days=7)
    assert len(recent_7d) == 1
    assert "Ureia" in recent_7d.iloc[0]["title"]

    by_nut = filter_news(df_news, nutrient="Potássicos (K)")
    assert len(by_nut) == 1
    assert "KCl" in by_nut.iloc[0]["title"]


def test_format_relative_date_handles_recent_and_none():
    assert format_relative_date(None) == "Recente"
    assert "min" in format_relative_date(datetime.now(timezone.utc) - timedelta(minutes=10))
    assert format_relative_date(datetime.now(timezone.utc) - timedelta(days=1, hours=2)) == "Ontem"
