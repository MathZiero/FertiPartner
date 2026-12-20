"""Value Object e utilitários de segurança para proteção de API keys (BYOK e sistema)."""

from __future__ import annotations

import re
from dataclasses import dataclass

_PLACEHOLDER_PATTERNS = (
    "sua_chave",
    "your_api_key",
    "placeholder",
    "changeme",
    "example",
    "api_key_here",
    "xxxx",
)

_QUERY_KEY_REGEX = re.compile(r"([?&]key=)([^&\s\"']+)", re.IGNORECASE)
_BEARER_REGEX = re.compile(r"(Bearer\s+)([^\s\"',;]+)", re.IGNORECASE)


def validate_api_key_format(raw_key: str | None) -> tuple[bool, str | None]:
    """Valida formato básico de uma chave de API sem registrar seu conteúdo."""
    if not raw_key or not isinstance(raw_key, str):
        return False, "Informe uma chave de API válida."

    cleaned = raw_key.strip().strip("\"'")
    if len(cleaned) < 20:
        return False, "A chave informada é curta demais para ser uma chave de API válida."
    if len(cleaned) > 256:
        return False, "A chave informada excede o tamanho máximo permitido."

    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        return False, "A chave de API não pode conter espaços ou caracteres de controle."

    lower = cleaned.lower()
    if any(token in lower for token in _PLACEHOLDER_PATTERNS):
        return False, "Substitua o texto de exemplo por uma chave de API real."

    return True, None


def scrub_secret(text: str | None, secret: str | None = None) -> str:
    """Remove qualquer vazamento da chave de API e parâmetros ?key= de textos de erro/log."""
    if not text:
        return ""
    cleaned = _QUERY_KEY_REGEX.sub(r"\1***REDACTED***", str(text))
    cleaned = _BEARER_REGEX.sub(r"\1***REDACTED***", cleaned)
    if secret:
        raw = secret.strip()
        if len(raw) >= 8:
            cleaned = cleaned.replace(raw, "***REDACTED***")
    return cleaned


def mask_secret(secret: str | None) -> str:
    """Mascara credenciais exclusivamente para diagnósticos internos controlados."""
    if not secret:
        return "None"
    clean = secret.strip()
    if len(clean) <= 8:
        return "***"
    return f"{clean[:4]}...{clean[-4:]}"


@dataclass(frozen=True)
class SecretApiKey:
    """Wrapper imutável que impede vazamento acidental de API keys em logs e tracebacks."""

    _secret: str

    @classmethod
    def from_raw(cls, raw_key: str) -> "SecretApiKey":
        cleaned = (raw_key or "").strip().strip("\"'")
        is_valid, err = validate_api_key_format(cleaned)
        if not is_valid:
            raise ValueError(err or "Chave de API inválida.")
        return cls(_secret=cleaned)

    def get_secret_value(self) -> str:
        return self._secret

    def scrub(self, text: str | None) -> str:
        return scrub_secret(text, self._secret)

    def __repr__(self) -> str:
        return "SecretApiKey(***REDACTED***)"

    def __str__(self) -> str:
        return "***REDACTED***"
