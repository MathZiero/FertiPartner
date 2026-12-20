"""Regras puras de domínio para mercado, balanço físico, consistência e auditoria."""

from __future__ import annotations

import unicodedata
from typing import Any
import pandas as pd

from domain.fertilizers import FERTILIZERS_CATALOG

UF_STATE_NAMES: dict[str, str] = {
    "AC": "Acre",
    "AL": "Alagoas",
    "AP": "Amapá",
    "AM": "Amazonas",
    "BA": "Bahia",
    "CE": "Ceará",
    "DF": "Distrito Federal",
    "ES": "Espírito Santo",
    "GO": "Goiás",
    "MA": "Maranhão",
    "MT": "Mato Grosso",
    "MS": "Mato Grosso do Sul",
    "MG": "Minas Gerais",
    "PA": "Pará",
    "PB": "Paraíba",
    "PR": "Paraná",
    "PE": "Pernambuco",
    "PI": "Piauí",
    "RJ": "Rio de Janeiro",
    "RN": "Rio Grande do Norte",
    "RS": "Rio Grande do Sul",
    "RO": "Rondônia",
    "RR": "Roraima",
    "SC": "Santa Catarina",
    "SP": "São Paulo",
    "SE": "Sergipe",
    "TO": "Tocantins",
    "ND": "Não Declarada",
    "EX": "Exterior",
}

UNIT_DISPLAY_LABELS: dict[str, str] = {
    "MT": "USD/MT",
    "INDEX_PTS": "Índice PPI (Base 100)",
    "MMBTU": "USD/MMBtu",
    "KG": "USD/kg",
    "SHORT_TON": "USD/Short Ton",
}

HIGH_DEPENDENCY_THRESHOLD_PCT: float = 70.0


def normalize_text(text: str) -> str:
    """Normaliza string removendo acentos e convertendo para minúsculas."""
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(c for c in nfkd if not unicodedata.combining(c)).lower().strip()


def find_fertilizer_in_catalog(query_or_slug_or_id: str | int) -> dict[str, Any] | None:
    """Localiza fertilizante no catálogo canônico por ID, slug, nome canônico ou sinônimo."""
    if query_or_slug_or_id is None:
        return None

    raw = str(query_or_slug_or_id).strip()
    if not raw:
        return None

    if raw.isdigit():
        target_id = int(raw)
        for fert in FERTILIZERS_CATALOG:
            if fert.get("id") == target_id:
                return fert
        return None

    q = normalize_text(raw)

    # 1. Correspondência exata por slug ou nome canônico
    for fert in FERTILIZERS_CATALOG:
        if normalize_text(str(fert.get("slug", ""))) == q:
            return fert
        if normalize_text(str(fert.get("canonical_name", ""))) == q:
            return fert

    # 2. Correspondência exata em sinônimos
    for fert in FERTILIZERS_CATALOG:
        synonyms = [normalize_text(str(s)) for s in fert.get("synonyms", [])]
        if q in synonyms:
            return fert

    # 3. Correspondência parcial controlada em nome canônico, slug ou sinônimos
    for fert in FERTILIZERS_CATALOG:
        canon = normalize_text(str(fert.get("canonical_name", "")))
        slug = normalize_text(str(fert.get("slug", "")))
        synonyms = [normalize_text(str(s)) for s in fert.get("synonyms", [])]
        if q in canon or q in slug or any(q in syn or syn in q for syn in synonyms if syn):
            return fert

    return None


def filter_by_fertilizer(
    df: pd.DataFrame,
    fertilizer_name: str | None = None,
    fertilizer_id: int | None = None,
) -> pd.DataFrame:
    """Filtra um DataFrame por fertilizante com prioridade para fertilizer_id e busca literal."""
    if df.empty:
        return df
    if fertilizer_id is not None and "fertilizer_id" in df.columns:
        fid_series = pd.to_numeric(df["fertilizer_id"], errors="coerce")
        return df[fid_series == int(fertilizer_id)]
    if fertilizer_name and fertilizer_name != "Todos" and "fertilizer_name" in df.columns:
        names = df["fertilizer_name"].astype(str)
        mask = (names == fertilizer_name) | names.str.contains(
            fertilizer_name, case=False, na=False, regex=False
        )
        return df[mask]
    return df


