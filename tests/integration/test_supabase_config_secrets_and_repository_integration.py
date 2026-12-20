"""Testes de integração hermética: Streamlit Secrets Bridge -> SupabaseConfig -> Repositório -> Data/AI Services."""

from __future__ import annotations

import os
from unittest.mock import MagicMock, patch
import pytest

from app.application.use_cases.market.market_query_service import MarketQueryService
from app.infrastructure.supabase.config import SupabaseConfig
from app.infrastructure.supabase.market_repository import SupabaseMarketRepository
from app.presentation.streamlit.secrets_bridge import (
    diagnose_supabase_env,
    sync_streamlit_secrets_to_env,
)
from app.presentation.streamlit.services.ai_service import FertiAIService
from app.presentation.streamlit.services.data_service import FertiDataService
from tests.integration.fakes import FakePostgRESTClient


class TestSecretsConfigAndRepositoryIntegration:
    @pytest.mark.parametrize(
        "secrets_dict,expected_url,expected_anon,expected_admin",
        [
            (
                {
                    "SUPABASE_URL": "https://cloud-a.supabase.co",
                    "SUPABASE_KEY": "anon-cloud-a-key-12345",
                    "NEW_SUPABASE_SERVICE_ROLE_KEY": "srv-new-cloud-a-key-67890",
                },
                "https://cloud-a.supabase.co",
                "anon-cloud-a-key-12345",
                "srv-new-cloud-a-key-67890",
            ),
            (
                {
                    "supabase": {
                        "url": "https://cloud-nested.supabase.co",
                        "anon_key": "anon-nested-key-12345",
                        "service_role_key": "srv-nested-key-67890",
                    }
                },
                "https://cloud-nested.supabase.co",
                "anon-nested-key-12345",
                "srv-nested-key-67890",
            ),
            (
                {
                    "NEXT_PUBLIC_SUPABASE_URL": "https://cloud-next.supabase.co",
                    "NEXT_PUBLIC_SUPABASE_ANON_KEY": "anon-next-key-12345",
                },
                "https://cloud-next.supabase.co",
                "anon-next-key-12345",
                None,
            ),
        ],
    )
    def test_secrets_bridge_feeds_supabase_config_and_env_diagnostics(
        self,
        monkeypatch: pytest.MonkeyPatch,
        secrets_dict: dict,
        expected_url: str,
        expected_anon: str,
        expected_admin: str | None,
    ):
        for k in list(os.environ.keys()):
            if "SUPABASE" in k or "GEMINI" in k:
                monkeypatch.delenv(k, raising=False)

        sync_streamlit_secrets_to_env(secrets_source=secrets_dict)
        diag = diagnose_supabase_env()
        assert diag["configured"] is True
        assert diag["has_url"] is True

        cfg = SupabaseConfig.from_env()
        assert cfg.url == expected_url
        assert cfg.key == expected_anon
        assert cfg.service_role_key == expected_admin

    def test_repository_falls_back_to_public_client_when_service_role_key_rejected_and_serves_data_service(self):
        SupabaseMarketRepository.reset_verified_client_cache()
        fake_db = FakePostgRESTClient()
        fake_db.tables["production_records"].append({
            "id": 1,
            "fertilizer_id": 1,
            "country_id": 1,
            "period_start_date": "2023-01-01",
            "period_type": "YEAR",
            "standard_quantity_mt": 735000.0,
            "source_id": 2,
        })

        broken_admin = MagicMock()
        broken_admin.table.side_effect = RuntimeError("JWT signature invalid Bearer secret_srv_jwt_999")

        FertiDataService.check_connection.clear()
        FertiDataService.get_global_production_rankings.clear()

        with patch("app.presentation.streamlit.services.data_service.sync_streamlit_secrets_to_env"), \
             patch("app.infrastructure.supabase.market_repository.SupabaseClientManager.get_admin_client", return_value=broken_admin), \
             patch("app.infrastructure.supabase.market_repository.SupabaseClientManager.get_client", return_value=fake_db):
            assert FertiDataService.check_connection() is True
            df_prod = FertiDataService.get_global_production_rankings()
            assert len(df_prod) == 1
            assert df_prod.iloc[0]["standard_quantity_mt"] == pytest.approx(735000.0)

        FertiDataService.check_connection.clear()
        FertiDataService.get_global_production_rankings.clear()

    def test_repository_paginates_over_2500_rows_without_postgrest_1000_row_truncation(self):
        fake_db = FakePostgRESTClient()
        for i in range(2550):
            fake_db.tables["price_records"].append({
                "id": i + 1,
                "fertilizer_id": 1,
                "benchmark_id": 1,
                "price_date": f"{2000 + (i // 12):04d}-{(i % 12) + 1:02d}-{(i % 28) + 1:02d}",
                "frequency": "DAILY",
                "price_type": "BENCHMARK",
                "original_price": 200.0 + (i * 0.01),
                "original_unit_code": "INDEX_PTS",
                "standard_price_usd_per_mt": None,
                "source_id": 7,
            })

        repo = SupabaseMarketRepository(client_factory=lambda: fake_db)
        svc = MarketQueryService(repository=repo)

        df_prices = svc.get_price_benchmark_trends()
        assert len(df_prices) == 2550
        assert repo.count_table_rows("price_records") == 2550

    def test_ai_service_secrets_session_byok_and_rate_limiter_integration(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("GEMINI_API", raising=False)
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)

        secrets = {"GEMINI_API_KEY": "AIzaSyCloudSecretSystemKey123456"}
        session_state: dict[str, object] = {}

        with patch("app.presentation.streamlit.services.ai_service.st.secrets", secrets), \
             patch("app.presentation.streamlit.services.ai_service.st.session_state", session_state), \
             patch("streamlit.secrets", secrets):
            assert FertiAIService.get_key_status_label() == "Serviço ativo"
            assert FertiAIService.get_api_key() == "AIzaSyCloudSecretSystemKey123456"

            ok, err = FertiAIService.set_user_key("AIzaSySessionPersonalByokKey9876")
            assert ok is True and err is None
            assert FertiAIService.is_using_user_key() is True
            assert FertiAIService.get_key_status_label() == "Chave pessoal ativa (sessão)"
            assert FertiAIService.get_api_key() == "AIzaSySessionPersonalByokKey9876"

            FertiAIService.clear_user_key()
            assert FertiAIService.is_using_user_key() is False
            assert FertiAIService.get_api_key() == "AIzaSyCloudSecretSystemKey123456"
