"""Regras puras de categorização, filtragem e análise de sentimento de notícias setoriais."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import unicodedata
from typing import Any
import pandas as pd

NEWS_COLUMNS: list[str] = [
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

SENTIMENT_POSITIVE_THRESHOLD = 1.5
SENTIMENT_NEGATIVE_THRESHOLD = -1.5

TOPICS_SENTIMENT_CONFIG: list[dict[str, Any]] = [
    {
        "topic": "FRETE / LOGÍSTICA",
        "short_name": "Frete & Logística",
        "keywords": ["frete", "porto", "paranagua", "santos", "itaqui", "barcarena", "navio", "fila", "espera", "maritimo", "logistica", "ferrovia", "cabotagem", "transporte", "embarque", "descarga", "graneis", "armazem", "estocagem", "escoamento", "canal"],
        "positive_label": "Melhorando (Fluidez e Tarifas Competitivas)",
        "neutral_label": "Estável (Fluxos e Portos Regulares)",
        "negative_label": "Piorando (Gargalos e Tarifas em Alta)",
        "pos_terms": ["queda de frete", "reducao de frete", "desconto", "fluidez", "desobstrucao", "ferrovia", "investimento", "eficiencia", "alivio", "capacidade", "agilidade", "normalizacao", "ampliacao", "recorde", "escoamento rapido", "modernizacao"],
        "neg_terms": ["alta com gargalos", "alta de frete", "aumento de frete", "gargalo", "gargalos", "fila", "espera", "demora", "sobretaxa", "custo elevado", "pressao", "greve", "parada", "bloqueio", "prejuizo", "congestionamento", "interrupcao"],
        "driver": "Operação de berços nos portos de Santos/Paranaguá e tarifas intermodais.",
    },
    {
        "topic": "PRODUÇÃO",
        "short_name": "Produção & Indústria",
        "keywords": ["producao", "fabrica", "planta", "capacidade", "industria", "petrobras", "gas natural", "ampliacao", "investimento", "fabricacao", "sintese", "heringer", "unigel", "nitrogenados", "fosfatados", "nacional", "fabricas"],
        "positive_label": "Melhorando (Capacidade e Oferta em Expansão)",
        "neutral_label": "Estável (Plantas em Operação Contínua)",
        "negative_label": "Piorando (Restrições e Paradas de Plantas)",
        "pos_terms": ["expansao", "inauguracao", "reabertura", "recorde", "aumento", "investimento", "incentivo", "eficiencia", "retomada", "hidrogenio verde", "recuperacao", "acordo", "programa nacional", "ampliacao", "estimula", "sancionad", "aprova", "sanciona"],
        "neg_terms": ["parada", "fechamento", "corte", "queda de producao", "reducao", "crise", "desabastecimento", "gas caro", "manutencao", "extrajudicial", "divida", "falencia", "adulterad", "fraude", "apreensao"],
        "driver": "Nível de atividade fabril nacional e incentivos ao gás competitivo.",
    },
    {
        "topic": "CONSUMO / DEMANDA",
        "short_name": "Consumo & Demanda",
        "keywords": ["consumo", "demanda", "safra", "produtor", "plantio", "compra", "entrega", "escoamento", "soja", "milho", "estoque", "aplicacao", "adubacao", "entregas", "compras", "vendas"],
        "positive_label": "Melhorando (Demanda Firme para Safras)",
        "neutral_label": "Estável (Ritmo Médio e Previsível)",
        "negative_label": "Piorando (Cautela e Atraso no Plantio)",
        "pos_terms": ["aquecid", "forte", "recorde", "antecipa", "avanco", "plantio acelerado", "crescimento", "compra", "expansao de area", "produtividade", "alta demanda", "cresce", "alta nas vendas", "ritmo acelerado"],
        "neg_terms": ["atrasa ritmo", "atraso", "cautela", "desacelera", "retracao", "queda de demanda", "inseguranca", "baixa", "parada de compras", "estiagem", "pisou no freio", "caem", "queda", "cai forte", "desaceleracao", "reducao"],
        "driver": "Apetite de compras do produtor rural para fechamento de pacotes na safra.",
    },
    {
        "topic": "PREÇOS / MERCADO",
        "short_name": "Preços & Mercado",
        "keywords": ["preco", "cotacao", "cotacoes", "dolar", "fob", "cfr", "custo", "relacao de troca", "spread", "mercado", "valor", "tonelada", "custos", "poder de compra", "precos"],
        "positive_label": "Melhorando (Cotações Acessíveis / Margem)",
        "neutral_label": "Estável (Paridades em Faixa Normal)",
        "negative_label": "Piorando (Pressão de Custos e Altas)",
        "pos_terms": ["queda de preco", "desconto", "relacao de troca favoravel", "alivio", "competitiv", "estavel", "acessivel", "barateamento", "recuo", "poder de compra melhorou", "queda nos precos", "precos em baixa", "reducao de custo", "aliviar custos", "melhorou"],
        "neg_terms": ["alta de precos", "sobem no exterior", "escalada", "pressao", "disparada", "encarece", "inflacao", "custo recorde", "prejuizo", "alta", "mais caros", "precos sobem", "subiram", "alta dos fertilizantes", "pressiona"],
        "driver": "Cotações internacionais e paridade de troca grão vs adubo.",
    },
    {
        "topic": "GEOPOLÍTICA / COMÉRCIO",
        "short_name": "Geopolítica & Comércio",
        "keywords": ["russia", "china", "belarus", "marrocos", "sancao", "sancoes", "tarifa", "mar vermelho", "guerra", "geopolitica", "restricao", "cota", "ormuz", "importacao", "exportacao", "conflito", "acordo", "comercio"],
        "positive_label": "Melhorando (Abertura Comercial e Acordos)",
        "neutral_label": "Estável (Fluxos e Relações Mantidas)",
        "negative_label": "Piorando (Sanções, Cotas e Tensões)",
        "pos_terms": ["acordo", "abertura", "isencao", "parceria", "embarque garantido", "distensao", "normalizacao", "cooperacao", "mantem lideranca", "livre comercio", "garantia de fornecimento"],
        "neg_terms": ["sancao", "sancoes", "restricao", "prorroga mecanismos", "controle de cotas", "cota", "guerra", "tensao", "bloqueio", "tarifa", "conflito", "embargo", "prejuizo", "risco geopolitico", "ormuz", "dependencia externa", "cai forte"],
        "driver": "Políticas alfandegárias de grandes players globais (Rússia, China, Oriente Médio).",
    },
]


def _strip_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(c for c in nfkd if not unicodedata.combining(c)).lower()


def categorize_article(title: str, snippet: str) -> tuple[str, str, str]:
    """Classifica uma notícia por tópico estratégico, cor semântica e nutriente associado."""
    text = f"{title} {snippet}".lower()

    if any(w in text for w in ["ureia", "amonia", "amônia", "nitrato", "nitrogenad"]):
        nutrient = "Nitrogenados (N)"
    elif any(w in text for w in ["map", "dap", "fosfato", "fosfatad", "superfosfato", "rocha fosf"]):
        nutrient = "Fosfatados (P)"
    elif any(w in text for w in ["potassio", "potássio", "kcl", "cloreto de potássio", "potássic"]):
        nutrient = "Potássicos (K)"
    elif any(w in text for w in ["enxofre", "secundario", "secundário"]):
        nutrient = "Secundários (S)"
    elif any(w in text for w in ["zinco", "boro", "micronutriente"]):
        nutrient = "Micronutrientes"
    elif "npk" in text or "fertilizantes" in text or "adubo" in text:
        nutrient = "Complexos NPK"
    else:
        nutrient = "Geral"

    if any(
        w in text
        for w in [
            "frete", "porto", "paranaguá", "paranagua", "santos", "itaqui", "barcarena",
            "navio", "fila", "espera", "marítim", "maritim", "logístic", "logistic",
            "ferrovia", "cabotagem", "transporte", "graneis", "granéis",
        ]
    ):
        return "FRETE / LOGÍSTICA", "blue", nutrient

    if any(
        w in text
        for w in [
            "preço", "preco", "preços", "precos", "cotação", "cotacao", "cotações",
            "cotacoes", "dólar", "dolar", "fob", "cfr", "custo", "custos",
            "relação de troca", "relacao de troca", "spread", "poder de compra",
        ]
    ):
        return "PREÇOS / MERCADO", "purple", nutrient

    if any(
        w in text
        for w in [
            "produção", "producao", "fábrica", "fabrica", "fábricas", "fabricas",
            "planta", "plantas", "capacidade", "indústria", "industria", "petrobras",
            "gás natural", "gas natural", "ampliação", "ampliacao",
            "investimento industrial", "hidrogênio verde", "hidrogenio verde",
        ]
    ):
        return "PRODUÇÃO", "emerald", nutrient

    if any(
        w in text
        for w in [
            "rússia", "russia", "china", "belarus", "marrocos", "sanção", "sanções",
            "sancao", "sancoes", "tarifa", "mar vermelho", "guerra", "geopolític",
            "geopolitic", "restrição de exportação", "restricao de exportacao",
            "cota", "cotas", "embargo",
        ]
    ):
        return "GEOPOLÍTICA / COMÉRCIO", "blue", nutrient

    if any(
        w in text
        for w in [
            "consumo", "demanda", "safra", "produtor", "plantio", "compra", "compras",
            "entrega", "entregas", "escoamento", "soja", "milho", "estoque",
        ]
    ):
        return "CONSUMO / DEMANDA", "amber", nutrient

    return "MERCADO GERAL", "emerald", nutrient


def format_relative_date(dt: datetime | None) -> str:
    """Formata data em string relativa legível."""
    if not dt:
        return "Recente"
    now = datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    diff = now - dt
    seconds = diff.total_seconds()
    if seconds < 3600:
        minutes = max(1, int(seconds // 60))
        return f"Há {minutes} min"
    if seconds < 86400:
        hours = int(seconds // 3600)
        return f"Há {hours} h"
    if seconds < 172800:
        return "Ontem"
    days = int(seconds // 86400)
    return f"Há {days} dias"


def classify_sentiment_score(score_val: float) -> str:
    """Classifica o score numérico em Melhorando, Estável ou Piorando."""
    if score_val >= SENTIMENT_POSITIVE_THRESHOLD:
        return "Melhorando"
    if score_val <= SENTIMENT_NEGATIVE_THRESHOLD:
        return "Piorando"
    return "Estável"


def analyze_sentiment_by_topic(df_news: pd.DataFrame) -> list[dict[str, Any]]:
    """Calcula barômetros de sentimento setorial (-10 a +10) sobre notícias reais."""
    results: list[dict[str, Any]] = []
    for cfg in TOPICS_SENTIMENT_CONFIG:
        t_name = cfg["topic"]
        matched_articles: list[str] = []
        if not df_news.empty:
            for _, row in df_news.iterrows():
                row_topic = str(row.get("topic", ""))
                txt_norm = _strip_accents(f"{row.get('title', '')} {row.get('snippet', '')}")
                if row_topic == t_name or any(kw in txt_norm for kw in cfg["keywords"]):
                    matched_articles.append(txt_norm)

        news_cnt = len(matched_articles)
        pos_arts = 0
        neg_arts = 0

        if news_cnt > 0:
            for txt in matched_articles:
                pos_hits = sum(1 for term in cfg["pos_terms"] if term in txt)
                neg_hits = sum(1 for term in cfg["neg_terms"] if term in txt)
                if pos_hits > neg_hits:
                    pos_arts += 1
                elif neg_hits > pos_hits:
                    neg_arts += 1

            total_polarized = pos_arts + neg_arts
            if total_polarized > 0:
                polar_ratio = (pos_arts - neg_arts) / total_polarized
                confidence = min(1.0, total_polarized / 3.0)
                calc_score = round(max(-10.0, min(10.0, polar_ratio * 10.0 * confidence)), 1)
            else:
                calc_score = 0.0
        else:
            calc_score = 0.0

        classification = classify_sentiment_score(calc_score)
        if classification == "Melhorando":
            label = cfg["positive_label"]
            badge_color = "emerald"
            score_str = f"+{calc_score:.1f}"
        elif classification == "Piorando":
            label = cfg["negative_label"]
            badge_color = "amber"
            score_str = f"{calc_score:.1f}"
        else:
            label = cfg["neutral_label"]
            badge_color = "blue"
            score_str = f"{calc_score:+.1f}" if calc_score != 0.0 else "0.0"

        results.append({
            "topic": t_name,
            "short_name": cfg["short_name"],
            "score": score_str,
            "score_val": calc_score,
            "classification": classification,
            "status_label": label,
            "badge_color": badge_color,
            "news_count": news_cnt,
            "driver": cfg["driver"],
        })

    return results


def filter_news(
    df_news: pd.DataFrame,
    topic: str | None = None,
    nutrient: str | None = None,
    keyword: str | None = None,
    max_days: int | None = None,
) -> pd.DataFrame:
    """Filtra e ordena notícias por tópico, nutriente, palavra-chave e janela temporal em dias."""
    if df_news.empty:
        return pd.DataFrame(columns=NEWS_COLUMNS)

    df_out = df_news.copy()

    if topic and topic not in ("Todas as Notícias", "TODOS"):
        df_out = df_out[df_out["topic"] == topic]

    if nutrient and nutrient not in ("Todos os Nutrientes", "TODOS"):
        df_out = df_out[df_out["nutrient"] == nutrient]

    if keyword and keyword.strip():
        kw = keyword.strip().lower()
        mask = (
            df_out["title"].astype(str).str.lower().str.contains(kw, na=False, regex=False)
            | df_out["snippet"].astype(str).str.lower().str.contains(kw, na=False, regex=False)
            | df_out["source"].astype(str).str.lower().str.contains(kw, na=False, regex=False)
        )
        df_out = df_out[mask]

    if not df_out.empty and "published_at" in df_out.columns:
        df_out["_sort_dt"] = pd.to_datetime(df_out["published_at"], errors="coerce", utc=True)
        if max_days is not None and max_days > 0:
            cutoff = datetime.now(timezone.utc) - timedelta(days=max_days)
            df_out = df_out[df_out["_sort_dt"].notna() & (df_out["_sort_dt"] >= cutoff)]
        df_out = df_out.sort_values(by="_sort_dt", ascending=False).drop(columns=["_sort_dt"]).reset_index(drop=True)

    return df_out
