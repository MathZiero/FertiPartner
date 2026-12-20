"""Testes unitários (TDD) para correções lógicas de coleta e salvamento nos coletores 4NF."""

from __future__ import annotations

from unittest.mock import MagicMock, patch
import pytest

from app.infrastructure.collectors.comex_stat_collector import ComexStatCollector
from app.infrastructure.collectors.comtrade_collector import UNComtradeCollector
from app.infrastructure.collectors.fred_collector import FREDCollector, DEFAULT_FRED_SERIES
from app.infrastructure.collectors.worldbank_collector import WorldBankCollector


@pytest.fixture
def base_mock_supabase():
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
                tbl.insert.return_value.execute.return_value = MagicMock(data=[{"id": 50}])
            elif name == "fertilizers":
                tbl.select.return_value.execute.return_value = fert_resp
            elif name == "fertilizer_classifications":
                tbl.select.return_value.execute.return_value = classif_resp
            elif name == "data_collection_runs":
                tbl.insert.return_value.execute.return_value = MagicMock(data=[{"id": "run-1"}])
                tbl.update.return_value.eq.return_value.execute.return_value = MagicMock(data=[{}])
            elif name == "raw_data":
                tbl.select.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(data=[])
                tbl.select.return_value.eq.return_value.eq.return_value.order.return_value.limit.return_value.execute.return_value = MagicMock(data=[])
                tbl.insert.return_value.execute.return_value = MagicMock(data=[{"id": 999}])
            else:
                tbl.upsert.return_value.execute.return_value = MagicMock(data=[{"id": 100}])
            tables[name] = tbl
        return tables[name]

    mock.table.side_effect = get_table
    mock._tables = tables
    return mock


