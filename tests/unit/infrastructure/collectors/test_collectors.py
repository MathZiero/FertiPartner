"""Testes unitários consolidados dos coletores 4NF (BaseCollector, FRED, Comex Stat e UN Comtrade)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch
import httpx
import pytest

from app.infrastructure.collectors.base import BaseCollector
from app.infrastructure.collectors.comex_stat_collector import ComexStatCollector, normalize_str
from app.infrastructure.collectors.comtrade_collector import UNComtradeCollector
from app.infrastructure.collectors.fred_collector import DEFAULT_FRED_SERIES, FREDCollector


class DummyCollector(BaseCollector):
    def run(self, **kwargs):
        return {"status": "SUCCESS"}


@pytest.fixture
def mock_supabase():
    mock = MagicMock()
    countries_resp = MagicMock(
        data=[
            {"id": 1, "iso2": "BR", "iso3": "BRA", "name": "Brasil", "numeric_code": 76},
            {"id": 4, "iso2": "US", "iso3": "USA", "name": "Estados Unidos", "numeric_code": 840},
            {"id": 5, "iso2": "RU", "iso3": "RUS", "name": "Rússia", "numeric_code": 643},
        ]
    )
    fert_resp = MagicMock(
        data=[
            {"id": 1, "slug": "ureia"},
            {"id": 2, "slug": "map"},
            {"id": 3, "slug": "dap"},
            {"id": 5, "slug": "amonia-anidra"},
            {"id": 8, "slug": "ssp"},
        ]
    )
    classif_resp = MagicMock(
        data=[
            {"fertilizer_id": 1, "classification_system": "HS6", "classification_code": "310210"},
            {"fertilizer_id": 2, "classification_system": "HS6", "classification_code": "310540"},
            {"fertilizer_id": 2, "classification_system": "HS6", "classification_code": "310520"},
        ]
    )

    tables: dict[str, MagicMock] = {}

    def get_table(name: str):
        if name not in tables:
            tbl = MagicMock()
            if name == "countries":
                tbl.select.return_value.execute.return_value = countries_resp
                tbl.insert.return_value.execute.return_value = MagicMock(
                    data=[{"id": 99, "numeric_code": 792, "iso2": "TR", "name": "Turquia"}]
                )
            elif name == "fertilizers":
                tbl.select.return_value.execute.return_value = fert_resp
            elif name == "fertilizer_classifications":
                tbl.select.return_value.execute.return_value = classif_resp
            elif name == "data_collection_runs":
                tbl.insert.return_value.execute.return_value = MagicMock(data=[{"id": "run-uuid-123"}])
                tbl.update.return_value.eq.return_value.execute.return_value = MagicMock(data=[{}])
            elif name == "raw_data":
                tbl.select.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(data=[])
                tbl.select.return_value.eq.return_value.eq.return_value.order.return_value.limit.return_value.execute.return_value = MagicMock(data=[])
                tbl.insert.return_value.execute.return_value = MagicMock(data=[{"id": 999}])
            else:
                tbl.upsert.side_effect = lambda rows, **kw: MagicMock(
                    execute=MagicMock(return_value=MagicMock(data=[{"id": 101 + i} for i in range(len(rows))]))
                )
            tables[name] = tbl
        return tables[name]

    mock.table.side_effect = get_table
    mock._tables = tables
    return mock


class TestBaseCollectorUnit:
    def test_resolves_country_and_fertilizer_caches(self, mock_supabase):
        collector = DummyCollector(supabase_client=mock_supabase)
        assert collector.resolve_country_id("BR") == 1
        assert collector.resolve_country_id("bra") == 1
        assert collector.resolve_country_id("Brasil") == 1
        assert collector.resolve_country_id("US") == 4
        assert collector.resolve_country_id("NONEXISTENT") is None

        assert collector.resolve_fertilizer_id("ureia") == 1
        assert collector.resolve_fertilizer_id("map") == 2
        assert collector.resolve_fertilizer_id("unknown") is None

    def test_auditing_run_lifecycle_and_raw_payload_dedup_and_endpoint_update(self, mock_supabase):
        collector = DummyCollector(supabase_client=mock_supabase)
        run_id = collector.start_collection_run(source_id=1, metadata={"test": True})
        assert run_id == "run-uuid-123"

        raw_id = collector.store_raw_payload("https://api.test/data", {"key": "val"}, collection_run_id=run_id)
        assert raw_id == 999
        collector.finish_collection_run(run_id, records_fetched=10, records_inserted=10)

        # Deduplicação por SHA-256 e atualização in-place por (source_id, endpoint_url)
        mock_supabase.table.side_effect = None
        raw_tbl = MagicMock()
        mock_supabase.table.return_value = raw_tbl

        select_mock = MagicMock()
        select_mock.eq.return_value.limit.return_value.execute.return_value.data = [{"id": 456}]
        raw_tbl.select.return_value = select_mock
        assert collector.store_raw_payload("https://api.example.com/test", {"data": [1, 2]}) == 456
        raw_tbl.insert.assert_not_called()

        # Hash mudou, mas endpoint existe -> update in-place
        select_mock.eq.return_value.limit.return_value.execute.return_value.data = []
        select_mock.eq.return_value.eq.return_value.order.return_value.limit.return_value.execute.return_value.data = [
            {"id": 555}
        ]
        assert collector.store_raw_payload("https://api.stlouisfed.org/fred?s=1", {"obs": [1]}, source_id=7) == 555
        raw_tbl.update.assert_called_once()

    def test_sanitize_raw_payload_strips_volatile_metadata_and_empty_fields(self, mock_supabase):
        collector = DummyCollector(supabase_client=mock_supabase)
        p1 = {
            "realtime_start": "2026-11-10",
            "elapsedTime": "1.2s",
            "processo_info": {"host": "n1"},
            "metadata": {"processing_time": 0.45, "dsd": [{"col": "A"}], "datasource": "FAOSTAT"},
            "data": [{"cmdCode": "310210", "netWgt": 1000.0, "cmdDesc": None, "motDesc": "", "realtime_end": "x"}],
        }
        p2 = {
            "realtime_start": "2026-11-11",
            "elapsedTime": "4.8s",
            "processo_info": {"host": "n2"},
            "metadata": {"processing_time": 1.98, "dsd": [{"col": "A"}], "datasource": "FAOSTAT"},
            "data": [{"cmdCode": "310210", "netWgt": 1000.0, "cmdDesc": None, "motDesc": "", "realtime_end": "y"}],
        }
        c1 = collector.sanitize_raw_payload(p1)
        c2 = collector.sanitize_raw_payload(p2)
        assert c1 == c2
        assert c1["data"] == [{"cmdCode": "310210", "netWgt": 1000.0}]


class TestFREDCollectorUnit:
    def test_default_fred_series_integrity_units_frequencies_and_unique_keys(self):
        by_id = {s["series_id"]: s for s in DEFAULT_FRED_SERIES}
        assert by_id["DHHNGSP"].get("unit_code") == "MMBTU"
        assert by_id["DHHNGSP"].get("frequency") == "DAILY"
        assert by_id["DHHNGSP"]["benchmark_id"] == 8

        for ppi_id in ("WPU0652013A6", "WPU0652026A", "PCU325311325311", "PCU325312325312A", "WPU06520202"):
            assert by_id[ppi_id].get("unit_code") == "INDEX_PTS"
            assert by_id[ppi_id].get("frequency") == "MONTHLY"

        assert by_id["PCU325312325312A"]["benchmark_id"] != 4
        assert by_id["WPU06520202"]["benchmark_id"] != 4

        keys = [(s["fertilizer_slug"], s["benchmark_id"], s.get("price_type", "BENCHMARK")) for s in DEFAULT_FRED_SERIES]
        assert len(keys) == len(set(keys))

    @patch("httpx.Client.request")
    def test_fred_collector_persists_exact_unit_without_fake_usd_per_mt(self, mock_http, mock_supabase):
        mock_http.return_value = MagicMock(
            status_code=200,
            json=MagicMock(
                return_value={
                    "observations": [
                        {"date": "2024-01-01", "value": "3.15"},
                        {"date": "2024-01-02", "value": "."},  # ponto faltante FRED -> ignorado
                        {"date": "2024-01-03", "value": "3.22"},
                    ]
                }
            ),
        )
        collector = FREDCollector(api_key="test_key", supabase_client=mock_supabase)
        res = collector.run(
            series_list=[
                {
                    "series_id": "DHHNGSP",
                    "fertilizer_slug": "amonia-anidra",
                    "benchmark_id": 8,
                    "price_type": "SPOT",
                    "unit_code": "MMBTU",
                    "frequency": "DAILY",
                }
            ],
            start_date="2024-01-01",
        )
        assert res["status"] == "SUCCESS"
        assert res["records_fetched"] == 3
        assert res["records_inserted"] == 2

        upserted = mock_supabase._tables["price_records"].upsert.call_args[0][0]
        assert len(upserted) == 2
        assert upserted[0]["original_unit_code"] == "MMBTU"
        assert upserted[0]["frequency"] == "DAILY"
        assert upserted[0]["original_price"] == pytest.approx(3.15)
        assert upserted[0]["standard_price_usd_per_mt"] is None

    @patch("httpx.Client.request")
    def test_fred_collector_empty_and_http_error(self, mock_http, mock_supabase):
        mock_http.return_value = MagicMock(status_code=200, json=MagicMock(return_value={"observations": []}))
        collector = FREDCollector(api_key="mock_key", supabase_client=mock_supabase)
        res = collector.run(series_list=[{"series_id": "EMPTY", "fertilizer_slug": "ureia", "benchmark_id": 1}])
        assert res["records_inserted"] == 0

        mock_http.side_effect = httpx.HTTPError("FRED timeout")
        with pytest.raises(httpx.HTTPError):
            collector.run(series_list=[{"series_id": "FAIL", "fertilizer_slug": "ureia", "benchmark_id": 1}])


class TestComexStatCollectorUnit:
    def test_normalize_str(self):
        assert normalize_str("São Paulo") == "sao paulo"
        assert normalize_str("Rússia") == "russia"

    @patch("httpx.Client.request")
    def test_comex_stat_aggregates_kg_to_mt_resolves_partners_and_matches_dominant_uf(self, mock_http, mock_supabase):
        mock_http.return_value = MagicMock(
            status_code=200,
            json=MagicMock(
                return_value={
                    "data": {
                        "list": [
                            {"coNcm": "31021010", "monthNumber": "01", "country": "Estados Unidos", "state": "Paraná", "metricFOB": "1000", "metricKG": "2000"},
                            {"coNcm": "31021010", "monthNumber": "01", "country": "Estados Unidos", "state": "Mato Grosso", "metricFOB": "3000", "metricKG": "4000"},
                            {"coNcm": "31021010", "monthNumber": "01", "country": "Rússia", "state": "Rio Grande do Sul", "metricFOB": "5000", "metricKG": "5000"},
                        ]
                    }
                }
            ),
        )
        # Retorna em ordem invertida para exigir casamento por chave natural
        mock_supabase.table("trade_records").upsert.side_effect = None
        mock_supabase.table("trade_records").upsert.return_value.execute.return_value = MagicMock(
            data=[
                {
                    "id": 202,
                    "fertilizer_id": 1,
                    "flow_type": "IMPORT",
                    "exporter_country_id": 5,
                    "importer_country_id": 1,
                    "period_start_date": "2024-01-01",
                    "period_type": "MONTH",
                    "source_id": 4,
                },
                {
                    "id": 201,
                    "fertilizer_id": 1,
                    "flow_type": "IMPORT",
                    "exporter_country_id": 4,
                    "importer_country_id": 1,
                    "period_start_date": "2024-01-01",
                    "period_type": "MONTH",
                    "source_id": 4,
                },
            ]
        )

        collector = ComexStatCollector(supabase_client=mock_supabase)
        res = collector.run(year=2024, month_start=1, month_end=1, flow="import")
        assert res["status"] == "SUCCESS"
        assert res["records_fetched"] == 3
        assert res["records_inserted"] == 2

        trade_rows = mock_supabase._tables["trade_records"].upsert.call_args[0][0]
        by_exp = {r["exporter_country_id"]: r for r in trade_rows}
        # US: 2000 + 4000 kg = 6.0 MT, 1000 + 3000 = 4000 USD
        assert by_exp[4]["standard_quantity_mt"] == pytest.approx(6.0)
        assert by_exp[4]["standard_value_usd"] == pytest.approx(4000.0)

        details_rows = mock_supabase._tables["brazil_trade_details"].upsert.call_args[0][0]
        by_tid = {d["trade_record_id"]: d for d in details_rows}
        assert by_tid[201]["brazilian_state_uf"] == "MT"
        assert by_tid[202]["brazilian_state_uf"] == "RS"

    @patch("httpx.Client.request")
    def test_comex_stat_resolves_extended_countries_and_empty_list(self, mock_http, mock_supabase):
        mock_http.return_value = MagicMock(
            status_code=200,
            json=MagicMock(
                return_value={
                    "data": {
                        "list": [
                            {"coNcm": "31021010", "monthNumber": "02", "country": "Países Baixos (Holanda)", "state": "Paraná", "metricFOB": "500000", "metricKG": "1200000"},
                            {"coNcm": "31021010", "monthNumber": "02", "country": "Lituânia", "state": "Mato Grosso", "metricFOB": "300000", "metricKG": "800000"},
                        ]
                    }
                }
            ),
        )
        mock_supabase.table("countries").insert.return_value.execute.side_effect = [
            MagicMock(data=[{"id": 61}]),
            MagicMock(data=[{"id": 62}]),
        ]
        collector = ComexStatCollector(supabase_client=mock_supabase)
        res = collector.run(year=2024, month_start=2, month_end=2, flow="import")
        assert res["records_inserted"] == 2

        mock_http.return_value = MagicMock(status_code=200, json=MagicMock(return_value={"data": {"list": []}}))
        res_empty = collector.run(year=2024, month_start=3, month_end=3, flow="import")
        assert res_empty["records_fetched"] == 0


class TestUNComtradeCollectorUnit:
    def test_dynamic_classifications_loading(self, mock_supabase):
        collector = UNComtradeCollector(api_key="mock_key", supabase_client=mock_supabase)
        assert collector.hs_fertilizer_map["310210"] == 1
        assert collector.hs_fertilizer_map["310540"] == 2

    @patch("httpx.Client.request")
    def test_discover_top_traders_and_ensure_country_exists(self, mock_http, mock_supabase):
        mock_http.return_value = MagicMock(
            status_code=200,
            json=MagicMock(
                return_value={
                    "data": [
                        {"reporterCode": 76, "flowCode": "M", "partnerCode": 0, "netWgt": 5000000000, "primaryValue": 2000000000},
                        {"reporterCode": 840, "flowCode": "M", "partnerCode": 0, "netWgt": 4000000000, "primaryValue": 1500000000},
                        {"reporterCode": 512, "flowCode": "X", "partnerCode": 0, "netWgt": 6000000000, "primaryValue": 2500000000},
                    ]
                }
            ),
        )
        collector = UNComtradeCollector(api_key="mock_key", supabase_client=mock_supabase)
        top = collector.discover_top_traders("310210", period=2023, top_n=2)
        assert top["importers"][0]["reporterCode"] == 76
        assert top["exporters"][0]["reporterCode"] == 512

        # País real com ISO válido -> insere
        mock_http.return_value = MagicMock(
            status_code=200,
            json=MagicMock(
                return_value={
                    "results": [
                        {"id": 792, "PartnerCode": 792, "PartnerDesc": "Turkey", "PartnerCodeIsoAlpha2": "TR", "PartnerCodeIsoAlpha3": "TUR", "isGroup": False},
                        {"id": 899, "text": "Areas, nes", "isGroup": False},
                    ]
                }
            ),
        )
        assert collector._ensure_country_exists(792) == 99
        # Área especial sem ISO válido -> rejeitada sem colisão
        assert collector._ensure_country_exists(899) is None

    @patch("httpx.Client.request")
    def test_total_filters_summing_and_request_budget(self, mock_http, mock_supabase):
        mock_http.return_value = MagicMock(
            status_code=200,
            json=MagicMock(
                return_value={
                    "data": [
                        {"period": 2023, "reporterCode": 76, "partnerCode": 840, "partner2Code": 0, "motCode": 0, "customsCode": "C00", "flowCode": "M", "netWgt": 2000000, "primaryValue": 800000},
                        {"period": 2023, "reporterCode": 76, "partnerCode": 840, "partner2Code": 0, "motCode": 1000, "customsCode": "C00", "flowCode": "M", "netWgt": 50000, "primaryValue": 20000},
                        {"period": 2023, "reporterCode": 76, "partnerCode": 840, "partner2Code": 0, "motCode": 0, "customsCode": "C00", "flowCode": "M", "netWgt": 1000000, "primaryValue": 400000},
                    ]
                }
            ),
        )
        collector = UNComtradeCollector(api_key="mock_key", supabase_client=mock_supabase)
        res = collector.run(period=2023, reporter_codes=[76], cmd_codes=["310210"])
        assert res["records_inserted"] == 1

        sent_params = mock_http.call_args[1]["params"]
        assert sent_params["partner2Code"] == "0"
        assert sent_params["motCode"] == "0"
        assert sent_params["customsCode"] == "C00"

        upserted = mock_supabase._tables["trade_records"].upsert.call_args[0][0]
        assert upserted[0]["standard_quantity_mt"] == pytest.approx(3000.0)
        assert upserted[0]["standard_value_usd"] == pytest.approx(1200000.0)

        # Respeito estrito ao orçamento max_requests em run_auto_top_flows
        collector_budget = UNComtradeCollector(api_key="mock_key", supabase_client=mock_supabase)
        res_budget = collector_budget.run_auto_top_flows(period=2023, top_n=5, cmd_codes=["310210"], max_requests=2)
        assert res_budget["requests_made"] <= 2
