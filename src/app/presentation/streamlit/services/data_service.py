"""Adaptador fino de apresentação (cache Streamlit) delegando consultas ao MarketQueryService."""

from __future__ import annotations

from typing import Any
import pandas as pd
import streamlit as st

from app.application.use_cases.market.market_query_service import MarketQueryService
from app.domain.analytics.market_rules import (
    UF_STATE_NAMES,
    UNIT_DISPLAY_LABELS,
    filter_by_fertilizer,
)
from app.infrastructure.supabase.market_repository import SupabaseMarketRepository
from app.presentation.streamlit.secrets_bridge import sync_streamlit_secrets_to_env


class FertiDataService:
    """Fachada fina com cache `@st.cache_data` para a UI Streamlit sem regras de negócio."""

    @staticmethod
    def _get_client() -> Any:
        sync_streamlit_secrets_to_env()
        return SupabaseMarketRepository.default_get_client()

    @staticmethod
    def _filter_by_fertilizer(
        df: pd.DataFrame,
        fertilizer_name: str | None = None,
        fertilizer_id: int | None = None,
    ) -> pd.DataFrame:
        return filter_by_fertilizer(df, fertilizer_name=fertilizer_name, fertilizer_id=fertilizer_id)

    @classmethod
    def _fetch_all_paginated(
        cls,
        table_or_view: str,
        select_cols: str = "*",
        order_col: str | None = None,
        ascending: bool = True,
        order_cols: list[tuple[str, bool]] | None = None,
        batch_size: int = 1000,
        max_total_rows: int = 100000,
    ) -> list[dict[str, Any]]:
        repo = SupabaseMarketRepository(client_factory=cls._get_client)
        return repo.fetch_all_paginated(
            table_or_view,
            select_cols=select_cols,
            order_col=order_col,
            ascending=ascending,
            order_cols=order_cols,
            batch_size=batch_size,
            max_total_rows=max_total_rows,
        )

    @classmethod
    def _build_query_service(cls) -> MarketQueryService:
        repo = SupabaseMarketRepository(
            client_factory=cls._get_client,
            paginator_fn=cls._fetch_all_paginated,
        )
        return MarketQueryService(repository=repo)

    @classmethod
    @st.cache_data(ttl=300, show_spinner=False)
    def check_connection(cls) -> bool:
        return cls._build_query_service().check_connection()

    @classmethod
    @st.cache_data(ttl=600, show_spinner=False)
    def get_fertilizer_profiles(cls) -> pd.DataFrame:
        return cls._build_query_service().get_fertilizer_profiles()

    @classmethod
    @st.cache_data(ttl=600, show_spinner=False)
    def get_global_production_rankings(cls) -> pd.DataFrame:
        return cls._build_query_service().get_global_production_rankings()

    @classmethod
    @st.cache_data(ttl=600, show_spinner=False)
    def get_bilateral_trade_flows(cls) -> pd.DataFrame:
        return cls._build_query_service().get_bilateral_trade_flows()

    @classmethod
    @st.cache_data(ttl=600, show_spinner=False)
    def get_brazil_external_dependency(cls) -> pd.DataFrame:
        return cls._build_query_service().get_brazil_external_dependency()

    @classmethod
    @st.cache_data(ttl=300, show_spinner=False)
    def get_database_consistency_matrix(cls) -> pd.DataFrame:
        return cls._build_query_service().get_database_consistency_matrix()

    @classmethod
    @st.cache_data(ttl=600, show_spinner=False)
    def get_price_benchmark_trends(cls) -> pd.DataFrame:
        return cls._build_query_service().get_price_benchmark_trends()

    @classmethod
    @st.cache_data(ttl=600, show_spinner=False)
    def get_brazil_uf_distribution(cls) -> pd.DataFrame:
        return cls._build_query_service().get_brazil_uf_distribution()

    @classmethod
    @st.cache_data(ttl=60, show_spinner=False)
    def get_audit_runs(cls) -> pd.DataFrame:
        return cls._build_query_service().get_audit_runs()

    @classmethod
    @st.cache_data(ttl=60, show_spinner=False)
    def get_sources_status(cls) -> pd.DataFrame:
        return cls._build_query_service().get_sources_status()

    @classmethod
    @st.cache_data(ttl=120, show_spinner=False)
    def get_database_coverage_summary(cls) -> dict[str, Any]:
        return cls._build_query_service().get_database_coverage_summary()

    @classmethod
    def get_fertilizer_by_slug_or_id(cls, slug_or_id: str | int) -> dict[str, Any] | None:
        return cls._build_query_service().get_fertilizer_by_slug_or_id(slug_or_id)

    @classmethod
    def get_years_for_flow_type(
        cls,
        flow_type: str = "Produção",
        fertilizer_name: str | None = None,
        fertilizer_id: int | None = None,
    ) -> list[int]:
        if flow_type == "Produção":
            df = cls.get_global_production_rankings()
            if not df.empty and "production_year" in df.columns:
                df = filter_by_fertilizer(df, fertilizer_name=fertilizer_name, fertilizer_id=fertilizer_id)
                return sorted(df["production_year"].dropna().unique().astype(int).tolist(), reverse=True)
            return []

        df = cls.get_bilateral_trade_flows()
        if not df.empty and "trade_year" in df.columns:
            df = filter_by_fertilizer(df, fertilizer_name=fertilizer_name, fertilizer_id=fertilizer_id)
            return sorted(df["trade_year"].dropna().unique().astype(int).tolist(), reverse=True)
        return []

    @classmethod
    @st.cache_data(ttl=300, show_spinner=False)
    def get_global_map_data(
        cls,
        fertilizer_name: str | None = None,
        year: int | None = None,
        flow_type: str = "Produção",
        fertilizer_id: int | None = None,
    ) -> pd.DataFrame:
        return cls._build_query_service().get_global_map_data(
            fertilizer_name=fertilizer_name,
            year=year,
            flow_type=flow_type,
            fertilizer_id=fertilizer_id,
        )


__all__ = ["FertiDataService", "UF_STATE_NAMES", "UNIT_DISPLAY_LABELS"]
