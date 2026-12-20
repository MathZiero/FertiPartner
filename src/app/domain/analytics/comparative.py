"""Regras puras de domínio para análises comparativas, paridades, HHI, correlação e fluxos."""

from __future__ import annotations

from typing import Any
import pandas as pd

HHI_HIGH_THRESHOLD = 2500.0
HHI_MODERATE_THRESHOLD = 1500.0

CORRELATION_CATALOG_ITEMS: list[dict[str, Any]] = [
    {"name": "Ureia", "query": ["ureia"]},
    {"name": "Amônia Anidra", "query": ["amônia", "amonia"]},
    {"name": "Nitrato Amônio", "query": ["nitrato"]},
    {"name": "Sulfato Amônio", "query": ["sulfato de am"]},
    {"name": "MAP", "query": ["map", "monoamônico", "monoamonico"]},
    {"name": "DAP", "query": ["dap", "diamônico", "diamonico"]},
    {"name": "SSP", "query": ["ssp", "superfosfato simples"]},
    {"name": "TSP", "query": ["tsp", "superfosfato triplo"]},
    {"name": "Rocha Fosfática", "query": ["rocha"]},
    {"name": "KCl", "query": ["kcl", "potássio", "potassio"]},
    {"name": "SOP", "query": ["sop", "sulfato de pot"]},
    {"name": "Enxofre", "query": ["enxofre"]},
    {"name": "Micronutrientes", "query": ["micronutrientes"]},
]


def filter_prices_by_criteria(
    df_prices: pd.DataFrame,
    unit_label: str,
    nutrient_filter: str = "Todos os Nutrientes (N, P, K)",
    time_window: str = "Histórico Completo",
) -> pd.DataFrame:
    """Filtra séries de preços por unidade compatível, nutriente e janela temporal."""
    if df_prices.empty:
        return pd.DataFrame()

    df_out = df_prices[df_prices["unit_label"] == unit_label].copy()
    nutrient_map = {
        "Nitrogenados (N)": "Nitrogenados",
        "Fosfatados (P)": "Fosfatados",
        "Potássicos (K)": "Potássicos",
    }
    if nutrient_filter in nutrient_map and "nutrient_type" in df_out.columns:
        df_out = df_out[df_out["nutrient_type"] == nutrient_map[nutrient_filter]]

    if df_out.empty:
        return df_out

    df_out = df_out.sort_values(by="price_date")
    max_date = df_out["price_date"].max()
    window_years = {"1 Ano": 1, "2 Anos": 2, "3 Anos": 3}
    if time_window in window_years:
        df_out = df_out[df_out["price_date"] >= max_date - pd.DateOffset(years=window_years[time_window])]
    return df_out


def compute_price_base_100(df_prices: pd.DataFrame) -> pd.DataFrame:
    """Normaliza cada série de benchmark para índice Base 100 no ponto inicial."""
    if df_prices.empty:
        return df_prices
    out = df_prices.sort_values(by="price_date").copy()
    out["price_base_100"] = out.groupby("benchmark_name")["metric_value"].transform(
        lambda x: (x / x.iloc[0] * 100.0) if len(x) > 0 and x.iloc[0] > 0 else 100.0
    )
    return out


def compute_price_summary_stats(df_prices: pd.DataFrame, unit_label: str) -> pd.DataFrame:
    """Calcula tabela resumo (atual, mínimo, máximo, média e variação %) por benchmark."""
    if df_prices.empty:
        return pd.DataFrame()

    summary_rows: list[dict[str, Any]] = []
    for bname, grp in df_prices.groupby("benchmark_name"):
        grp_s = grp.sort_values("price_date")
        p_curr = float(grp_s["metric_value"].iloc[-1])
        p_min = float(grp_s["metric_value"].min())
        p_max = float(grp_s["metric_value"].max())
        p_avg = float(grp_s["metric_value"].mean())
        p_start = float(grp_s["metric_value"].iloc[0])
        var_pct = ((p_curr - p_start) / p_start * 100.0) if p_start > 0 else 0.0
        summary_rows.append({
            "Benchmark": bname,
            "Nutriente": grp_s["nutrient_type"].iloc[0] if "nutrient_type" in grp_s.columns else "NPK",
            "Unidade": unit_label,
            "Valor Atual": p_curr,
            "Mínimo Período": p_min,
            "Máximo Período": p_max,
            "Média Histórica": p_avg,
            "Variação no Período (%)": var_pct,
        })
    return pd.DataFrame(summary_rows)


