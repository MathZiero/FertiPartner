"""Serviço de aplicação para consultas analíticas reais de mercado (desacoplado de UI)."""

from __future__ import annotations

import logging
from typing import Any
import pandas as pd

from app.domain.analytics.market_rules import (
    apply_temporal_asymmetry_guard,
    build_sources_status,
    compute_consistency_matrix,
    compute_global_map_trade,
    compute_uf_distribution,
    enrich_price_metrics,
    filter_by_fertilizer,
    find_fertilizer_in_catalog,
    format_collection_run_records,
)
from app.infrastructure.supabase.market_repository import SupabaseMarketRepository
from domain.fertilizers import FERTILIZERS_CATALOG

logger = logging.getLogger(__name__)


class MarketQueryService:
    """Coordena repositório Supabase com regras de domínio de mercado de fertilizantes."""

    COVERAGE_TABLES: list[tuple[str, str]] = [
        ("trade_records", "Comércio Exterior"),
        ("production_records", "Produção Global"),
        ("price_records", "Preços & Índices"),
        ("brazil_trade_details", "Detalhes UF (Brasil)"),
        ("consumption_records", "Consumo Agrícola"),
        ("country_indicators", "Indicadores Macro"),
        ("raw_data", "Payloads Brutos (Auditoria)"),
    ]

    def __init__(self, repository: SupabaseMarketRepository | None = None) -> None:
        self.repo = repository or SupabaseMarketRepository()

    def check_connection(self) -> bool:
        return self.repo.check_connection()

    def get_fertilizer_profiles(self) -> pd.DataFrame:
        if self.repo.get_client():
            try:
                rows = self.repo.fetch_all_paginated("v_fertilizer_profiles", order_col="id", ascending=True)
                if rows:
                    return pd.DataFrame(rows)
            except Exception as exc:
                logger.warning("Falha ao buscar v_fertilizer_profiles: %s", exc)
        return pd.DataFrame(FERTILIZERS_CATALOG)

    def get_global_production_rankings(self) -> pd.DataFrame:
        if not self.repo.get_client():
            return pd.DataFrame()
        try:
            rows = self.repo.fetch_all_paginated(
                "v_global_production_rankings",
                order_cols=[
                    ("production_year", False),
                    ("fertilizer_id", True),
                    ("country_id", True),
                ],
            )
            if not rows:
                return pd.DataFrame()
            df = pd.DataFrame(rows)
            for col in [
                "fertilizer_id",
                "country_id",
                "production_year",
                "standard_quantity_mt",
                "global_total_mt",
                "global_market_share_pct",
                "rank_position",
            ]:
                if col in df.columns:
                    df[col] = pd.to_numeric(df[col], errors="coerce")
            return df
        except Exception as exc:
            logger.warning("Falha ao buscar v_global_production_rankings: %s", exc)
            return pd.DataFrame()

    def get_bilateral_trade_flows(self) -> pd.DataFrame:
        if not self.repo.get_client():
            return pd.DataFrame()
        try:
            rows = self.repo.fetch_all_paginated(
                "v_bilateral_trade_flows",
                order_cols=[
                    ("trade_year", False),
                    ("fertilizer_id", True),
                    ("flow_type", True),
                    ("exporter_id", True),
                    ("importer_id", True),
                ],
            )
            if not rows:
                return pd.DataFrame()
            df = pd.DataFrame(rows)
            for col in [
                "fertilizer_id",
                "exporter_id",
                "importer_id",
                "total_quantity_mt",
                "total_value_usd",
                "avg_usd_per_mt",
                "trade_year",
            ]:
                if col in df.columns:
                    df[col] = pd.to_numeric(df[col], errors="coerce")
            return df
        except Exception as exc:
            logger.warning("Falha ao buscar v_bilateral_trade_flows: %s", exc)
            return pd.DataFrame()

    def get_brazil_external_dependency(self) -> pd.DataFrame:
        if not self.repo.get_client():
            return pd.DataFrame()
        try:
            rows = self.repo.fetch_all_paginated(
                "v_brazil_external_dependency",
                order_cols=[("ref_year", False), ("fertilizer_id", True)],
            )
            if not rows:
                return pd.DataFrame()
            return apply_temporal_asymmetry_guard(pd.DataFrame(rows))
        except Exception as exc:
            logger.warning("Falha ao buscar v_brazil_external_dependency: %s", exc)
            return pd.DataFrame()

    def get_database_consistency_matrix(self) -> pd.DataFrame:
        if not self.repo.get_client():
            return pd.DataFrame()
        try:
            rows = self.repo.fetch_all_paginated(
                "v_data_consistency_matrix",
                order_cols=[("ref_year", False), ("fertilizer_id", True)],
            )
            if rows:
                df = pd.DataFrame(rows)
                for col in [
                    "ref_year",
                    "fertilizer_id",
                    "trade_records_count",
                    "prod_records_count",
                    "producing_countries_count",
                    "price_points_count",
                ]:
                    if col in df.columns:
                        df[col] = pd.to_numeric(df[col], errors="coerce")
                return df
        except Exception as exc:
            logger.debug("View v_data_consistency_matrix indisponível (%s). Computando via tabelas base...", exc)

        try:
            raw_t = self.repo.fetch_all_paginated("trade_records", select_cols="id, fertilizer_id, period_start_date", order_col="id")
            raw_p = self.repo.fetch_all_paginated("production_records", select_cols="id, fertilizer_id, period_start_date, country_id", order_col="id")
            raw_pr = self.repo.fetch_all_paginated("price_records", select_cols="id, fertilizer_id, price_date", order_col="id")
            raw_f = self.repo.fetch_all_paginated("fertilizers", select_cols="id, canonical_name", order_col="id")
            fert_map = {f["id"]: f["canonical_name"] for f in raw_f if "id" in f and "canonical_name" in f}
            return compute_consistency_matrix(raw_t, raw_p, raw_pr, fert_map)
        except Exception as exc2:
            logger.warning("Falha ao gerar matriz de consistência dinâmica: %s", exc2)
            return pd.DataFrame()

    def get_price_benchmark_trends(self) -> pd.DataFrame:
        if not self.repo.get_client():
            return pd.DataFrame()
        try:
            rows = self.repo.fetch_all_paginated(
                "v_price_benchmark_trends",
                order_cols=[
                    ("price_date", True),
                    ("fertilizer_id", True),
                    ("benchmark_id", True),
                ],
            )
            if not rows:
                return pd.DataFrame()
            return enrich_price_metrics(pd.DataFrame(rows))
        except Exception as exc:
            logger.warning("Falha ao buscar v_price_benchmark_trends: %s", exc)
            return pd.DataFrame()

    def get_brazil_uf_distribution(self) -> pd.DataFrame:
        if not self.repo.get_client():
            return pd.DataFrame()
        try:
            raw_uf = self.repo.fetch_all_paginated(
                "brazil_trade_details",
                select_cols="trade_record_id, brazilian_state_uf, trade_records(standard_quantity_mt)",
                order_col="trade_record_id",
            )
            return compute_uf_distribution(raw_uf)
        except Exception as exc:
            logger.warning("Falha ao buscar brazil_trade_details: %s", exc)
            return pd.DataFrame()

    def get_audit_runs(self, limit: int = 50) -> pd.DataFrame:
        raw_runs = self.repo.fetch_audit_runs(limit=limit)
        return format_collection_run_records(raw_runs)

    def get_sources_status(self) -> pd.DataFrame:
        sources, runs = self.repo.fetch_sources_and_recent_runs()
        return build_sources_status(sources, runs)

    def get_database_coverage_summary(self) -> dict[str, Any]:
        """Resumo consolidado da cobertura real do banco (contagens, anos e última coleta)."""
        table_counts: list[dict[str, Any]] = []
        for tbl_name, label in self.COVERAGE_TABLES:
            cnt = self.repo.count_table_rows(tbl_name)
            table_counts.append({
                "table": tbl_name,
                "label": label,
                "rows": cnt,
            })

        df_runs = self.get_audit_runs(limit=10)
        last_run_at = None
        if not df_runs.empty and "started_at" in df_runs.columns:
            last_run_at = str(df_runs.iloc[0]["started_at"])

        return {
            "connected": self.check_connection(),
            "last_run_at": last_run_at,
            "tables": table_counts,
        }

    def get_fertilizer_by_slug_or_id(self, slug_or_id: str | int) -> dict[str, Any] | None:
        return find_fertilizer_in_catalog(slug_or_id)

    def get_years_for_flow_type(
        self,
        flow_type: str = "Produção",
        fertilizer_name: str | None = None,
        fertilizer_id: int | None = None,
    ) -> list[int]:
        if flow_type == "Produção":
            df = self.get_global_production_rankings()
            if not df.empty and "production_year" in df.columns:
                df = filter_by_fertilizer(df, fertilizer_name=fertilizer_name, fertilizer_id=fertilizer_id)
                return sorted(df["production_year"].dropna().unique().astype(int).tolist(), reverse=True)
            return []

        df = self.get_bilateral_trade_flows()
        if not df.empty and "trade_year" in df.columns:
            df = filter_by_fertilizer(df, fertilizer_name=fertilizer_name, fertilizer_id=fertilizer_id)
            return sorted(df["trade_year"].dropna().unique().astype(int).tolist(), reverse=True)
        return []

    def get_global_map_data(
        self,
        fertilizer_name: str | None = None,
        year: int | None = None,
        flow_type: str = "Produção",
        fertilizer_id: int | None = None,
    ) -> pd.DataFrame:
        if flow_type == "Produção":
            df = self.get_global_production_rankings()
            if df.empty:
                return pd.DataFrame()
            df = filter_by_fertilizer(df.copy(), fertilizer_name=fertilizer_name, fertilizer_id=fertilizer_id)
            if year is not None and "production_year" in df.columns:
                df = df[df["production_year"] == year]
            return df.rename(columns={"production_year": "ref_year"})

        if flow_type in ("Exportação", "Importação"):
            df_trade = self.get_bilateral_trade_flows()
            if df_trade.empty:
                return pd.DataFrame()
            df_trade = filter_by_fertilizer(
                df_trade.copy(), fertilizer_name=fertilizer_name, fertilizer_id=fertilizer_id
            )
            return compute_global_map_trade(df_trade, flow_type=flow_type, year=year)

        return pd.DataFrame()
