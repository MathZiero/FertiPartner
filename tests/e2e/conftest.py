"""Fixtures do pytest para a camada E2E (AppTest determinístico e Selenium opcional)."""

from __future__ import annotations

import os
import time
import httpx
import pytest


@pytest.fixture(scope="session")
def app_url() -> str:
    """URL base de um servidor Streamlit externo para sondas Selenium opcionais."""
    return os.environ.get("STREAMLIT_URL", "http://localhost:8501")


@pytest.fixture(scope="session")
def ensure_streamlit_server_is_online(app_url: str) -> None:
    """Verifica se o servidor Streamlit externo está ativo antes de testes Selenium."""
    for _ in range(3):
        try:
            with httpx.Client(timeout=2.0) as client:
                resp = client.get(app_url)
                if resp.status_code in (200, 304):
                    return
        except Exception:
            time.sleep(0.5)
    pytest.skip(
        f"Servidor Streamlit não está respondendo em {app_url}. "
        "Inicie com 'uv run streamlit run main.py' para executar testes -m selenium."
    )


@pytest.fixture(scope="session")
def chrome_options():
    """Configurações do Chrome Headless para sondas Selenium."""
    from selenium.webdriver.chrome.options import Options as ChromeOptions

    opts = ChromeOptions()
    opts.add_argument("--headless=new")
    opts.add_argument("--window-size=1920,1080")
    opts.add_argument("--disable-gpu")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--disable-extensions")
    opts.add_argument("--log-level=3")
    opts.add_experimental_option("excludeSwitches", ["enable-automation"])
    opts.add_experimental_option("useAutomationExtension", False)
    return opts


@pytest.fixture(scope="function")
def driver(chrome_options, ensure_streamlit_server_is_online):
    """Instancia um WebDriver Chrome isolado apenas para testes marcados com @pytest.mark.selenium."""
    from selenium import webdriver

    drv = webdriver.Chrome(options=chrome_options)
    drv.set_page_load_timeout(30)
    drv.implicitly_wait(2)
    try:
        yield drv
    finally:
        try:
            drv.quit()
        except Exception:
            pass