def apply_temporal_asymmetry_guard(df: pd.DataFrame) -> pd.DataFrame:
    """Aplica proteção sistêmica contra assimetria temporal no balanço brasileiro.

    Quando a produção nacional está ausente, marca `PENDING_PRODUCTION` e anula
    consumo aparente e taxa de dependência externa para evitar distorções.
    """
    if df.empty:
        return df

    out = df.copy()
    for col in [
        "fertilizer_id",
        "national_production_mt",
        "total_imports_mt",
        "total_exports_mt",
        "apparent_consumption_mt",
        "external_dependency_pct",
        "ref_year",
    ]:
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce")

    if "data_status" not in out.columns:
        has_prod = out["national_production_mt"].notna() & (out["national_production_mt"] >= 0)
        has_import = out["total_imports_mt"].notna() & (out["total_imports_mt"] >= 0)
        out["is_consolidated"] = has_prod & (has_import | (out["national_production_mt"] > 0))
        out["data_status"] = out["is_consolidated"].map({True: "CONSOLIDATED", False: "PENDING_PRODUCTION"})
    else:
        out["is_consolidated"] = out["data_status"] == "CONSOLIDATED"

    mask_incomplete = ~out["is_consolidated"]
    out.loc[mask_incomplete, "apparent_consumption_mt"] = None
    out.loc[mask_incomplete, "external_dependency_pct"] = None
    return out


def compute_brazil_supply_kpis(df_filtered: pd.DataFrame) -> dict[str, Any]:
    """Calcula KPIs de balanço físico brasileiro preservando None quando produção está ausente."""
    if df_filtered.empty:
        return {
            "total_imports_mt": None,
            "national_production_mt": None,
            "total_exports_mt": None,
            "apparent_consumption_mt": None,
            "external_dependency_pct": None,
            "import_share_pct": None,
            "production_share_pct": None,
            "is_high_dependency_alert": None,
        }

    total_imp = float(df_filtered["total_imports_mt"].fillna(0).sum())
    has_prod = df_filtered["national_production_mt"].notna().any()
    total_prod = float(df_filtered["national_production_mt"].fillna(0).sum()) if has_prod else None
    total_exp = float(df_filtered["total_exports_mt"].fillna(0).sum()) if "total_exports_mt" in df_filtered.columns else 0.0

    apparent_cons = max(0.0, total_prod + total_imp - total_exp) if total_prod is not None else None
    dep_rate = (total_imp / apparent_cons * 100.0) if (apparent_cons and apparent_cons > 0) else None
    import_share = (total_imp / apparent_cons * 100.0) if (apparent_cons and apparent_cons > 0) else None
    prod_share = (
        (total_prod / apparent_cons * 100.0)
        if (total_prod is not None and apparent_cons and apparent_cons > 0)
        else None
    )

    return {
        "total_imports_mt": total_imp,
        "national_production_mt": total_prod,
        "total_exports_mt": total_exp,
        "apparent_consumption_mt": apparent_cons,
        "external_dependency_pct": dep_rate,
        "import_share_pct": import_share,
        "production_share_pct": prod_share,
        "is_high_dependency_alert": (dep_rate > HIGH_DEPENDENCY_THRESHOLD_PCT) if dep_rate is not None else None,
    }


def classify_nutrient_from_name(name: str, existing_value: Any = None) -> str:
    """Determina o grupo nutricional canônico a partir do valor salvo ou do nome do fertilizante."""
    if pd.notna(existing_value) and str(existing_value).strip() not in ("", "Outros", "nan"):
        return str(existing_value)
    lower = str(name).lower()
    if any(k in lower for k in ("ureia", "nitr", "sulfato de am", "amônia", "amonia")):
        return "Nitrogenados"
    if any(k in lower for k in ("dap", "map", "fosfat", "ssp", "tsp", "rocha")):
        return "Fosfatados"
    if any(k in lower for k in ("potássio", "potassio", "kcl", "sop")):
        return "Potássicos"
    if "enxofre" in lower:
        return "Secundários"
    return "Outros"


