"""Testes unitários completos do coletor FAOSTAT RFB (produção e consumo agrícola)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch
import pytest

from app.infrastructure.collectors.faostat_collector import (
    FAOSTAT_SOURCE_ID,
    FAOSTATCollector,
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
                        {"id": 2, "iso2": "CN", "iso3": "CHN", "name": "China"},
                    ]
                )
            elif name == "fertilizers":
                tbl.select.return_value.execute.return_value = MagicMock(
                    data=[{"id": 1, "slug": "ureia"}, {"id": 2, "slug": "map"}]
                )
            elif name == "data_collection_runs":
                tbl.insert.return_value.execute.return_value = MagicMock(data=[{"id": "fao-rfb-run-1"}])
                tbl.update.return_value.eq.return_value.execute.return_value = MagicMock(data=[{}])
            elif name == "raw_data":
                tbl.select.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(data=[])
                tbl.select.return_value.eq.return_value.eq.return_value.order.return_value.limit.return_value.execute.return_value = MagicMock(data=[])
                tbl.insert.return_value.execute.return_value = MagicMock(data=[{"id": 501}])
            elif name in ("production_records", "consumption_records"):
                tbl.upsert.side_effect = lambda rows, **kw: MagicMock(
                    execute=MagicMock(return_value=MagicMock(data=[{"id": i + 1} for i in range(len(rows))]))
                )
            tables[name] = tbl
        return tables[name]

    mock.table.side_effect = get_table
    mock._tables = tables
    return mock


@patch("app.infrastructure.faostat.auth.FAOSTATAuthManager.get_token", return_value="jwt_token")
@patch("httpx.Client.request")
def test_faostat_collector_persists_production_and_consumption_and_filters_fertilizer(mock_http, mock_token, mock_supabase):
    mock_http.return_value = MagicMock(
        status_code=200,
        json=MagicMock(
            return_value={
                "data": [
                    {"Item Code": "4001", "Element": "Production", "Value": "740327.0"},
                    {"Item Code": "4001", "Element": "Agricultural Use", "Value": "6800000.0"},
                    {"Item Code": "4023", "Element": "Production", "Value": "987893.0"},
                    {"Item Code": "4001", "Element": "Export Quantity", "Value": "15000.0"},  # elemento não rastreado aqui
                    {"Item Code": "4001", "Element": "Production", "Value": "N/A"},  # não numérico -> ignorado
                    {"Item Code": "9999", "Element": "Production", "Value": "500.0"},  # código desconhecido
                ]
            }
        ),
    )

    collector = FAOSTATCollector(supabase_client=mock_supabase)
    assert collector.source_id == FAOSTAT_SOURCE_ID

    # Executa filtrando apenas Ureia (fertilizer_id=1) e incluindo uma área não cadastrada ("999")
    res = collector.run(year=2022, area_codes=["999", "21"], fertilizer_id=1)

    assert res["status"] == "SUCCESS"
    assert res["records_fetched"] == 6
    assert res["records_inserted"] == 2

    prod_rows = mock_supabase._tables["production_records"].upsert.call_args[0][0]
    cons_rows = mock_supabase._tables["consumption_records"].upsert.call_args[0][0]

    assert len(prod_rows) == 1
    assert prod_rows[0]["fertilizer_id"] == 1
    assert prod_rows[0]["country_id"] == 1
    assert prod_rows[0]["standard_quantity_mt"] == pytest.approx(740327.0)
    assert prod_rows[0]["period_start_date"] == "2022-01-01"

    assert len(cons_rows) == 1
    assert cons_rows[0]["fertilizer_id"] == 1
    assert cons_rows[0]["sector"] == "AGRICULTURE"
    assert cons_rows[0]["standard_quantity_mt"] == pytest.approx(6800000.0)


@patch("app.infrastructure.faostat.auth.FAOSTATAuthManager.get_token", return_value="jwt_token")
@patch("httpx.Client.request")
def test_faostat_collector_skips_empty_or_unmatched_payloads_and_handles_failure(mock_http, mock_token, mock_supabase):
    # 1. Payload vazio
    mock_http.return_value = MagicMock(status_code=200, json=MagicMock(return_value={"data": []}))
    collector = FAOSTATCollector(supabase_client=mock_supabase)
    with patch.object(collector, "store_raw_payload") as mock_raw:
        res = collector.run(year=2022, area_codes=["21"])
        assert res["records_inserted"] == 0
        mock_raw.assert_not_called()

    # 2. Falha HTTP marca run como FAILED
    mock_http.side_effect = RuntimeError("FAOSTAT RFB timeout")
    with pytest.raises(RuntimeError, match="FAOSTAT RFB timeout"):
        collector.run(year=2022, area_codes=["21"])

    update_payload = mock_supabase._tables["data_collection_runs"].update.call_args[0][0]
    assert update_payload["status"] == "FAILED"
