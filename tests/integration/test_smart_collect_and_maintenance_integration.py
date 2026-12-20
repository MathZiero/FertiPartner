"""Testes de integração hermética: GapDetector + SmartCollector + cleanup_raw_data sobre FakePostgRESTClient."""

from __future__ import annotations

import httpx
import pytest

from app.infrastructure.collectors.comex_stat_collector import ComexStatCollector
from app.infrastructure.collectors.faostat_collector import FAOSTATCollector
from app.infrastructure.collectors.worldbank_collector import WorldBankCollector
from app.infrastructure.http.resilient_client import ResilientHttpClient
import scripts.cleanup_raw_data as cleanup_mod
from scripts.smart_collect import GapDetector, SmartCollector
from tests.integration.fakes import FakePostgRESTClient


def _http(handler) -> ResilientHttpClient:
    return ResilientHttpClient(
        min_interval_seconds=0.0,
        max_retries=1,
        transport=httpx.MockTransport(handler),
    )


class TestSmartCollectAndMaintenanceIntegration:
    def test_gap_detector_and_smart_collector_fill_faostat_gaps_end_to_end(self):
        fake_db = FakePostgRESTClient()
        # Semeia produção de Ureia para 2021 e 2023 -> falta apenas 2022!
        for yr in (2021, 2023):
            fake_db.tables["production_records"].append({
                "id": yr,
                "fertilizer_id": 1,
                "country_id": 1,
                "period_start_date": f"{yr}-01-01",
                "period_end_date": f"{yr}-12-31",
                "period_type": "YEAR",
                "standard_quantity_mt": 700000.0,
                "source_id": 2,
            })

        detector = GapDetector(supabase_client=fake_db)
        before = detector.detect_faostat_gaps(fertilizer_id=1, min_year=2021, max_year=2023)
        assert before.missing_years == [2022]
        assert before.has_gaps is True

        # SmartCollector executa FAOSTATCollector real contra FakePostgRESTClient apenas para 2022
        collected_years: list[int] = []

        def _collect_faostat_real(source: str, fert_id: int, year: int, **kwargs):
            collected_years.append(year)
            fao = FAOSTATCollector(
                supabase_client=fake_db,  # type: ignore[arg-type]
                http_client=_http(
                    lambda req: httpx.Response(
                        200,
                        json={"data": [{"Item Code": "4001", "Element": "Production", "Value": "740327.0"}]},
                    )
                ),
            )
            fao.auth_manager.get_token = lambda: "jwt"  # type: ignore[method-assign]
            res = fao.run(year=year, area_codes=["21"], fertilizer_id=fert_id)
            return {
                "source": source,
                "fertilizer_id": fert_id,
                "year": year,
                "status": "SUCESSO",
                "records": res["records_inserted"],
            }

        sc = SmartCollector(supabase_client=fake_db)
        sc._collect_year = _collect_faostat_real  # type: ignore[method-assign]
        report = sc.run(
            sources=["faostat"],
            fertilizer_ids=[1],
            mode="gap-fill",
            min_year_override=2021,
            max_year_override=2023,
        )

        assert collected_years == [2022]
        assert report.total_collected == 1
        assert "2022" in report.to_markdown()

        # Segunda passagem do GapDetector comprova lacuna fechada no banco 4NF!
        after = detector.detect_faostat_gaps(fertilizer_id=1, min_year=2021, max_year=2023)
        assert after.missing_years == []
        assert after.has_gaps is False

    def test_gap_detector_paginates_over_1200_monthly_comex_rows_and_fills_missing_quarter(self):
        fake_db = FakePostgRESTClient()
        # Insere 1.200 registros cobrindo meses 1..9 de 2023 (múltiplos parceiros por mês), faltando meses 10..12
        for i in range(1200):
            month = (i % 9) + 1
            fake_db.tables["trade_records"].append({
                "id": i + 1,
                "fertilizer_id": 1,
                "flow_type": "IMPORT",
                "exporter_country_id": 5,
                "importer_country_id": 1,
                "period_start_date": f"2023-{month:02d}-01",
                "period_type": "MONTH",
                "standard_quantity_mt": 10.0,
                "standard_value_usd": 3000.0,
                "source_id": 4,
            })

        detector = GapDetector(supabase_client=fake_db)
        gaps = detector.detect_comex_gaps(fertilizer_id=1, min_year=2023, max_year=2023)
        assert gaps.missing_months == [(2023, 10), (2023, 11), (2023, 12)]

        # Coletor Comex preenche meses 10..12
        comex = ComexStatCollector(
            supabase_client=fake_db,  # type: ignore[arg-type]
            http_client=_http(
                lambda req: httpx.Response(
                    200,
                    json={
                        "data": {
                            "list": [
                                {"coNcm": "31021010", "monthNumber": "10", "country": "Rússia", "state": "Paraná", "metricFOB": "1000", "metricKG": "3000"},
                                {"coNcm": "31021010", "monthNumber": "11", "country": "Rússia", "state": "Paraná", "metricFOB": "1000", "metricKG": "3000"},
                                {"coNcm": "31021010", "monthNumber": "12", "country": "Rússia", "state": "Paraná", "metricFOB": "1000", "metricKG": "3000"},
                            ]
                        }
                    },
                )
            ),
        )
        comex.run(year=2023, month_start=10, month_end=12, flow="import", ncms=["31021010"])

        after = detector.detect_comex_gaps(fertilizer_id=1, min_year=2023, max_year=2023)
        assert after.missing_months == []
        assert after.has_gaps is False

    def test_worldbank_gap_detection_and_fill_on_fake_db(self):
        fake_db = FakePostgRESTClient()
        fake_db.tables["country_indicators"].append({
            "id": 1,
            "country_id": 1,
            "indicator_code": "AG.CON.FERT.ZS",
            "year": 2021,
            "value": 330.0,
            "source_id": 8,
        })
        detector = GapDetector(supabase_client=fake_db)
        wb_gaps = detector.detect_worldbank_gaps(min_year=2021, max_year=2022)
        assert wb_gaps.missing_years == [2022]

        wb = WorldBankCollector(
            supabase_client=fake_db,  # type: ignore[arg-type]
            http_client=_http(
                lambda req: httpx.Response(
                    200,
                    json=[
                        {"page": 1, "pages": 1},
                        [{"indicator": {"id": "AG.CON.FERT.ZS", "value": "kg/ha"}, "country": {"id": "BR"}, "countryiso3code": "BRA", "date": "2022", "value": 344.0}],
                    ],
                )
            ),
        )
        wb.run(indicator_id="AG.CON.FERT.ZS", country_codes=["BRA"], start_year=2022, end_year=2022)
        assert detector.detect_worldbank_gaps(min_year=2021, max_year=2022).missing_years == []

    def test_cleanup_raw_data_deduplicates_endpoints_remaps_fks_removes_orphans_and_compacts_payloads(self):
        fake_db = FakePostgRESTClient()

        # 3 linhas em raw_data:
        # id=10 e id=11 são duplicatas do mesmo (source_id=2, endpoint_url='https://fao/rfb?2022'), ambas referenciadas
        # id=12 é órfão não referenciado por nenhuma tabela de fatos
        fake_db.tables["raw_data"] = [
            {
                "id": 10,
                "source_id": 2,
                "endpoint_url": "https://fao/rfb?2022",
                "payload_hash": "hash_old",
                "raw_payload": {
                    "processing_time": 0.99,
                    "data": [
                        {"Item Code": "4001", "Value": "500.0"},
                        {"Item Code": "9999", "Value": "100.0"},  # item não fertilizante -> deve ser removido na compactação
                    ],
                },
            },
            {
                "id": 11,
                "source_id": 2,
                "endpoint_url": "https://fao/rfb?2022",
                "payload_hash": "hash_dup",
                "raw_payload": {
                    "processing_time": 1.42,
                    "data": [
                        {"Item Code": "4001", "Value": "500.0"},
                        {"Item Code": "9999", "Value": "100.0"},
                    ],
                },
            },
            {
                "id": 12,
                "source_id": 3,
                "endpoint_url": "https://comtrade/orphan",
                "payload_hash": "hash_orphan",
                "raw_payload": {"data": []},
            },
        ]
        fake_db.tables["production_records"] = [
            {"id": 1, "fertilizer_id": 1, "country_id": 1, "period_start_date": "2022-01-01", "period_type": "YEAR", "standard_quantity_mt": 500.0, "source_id": 2, "raw_data_id": 10},
            {"id": 2, "fertilizer_id": 1, "country_id": 2, "period_start_date": "2022-01-01", "period_type": "YEAR", "standard_quantity_mt": 900.0, "source_id": 2, "raw_data_id": 11},
        ]

        # 1. Dry-run contabiliza órfãos encontrados mas não remove linhas do banco
        stats_dry = cleanup_mod.run_cleanup(client=fake_db, dry_run=True, compact_payloads=True)
        assert stats_dry["orphans_found"] >= 1
        assert stats_dry["orphans_deleted"] == 0
        assert len(fake_db.tables["raw_data"]) == 3

        # 2. Execução oficial redireciona FK, remove duplicata + órfão e compacta payload restante
        stats_live = cleanup_mod.run_cleanup(client=fake_db, dry_run=False, compact_payloads=True)
        assert len(fake_db.tables["raw_data"]) == 1
        survivor_id = fake_db.tables["raw_data"][0]["id"]

        # Todos os fatos de production_records agora apontam para o ID canônico sobrevivente (zero FK órfã!)
        for prod_row in fake_db.tables["production_records"]:
            assert prod_row["raw_data_id"] == survivor_id

        compacted_payload = fake_db.tables["raw_data"][0]["raw_payload"]
        assert "processing_time" not in compacted_payload
        assert len(compacted_payload["data"]) == 1
        assert compacted_payload["data"][0]["Item Code"] == "4001"
        assert stats_live["payloads_compacted"] == 1
