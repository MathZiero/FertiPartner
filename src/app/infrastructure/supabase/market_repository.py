"""Repositório de leitura analítica do Supabase (camada de infraestrutura)."""

from __future__ import annotations

import logging
from typing import Any, Callable, cast

from app.domain.ai.credentials import scrub_secret
from app.infrastructure.supabase.client import SupabaseClientManager

logger = logging.getLogger(__name__)


class SupabaseMarketRepository:
    """Encapsula acesso paginado às tabelas e views analíticas no Supabase (PostgREST)."""

    _verified_client: Any = None
    _last_connection_error: str | None = None

    def __init__(
        self,
        client_factory: Callable[[], Any] | None = None,
        paginator_fn: Callable[..., list[dict[str, Any]]] | None = None,
    ) -> None:
        self._client_factory = client_factory or self.default_get_client
        self._paginator_fn = paginator_fn

    @classmethod
    def reset_verified_client_cache(cls) -> None:
        cls._verified_client = None
        cls._last_connection_error = None

    @classmethod
    def get_last_connection_error(cls) -> str | None:
        return cls._last_connection_error

    @staticmethod
    def _probe_client(client: Any) -> tuple[bool, str | None]:
        """Valida se o cliente consegue efetivamente autenticar e consultar o Supabase."""
        try:
            res = client.table("fertilizers").select("id").limit(1).execute()
            return (res.data is not None), None
        except Exception as exc:
            return False, str(exc)

    @classmethod
    def default_get_client(cls) -> Any:
        """Obtém cliente Supabase verificado (admin com fallback automático para anon se falhar auth)."""
        if cls._verified_client is not None:
            return cls._verified_client

        last_err: str | None = None

        # 1. Tenta cliente admin (service_role) e valida acesso real antes de fixar
        try:
            admin_client = SupabaseClientManager.get_admin_client()
            ok, probe_err = cls._probe_client(admin_client)
            if ok:
                cls._verified_client = admin_client
                cls._last_connection_error = None
                return admin_client
            last_err = probe_err
            logger.warning("Cliente admin Supabase falhou na validação; tentando chave pública (anon): %s", probe_err)
        except Exception as exc:
            last_err = str(exc)

        # 2. Fallback para cliente público (anon)
        try:
            public_client = SupabaseClientManager.get_client()
            ok, probe_err = cls._probe_client(public_client)
            if ok:
                cls._verified_client = public_client
                cls._last_connection_error = None
                return public_client
            last_err = probe_err or last_err
            logger.warning("Cliente público Supabase falhou na validação: %s", probe_err)
        except Exception as exc:
            last_err = str(exc)
            logger.warning("Supabase não acessível diretamente: %s", exc)

        cls._last_connection_error = scrub_secret(last_err) if last_err else None
        return None

    def get_client(self) -> Any:
        return self._client_factory()

    def check_connection(self) -> bool:
        """Verifica se o banco Supabase responde a uma consulta leve."""
        client = self.get_client()
        if client is None:
            return False
        try:
            res = client.table("fertilizers").select("id").limit(1).execute()
            return res.data is not None
        except Exception:
            return False

    def fetch_all_paginated(
        self,
        table_or_view: str,
        select_cols: str = "*",
        order_col: str | None = None,
        ascending: bool = True,
        order_cols: list[tuple[str, bool]] | None = None,
        batch_size: int = 1000,
        max_total_rows: int = 100000,
    ) -> list[dict[str, Any]]:
        """Pagina determinísticamente uma tabela ou view via .range() superando o teto de 1.000 linhas."""
        if self._paginator_fn is not None:
            return self._paginator_fn(
                table_or_view,
                select_cols=select_cols,
                order_col=order_col,
                ascending=ascending,
                order_cols=order_cols,
                batch_size=batch_size,
                max_total_rows=max_total_rows,
            )

        client = self.get_client()
        if not client:
            return []

        effective_orders: list[tuple[str, bool]] = []
        if order_cols:
            effective_orders = list(order_cols)
        elif order_col:
            effective_orders = [(order_col, ascending)]

        def _paginate(orders: list[tuple[str, bool]]) -> list[dict[str, Any]]:
            collected: list[dict[str, Any]] = []
            start = 0
            while len(collected) < max_total_rows:
                query = client.table(table_or_view).select(select_cols)
                for col_name, is_asc in orders:
                    query = query.order(col_name, desc=not is_asc)
                res = query.range(start, start + batch_size - 1).execute()
                data = [r for r in (res.data or []) if isinstance(r, dict)]
                collected.extend(data)
                if len(data) < batch_size:
                    break
                start += batch_size
            return collected

        try:
            return _paginate(effective_orders)
        except Exception as exc:
            if effective_orders:
                logger.warning(
                    "Falha na busca paginada ordenada em %s (%s). Tentando sem ordenação...",
                    table_or_view,
                    exc,
                )
                try:
                    return _paginate([])
                except Exception as exc2:
                    logger.warning("Erro durante busca paginada em %s: %s", table_or_view, exc2)
                    return []
            logger.warning("Erro durante busca paginada em %s: %s", table_or_view, exc)
            return []

    def fetch_audit_runs(self, limit: int = 50) -> list[dict[str, Any]]:
        """Busca logs recentes de execução de coleta."""
        client = self.get_client()
        if not client:
            return []
        try:
            res = (
                client.table("data_collection_runs")
                .select("*, data_sources(name, code)")
                .order("started_at", desc=True)
                .limit(limit)
                .execute()
            )
            return cast(list[dict[str, Any]], res.data or [])
        except Exception as exc:
            logger.warning("Falha ao buscar data_collection_runs: %s", exc)
            return []

    def fetch_sources_and_recent_runs(self, runs_limit: int = 200) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Busca cadastro de fontes e histórico recente de execuções."""
        client = self.get_client()
        if not client:
            return [], []
        try:
            res_sources = client.table("data_sources").select("id, code, name, update_frequency, is_active").execute()
            res_runs = (
                client.table("data_collection_runs")
                .select("*")
                .order("started_at", desc=True)
                .limit(runs_limit)
                .execute()
            )
            return (
                cast(list[dict[str, Any]], res_sources.data or []),
                cast(list[dict[str, Any]], res_runs.data or []),
            )
        except Exception as exc:
            logger.warning("Falha ao buscar status das fontes: %s", exc)
            return [], []

    def count_table_rows(self, table_name: str) -> int | None:
        """Obtém a contagem exata de registros de uma tabela via cabeçalho PostgREST count='exact'."""
        client = self.get_client()
        if not client:
            return None
        try:
            res = client.table(table_name).select("id", count="exact").limit(1).execute()
            if getattr(res, "count", None) is not None:
                return int(res.count)
            return len(res.data or [])
        except Exception as exc:
            logger.debug("Não foi possível contar linhas de %s: %s", table_name, exc)
            return None