class TestComexStatCollectorFixes:
    """Valida resolução ampliada de países e casamento de brazil_trade_details por chave natural e maior volume."""

    @patch("httpx.Client.request")
    def test_resolves_extended_partner_countries_instead_of_dropping(self, mock_http, base_mock_supabase):
        mock_http.return_value = MagicMock(
            status_code=200,
            json=MagicMock(
                return_value={
                    "data": {
                        "list": [
                            {
                                "coNcm": "31021010",
                                "year": "2024",
                                "monthNumber": "02",
                                "country": "Países Baixos (Holanda)",
                                "state": "Paraná",
                                "metricFOB": "500000",
                                "metricKG": "1200000",
                            },
                            {
                                "coNcm": "31021010",
                                "year": "2024",
                                "monthNumber": "02",
                                "country": "Lituânia",
                                "state": "Mato Grosso",
                                "metricFOB": "300000",
                                "metricKG": "800000",
                            },
                        ]
                    }
                }
            ),
        )
        # Simula inserções distintas na tabela countries
        base_mock_supabase.table("countries").insert.return_value.execute.side_effect = [
            MagicMock(data=[{"id": 61}]),
            MagicMock(data=[{"id": 62}]),
        ]

        collector = ComexStatCollector(supabase_client=base_mock_supabase)
        res = collector.run(year=2024, month_start=2, month_end=2, flow="import")

        assert res["status"] == "SUCCESS"
        assert res["records_inserted"] > 0
        trade_upsert_rows = base_mock_supabase._tables["trade_records"].upsert.call_args[0][0]
        assert len(trade_upsert_rows) == 2

    @patch("httpx.Client.request")
    def test_brazil_trade_details_matches_by_natural_key_and_picks_dominant_uf(self, mock_http, base_mock_supabase):
        mock_http.return_value = MagicMock(
            status_code=200,
            json=MagicMock(
                return_value={
                    "data": {
                        "list": [
                            # US: PR tem 100kg, MT tem 9000kg -> MT deve ser a UF dominante
                            {"coNcm": "31021010", "monthNumber": "01", "country": "Estados Unidos", "state": "Paraná", "metricFOB": "100", "metricKG": "100"},
                            {"coNcm": "31021010", "monthNumber": "01", "country": "Estados Unidos", "state": "Mato Grosso", "metricFOB": "9000", "metricKG": "9000"},
                            # RU: RS tem 5000kg -> RS deve ser a UF dominante
                            {"coNcm": "31021010", "monthNumber": "01", "country": "Rússia", "state": "Rio Grande do Sul", "metricFOB": "5000", "metricKG": "5000"},
                        ]
                    }
                }
            ),
        )
        # Retorna res.data em ORDEM INVERTIDA em relação ao chunk para validar matching por chave natural!
        base_mock_supabase.table("trade_records").upsert.return_value.execute.return_value = MagicMock(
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

        collector = ComexStatCollector(supabase_client=base_mock_supabase)
        collector.run(year=2024, month_start=1, month_end=1, flow="import")

        details_rows = base_mock_supabase._tables["brazil_trade_details"].upsert.call_args[0][0]
        by_id = {d["trade_record_id"]: d for d in details_rows}
        assert by_id[201]["brazilian_state_uf"] == "MT"  # US -> MT (maior volume)
        assert by_id[202]["brazilian_state_uf"] == "RS"  # RU -> RS (mesmo invertido!)


class TestUNComtradeCollectorFixes:
    """Valida filtros de totalização, agregação (soma) de sublinhas, ISO seguro e orçamento de requisições."""

    @patch("httpx.Client.request")
    def test_sends_total_filters_and_aggregates_duplicate_keys_by_summing(self, mock_http, base_mock_supabase):
        mock_http.return_value = MagicMock(
            status_code=200,
            json=MagicMock(
                return_value={
                    "data": [
                        # Linha total válida (partner2Code=0, motCode=0, customsCode=C00)
                        {"period": 2023, "reporterCode": 76, "partnerCode": 840, "partner2Code": 0, "motCode": 0, "customsCode": "C00", "flowCode": "M", "netWgt": 2000000, "primaryValue": 800000},
                        # Sublinha de modal de transporte (motCode != 0) -> deve ser IGNORADA
                        {"period": 2023, "reporterCode": 76, "partnerCode": 840, "partner2Code": 0, "motCode": 1000, "customsCode": "C00", "flowCode": "M", "netWgt": 50000, "primaryValue": 20000},
                        # Outra linha total válida para mesmo par (ex: segundo registro consolidado) -> deve SOMAR
                        {"period": 2023, "reporterCode": 76, "partnerCode": 840, "partner2Code": 0, "motCode": 0, "customsCode": "C00", "flowCode": "M", "netWgt": 1000000, "primaryValue": 400000},
                    ]
                }
            ),
        )

        collector = UNComtradeCollector(api_key="mock_key", supabase_client=base_mock_supabase)
        collector.run(period=2023, reporter_codes=[76], cmd_codes=["310210"])

        # Verifica filtros de totalização enviados na requisição HTTP
        sent_params = mock_http.call_args[1]["params"]
        assert sent_params.get("partner2Code") == "0"
        assert sent_params.get("motCode") == "0"
        assert sent_params.get("customsCode") == "C00"

        # Verifica que somou 2000 + 1000 = 3000 MT e ignorou sublinha motCode=1000
        upserted = base_mock_supabase._tables["trade_records"].upsert.call_args[0][0]
        assert len(upserted) == 1
        assert upserted[0]["standard_quantity_mt"] == pytest.approx(3000.0)
        assert upserted[0]["standard_value_usd"] == pytest.approx(1200000.0)

    @patch("httpx.Client.request")
    def test_ensure_country_exists_skips_invalid_special_areas_without_colliding_iso2(self, mock_http, base_mock_supabase):
        """Áreas especiais da ONU sem ISO2/ISO3 válidos não podem gerar códigos colidentes como 'X1'..'X9'."""
        mock_http.return_value = MagicMock(
            status_code=200,
            json=MagicMock(
                return_value={
                    "results": [
                        {"id": 899, "text": "Areas, nes", "isGroup": False},
                    ]
                }
            ),
        )
        collector = UNComtradeCollector(api_key="mock_key", supabase_client=base_mock_supabase)
        cid = collector._ensure_country_exists(899)
        assert cid is None
        base_mock_supabase._tables["countries"].insert.assert_not_called()

    @patch("httpx.Client.request")
    def test_respects_max_requests_budget(self, mock_http, base_mock_supabase):
        mock_http.return_value = MagicMock(
            status_code=200,
            json=MagicMock(
                return_value={
                    "data": [
                        {"reporterCode": 76, "flowCode": "M", "partnerCode": 0, "netWgt": 1000, "primaryValue": 500},
                        {"reporterCode": 840, "flowCode": "X", "partnerCode": 0, "netWgt": 1000, "primaryValue": 500},
                        {"reporterCode": 643, "flowCode": "X", "partnerCode": 0, "netWgt": 1000, "primaryValue": 500},
                    ]
                }
            ),
        )
        collector = UNComtradeCollector(api_key="mock_key", supabase_client=base_mock_supabase)
        res = collector.run_auto_top_flows(period=2023, top_n=5, cmd_codes=["310210"], max_requests=2)
        assert collector.requests_made <= 2
        assert res["requests_made"] <= 2


class TestFREDCollectorFixes:
    """Valida unidades corretas (INDEX_PTS vs MMBTU vs MT), frequências e benchmarks dedicados."""

    def test_default_fred_series_has_accurate_units_frequencies_and_no_dap_mislabeling(self):
        by_id = {s["series_id"]: s for s in DEFAULT_FRED_SERIES}

        # Henry Hub é diário em USD/MMBtu
        assert by_id["DHHNGSP"]["unit_code"] == "MMBTU"
        assert by_id["DHHNGSP"]["frequency"] == "DAILY"
        assert by_id["DHHNGSP"]["benchmark_id"] == 8

        # Séries PPI são índices mensais (INDEX_PTS), não USD/MT
        for ppi_id in ("WPU0652013A6", "WPU0652026A", "PCU325311325311", "PCU325312325312A", "WPU06520202"):
            assert by_id[ppi_id]["unit_code"] == "INDEX_PTS"
            assert by_id[ppi_id]["frequency"] == "MONTHLY"

        # MAP e SSP não devem ser gravados no benchmark 4 (DAP US Gulf)
        assert by_id["PCU325312325312A"]["benchmark_id"] != 4
        assert by_id["WPU06520202"]["benchmark_id"] != 4

    @patch("httpx.Client.request")
    def test_fred_does_not_write_ppi_or_mmbtu_as_usd_per_mt(self, mock_http, base_mock_supabase):
        mock_http.return_value = MagicMock(
            status_code=200,
            json=MagicMock(
                return_value={
                    "observations": [
                        {"date": "2024-01-01", "value": "3.15"},
                        {"date": "2024-01-02", "value": "3.22"},
                    ]
                }
            ),
        )
        collector = FREDCollector(api_key="test_key", supabase_client=base_mock_supabase)
        collector.run(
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
        upserted = base_mock_supabase._tables["price_records"].upsert.call_args[0][0]
        assert len(upserted) == 2
        assert upserted[0]["original_unit_code"] == "MMBTU"
        assert upserted[0]["frequency"] == "DAILY"
        assert upserted[0]["original_price"] == pytest.approx(3.15)
        assert upserted[0]["standard_price_usd_per_mt"] is None


class TestWorldBankCollectorFixes:
    """Valida filtragem pré-raw_data no WorldBankCollector."""

    @patch("httpx.Client.request")
    def test_skips_store_raw_payload_when_all_observations_are_null(self, mock_http, base_mock_supabase):
        mock_http.return_value = MagicMock(
            status_code=200,
            json=MagicMock(
                return_value=[
                    {"page": 1, "pages": 1, "per_page": 100, "total": 1},
                    [
                        {
                            "country": {"id": "BR", "value": "Brazil"},
                            "countryiso3code": "BRA",
                            "date": "2024",
                            "value": None,
                        }
                    ],
                ]
            ),
        )
        collector = WorldBankCollector(supabase_client=base_mock_supabase)
        with patch.object(collector, "store_raw_payload") as mock_store_raw:
            res = collector.run(indicator_id="AG.CON.FERT.ZS", country_codes=["BRA"], start_year=2024, end_year=2024)
            assert res["records_inserted"] == 0
            mock_store_raw.assert_not_called()