def enrich_price_metrics(df: pd.DataFrame) -> pd.DataFrame:
    """Enriquece séries de preços preservando unidade real e grupo nutricional sem misturar escalas."""
    if df.empty:
        return df

    out = df.copy()
    for col in [
        "fertilizer_id",
        "benchmark_id",
        "original_price",
        "standard_price_usd_per_mt",
        "prev_price_usd_per_mt",
        "month_over_month_pct_change",
        "moving_avg_3m_usd",
        "source_id",
    ]:
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce")

    if "price_date" in out.columns:
        out["price_date"] = pd.to_datetime(out["price_date"], errors="coerce")

    if "original_unit_code" not in out.columns:
        out["original_unit_code"] = "MT"
    else:
        out["original_unit_code"] = out["original_unit_code"].fillna("MT").astype(str).str.upper()

    if "original_price" in out.columns:
        out["metric_value"] = out["standard_price_usd_per_mt"].where(
            out["original_unit_code"] == "MT", out["original_price"]
        )
        out["metric_value"] = out["metric_value"].fillna(out["original_price"]).fillna(
            out["standard_price_usd_per_mt"]
        )
    else:
        out["metric_value"] = out["standard_price_usd_per_mt"]

    out["unit_label"] = out["original_unit_code"].map(UNIT_DISPLAY_LABELS).fillna(out["original_unit_code"])
    out["nutrient_type"] = out.apply(
        lambda row: classify_nutrient_from_name(row.get("fertilizer_name", ""), row.get("nutrient_type")),
        axis=1,
    )
    return out


def compute_consistency_matrix(
    raw_trade: list[dict[str, Any]],
    raw_prod: list[dict[str, Any]],
    raw_prices: list[dict[str, Any]],
    fert_map: dict[Any, str],
) -> pd.DataFrame:
    """Computa matriz de consistência temporal pareando Comércio, Produção e Preços por ano e fertilizante."""
    years: set[int] = set()
    for t in raw_trade:
        if t.get("period_start_date"):
            years.add(int(str(t["period_start_date"])[:4]))
    for p in raw_prod:
        if p.get("period_start_date"):
            years.add(int(str(p["period_start_date"])[:4]))
    for pr in raw_prices:
        if pr.get("price_date"):
            years.add(int(str(pr["price_date"])[:4]))

    matrix_rows: list[dict[str, Any]] = []
    for y in sorted(years, reverse=True):
        y_str = str(y)
        for fid, fname in fert_map.items():
            t_count = sum(
                1 for t in raw_trade if t.get("fertilizer_id") == fid and str(t.get("period_start_date", ""))[:4] == y_str
            )
            p_recs = [
                p for p in raw_prod if p.get("fertilizer_id") == fid and str(p.get("period_start_date", ""))[:4] == y_str
            ]
            pr_count = sum(
                1 for pr in raw_prices if pr.get("fertilizer_id") == fid and str(pr.get("price_date", ""))[:4] == y_str
            )

            prod_count = len(p_recs)
            prod_countries = len({p.get("country_id") for p in p_recs if p.get("country_id")})

            if t_count + prod_count + pr_count == 0:
                continue

            if t_count > 0 and prod_count > 0 and pr_count > 0:
                status = "FULLY_SYNCHRONIZED"
            elif t_count > 0 and prod_count == 0:
                status = "AWAITING_PRODUCTION_SURVEY"
            elif t_count == 0 and prod_count > 0:
                status = "AWAITING_TRADE_DATA"
            else:
                status = "PARTIAL_DATA"

            matrix_rows.append({
                "ref_year": y,
                "fertilizer_id": fid,
                "fertilizer_name": fname,
                "trade_records_count": t_count,
                "prod_records_count": prod_count,
                "producing_countries_count": prod_countries,
                "price_points_count": pr_count,
                "synchronization_status": status,
            })

    return pd.DataFrame(matrix_rows)


