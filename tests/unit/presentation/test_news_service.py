"""Testes unitários determinísticos para o serviço de notícias do Google News RSS (sem mocks na aplicação)."""

from datetime import datetime, timezone, timedelta
from unittest.mock import MagicMock, patch
import pandas as pd
import pytest

from app.presentation.streamlit.services.news_service import GoogleNewsService


def _build_sample_rss_xml() -> bytes:
    now = datetime.now(timezone.utc)
    d1 = (now - timedelta(days=1)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    d2 = (now - timedelta(days=5)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    d_old = (now - timedelta(days=250)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0">
      <channel>
        <title>Google News</title>
        <item>
          <title>Producao de Ureia no Brasil tem recorde - Globo Rural</title>
          <link>https://globorural.globo.com/noticia/1</link>
          <pubDate>{d1}</pubDate>
          <description>&lt;p&gt;Industria amplia fornecimento domestico de nitrogenados.&lt;/p&gt;</description>
          <source url="https://globorural.globo.com">Globo Rural</source>
        </item>
        <item>
          <title>Frete maritimo de KCl sobe em Paranagua - Canal Rural</title>
          <link>https://canalrural.com.br/noticia/2</link>
          <pubDate>{d2}</pubDate>
          <description>&lt;p&gt;Filas de navios pressionam custo de potassio.&lt;/p&gt;</description>
          <source url="https://canalrural.com.br">Canal Rural</source>
        </item>
        <item>
          <title>Noticia antiga de fertilizantes fora da janela - Fonte Antiga</title>
          <link>https://example.com/old</link>
          <pubDate>{d_old}</pubDate>
          <description>&lt;p&gt;Deve ser descartada pelo corte de 180 dias.&lt;/p&gt;</description>
          <source url="https://example.com">Fonte Antiga</source>
        </item>
      </channel>
    </rss>
    """
    return xml.encode("utf-8")


@pytest.fixture(autouse=True)
def clear_news_cache():
    if hasattr(GoogleNewsService.fetch_fertilizer_news, "clear"):
        GoogleNewsService.fetch_fertilizer_news.clear()


def _mock_urlopen_response(xml_bytes: bytes):
    cm = MagicMock()
    cm.__enter__.return_value.read.return_value = xml_bytes
    return cm


def test_fetch_fertilizer_news_returns_valid_dataframe():
    """Garante que a busca de notícias RSS retorna um DataFrame populado com as colunas necessárias."""
    with patch("urllib.request.urlopen", return_value=_mock_urlopen_response(_build_sample_rss_xml())):
        df = GoogleNewsService.fetch_fertilizer_news()

    assert isinstance(df, pd.DataFrame)
    assert len(df) == 2

    required_cols = [
        "title",
        "link",
        "source",
        "published_at",
        "pub_date_relative",
        "snippet",
        "topic",
        "topic_color",
        "nutrient",
    ]
    for col in required_cols:
        assert col in df.columns, f"Coluna {col} ausente no DataFrame de notícias"


def test_categorize_article_topics():
    """Valida a categorização semântica por palavras-chave em tópicos de impacto."""
    topic_frete, color, nut = GoogleNewsService._categorize_article(
        "Frete marítimo de fertilizantes sobe e gera filas no porto de Paranaguá",
        "Navios enfrentam espera para descarregar cloreto de potássio.",
    )
    assert topic_frete == "FRETE / LOGÍSTICA"
    assert color == "blue"
    assert "Potássicos" in nut

    topic_prod, color, nut = GoogleNewsService._categorize_article(
        "Petrobras estuda reabertura de fábrica de fertilizantes para elevar produção",
        "Planta de ureia e amônia visa diminuir dependência de importações.",
    )
    assert topic_prod == "PRODUÇÃO"
    assert color == "emerald"
    assert "Nitrogenados" in nut

    topic_geo, color, nut = GoogleNewsService._categorize_article(
        "Restrição de exportação da China e sanções afetam fornecimento de MAP",
        "Tensões geopolíticas e cotas pressionam mercado internacional.",
    )
    assert topic_geo == "GEOPOLÍTICA / COMÉRCIO"
    assert "Fosfatados" in nut

    topic_price, color, nut = GoogleNewsService._categorize_article(
        "Cotações internacionais de fertilizantes registram alta no CFR Brasil",
        "Preço médio por tonelada e relação de troca com a saca de soja.",
    )
    assert topic_price == "PREÇOS / MERCADO"
    assert color == "purple"

    topic_cons, color, nut = GoogleNewsService._categorize_article(
        "Ritmo de compras do produtor rural para a safra de verão dita consumo",
        "Demanda interna de fertilizantes avança com o início do plantio do milho.",
    )
    assert topic_cons == "CONSUMO / DEMANDA"
    assert color == "amber"


def test_parse_xml_feed_parses_sample_xml():
    """Valida a extração e limpeza de elementos XML do feed RSS do Google News."""
    now_str = (datetime.now(timezone.utc) - timedelta(days=2)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    sample_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0">
      <channel>
        <title>Google News</title>
        <item>
          <title>Producao de Ureia no Brasil tem recorde - Globo Rural</title>
          <link>https://globorural.globo.com/noticia/123</link>
          <pubDate>{now_str}</pubDate>
          <description>&lt;p&gt;Industria amplia fornecimento domestico de nitrogenados.&lt;/p&gt;</description>
          <source url="https://globorural.globo.com">Globo Rural</source>
        </item>
      </channel>
    </rss>
    """.encode("utf-8")
    articles = GoogleNewsService._parse_xml_feed(sample_xml)
    assert len(articles) == 1
    art = articles[0]
    assert art["title"] == "Producao de Ureia no Brasil tem recorde"
    assert art["source"] == "Globo Rural"
    assert art["link"] == "https://globorural.globo.com/noticia/123"
    assert art["topic"] == "PRODUÇÃO"
    assert art["nutrient"] == "Nitrogenados (N)"
    assert "<p>" not in art["snippet"]


def test_fetch_fertilizer_news_strictly_under_180_days():
    """Garante que notícias com mais de 180 dias são filtradas."""
    with patch("urllib.request.urlopen", return_value=_mock_urlopen_response(_build_sample_rss_xml())):
        df = GoogleNewsService.fetch_fertilizer_news()
    assert len(df) == 2
    now_utc = datetime.now(timezone.utc)
    cutoff = now_utc - timedelta(days=180)

    for _, row in df.iterrows():
        pub_str = row.get("published_at")
        assert pub_str is not None
        dt = pd.to_datetime(pub_str, utc=True)
        assert dt >= (cutoff - timedelta(seconds=5))


def test_analyze_sentiment_by_topic_returns_structured_metrics():
    """Garante que o barômetro de sentimento calcula os 5 tópicos com 3 classificações e pontuações."""
    with patch("urllib.request.urlopen", return_value=_mock_urlopen_response(_build_sample_rss_xml())):
        df = GoogleNewsService.fetch_fertilizer_news()
    sentiments = GoogleNewsService.analyze_sentiment_by_topic(df)

    assert len(sentiments) == 5
    expected_topics = [
        "FRETE / LOGÍSTICA",
        "PRODUÇÃO",
        "CONSUMO / DEMANDA",
        "PREÇOS / MERCADO",
        "GEOPOLÍTICA / COMÉRCIO",
    ]
    for s in sentiments:
        assert s["topic"] in expected_topics
        assert s["classification"] in ["Melhorando", "Estável", "Piorando"]
        assert -10.0 <= s["score_val"] <= 10.0
        assert s["badge_color"] in ["emerald", "blue", "amber"]
        assert len(s["status_label"]) > 0


def test_analyze_sentiment_sensitivity_to_market_trends():
    """Valida que o algoritmo de sentimento é sensível a tendências positivas e negativas."""
    test_articles = [
        {
            "title": "Governo sanciona programa de incentivo e amplia produção nacional de fertilizantes",
            "snippet": "Medida prevê estímulos e investimento recorde na expansão de fábricas e reabertura de plantas.",
            "topic": "PRODUÇÃO",
            "published_at": "2026-09-10 10:00:00",
        },
        {
            "title": "Petrobras aprova reabertura de fábrica de fertilizantes nitrogenados",
            "snippet": "Retomada industrial eleva capacidade produtiva e alivia dependência com eficiência.",
            "topic": "PRODUÇÃO",
            "published_at": "2026-09-08 12:00:00",
        },
        {
            "title": "Sanções internacionais e controle de cotas geram risco geopolítico no abastecimento",
            "snippet": "Restrição de exportação da China e tensão no Mar Vermelho reduzem embarques de fosfatados.",
            "topic": "GEOPOLÍTICA / COMÉRCIO",
            "published_at": "2026-09-09 14:00:00",
        },
        {
            "title": "Guerra e bloqueio portuário causam prejuízo e encarecem suprimentos globais",
            "snippet": "Embargo e restrições alfandegárias afetam comércio de fertilizantes.",
            "topic": "GEOPOLÍTICA / COMÉRCIO",
            "published_at": "2026-09-07 09:00:00",
        },
        {
            "title": "Movimentação portuária de granéis no Porto de Santos",
            "snippet": "Dados gerais sobre navios e logística de cargas no porto.",
            "topic": "FRETE / LOGÍSTICA",
            "published_at": "2026-09-06 15:00:00",
        },
        {
            "title": "Poder de compra de fertilizantes melhorou 7% com queda de preços",
            "snippet": "Relação de troca mais favorável traz alívio aos custos de insumos do produtor.",
            "topic": "PREÇOS / MERCADO",
            "published_at": "2026-09-10 09:00:00",
        },
        {
            "title": "Cotações em queda aliviam custos na aquisição de nitrogenados",
            "snippet": "Preços mais acessíveis no porto de Paranaguá beneficiam compras da safra.",
            "topic": "PREÇOS / MERCADO",
            "published_at": "2026-09-09 11:00:00",
        },
        {
            "title": "Desconto nas cotações e barateamento de insumos agrícolas",
            "snippet": "Mercado registra alívio nas cotações internacionais de adubos.",
            "topic": "PREÇOS / MERCADO",
            "published_at": "2026-09-08 14:00:00",
        },
    ]
    df_synthetic = pd.DataFrame(test_articles)
    sentiments = GoogleNewsService.analyze_sentiment_by_topic(df_synthetic)
    sent_dict = {s["topic"]: s for s in sentiments}

    assert sent_dict["PRODUÇÃO"]["classification"] == "Melhorando"
    assert sent_dict["PRODUÇÃO"]["score_val"] > 1.5
    assert sent_dict["GEOPOLÍTICA / COMÉRCIO"]["classification"] == "Piorando"
    assert sent_dict["GEOPOLÍTICA / COMÉRCIO"]["score_val"] < -1.5
    assert sent_dict["PREÇOS / MERCADO"]["classification"] == "Melhorando"
    assert sent_dict["FRETE / LOGÍSTICA"]["classification"] == "Estável"


def test_fetch_fertilizer_news_is_sorted_by_recency():
    """Garante que as notícias são ordenadas decrescentemente (mais recentes no topo)."""
    with patch("urllib.request.urlopen", return_value=_mock_urlopen_response(_build_sample_rss_xml())):
        df = GoogleNewsService.fetch_fertilizer_news()
    assert not df.empty
    dates = pd.to_datetime(df["published_at"], utc=True)
    assert dates.is_monotonic_decreasing