def compute_price_window_and_kpis(
    df_prices_unit: pd.DataFrame,
    benchmark: str = "Todos",
    time_window: str = "Tudo",
) -> tuple[pd.DataFrame, dict[str, Any] | None]:
    """Filtra janela de preços para um fertilizante e calcula KPIs de último ponto, média 3M e amplitude."""
    if df_prices_unit.empty:
        return pd.DataFrame(), None

    filtered = df_prices_unit.copy()
    if benchmark != "Todos":
        filtered = filtered[filtered["benchmark_name"] == benchmark]

    if filtered.empty:
        return filtered, None

    filtered = filtered.sort_values(by="price_date")
    if time_window != "Tudo" and time_window.endswith("A"):
        try:
            years_back = int(time_window.replace("A", ""))
            max_date = filtered["price_date"].max()
            filtered = filtered[filtered["price_date"] >= max_date - pd.DateOffset(years=years_back)]
        except ValueError:
            pass

    if filtered.empty:
        return filtered, None

    latest_row = filtered.iloc[-1]
    min_v = float(filtered["metric_value"].min())
    max_v = float(filtered["metric_value"].max())
    mom_raw = latest_row.get("month_over_month_pct_change")
    ma_raw = latest_row.get("moving_avg_3m_usd")

    kpis = {
        "latest_val": float(latest_row["metric_value"]),
        "mom_change": float(mom_raw) if pd.notna(mom_raw) else None,
        "moving_avg_3m": float(ma_raw) if pd.notna(ma_raw) else None,
        "hub_name": str(latest_row.get("hub_port_name", "Global")),
        "min_val": min_v,
        "max_val": max_v,
        "spread": max_v - min_v,
    }
    return filtered, kpis


def build_unit_price_pivot(df_prices_valid: pd.DataFrame, unit_label: str | None) -> pd.DataFrame:
    """Constrói matriz pivô (data × fertilizante) exclusivamente para séries da mesma unidade."""
    if unit_label is None or df_prices_valid.empty:
        return pd.DataFrame()
    df_same = df_prices_valid[df_prices_valid["unit_label"] == unit_label]
    if df_same.empty:
        return pd.DataFrame()
    return df_same.pivot_table(
        index="price_date",
        columns="fertilizer_name",
        values="metric_value",
        aggfunc="mean",
    )


def compute_parity_ratio(
    pivoted_prices: pd.DataFrame,
    fert_a: str,
    fert_b: str,
    unit_label: str,
) -> dict[str, Any] | None:
    """Calcula série de paridade (A ÷ B), média histórica e bandas ±1σ."""
    if pivoted_prices.empty or fert_a not in pivoted_prices.columns or fert_b not in pivoted_prices.columns:
        return None

    if fert_a == fert_b:
        pair_df = pivoted_prices[[fert_a]].dropna()
        if pair_df.empty:
            return None
        ratio_series = pd.Series(1.0, index=pair_df.index)
        ratio_label = f"Ratio: {fert_a} ÷ {fert_b} (1.00x)"
    else:
        pair_df = pivoted_prices[[fert_a, fert_b]].dropna()
        if pair_df.empty:
            return None
        denom = pair_df[fert_b].replace(0, pd.NA)
        ratio_series = (pair_df[fert_a] / denom).dropna()
        ratio_label = f"Ratio: {fert_a} ÷ {fert_b} ({unit_label})"

    if ratio_series.empty:
        return None

    curr_ratio = float(ratio_series.iloc[-1])
    avg_ratio = float(ratio_series.mean())
    std_ratio = float(ratio_series.std()) if len(ratio_series) > 1 else 0.0
    upper_bound = avg_ratio + std_ratio
    lower_bound = max(0.0, avg_ratio - std_ratio)

    if fert_a == fert_b:
        status_text = "Paridade Unitária Neutra"
        badge_class = "fp-badge-emerald"
    elif curr_ratio > upper_bound:
        status_text = f"{fert_a} acima de +1σ vs {fert_b}"
        badge_class = "fp-badge-amber"
    elif curr_ratio < lower_bound:
        status_text = f"{fert_a} abaixo de -1σ vs {fert_b}"
        badge_class = "fp-badge-blue"
    else:
        status_text = "Paridade em equilíbrio (±1σ)"
        badge_class = "fp-badge-emerald"

    return {
        "ratio_series": ratio_series,
        "ratio_label": ratio_label,
        "curr_ratio": curr_ratio,
        "avg_ratio": avg_ratio,
        "std_ratio": std_ratio,
        "upper_bound": upper_bound,
        "lower_bound": lower_bound,
        "status_text": status_text,
        "badge_class": badge_class,
        "is_same_product": fert_a == fert_b,
    }


