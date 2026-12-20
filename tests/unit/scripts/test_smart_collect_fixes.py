"""Testes unitários (TDD) para correções de paginação, prioridade, orçamento e falhas no smart_collect."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch
import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import scripts.smart_collect as sc
import scripts.collect_fertilizer_all_sources as aggregator


class TestGapDetectorPaginationAndSqlFilters:
    """Garante paginação completa (>1.000 linhas) e filtros SQL corretos no GapDetector."""

    def test_comex_gap_detector_paginates_beyond_1000_rows_and_filters_period_type_in_sql(self):
        mock_sb = MagicMock()
        # Página 1: 1000 linhas de 2022 meses 1..12; Página 2: 2023 meses 1..12
        page_1 = [{"period_start_date": f"2022-{(i % 12) + 1:02d}-01", "period_type": "MONTH"} for i in range(1000)]
        page_2 = [{"period_start_date": f"2023-{m:02d}-01", "period_type": "MONTH"} for m in range(1, 13)]

        query = MagicMock()
        query.eq.return_value = query
        query.order.return_value = query
        query.range.side_effect = [
            MagicMock(execute=MagicMock(return_value=MagicMock(data=page_1))),
            MagicMock(execute=MagicMock(return_value=MagicMock(data=page_2))),
        ]
        mock_sb.table.return_value.select.return_value = query

        detector = sc.GapDetector(supabase_client=mock_sb)
        res = detector.detect_comex_gaps(fertilizer_id=1, min_year=2022, max_year=2023)

        assert res.missing_months == []
        assert res.present_years == [2022, 2023]
        # Deve filtrar period_type='MONTH' na query SQL
        eq_calls = [c.args for c in query.eq.call_args_list]
        assert ("period_type", "MONTH") in eq_calls

    def test_comtrade_gap_detector_filters_period_type_year_in_sql(self):
        mock_sb = MagicMock()
        query = MagicMock()
        query.eq.return_value = query
        query.order.return_value = query
        query.range.return_value.execute.return_value = MagicMock(
            data=[{"period_start_date": "2023-01-01", "period_type": "YEAR"}]
        )
        mock_sb.table.return_value.select.return_value = query

        detector = sc.GapDetector(supabase_client=mock_sb)
        res = detector.detect_comtrade_gaps(fertilizer_id=1, min_year=2022, max_year=2023)

        assert res.missing_years == [2022]
        eq_calls = [c.args for c in query.eq.call_args_list]
        assert ("period_type", "YEAR") in eq_calls

    def test_fred_gap_detector_filters_source_id_7_in_sql(self):
        mock_sb = MagicMock()
        query = MagicMock()
        query.eq.return_value = query
        query.order.return_value = query
        query.range.return_value.execute.return_value = MagicMock(
            data=[{"price_date": f"2023-{m:02d}-01"} for m in range(1, 13)]
        )
        mock_sb.table.return_value.select.return_value = query

        detector = sc.GapDetector(supabase_client=mock_sb)
        res = detector.detect_fred_gaps(fertilizer_id=1, min_year=2023, max_year=2023)

        assert res.missing_months == []
        eq_calls = [c.args for c in query.eq.call_args_list]
        assert ("source_id", 7) in eq_calls


class TestSmartCollectorPrioritiesAndBudgets:
    """Garante desativação do faostat_prices no padrão, prioridade recente, mês Comex e orçamentos."""

    def test_faostat_prices_is_disabled_by_default_in_smart_collect(self):
        default_names = [c.name for c in sc.SOURCE_CONFIGS if c.enabled_by_default]
        assert "faostat_prices" not in default_names
        assert "comex" in default_names
        assert "faostat" in default_names
        assert "fred" in default_names
        assert "comtrade" in default_names
        assert "worldbank" in default_names

    def test_collects_most_recent_years_first(self):
        mock_sb = MagicMock()
        query = MagicMock()
        query.eq.return_value = query
        query.order.return_value = query
        query.range.return_value.execute.return_value = MagicMock(data=[])
        mock_sb.table.return_value.select.return_value = query

        collector = sc.SmartCollector(supabase_client=mock_sb)
        called_years: list[int] = []

        def fake_collect(source, fert_id, year, **kwargs):
            called_years.append(year)
            return {"source": source, "fertilizer_id": fert_id, "year": year, "status": "SUCESSO", "records": 5}

        with patch.object(collector, "_collect_year", side_effect=fake_collect):
            collector.run(
                sources=["faostat"],
                fertilizer_ids=[1],
                mode="gap-fill",
                min_year_override=2021,
                max_year_override=2024,
            )

        assert called_years == [2024, 2023, 2022, 2021]

    def test_comex_passes_exact_missing_month_window(self):
        mock_sb = MagicMock()
        # Já existem meses 1..9 de 2024; faltam apenas 10..11
        query = MagicMock()
        query.eq.return_value = query
        query.order.return_value = query
        query.range.return_value.execute.return_value = MagicMock(
            data=[{"period_start_date": f"2024-{m:02d}-01", "period_type": "MONTH"} for m in range(1, 10)]
        )
        mock_sb.table.return_value.select.return_value = query

        collector = sc.SmartCollector(supabase_client=mock_sb)
        with patch("scripts.collect_fertilizer_all_sources.run_comex_stat_pipeline", return_value={"status": "SUCESSO", "records": 10}) as mock_comex:
            collector.run(
                sources=["comex"],
                fertilizer_ids=[1],
                mode="gap-fill",
                min_year_override=2024,
                max_year_override=2024,
            )

        mock_comex.assert_called_once()
        kwargs = mock_comex.call_args[1]
        assert kwargs["month_start"] == 10
        assert kwargs["month_end"] == 12

    def test_worldbank_consolidates_missing_years_into_single_range_call(self):
        mock_sb = MagicMock()
        query = MagicMock()
        query.eq.return_value = query
        query.order.return_value = query
        query.range.return_value.execute.return_value = MagicMock(data=[])
        mock_sb.table.return_value.select.return_value = query

        collector = sc.SmartCollector(supabase_client=mock_sb)
        with patch("scripts.collect_fertilizer_all_sources.run_worldbank_pipeline", return_value={"status": "SUCESSO", "records": 40}) as mock_wb:
            collector.run(
                sources=["worldbank"],
                fertilizer_ids=[1, 2],
                mode="gap-fill",
                min_year_override=2020,
                max_year_override=2023,
            )

        mock_wb.assert_called_once_with(year=2020, end_year=2023, dry_run=False)

    def test_comtrade_request_budget_stops_extra_calls(self):
        mock_sb = MagicMock()
        query = MagicMock()
        query.eq.return_value = query
        query.order.return_value = query
        query.range.return_value.execute.return_value = MagicMock(data=[])
        mock_sb.table.return_value.select.return_value = query

        collector = sc.SmartCollector(supabase_client=mock_sb, max_comtrade_requests=25)
        with patch.object(
            collector,
            "_collect_year",
            return_value={"source": "comtrade", "fertilizer_id": 1, "year": 2024, "status": "SUCESSO", "records": 10, "requests_made": 25},
        ) as mock_collect:
            collector.run(
                sources=["comtrade"],
                fertilizer_ids=[1],
                mode="gap-fill",
                min_year_override=2020,
                max_year_override=2024,
            )
            # Após gastar o orçamento de 25 requests na 1a chamada, não deve disparar mais 4 anos
            assert mock_collect.call_count == 1

    def test_main_exits_nonzero_when_all_attempted_collections_fail(self, monkeypatch):
        monkeypatch.setattr("sys.argv", ["smart_collect.py", "--source", "faostat", "--fertilizer-id", "1"])
        failed_report = sc.CollectionReport(
            results=[sc.DatasetGapResult("faostat", 1, [2024], [])],
            collected=[{"source": "faostat", "fertilizer_id": 1, "year": 2024, "status": "FALHA", "records": 0}],
        )
        with patch("scripts.smart_collect.SmartCollector") as MockSC:
            MockSC.return_value.run.return_value = failed_report
            with pytest.raises(SystemExit) as exc:
                sc.main()
            assert exc.value.code == 1


class TestNoAutomaticOfflineBenchmarksInFaostat:
    """Garante que falha na API da FAOSTAT propaga erro e nunca grava benchmarks manuais automaticamente."""

    def test_run_faostat_pipeline_raises_on_api_error_without_offline_fallback(self):
        with patch("app.infrastructure.collectors.faostat_collector.FAOSTATCollector") as MockFAO, \
             patch("scripts.collect_faostat_production.run_offline_benchmarks") as mock_offline:
            MockFAO.return_value.run.side_effect = RuntimeError("FAOSTAT 503")
            with pytest.raises(RuntimeError, match="FAOSTAT 503"):
                aggregator.run_faostat_pipeline(fertilizer_id=1, year=2023)
            mock_offline.assert_not_called()
