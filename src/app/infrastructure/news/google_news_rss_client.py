"""Cliente HTTP/XML para coleta de notícias agrícolas via Google News RSS (desacoplado de UI)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import logging
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any
import pandas as pd

from app.domain.news.sentiment import (
    NEWS_COLUMNS,
    categorize_article,
    format_relative_date,
)

logger = logging.getLogger(__name__)


class GoogleNewsRssClient:
    """Adaptador de infraestrutura para feeds RSS do Google News (<= 180 dias)."""

    BASE_RSS_URL = "https://news.google.com/rss/search"

    DEFAULT_QUERIES: list[str] = [
        "frete fertilizantes when:180d",
        "logistica fertilizantes when:180d",
        "producao fertilizantes when:180d",
        "industria fertilizantes when:180d",
        "consumo fertilizantes when:180d",
        "demanda fertilizantes when:180d",
        "preco fertilizantes when:180d",
        "mercado fertilizantes when:180d",
        "geopolitica fertilizantes when:180d",
        "comercio fertilizantes when:180d",
        "fertilizantes when:180d",
        "adubos when:180d",
    ]

    @classmethod
    def parse_xml_feed(cls, xml_bytes: bytes) -> list[dict[str, Any]]:
        """Analisa XML do Google News RSS descartando matérias mais antigas que 180 dias."""
        root = ET.fromstring(xml_bytes)
        articles: list[dict[str, Any]] = []
        now_utc = datetime.now(timezone.utc)

        for item in root.findall(".//item"):
            title_el = item.find("title")
            raw_title = (title_el.text or "Notícia Setorial") if title_el is not None and title_el.text else "Notícia Setorial"

            link_el = item.find("link")
            link = (link_el.text or "https://news.google.com") if link_el is not None and link_el.text else "https://news.google.com"

            pub_el = item.find("pubDate")
            pub_date_str = (pub_el.text or "") if pub_el is not None and pub_el.text else ""

            desc_el = item.find("description")
            desc = (desc_el.text or "") if desc_el is not None and desc_el.text else ""

            parsed_dt = None
            if pub_date_str:
                try:
                    parsed_dt = pd.to_datetime(pub_date_str, utc=True)
                except Exception:
                    pass

            if parsed_dt is not None:
                diff_sec = (now_utc - parsed_dt).total_seconds()
                if diff_sec > 15552000:
                    continue

            source_el = item.find("source")
            if source_el is not None and source_el.text:
                source = source_el.text.strip()
                if raw_title.endswith(f" - {source}"):
                    title = raw_title[: -len(f" - {source}")].strip()
                elif " - " in raw_title:
                    title = raw_title.rsplit(" - ", 1)[0].strip()
                else:
                    title = raw_title.strip()
            elif " - " in raw_title:
                parts = raw_title.rsplit(" - ", 1)
                title = parts[0].strip()
                source = parts[1].strip()
            else:
                title = raw_title.strip()
                source = "Google Notícias"

            snippet = re.sub(r"<[^>]+>", "", desc).strip()
            if not snippet or snippet.startswith(title[:20]):
                snippet = "Acompanhe os desdobramentos completos desta matéria na publicação original."

            published_at_str = (
                parsed_dt.strftime("%Y-%m-%d %H:%M:%S")
                if parsed_dt is not None
                else now_utc.strftime("%Y-%m-%d %H:%M:%S")
            )
            rel_date = format_relative_date(parsed_dt.to_pydatetime() if parsed_dt is not None else None)
            topic, topic_color, nutrient = categorize_article(title, snippet)

            articles.append({
                "title": title,
                "link": link,
                "source": source,
                "published_at": published_at_str,
                "pub_date_relative": rel_date,
                "snippet": snippet,
                "topic": topic,
                "topic_color": topic_color,
                "nutrient": nutrient,
            })

        return articles

    @classmethod
    def _read_rss_bytes(cls, url: str) -> bytes:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 FertiPartner/1.0"},
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            return resp.read()

    @classmethod
    def fetch_articles(cls, search_query: str | None = None) -> pd.DataFrame:
        """Consulta feeds RSS em paralelo e retorna DataFrame ordenado por data decrescente."""
        if search_query:
            queries = [
                f"(fertilizantes {search_query}) when:180d",
                f"({search_query} adubo) when:180d",
            ]
        else:
            queries = list(cls.DEFAULT_QUERIES)

        def _fetch_single(q: str) -> list[dict[str, Any]]:
            encoded = urllib.parse.quote(q.strip())
            url = f"{cls.BASE_RSS_URL}?q={encoded}&hl=pt-BR&gl=BR&ceid=BR:pt-419"
            try:
                xml_data = cls._read_rss_bytes(url)
                return cls.parse_xml_feed(xml_data)
            except Exception as exc:
                logger.info("Consulta externa do Google News falhou para '%s' (%s).", q, exc)
                return []

        articles: list[dict[str, Any]] = []
        seen_titles: set[str] = set()
        try:
            with ThreadPoolExecutor(max_workers=min(8, len(queries))) as executor:
                batch_results = list(executor.map(_fetch_single, queries))
            for batch in batch_results:
                for art in batch:
                    title_key = art.get("title", "").strip().lower()
                    if title_key and title_key not in seen_titles:
                        seen_titles.add(title_key)
                        articles.append(art)
        except Exception as exc:
            logger.info("Execução paralela de feeds do Google News falhou (%s).", exc)

        if not articles:
            return pd.DataFrame(columns=NEWS_COLUMNS)

        df = pd.DataFrame(articles)
        if not df.empty and "published_at" in df.columns:
            cutoff = datetime.now(timezone.utc) - timedelta(days=180)
            df["_dt_chk"] = pd.to_datetime(df["published_at"], errors="coerce", utc=True)
            df = pd.DataFrame(df[df["_dt_chk"].isna() | (df["_dt_chk"] >= cutoff)])
            df = df.sort_values(by="_dt_chk", ascending=False).drop(columns=["_dt_chk"]).reset_index(drop=True)
        return df
