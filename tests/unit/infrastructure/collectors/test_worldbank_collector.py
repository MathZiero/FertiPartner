"""Testes unitários rigorosos do coletor World Bank Indicators API."""

from __future__ import annotations

from unittest.mock import MagicMock, patch
import pytest

from app.infrastructure.collectors.worldbank_collector import (
    DEFAULT_WB_INDICATORS,
    WB_INDICATORS_SOURCE_ID,
    WorldBankCollector,
)


@pytest.fixture
def mock_supabase():
    mock = MagicMock()
    tables: dict[str, MagicMock] = {}

    def get_table(name: str):
        if name not in tables:
            tbl = MagicMock()
            if name == "countries":
                tbl.select.return_value.execute.return_value = MagicMock(
                    data=[
                        {"id": 1, "iso2": "BR", "iso3": "BRA", "name": "Brasil"},
                        {"id": 4, "iso2": "US", "iso3": "USA", "name": "Estados Unidos"},
                        {"id": 5, "iso2": "CN", "iso3": "CHN", "name": "China"},
                    ]
                )
            elif name == "data_collection_runs":
                tbl.insert.return_value.execute.return_value = MagicMock(data=[{"id": "wb-run-uuid-1"}])
                tbl.update.return_value.eq.return_value.execute.return_value = MagicMock(data=[{}])
            elif name == "raw_data":
                tbl.select.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(data=[])
                tbl.select.return_value.eq.return_value.eq.return_value.order.return_value.limit.return_value.execute.return_value = MagicMock(data=[])
                tbl.insert.return_value.execute.return_value = MagicMock(data=[{"id": 888}])
            elif name == "country_indicators":
                tbl.upsert.side_effect = lambda rows, **kw: MagicMock(
                    execute=MagicMock(return_value=MagicMock(data=[{"id": 10 + i} for i in range(len(rows))]))
                )
            tables[name] = tbl
        return tables[name]

    mock.table.side_effect = get_table
    mock._tables = tables
    return mock


def test_worldbank_collector_initialization(mock_supabase):
    collector = WorldBankCollector(supabase_client=mock_supabase)
    assert collector.source_id == WB_INDICATORS_SOURCE_ID
    assert "AG.CON.FERT.ZS" in DEFAULT_WB_INDICATORS


@patch("httpx.Client.request")
def test_worldbank_collector_run_persists_valid_rows_and_skips_nulls(mock_http, mock_supabase):
    mock_http.return_value = MagicMock(
        status_code=200,
        json=MagicMock(
            return_value=[
                {"page": 1, "pages": 1, "per_page": 50, "total": 3},
                [
                    {
                        "indicator": {"id": "AG.CON.FERT.ZS", "value": "Fertilizer consumption (kg/ha)"},
                        "country": {"id": "BR", "value": "Brazil"},
                        "countryiso3code": "BRA",
                        "date": "2023",
                        "value": 344.09,
                    },
                    {
                        "indicator": {"id": "AG.CON.FERT.ZS", "value": "Fertilizer consumption (kg/ha)"},
                        "country": {"id": "US", "value": "United States"},
                        "countryiso3code": "USA",
                        "date": "2023",
                        "value": 130.50,
                    },
                    {
                        "indicator": {"id": "AG.CON.FERT.ZS", "value": "Fertilizer consumption (kg/ha)"},
                        "country": {"id": "US", "value": "United States"},
                        "countryiso3code": "USA",
                        "date": "2022",
                        "value": None,
                    },
                ],
            ]
        ),
    )

    collector = WorldBankCollector(supabase_client=mock_supabase)
    result = collector.run(indicator_id="AG.CON.FERT.ZS", country_codes=["BRA", "USA"], start_year=2022, end_year=2023)

    assert result["status"] == "SUCCESS"
    assert result["records_fetched"] == 3
    assert result["records_inserted"] == 2

    rows = mock_supabase._tables["country_indicators"].upsert.call_args[0][0]
    assert len(rows) == 2
    by_country = {r["country_id"]: r["value"] for r in rows}
    assert by_country[1] == pytest.approx(344.09)
    assert by_country[4] == pytest.approx(130.50)


@patch("httpx.Client.request")
def test_worldbank_collector_skips_raw_data_when_all_observations_null_or_malformed(mock_http, mock_supabase):
    mock_http.return_value = MagicMock(
        status_code=200,
        json=MagicMock(
            return_value=[
                {"page": 1, "pages": 1},
                [{"country": {"id": "BR"}, "countryiso3code": "BRA", "date": "2024", "value": None}],
            ]
        ),
    )
    collector = WorldBankCollector(supabase_client=mock_supabase)
    with patch.object(collector, "store_raw_payload") as mock_store_raw:
        res = collector.run(indicator_id="AG.CON.FERT.ZS", country_codes=["BRA"], start_year=2024, end_year=2024)
        assert res["records_inserted"] == 0
        mock_store_raw.assert_not_called()

    mock_http.return_value = MagicMock(
        status_code=200,
        json=MagicMock(return_value=[{"message": [{"id": "120", "key": "Not found"}]}]),
    )
    res_malformed = collector.run(indicator_id="INVALID_IND", country_codes=["BRA"])
    assert res_malformed["records_fetched"] == 0
    assert res_malformed["records_inserted"] == 0


@patch("httpx.Client.request", side_effect=RuntimeError("World Bank API timeout"))
def test_worldbank_collector_handles_http_error(mock_http, mock_supabase):
    collector = WorldBankCollector(supabase_client=mock_supabase)
    with pytest.raises(RuntimeError, match="World Bank API timeout"):
        collector.run(indicator_id="AG.CON.FERT.ZS", country_codes=["BRA"])

    update_payload = mock_supabase._tables["data_collection_runs"].update.call_args[0][0]
    assert update_payload["status"] == "FAILED"
