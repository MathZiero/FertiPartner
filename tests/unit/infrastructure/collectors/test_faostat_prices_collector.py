"""Testes unitários rigorosos do coletor FAOSTAT Input Prices (domínio PP)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch
import pytest

from app.infrastructure.collectors.faostat_prices_collector import (
    FAO_PRICE_ITEM_FERTILIZER_MAP,
    FAOSTAT_PP_SOURCE_ID,
    FAOSTATInputPricesCollector,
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
                    ]
                )
            elif name == "fertilizers":
                tbl.select.return_value.execute.return_value = MagicMock(
                    data=[
                        {"id": 1, "slug": "ureia"},
                        {"id": 2, "slug": "map"},
                        {"id": 3, "slug": "dap"},
                        {"id": 4, "slug": "cloreto-de-potassio"},
                    ]
                )
            elif name == "data_collection_runs":
                tbl.insert.return_value.execute.return_value = MagicMock(data=[{"id": "faostat-pp-run-1"}])
                tbl.update.return_value.eq.return_value.execute.return_value = MagicMock(data=[{}])
            elif name == "raw_data":
                tbl.select.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(data=[])
                tbl.select.return_value.eq.return_value.eq.return_value.order.return_value.limit.return_value.execute.return_value = MagicMock(data=[])
                tbl.insert.return_value.execute.return_value = MagicMock(data=[{"id": 777}])
            elif name == "price_records":
                tbl.upsert.side_effect = lambda rows, **kw: MagicMock(
                    execute=MagicMock(return_value=MagicMock(data=[{"id": 100 + i} for i in range(len(rows))]))
                )
            tables[name] = tbl
        return tables[name]

    mock.table.side_effect = get_table
    mock._tables = tables
    return mock


def test_faostat_prices_collector_initialization_and_benchmark_mapping(mock_supabase):
    collector = FAOSTATInputPricesCollector(supabase_client=mock_supabase)
    assert collector.source_id == FAOSTAT_PP_SOURCE_ID
    assert FAO_PRICE_ITEM_FERTILIZER_MAP["4001"] == 1

    # Brasil: nitrogenado/fosfatado -> 3, potássico -> 7
    assert collector.resolve_benchmark_id(area_code="21", fertilizer_id=1) == 3
    assert collector.resolve_benchmark_id(area_code="21", fertilizer_id=4) == 7
    # Canadá potássio -> 6
    assert collector.resolve_benchmark_id(area_code="33", fertilizer_id=4) == 6
    # Marrocos fosfato -> 5
    assert collector.resolve_benchmark_id(area_code="143", fertilizer_id=3) == 5
    # Regras globais por grupo nutricional
    assert collector.resolve_benchmark_id(area_code="231", fertilizer_id=1) == 2
    assert collector.resolve_benchmark_id(area_code="231", fertilizer_id=3) == 4
    assert collector.resolve_benchmark_id(area_code="79", fertilizer_id=11) == 6


@patch("app.infrastructure.faostat.auth.FAOSTATAuthManager.get_token", return_value="mock_token")
@patch("httpx.Client.request")
def test_faostat_prices_collector_persists_exact_rows_and_skips_invalid_values(mock_http, mock_token, mock_supabase):
    mock_http.return_value = MagicMock(
        status_code=200,
        json=MagicMock(
            return_value={
                "data": [
                    {"Area Code": "21", "Item Code": "4001", "Year": 2022, "Value": "550.00"},
                    {"Area Code": "21", "Item Code": "4022", "Year": 2022, "Value": "780.50"},
                    {"Area Code": "21", "Item Code": "4016", "Year": 2022, "Value": ".."},  # inválido -> ignorado
                ]
            }
        ),
    )

    collector = FAOSTATInputPricesCollector(supabase_client=mock_supabase)
    result = collector.run(year=2022, area_codes=["21"])

    assert result["status"] == "SUCCESS"
    assert result["records_fetched"] == 3
    assert result["records_inserted"] == 2

    upserted = mock_supabase._tables["price_records"].upsert.call_args[0][0]
    assert len(upserted) == 2
    assert upserted[0]["fertilizer_id"] == 1
    assert upserted[0]["benchmark_id"] == 3
    assert upserted[0]["standard_price_usd_per_mt"] == pytest.approx(550.0)
    assert upserted[1]["fertilizer_id"] == 3
    assert upserted[1]["standard_price_usd_per_mt"] == pytest.approx(780.5)


@patch("app.infrastructure.faostat.auth.FAOSTATAuthManager.get_token", return_value="mock_token")
@patch("httpx.Client.request")
def test_faostat_prices_collector_filters_single_fertilizer_strictly(mock_http, mock_token, mock_supabase):
    mock_http.return_value = MagicMock(
        status_code=200,
        json=MagicMock(
            return_value={
                "data": [
                    {"Area Code": "21", "Item Code": "4001", "Year": 2022, "Value": "550.00"},
                    {"Area Code": "21", "Item Code": "4022", "Year": 2022, "Value": "780.50"},
                ]
            }
        ),
    )

    collector = FAOSTATInputPricesCollector(supabase_client=mock_supabase)
    result = collector.run(year=2022, area_codes=["21"], fertilizer_id=1)

    assert result["status"] == "SUCCESS"
    assert result["records_fetched"] == 2
    assert result["records_inserted"] == 1

    upserted = mock_supabase._tables["price_records"].upsert.call_args[0][0]
    assert len(upserted) == 1
    assert upserted[0]["fertilizer_id"] == 1
    assert upserted[0]["standard_price_usd_per_mt"] == pytest.approx(550.0)


@patch("app.infrastructure.faostat.auth.FAOSTATAuthManager.get_token", return_value="mock_token")
@patch("httpx.Client.request")
def test_faostat_prices_collector_skips_empty_or_unmatched_and_stores_filtered_raw(mock_http, mock_token, mock_supabase):
    # 1. Itens não fertilizantes -> zero inserções e zero gravações em raw_data
    mock_http.return_value = MagicMock(
        status_code=200,
        json=MagicMock(return_value={"data": [{"Area Code": "21", "Item Code": "515", "Value": "400.0"}]}),
    )
    collector = FAOSTATInputPricesCollector(supabase_client=mock_supabase)
    with patch.object(collector, "store_raw_payload") as mock_raw:
        res_skip = collector.run(year=2022, area_codes=["21"])
        assert res_skip["records_inserted"] == 0
        mock_raw.assert_not_called()

    # 2. Mistura de item agrícola e fertilizante -> raw_data armazena apenas o fertilizante
    mock_http.return_value = MagicMock(
        status_code=200,
        json=MagicMock(
            return_value={
                "data": [
                    {"Area Code": "21", "Item Code": "515", "Item": "Apples", "Value": "400.0"},
                    {"Area Code": "21", "Item Code": "4001", "Item": "Urea", "Value": "550.0"},
                ],
                "metadata": {"datasource": "FAOSTAT"},
            }
        ),
    )
    with patch.object(collector, "store_raw_payload", return_value=777) as mock_raw2:
        collector.run(year=2022, area_codes=["21"])
        stored_payload = mock_raw2.call_args.kwargs["payload_data"]
        assert len(stored_payload["data"]) == 1
        assert stored_payload["data"][0]["Item Code"] == "4001"


@patch("app.infrastructure.faostat.auth.FAOSTATAuthManager.get_token", return_value="mock_token")
@patch("httpx.Client.request", side_effect=RuntimeError("FAOSTAT PP 503"))
def test_faostat_prices_collector_marks_run_failed_on_exception(mock_http, mock_token, mock_supabase):
    collector = FAOSTATInputPricesCollector(supabase_client=mock_supabase)
    with pytest.raises(RuntimeError, match="FAOSTAT PP 503"):
        collector.run(year=2022, area_codes=["21"])

    update_payload = mock_supabase._tables["data_collection_runs"].update.call_args[0][0]
    assert update_payload["status"] == "FAILED"
    assert "FAOSTAT PP 503" in update_payload["error_message"]
