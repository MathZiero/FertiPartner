"""Configuração global hermética da suíte de testes do FertiPartner.

Garante que:
1. Nenhum segredo real de `.env` vaze para testes unitários, de integração hermética ou E2E AppTest.
2. Nenhuma conexão TCP externa (fora de loopback 127.0.0.1/::1/localhost) ocorra acidentalmente.
3. Singletons de infraestrutura e caches sejam reiniciados entre testes para independência total de ordem.
4. Marcadores da pirâmide (`unit`, `integration`, `e2e`) sejam atribuídos consistentemente por diretório.
"""

from __future__ import annotations

import os
import socket
from pathlib import Path
from typing import Any
import pytest


_SENSITIVE_ENV_KEYS = (
    "SUPABASE_URL",
    "NEXT_PUBLIC_SUPABASE_URL",
    "SUPABASE_KEY",
    "SUPABASE_ANON_KEY",
    "NEXT_PUBLIC_SUPABASE_ANON_KEY",
    "SUPABASE_SERVICE_ROLE_KEY",
    "SUPABASE_SERVICE_KEY",
    "NEW_SUPABASE_SERVICE_ROLE_KEY",
    "GEMINI_API",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "GEMINI_KEY",
    "FRED_API_KEY",
    "COMTRADE_API_KEY",
    "COMTRADE_PRIMARY_KEY",
    "COMTRADE_SECONDARY_KEY",
    "COMTRADE_SUBSCRIPTION_KEY",
    "FAOSTAT_USERNAME",
    "FAOSTAT_PASSWORD",
    "FAOSTAT_TOKEN",
)

_HERMETIC_ENV_DEFAULTS = {
    "SUPABASE_URL": "https://test-project.supabase.co",
    "SUPABASE_KEY": "test-anon-key-1234567890",
    "SUPABASE_SERVICE_ROLE_KEY": "test-service-role-key-1234567890",
    "SUPABASE_SCHEMA": "public",
    "SUPABASE_TIMEOUT": "5.0",
    "FRED_API_KEY": "test_fred_key_hermetic",
    "COMTRADE_API_KEY": "test_comtrade_key_hermetic",
}

_LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost", "0.0.0.0"}


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Atribui automaticamente marcadores da pirâmide conforme o diretório do teste."""
    for item in items:
        parts = Path(str(item.fspath)).parts
        if "unit" in parts:
            item.add_marker(pytest.mark.unit)
        elif "integration" in parts:
            item.add_marker(pytest.mark.integration)
        elif "e2e" in parts:
            item.add_marker(pytest.mark.e2e)


@pytest.fixture(autouse=True)
def isolate_environment_and_network(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch):
    """Isola variáveis de ambiente, singletons e bloqueia sockets externos em testes herméticos."""
    is_live = request.node.get_closest_marker("live") is not None
    is_selenium = request.node.get_closest_marker("selenium") is not None

    if is_live or is_selenium:
        from dotenv import load_dotenv

        load_dotenv(override=False)
        yield
        return

    # 1. Remove qualquer credencial real herdada do processo ou .env
    for key in _SENSITIVE_ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    for key, val in _HERMETIC_ENV_DEFAULTS.items():
        monkeypatch.setenv(key, val)

    # 2. Bloqueia conexões de rede externas (permite apenas loopback para asyncio/AppTest no Windows)
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex

    def _is_allowed_address(address: Any) -> bool:
        if not isinstance(address, tuple) or not address:
            return True
        host = str(address[0]).strip().lower()
        return host in _LOOPBACK_HOSTS or host.startswith("127.")

    def _guarded_connect(self: socket.socket, address: Any) -> Any:
        if not _is_allowed_address(address):
            raise RuntimeError(
                f"Conexão de rede externa bloqueada em teste hermético: {address!r}. "
                "Injete um cliente/transporte fake ou marque sondas reais com @pytest.mark.live."
            )
        return real_connect(self, address)

    def _guarded_connect_ex(self: socket.socket, address: Any) -> int:
        if not _is_allowed_address(address):
            raise RuntimeError(
                f"Conexão de rede externa bloqueada em teste hermético: {address!r}. "
                "Injete um cliente/transporte fake ou marque sondas reais com @pytest.mark.live."
            )
        return real_connect_ex(self, address)

    monkeypatch.setattr(socket.socket, "connect", _guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", _guarded_connect_ex)

    # 3. Limpa caches de clientes Supabase antes e depois de cada teste
    try:
        from app.infrastructure.supabase.client import SupabaseClientManager
        from app.infrastructure.supabase.market_repository import SupabaseMarketRepository

        SupabaseClientManager.reset()
        SupabaseMarketRepository.reset_verified_client_cache()
    except Exception:
        pass

    yield

    try:
        from app.infrastructure.supabase.client import SupabaseClientManager
        from app.infrastructure.supabase.market_repository import SupabaseMarketRepository

        SupabaseClientManager.reset()
        SupabaseMarketRepository.reset_verified_client_cache()
    except Exception:
        pass
