"""Testes unitários rigorosos para segurança de credenciais BYOK e mascaramento de segredos."""

from __future__ import annotations

from app.domain.ai.credentials import (
    SecretApiKey,
    mask_secret,
    scrub_secret,
    validate_api_key_format,
)


class TestApiKeyCredentialsDomain:
    def test_secret_api_key_never_leaks_in_repr_str_or_bool(self):
        raw = "AIzaSySecretKeyValue1234567890ABCD"
        secret = SecretApiKey.from_raw(f'  "{raw}"  ')
        assert bool(secret) is True
        assert raw not in repr(secret)
        assert raw not in str(secret)
        assert str(secret) == "***REDACTED***"
        assert secret.get_secret_value() == raw
        assert raw not in secret.scrub(f"err: {raw}")

        import pytest
        with pytest.raises(ValueError):
            SecretApiKey.from_raw("")

    def test_mask_secret_protects_credentials(self):
        assert mask_secret("") == "None"
        assert mask_secret(None) == "None"
        assert mask_secret("short") == "***"
        masked = mask_secret("AIzaSy1234567890abcdefXYZ")
        assert masked.startswith("AIza...")
        assert "1234567890abcdef" not in masked

    def test_validate_api_key_format_rejects_invalid_and_placeholders(self):
        assert validate_api_key_format("")[0] is False
        assert validate_api_key_format("short_key")[0] is False
        assert validate_api_key_format("A" * 260)[0] is False
        assert validate_api_key_format("AIzaSy key with spaces 1234567")[0] is False
        assert validate_api_key_format("AIzaSy\nnewline1234567890")[0] is False
        assert validate_api_key_format("sua_chave_api_aqui_123456789")[0] is False
        assert validate_api_key_format("AIzaSyValidKey1234567890ABCD")[0] is True

    def test_scrub_secret_redacts_raw_key_query_param_and_bearer(self):
        assert scrub_secret(None) == ""
        raw = "AIzaSySecretKeyValue1234567890ABCD"
        msg = f"Failed GET https://api.example.com/v1?key={raw} header Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9 with {raw}"
        cleaned = scrub_secret(msg, raw)
        assert raw not in cleaned
        assert "?key=***REDACTED***" in cleaned
        assert "Bearer ***REDACTED***" in cleaned