def compute_hhi_concentration(
    df_production: pd.DataFrame,
    fertilizer_name: str,
    year: int | None = None,
) -> dict[str, Any] | None:
    """Calcula Índice Herfindahl-Hirschman (HHI) e composição Top 5 + Demais para um fertilizante."""
    if df_production.empty:
        return None

    df_prod_f = df_production[df_production["fertilizer_name"] == fertilizer_name].copy()
    if df_prod_f.empty:
        return None

    target_year = int(year) if year is not None else int(df_prod_f["production_year"].max())
    df_prod_fy = df_prod_f[df_prod_f["production_year"] == target_year].sort_values(
        "standard_quantity_mt", ascending=False
    )
    if df_prod_fy.empty:
        return None

    hhi_score = float((df_prod_fy["global_market_share_pct"] ** 2).sum())
    if hhi_score > HHI_HIGH_THRESHOLD:
        hhi_level = "HIGH"
        hhi_class = "Alta Concentração (Risco Geopolítico Elevado)"
        hhi_color = "purple"
    elif hhi_score > HHI_MODERATE_THRESHOLD:
        hhi_level = "MODERATE"
        hhi_class = "Concentração Moderada"
        hhi_color = "amber"
    else:
        hhi_level = "LOW"
        hhi_class = "Baixa Concentração (Mercado Competitivo)"
        hhi_color = "emerald"

    top5_df = df_prod_fy.head(5).copy()
    others_vol = float(df_prod_fy.iloc[5:]["standard_quantity_mt"].sum()) if len(df_prod_fy) > 5 else 0.0
    if others_vol > 0:
        total_vol = float(df_prod_fy["standard_quantity_mt"].sum())
        top5_df = pd.concat(
            [
                top5_df,
                pd.DataFrame([{
                    "country_name": "Demais Produtores",
                    "standard_quantity_mt": others_vol,
                    "global_market_share_pct": (others_vol / total_vol * 100.0) if total_vol > 0 else 0.0,
                }]),
            ],
            ignore_index=True,
        )

    return {
        "latest_year": target_year,
        "hhi_score": hhi_score,
        "hhi_level": hhi_level,
        "hhi_class": hhi_class,
        "hhi_color": hhi_color,
        "top5_df": top5_df,
        "producers_count": int(df_prod_fy["country_name"].nunique()),
    }


def compute_correlation_and_volatility(
    pivoted_prices: pd.DataFrame,
    unit_label: str,
) -> dict[str, Any]:
    """Calcula matriz de correlação de Pearson no catálogo e ranking de volatilidade (CV %)."""
    fert_col_map: dict[str, str | None] = {}
    for item in CORRELATION_CATALOG_ITEMS:
        matched_col = None
        for col in pivoted_prices.columns:
            col_l = str(col).lower()
            if any(q in col_l for q in item["query"]):
                matched_col = str(col)
                break
        fert_col_map[item["name"]] = matched_col

    all_names = [item["name"] for item in CORRELATION_CATALOG_ITEMS]
    n_total = len(all_names)
    z_corr: list[list[float | None]] = [[None for _ in range(n_total)] for _ in range(n_total)]

    for i, row_name in enumerate(all_names):
        col_i = fert_col_map.get(row_name)
        for j, col_name in enumerate(all_names):
            col_j = fert_col_map.get(col_name)
            val = None
            if col_i is not None and col_j is not None:
                if i == j:
                    val = 1.0
                else:
                    c_val = pivoted_prices[col_i].corr(pivoted_prices[col_j])
                    if pd.notna(c_val):
                        val = round(float(c_val), 2)
            z_corr[i][j] = val

    vol_records: list[dict[str, Any]] = []
    for cname in pivoted_prices.columns:
        series = pivoted_prices[cname].dropna()
        if len(series) < 2:
            continue
        mean_v = float(series.mean())
        std_v = float(series.std())
        cov_pct = (std_v / mean_v * 100.0) if mean_v > 0 else 0.0
        vol_records.append({
            "Fertilizante": cname,
            "Unidade": unit_label,
            "Média": mean_v,
            "Desvio Padrão": std_v,
            "Volatilidade (CV %)": cov_pct,
        })

    vol_df = (
        pd.DataFrame(vol_records).sort_values("Volatilidade (CV %)", ascending=False).reset_index(drop=True)
        if vol_records
        else pd.DataFrame()
    )

    return {
        "all_names": all_names,
        "z_corr": z_corr,
        "volatility_df": vol_df,
    }


def compute_sankey_routes(
    df_trade: pd.DataFrame,
    year: int,
    metric: str = "Volume (MT)",
    top_n: int = 10,
) -> pd.DataFrame:
    """Agrega as principais rotas bilaterais positivas para visualização Sankey."""
    if df_trade.empty:
        return pd.DataFrame()
    filtered = df_trade[df_trade["trade_year"] == year]
    agg_col = "total_quantity_mt" if "Volume" in metric else "total_value_usd"
    if filtered.empty or agg_col not in filtered.columns:
        return pd.DataFrame()
    routes = filtered.groupby(["exporter_country", "importer_country"])[agg_col].sum().reset_index()
    return routes[routes[agg_col] > 0].sort_values(by=agg_col, ascending=False).head(top_n).reset_index(drop=True)


def compute_top_trade_partners(
    df_trade: pd.DataFrame,
    year: int,
    top_n: int = 8,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Retorna rankings de maiores exportadores, importadores e transações filtradas do ano."""
    if df_trade.empty:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()
    filtered = df_trade[df_trade["trade_year"] == year]
    if filtered.empty:
        return pd.DataFrame(), pd.DataFrame(), filtered

    exp_summary = (
        filtered.groupby("exporter_country")["total_quantity_mt"]
        .sum()
        .reset_index()
        .sort_values(by="total_quantity_mt", ascending=True)
        .tail(top_n)
    )
    imp_summary = (
        filtered.groupby("importer_country")["total_quantity_mt"]
        .sum()
        .reset_index()
        .sort_values(by="total_quantity_mt", ascending=True)
        .tail(top_n)
    )
    return exp_summary, imp_summary, filtered