def compute_uf_distribution(raw_uf_rows: list[dict[str, Any]]) -> pd.DataFrame:
    """Agrega distribuição interestadual brasileira a partir de registros de brazil_trade_details."""
    if not raw_uf_rows:
        return pd.DataFrame()

    parsed_rows: list[dict[str, Any]] = []
    for row in raw_uf_rows:
        uf = str(row.get("brazilian_state_uf") or "").strip().upper()
        if not uf:
            continue
        tr = row.get("trade_records")
        qty_val: float | None = None
        if isinstance(tr, dict) and tr.get("standard_quantity_mt") is not None:
            try:
                qty_val = float(tr["standard_quantity_mt"])
            except (TypeError, ValueError):
                qty_val = None
        elif isinstance(tr, list) and tr and isinstance(tr[0], dict) and tr[0].get("standard_quantity_mt") is not None:
            try:
                qty_val = float(tr[0]["standard_quantity_mt"])
            except (TypeError, ValueError):
                qty_val = None
        parsed_rows.append({"uf": uf, "quantity_mt": qty_val})

    if not parsed_rows:
        return pd.DataFrame()

    df_raw = pd.DataFrame(parsed_rows)
    has_real_volumes = df_raw["quantity_mt"].notna().any() and (df_raw["quantity_mt"].fillna(0).sum() > 0)

    if has_real_volumes:
        grouped = (
            df_raw.groupby("uf", as_index=False)
            .agg(
                records=("uf", "size"),
                quantity_mt=("quantity_mt", "sum"),
            )
            .sort_values(by="quantity_mt", ascending=False)
        )
        total_mt = float(grouped["quantity_mt"].sum())
        grouped["share_pct"] = (grouped["quantity_mt"] / total_mt * 100.0) if total_mt > 0 else 0.0
    else:
        grouped = (
            df_raw.groupby("uf", as_index=False)
            .agg(records=("uf", "size"))
            .sort_values(by="records", ascending=False)
        )
        total_rec = float(grouped["records"].sum())
        grouped["share_pct"] = (grouped["records"] / total_rec * 100.0) if total_rec > 0 else 0.0
        grouped["quantity_mt"] = None

    grouped["state_name"] = grouped["uf"].map(UF_STATE_NAMES).fillna(grouped["uf"])
    return grouped.reset_index(drop=True)


def compute_global_map_trade(
    df_trade: pd.DataFrame,
    flow_type: str,
    year: int | None = None,
) -> pd.DataFrame:
    """Agrega fluxos bilaterais para visualização geográfica de Exportação ou Importação."""
    if df_trade.empty or flow_type not in ("Exportação", "Importação"):
        return pd.DataFrame()

    df_work = df_trade.copy()
    if year is not None and "trade_year" in df_work.columns:
        df_work = df_work[df_work["trade_year"] == year]

    country_col = "exporter_country" if flow_type == "Exportação" else "importer_country"
    iso3_col = "exporter_iso3" if flow_type == "Exportação" else "importer_iso3"

    if df_work.empty or country_col not in df_work.columns:
        return pd.DataFrame()

    grouped = df_work.groupby([country_col, iso3_col, "trade_year"], as_index=False).agg(
        standard_quantity_mt=("total_quantity_mt", "sum"),
        total_value_usd=("total_value_usd", "sum"),
    )
    total_vol = float(grouped["standard_quantity_mt"].sum())
    grouped["global_market_share_pct"] = (
        (grouped["standard_quantity_mt"] / total_vol * 100.0) if total_vol > 0 else 0.0
    )
    grouped = grouped.rename(columns={
        country_col: "country_name",
        iso3_col: "country_iso3",
        "trade_year": "ref_year",
    })
    grouped["rank_position"] = grouped["standard_quantity_mt"].rank(ascending=False, method="min").astype(int)
    return grouped.sort_values(by="standard_quantity_mt", ascending=False).reset_index(drop=True)


