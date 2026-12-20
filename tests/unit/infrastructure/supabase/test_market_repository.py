"""Testes unitários rigorosos para SupabaseMarketRepository (paginação, fallback auth e resiliência)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from app.infrastructure.supabase.market_repository import SupabaseMarketRepository


class TestSupabaseMarketRepositoryUnit:
    def test_default_get_client_caches_verified_admin_and_falls_back_to_public_or_none(self):
        SupabaseMarketRepository.reset_verified_client_cache()

        # 1. Admin falha no probe (ex: JWT inválido), público funciona -> fixa cliente público
        bad_admin = MagicMock()
        bad_admin.table.side_effect = RuntimeError("Invalid API key Bearer secret_jwt_token_123")
        good_public = MagicMock()
        good_public.table.return_value.select.return_value.limit.return_value.execute.return_value = MagicMock(data=[{"id": 1}])

        with patch("app.infrastructure.supabase.market_repository.SupabaseClientManager.get_admin_client", return_value=bad_admin), \
             patch("app.infrastructure.supabase.market_repository.SupabaseClientManager.get_client", return_value=good_public) as mock_pub:
            c1 = SupabaseMarketRepository.default_get_client()
            c2 = SupabaseMarketRepository.default_get_client()
            assert c1 is good_public
            assert c2 is good_public
            # Segunda chamada usa cache verificado sem recriar cliente
            assert mock_pub.call_count == 1
            assert SupabaseMarketRepository.get_last_connection_error() is None

        # 2. Ambos falham -> retorna None e mascara segredo no erro armazenado
        SupabaseMarketRepository.reset_verified_client_cache()
        with patch("app.infrastructure.supabase.market_repository.SupabaseClientManager.get_admin_client", side_effect=RuntimeError("Bearer topsecret123")), \
             patch("app.infrastructure.supabase.market_repository.SupabaseClientManager.get_client", side_effect=RuntimeError("Bearer anonsecret456")):
            assert SupabaseMarketRepository.default_get_client() is None
            err = SupabaseMarketRepository.get_last_connection_error() or ""
            assert "anonsecret456" not in err
            assert "***REDACTED***" in err

    def test_check_connection_and_offline_methods(self):
        offline_repo = SupabaseMarketRepository(client_factory=lambda: None)
        assert offline_repo.check_connection() is False
        assert offline_repo.fetch_all_paginated("fertilizers") == []
        assert offline_repo.fetch_audit_runs() == []
        assert offline_repo.fetch_sources_and_recent_runs() == ([], [])
        assert offline_repo.count_table_rows("trade_records") is None

        err_client = MagicMock()
        err_client.table.side_effect = RuntimeError("Connection reset")
        broken_repo = SupabaseMarketRepository(client_factory=lambda: err_client)
        assert broken_repo.check_connection() is False
        assert broken_repo.fetch_audit_runs() == []
        assert broken_repo.fetch_sources_and_recent_runs() == ([], [])
        assert broken_repo.count_table_rows("trade_records") is None

    def test_fetch_all_paginated_multi_batch_and_unordered_fallback_on_view_error(self):
        client = MagicMock()
        query = MagicMock()
        query.order.side_effect = RuntimeError("column invalid_col does not exist")
        # Quando chamada sem .order() (fallback), .range() retorna os registros com sucesso!
        query.range.return_value.execute.return_value = MagicMock(data=[{"id": 1}, {"id": 2}, "lixo_nao_dict"])
        client.table.return_value.select.return_value = query

        repo = SupabaseMarketRepository(client_factory=lambda: client)
        rows = repo.fetch_all_paginated("v_custom_view", order_col="invalid_col", batch_size=10)
        assert rows == [{"id": 1}, {"id": 2}]

        # Se até sem ordenação falhar -> retorna []
        query.range.side_effect = RuntimeError("view crashed")
        assert repo.fetch_all_paginated("v_custom_view", order_col="invalid_col") == []
        assert repo.fetch_all_paginated("v_custom_view") == []

    def test_fetch_sources_runs_and_count_table_rows_exact_and_fallback(self):
        client = MagicMock()

        def _table(name: str):
            tbl = MagicMock()
            if name == "data_sources":
                tbl.select.return_value.execute.return_value = MagicMock(data=[{"id": 1, "code": "COMEX"}])
            elif name == "data_collection_runs":
                tbl.select.return_value.order.return_value.limit.return_value.execute.return_value = MagicMock(
                    data=[{"id": "r1", "source_id": 1, "status": "SUCCESS"}]
                )
            elif name == "trade_records":
                tbl.select.return_value.limit.return_value.execute.return_value = MagicMock(count=15420, data=[{"id": 1}])
            elif name == "legacy_table":
                tbl.select.return_value.limit.return_value.execute.return_value = MagicMock(count=None, data=[{"id": 1}, {"id": 2}])
            return tbl

        client.table.side_effect = _table
        repo = SupabaseMarketRepository(client_factory=lambda: client)

        sources, runs = repo.fetch_sources_and_recent_runs()
        assert len(sources) == 1 and sources[0]["code"] == "COMEX"
        assert len(runs) == 1 and runs[0]["id"] == "r1"
        assert len(repo.fetch_audit_runs()) == 1
        assert repo.count_table_rows("trade_records") == 15420
        assert repo.count_table_rows("legacy_table") == 2
