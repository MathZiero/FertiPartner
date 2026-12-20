"""Testes unitários (TDD) para leitura segura de st.secrets no Streamlit Cloud e fallback de cliente Supabase."""

from __future__ import annotations

import os
from unittest.mock import MagicMock, patch
import pytest

from app.infrastructure.supabase.config import SupabaseConfig
from app.infrastructure.supabase.market_repository import SupabaseMarketRepository
from app.presentation.streamlit.secrets_bridge import (
    diagnose_supabase_env,
    sync_streamlit_secrets_to_env,
)


def test_sync_streamlit_secrets_exports_top_level_and_nested_sections():
    fake_secrets = {
        "SUPABASE_URL": "  \"https://cloud-proj.supabase.co/\"  ",
        "NEW_SUPABASE_SERVICE_ROLE_KEY": "sb_secret_from_cloud_1234567890",
        "supabase": {
            "anon_key": "anon_key_nested_1234567890",
        },
        "gemini": {
            "api_key": "AIzaSyNestedGeminiKey1234567890",
        },
    }
    with patch.dict(os.environ, {}, clear=True):
        count = sync_streamlit_secrets_to_env(secrets_source=fake_secrets)
        assert count >= 4
        assert os.environ["SUPABASE_URL"] == "https://cloud-proj.supabase.co/"
        assert os.environ["NEW_SUPABASE_SERVICE_ROLE_KEY"] == "sb_secret_from_cloud_1234567890"
        assert os.environ["SUPABASE_ANON_KEY"] == "anon_key_nested_1234567890"
        assert os.environ["GEMINI_API_KEY"] == "AIzaSyNestedGeminiKey1234567890"

        cfg = SupabaseConfig.from_env(load_env=False)
        assert cfg.url == "https://cloud-proj.supabase.co"
        assert cfg.key == "anon_key_nested_1234567890"
        assert cfg.service_role_key == "sb_secret_from_cloud_1234567890"


def test_sync_streamlit_secrets_handles_lowercase_nested_supabase_section():
    fake_secrets = {
        "supabase": {
            "url": "https://nested-only.supabase.co",
            "key": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.valid_anon",
        }
    }
    with patch.dict(os.environ, {}, clear=True):
        sync_streamlit_secrets_to_env(secrets_source=fake_secrets)
        cfg = SupabaseConfig.from_env(load_env=False)
        assert cfg.url == "https://nested-only.supabase.co"
        assert cfg.key == "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.valid_anon"


def test_supabase_config_supports_new_service_role_key_and_strips_quotes():
    env = {
        "SUPABASE_URL": '"https://quoted.supabase.co/rest/v1/"',
        "NEW_SUPABASE_SERVICE_ROLE_KEY": '"sb_secret_new_role_123456"',
    }
    with patch.dict(os.environ, env, clear=True):
        cfg = SupabaseConfig.from_env(load_env=False)
        assert cfg.url == "https://quoted.supabase.co"
        assert cfg.service_role_key == "sb_secret_new_role_123456"
        assert cfg.key == "sb_secret_new_role_123456"


def test_diagnose_supabase_env_reports_missing_without_exposing_values():
    with patch.dict(os.environ, {}, clear=True):
        diag = diagnose_supabase_env()
        assert diag["configured"] is False
        assert "SUPABASE_URL" in diag["missing"]
        assert "SUPABASE_KEY" in diag["missing"]

    secret_val = "eyJSuperSecretTokenValueShouldNeverAppear"
    with patch.dict(os.environ, {"SUPABASE_URL": "https://ok.supabase.co", "SUPABASE_KEY": secret_val}, clear=True):
        diag = diagnose_supabase_env()
        assert diag["configured"] is True
        assert secret_val not in str(diag)


def test_market_repository_falls_back_to_public_client_when_admin_client_fails_auth():
    broken_admin = MagicMock()
    broken_admin.table.return_value.select.return_value.limit.return_value.execute.side_effect = RuntimeError("401 Invalid API key")

    healthy_anon = MagicMock()
    healthy_anon.table.return_value.select.return_value.limit.return_value.execute.return_value = MagicMock(data=[{"id": 1}])

    with patch("app.infrastructure.supabase.market_repository.SupabaseClientManager.get_admin_client", return_value=broken_admin), \
         patch("app.infrastructure.supabase.market_repository.SupabaseClientManager.get_client", return_value=healthy_anon):
        SupabaseMarketRepository.reset_verified_client_cache()
        client = SupabaseMarketRepository.default_get_client()
        assert client is healthy_anon