def _summarize_run_metadata(meta: Any, default_label: str) -> str:
    """Resume metadados operacionais de uma coleta em descrição curta legível."""
    if not isinstance(meta, dict) or not meta:
        return default_label
    parts: list[str] = []
    if "period" in meta:
        parts.append(f"Período: {meta['period']}")
    elif "year" in meta:
        parts.append(f"Ano: {meta['year']}")
    if "flow" in meta:
        parts.append(f"Fluxo: {str(meta['flow']).upper()}")
    if "top_n" in meta:
        parts.append(f"Top {meta['top_n']}")
    if "commodities" in meta:
        parts.append(f"{len(meta['commodities'])} códigos HS")
    if "reporters" in meta:
        parts.append(f"{len(meta['reporters'])} declarantes")
    return " • ".join(parts) if parts else default_label


def format_collection_run_records(runs_data: list[dict[str, Any]]) -> pd.DataFrame:
    """Normaliza logs de data_collection_runs com duração e resumo de escopo."""
    if not runs_data:
        return pd.DataFrame()

    runs: list[dict[str, Any]] = []
    for r in runs_data:
        if not isinstance(r, dict):
            continue
        src = r.get("data_sources")
        src_dict: dict[str, Any] = (
            src
            if isinstance(src, dict)
            else (src[0] if isinstance(src, list) and src and isinstance(src[0], dict) else {})
        )
        started = r.get("started_at")
        finished = r.get("finished_at")
        duration_sec = 0.0
        if started and finished:
            try:
                t_start = pd.to_datetime(started)
                t_finish = pd.to_datetime(finished)
                duration_sec = max(0.0, (t_finish - t_start).total_seconds())
            except Exception:
                pass

        runs.append({
            "source_name": src_dict.get("name", "Fonte Oficial"),
            "source_code": src_dict.get("code", "N/A"),
            "requested_data": _summarize_run_metadata(r.get("metadata"), "Carga padrão"),
            "status": r.get("status", "SUCCESS"),
            "records_count": r.get("records_inserted", 0) or 0,
            "records_fetched": r.get("records_fetched", 0) or 0,
            "started_at": started,
            "finished_at": finished,
            "execution_time_sec": duration_sec,
            "error_message": r.get("error_message"),
        })
    return pd.DataFrame(runs)


def build_sources_status(
    sources: list[dict[str, Any]],
    runs: list[dict[str, Any]],
) -> pd.DataFrame:
    """Consolida o status operacional mais recente de cada fonte cadastrada."""
    if not sources:
        return pd.DataFrame()

    latest_by_source: dict[Any, dict[str, Any]] = {}
    for r in runs:
        if not isinstance(r, dict):
            continue
        sid = r.get("source_id")
        if sid and sid not in latest_by_source:
            latest_by_source[sid] = r

    status_list: list[dict[str, Any]] = []
    for s in sources:
        if not isinstance(s, dict):
            continue
        sid = s.get("id")
        last_run = latest_by_source.get(sid)
        last_time = last_run.get("started_at") if last_run else None
        status = last_run.get("status") if last_run else ("Ativo" if s.get("is_active") else "Inativo")
        inserted = (last_run.get("records_inserted", 0) or 0) if last_run else 0
        meta = last_run.get("metadata") if last_run else {}
        req_desc = _summarize_run_metadata(meta, "Sem execução registrada")

        status_list.append({
            "source_name": s.get("name"),
            "source_code": s.get("code"),
            "frequency": s.get("update_frequency", "MENSAL"),
            "last_ingestion": last_time or "Sem execução registrada",
            "last_status": status,
            "records_inserted": inserted,
            "requested_data": req_desc,
        })
    return pd.DataFrame(status_list)
