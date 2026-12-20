"""Limitador de taxa em memória por sessão para proteger a chave compartilhada do sistema."""

from __future__ import annotations

from collections import deque
import time


class SessionRateLimiter:
    """Rate limiter por janela móvel aplicado apenas quando a chave do sistema está em uso."""

    def __init__(self, max_requests: int = 20, window_seconds: int = 300) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: dict[str, deque[float]] = {}

    def check_and_record(self, session_id: str, is_byok: bool = False) -> tuple[bool, str | None]:
        """Verifica se a sessão pode executar nova consulta de IA. BYOK não consome cota compartilhada."""
        if is_byok:
            return True, None

        now = time.monotonic()
        bucket = self._buckets.setdefault(session_id or "default", deque())
        cutoff = now - self.window_seconds

        while bucket and bucket[0] < cutoff:
            bucket.popleft()

        if len(bucket) >= self.max_requests:
            wait_sec = max(1, int(self.window_seconds - (now - bucket[0])))
            return (
                False,
                f"Limite temporário de consultas da chave compartilhada atingido. "
                f"Aguarde cerca de {wait_sec}s ou configure sua chave pessoal em Configurações.",
            )

        bucket.append(now)
        return True, None

    def reset(self, session_id: str | None = None) -> None:
        if session_id is None:
            self._buckets.clear()
        else:
            self._buckets.pop(session_id, None)
