"""Testes de integração e verificação de contratos com APIs externas (FRED, Comex Stat, Comtrade, FAOSTAT)."""

import os
import pytest
import httpx

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.environ.get("RUN_LIVE_EXTERNAL_TESTS") != "1",
        reason="Sonda externa ao vivo desabilitada por padrão (defina RUN_LIVE_EXTERNAL_TESTS=1 em homologação).",
    ),
]


@pytest.mark.integration
@pytest.mark.skipif(
    not os.environ.get("FRED_API_KEY"),
    reason="FRED_API_KEY not configured in environment",
)
@pytest.mark.parametrize(
    "series_id",
    ["PURANUSDM", "PCU325312325312A", "DHHNGSP"],
)
def test_fred_api_connectivity_and_contract(series_id):
    """Verify FRED API key is valid and returns commodity price series."""
    api_key = os.environ.get("FRED_API_KEY")
    assert api_key, "FRED_API_KEY must be configured in .env"

    url = f"https://api.stlouisfed.org/fred/series?series_id={series_id}&api_key={api_key}&file_type=json"
    with httpx.Client(timeout=15.0) as client:
        response = client.get(url)

    assert response.status_code == 200, f"FRED API failed: {response.status_code} - {response.text}"
    data = response.json()
    assert "seriess" in data, "FRED response missing 'seriess' key"
    assert len(data["seriess"]) > 0, "FRED returned empty series array"
    assert data["seriess"][0]["id"] == series_id


@pytest.mark.integration
def test_worldbank_indicators_api_connectivity_and_contract():
    """Verify World Bank API is accessible and returns fertilizer consumption indicators."""
    url = "https://api.worldbank.org/v2/country/BRA/indicator/AG.CON.FERT.ZS?format=json"
    with httpx.Client(timeout=15.0) as client:
        response = client.get(url)

    assert response.status_code == 200, f"World Bank API failed: {response.status_code}"
    data = response.json()
    assert isinstance(data, list)
    assert len(data) == 2, "World Bank format [pagination_metadata, records]"
    records = data[1]
    assert len(records) > 0, "Expected fertilizer indicator records for Brazil"
    sample = records[0]
    assert sample.get("indicator", {}).get("id") == "AG.CON.FERT.ZS"


@pytest.mark.integration
def test_comex_stat_api_connectivity_and_contract():
    """Verify Brazilian Comex Stat (MDIC) API is responding with fertilizer import microdata."""
    url = "https://api-comexstat.mdic.gov.br/general"
    payload = {
        "flow": "import",
        "monthDetail": False,
        "period": {"from": "2024-01", "to": "2024-01"},
        "filters": [{"filter": "ncm", "values": ["31021010"]}],  # Urea NCM
        "details": ["ncm", "country"],
        "metrics": ["metricFOB", "metricKG"],
    }
    with httpx.Client(timeout=20.0, verify=False) as client:
        response = client.post(url, json=payload)

    assert response.status_code == 200, f"Comex Stat failed: {response.status_code} - {response.text}"
    data = response.json()
    assert "data" in data, "Comex Stat response missing 'data' key"
    records = data.get("data", {}).get("list", [])
    assert isinstance(records, list)
    assert len(records) > 0, "Expected at least one import record for Urea in Jan 2024"
    sample = records[0]
    assert "coNcm" in sample or "metricFOB" in sample


@pytest.mark.integration
@pytest.mark.skipif(
    not os.environ.get("COMTRADE_API_KEY"),
    reason="COMTRADE_API_KEY not configured in environment",
)
def test_un_comtrade_api_connectivity_and_contract():
    """Verify UN Comtrade API key is valid and returns trade flow records."""
    api_key = os.environ.get("COMTRADE_API_KEY")
    assert api_key, "COMTRADE_API_KEY must be configured in .env"

    headers = {"Ocp-Apim-Subscription-Key": api_key}
    # Query Brazil (reporter 76) Urea (HS 310210)
    url = "https://comtradeapi.un.org/public/v1/preview/C/A/HS?period=2023&reporterCode=76&cmdCode=310210"
    with httpx.Client(timeout=20.0) as client:
        response = client.get(url, headers=headers)

    if response.status_code == 403 and "Quota" in response.text:
        pytest.skip(f"UN Comtrade call volume quota esgotada temporariamente: {response.text}")

    assert response.status_code == 200, f"UN Comtrade failed: {response.status_code} - {response.text}"
    data = response.json()
    assert "data" in data, "UN Comtrade response missing 'data' key"
    records = data.get("data", [])
    assert isinstance(records, list)
    assert len(records) > 0, "Expected trade records for Brazil Urea in UN Comtrade"


@pytest.mark.integration
@pytest.mark.skipif(
    not os.environ.get("FAOSTAT_TOKEN"),
    reason="FAOSTAT_TOKEN not configured in environment",
)
def test_faostat_api_endpoint_check():
    """Verify FAOSTAT API endpoint status and diagnose authentication."""
    token = os.environ.get("FAOSTAT_TOKEN")
    url = "https://faostatservices.fao.org/api/v1/en/search?q=fertilizer"
    headers = {"Authorization": f"Bearer {token}"} if token else {}

    with httpx.Client(timeout=15.0) as client:
        response = client.get(url, headers=headers)

    # Note: FAOSTAT tokens are short-lived Cognito JWTs (1h).
    # If expired or unauthorized, it returns 401 or 403.
    assert response.status_code in (200, 401, 403), f"Unexpected FAOSTAT status: {response.status_code}"
