"""Ponte segura entre st.secrets (Streamlit Cloud) e variáveis de ambiente (os.environ)."""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any

_SUPABASE_SECTION_MAP: dict[str, str] = {
    "url": "SUPABASE_URL",
    "project_url": "SUPABASE_URL",
    "supabase_url": "SUPABASE_URL",
    "key": "SUPABASE_KEY",
    "api_key": "SUPABASE_KEY",
    "supabase_key": "SUPABASE_KEY",
    "anon_key": "SUPABASE_ANON_KEY",
    "public_key": "SUPABASE_ANON_KEY",
    "publishable_key": "sb_publishable_key",
    "sb_publishable_key": "sb_publishable_key",
    "service_role_key": "SUPABASE_SERVICE_ROLE_KEY",
    "service_key": "SUPABASE_SERVICE_ROLE_KEY",
    "secret_key": "SUPABASE_SECRET_KEY",
    "sb_secret_key": "sb_secret_key",
    "new_service_role_key": "NEW_SUPABASE_SERVICE_ROLE_KEY",
    "new_supabase_service_role_key": "NEW_SUPABASE_SERVICE_ROLE_KEY",
    "schema": "SUPABASE_SCHEMA",
    "timeout": "SUPABASE_TIMEOUT",
}

_GEMINI_SECTION_MAP: dict[str, str] = {
    "api_key": "GEMINI_API_KEY",
    "key": "GEMINI_API_KEY",
    "gemini_api": "GEMINI_API",
    "gemini_api_key": "GEMINI_API_KEY",
    "google_api_key": "GOOGLE_API_KEY",
}

_URL_ALIASES = ("SUPABASE_URL", "SUPABASE_PROJECT_URL", "NEXT_PUBLIC_SUPABASE_URL")
_PUBLIC_KEY_ALIASES = (
    "SUPABASE_KEY",
    "SUPABASE_ANON_KEY",
    "NEXT_PUBLIC_SUPABASE_ANON_KEY",
    "SUPABASE_API_KEY",
    "SUPABASE_PUBLIC_KEY",
    "sb_publishable_key",
    "SB_PUBLISHABLE_KEY",
)
_SERVICE_KEY_ALIASES = (
    "NEW_SUPABASE_SERVICE_ROLE_KEY",
    "SUPABASE_SERVICE_ROLE_KEY",
    "SUPABASE_SERVICE_KEY",
    "SUPABASE_SECRET_KEY",
    "sb_secret_key",
    "SB_SECRET_KEY",
)


def _clean_secret_str(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip().strip("\"'").strip()


def _set_env_if_missing(key: str, value: str) -> bool:
    if not key or not value:
        return False
    if not os.environ.get(key, "").strip():
        os.environ[key] = value
        return True
    return False


def sync_streamlit_secrets_to_env(secrets_source: Mapping[str, Any] | None = None) -> int:
    """Exporta st.secrets (nível raiz e seções [supabase]/[gemini]) para os.environ sem logar segredos."""
    source: Mapping[str, Any] | None = secrets_source
    if source is None:
        try:
            import streamlit as st
            source = st.secrets
        except Exception:
            return 0

    if source is None:
        return 0

    exported = 0
    try:
        items = list(source.items())
    except Exception:
        return 0

    for raw_key, raw_val in items:
        key_str = str(raw_key).strip()
        key_lower = key_str.lower()

        if isinstance(raw_val, Mapping):
            section_map = (
                _SUPABASE_SECTION_MAP
                if key_lower in ("supabase", "database", "db")
                else (_GEMINI_SECTION_MAP if key_lower in ("gemini", "ai", "google") else None)
            )
            try:
                sub_items = list(raw_val.items())
            except Exception:
                continue
            for sub_k, sub_v in sub_items:
                if isinstance(sub_v, Mapping):
                    continue
                val_clean = _clean_secret_str(sub_v)
                if not val_clean:
                    continue
                sub_k_str = str(sub_k).strip()
                target_env = section_map.get(sub_k_str.lower()) if section_map else sub_k_str
                if target_env and _set_env_if_missing(target_env, val_clean):
                    exported += 1
        else:
            val_clean = _clean_secret_str(raw_val)
            if not val_clean:
                continue
            if _set_env_if_missing(key_str, val_clean):
                exported += 1
            # Suporta chaves cadastradas em minúsculas no topo do TOML (ex.: supabase_url)
            upper_key = key_str.upper()
            if upper_key != key_str and upper_key.startswith(("SUPABASE_", "NEW_SUPABASE_", "GEMINI_", "GOOGLE_", "FRED_", "COMTRADE_")):
                if _set_env_if_missing(upper_key, val_clean):
                    exported += 1

    return exported


def diagnose_supabase_env() -> dict[str, Any]:
    """Diagnostica presença das variáveis do Supabase sem jamais expor valores de credenciais."""
    has_url = any(bool(os.environ.get(k, "").strip()) for k in _URL_ALIASES)
    has_public = any(bool(os.environ.get(k, "").strip()) for k in _PUBLIC_KEY_ALIASES)
    has_service = any(bool(os.environ.get(k, "").strip()) for k in _SERVICE_KEY_ALIASES)

    missing: list[str] = []
    if not has_url:
        missing.append("SUPABASE_URL")
    if not (has_public or has_service):
        missing.append("SUPABASE_KEY")

    return {
        "configured": has_url and (has_public or has_service),
        "has_url": has_url,
        "has_public_key": has_public,
        "has_service_key": has_service,
        "missing": missing,
    }
