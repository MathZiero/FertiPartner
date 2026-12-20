"""Testes unitários para o script smart_collect.py.

Cobre os comportamentos críticos de GapDetector, SmartCollector e CollectionReport
sem dependência de banco real, rede ou APIs externas.
"""

from __future__ import annotations

import sys
from pathlib import Path
from datetime import datetime
from typing import Any
from unittest.mock import MagicMock, patch, call
import pytest

# Garante que scripts/ e src/ estejam no path
PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from scripts.smart_collect import (
    GapDetector,
    SmartCollector,
    CollectionReport,
    DatasetGapResult,
    SourceConfig,
    SOURCE_CONFIGS,
    _compute_missing_years,
    _compute_missing_months,
    _extract_rows,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _configure_paginated_response(mock_supabase: MagicMock, rows: list[dict[str, Any]]) -> MagicMock:
    """Configura mock fluido compatível com consultas paginadas (.eq().order().range().execute())."""
    q = MagicMock()
    q.eq.return_value = q
    q.order.return_value = q
    q.range.side_effect = lambda start, end: MagicMock(
        execute=MagicMock(return_value=MagicMock(data=rows[start : end + 1]))
    )
    q.execute.return_value = MagicMock(data=rows)
    mock_supabase.table.return_value.select.return_value = q
    return q


@pytest.fixture
def mock_supabase():
    """Mock do client Supabase."""
    return MagicMock()


@pytest.fixture
def gap_detector(mock_supabase):
    """GapDetector com Supabase mockado."""
    return GapDetector(supabase_client=mock_supabase)


@pytest.fixture
def current_year() -> int:
    return datetime.now().year


# ---------------------------------------------------------------------------
# _compute_missing_years — lógica pura, sem dependências externas
# ---------------------------------------------------------------------------

class TestComputeMissingYears:

    def test_retorna_gaps_quando_ha_anos_ausentes_entre_cobertura(self):
        # Arrange
        present = [2010, 2011, 2014, 2015]
        min_year, max_year = 2010, 2015

        # Act
        gaps = _compute_missing_years(present, min_year, max_year)

        # Assert
        assert gaps == [2012, 2013]

    def test_retorna_vazio_quando_cobertura_e_completa(self):
        present = [2010, 2011, 2012, 2013]
        gaps = _compute_missing_years(present, 2010, 2013)
        assert gaps == []

    def test_retorna_todos_os_anos_quando_dataset_vazio(self):
        gaps = _compute_missing_years([], 2020, 2023)
        assert gaps == [2020, 2021, 2022, 2023]

    def test_retorna_anos_anteriores_ao_minimo_existente(self):
        # min_year < menor ano presente → gaps no passado
        present = [2015, 2016]
        gaps = _compute_missing_years(present, 2012, 2016)
        assert 2012 in gaps
        assert 2013 in gaps
        assert 2014 in gaps

    def test_retorna_anos_posteriores_ao_maximo_existente(self):
        present = [2015, 2016]
        gaps = _compute_missing_years(present, 2015, 2018)
        assert 2017 in gaps
        assert 2018 in gaps

    def test_ignora_anos_fora_da_janela_solicitada(self):
        # Anos presentes fora do range não devem distorcer o resultado
        present = [2000, 2010, 2020]
        gaps = _compute_missing_years(present, 2010, 2012)
        assert 2000 not in gaps
        assert 2011 in gaps
        assert 2012 in gaps

    @pytest.mark.parametrize("present,min_y,max_y,expected", [
        ([2022, 2025], 2022, 2025, [2023, 2024]),
        ([2022, 2023, 2024, 2025], 2022, 2025, []),
        ([], 2024, 2024, [2024]),
        ([2024], 2024, 2024, []),
    ])
    def test_casos_parametrizados(self, present, min_y, max_y, expected):
        assert _compute_missing_years(present, min_y, max_y) == expected


# ---------------------------------------------------------------------------
# _compute_missing_months — para Comex Stat e FRED (granularidade mensal)
# ---------------------------------------------------------------------------

class TestComputeMissingMonths:

    def test_retorna_gap_de_meses_ausentes(self):
        # Dados presentes: ano 2022 meses 1-6 e ano 2022 meses 10-12
        present = [(2022, m) for m in range(1, 7)] + [(2022, m) for m in range(10, 13)]
        gaps = _compute_missing_months(present, min_year=2022, max_year=2022)
        assert (2022, 7) in gaps
        assert (2022, 8) in gaps
        assert (2022, 9) in gaps

    def test_retorna_vazio_quando_todos_os_meses_presentes(self):
        present = [(2022, m) for m in range(1, 13)]
        gaps = _compute_missing_months(present, min_year=2022, max_year=2022)
        assert gaps == []

    def test_retorna_todos_os_meses_quando_dataset_vazio(self):
        gaps = _compute_missing_months([], min_year=2023, max_year=2023)
        assert len(gaps) == 12
        assert (2023, 1) in gaps
        assert (2023, 12) in gaps

    def test_cobre_multiplos_anos(self):
        present = [(2021, m) for m in range(1, 13)] + [(2023, m) for m in range(1, 13)]
        gaps = _compute_missing_months(present, min_year=2021, max_year=2023)
        # 2022 inteiro deve estar ausente
        for month in range(1, 13):
            assert (2022, month) in gaps

    def test_nao_retorna_meses_presentes_como_gap(self):
        present = [(2022, m) for m in range(1, 13)]
        gaps = _compute_missing_months(present, min_year=2021, max_year=2022)
        for month in range(1, 13):
            assert (2022, month) not in gaps


# ---------------------------------------------------------------------------
# GapDetector — consultas ao Supabase mockadas
# ---------------------------------------------------------------------------

class TestGapDetectorFaostat:

    def test_detecta_gap_anual_em_production_records(self, gap_detector, mock_supabase, current_year):
        _configure_paginated_response(mock_supabase, [{"year": 2010}, {"year": 2014}])

        # Act
        result = gap_detector.detect_faostat_gaps(
            fertilizer_id=8, min_year=2010, max_year=2014
        )

        # Assert
        assert isinstance(result, DatasetGapResult)
        assert result.source == "faostat"
        assert result.fertilizer_id == 8
        assert 2011 in result.missing_years
        assert 2012 in result.missing_years
        assert 2013 in result.missing_years
        assert 2010 not in result.missing_years
        assert 2014 not in result.missing_years

    def test_sem_dados_retorna_todos_os_anos_como_gap(self, gap_detector, mock_supabase):
        _configure_paginated_response(mock_supabase, [])

        result = gap_detector.detect_faostat_gaps(
            fertilizer_id=1, min_year=2020, max_year=2022
        )

        assert result.missing_years == [2020, 2021, 2022]

    def test_sem_gaps_retorna_lista_vazia(self, gap_detector, mock_supabase):
        _configure_paginated_response(mock_supabase, [{"year": y} for y in range(2020, 2023)])

        result = gap_detector.detect_faostat_gaps(
            fertilizer_id=1, min_year=2020, max_year=2022
        )

        assert result.missing_years == []
        assert result.has_gaps is False


class TestGapDetectorComex:

    def test_detecta_gap_mensal_em_trade_records(self, gap_detector, mock_supabase):
        present = [{"year": 2022, "month": m} for m in list(range(1, 7)) + list(range(10, 13))]
        _configure_paginated_response(mock_supabase, present)

        result = gap_detector.detect_comex_gaps(
            fertilizer_id=8, min_year=2022, max_year=2022
        )

        assert result.source == "comex"
        assert (2022, 7) in result.missing_months
        assert (2022, 8) in result.missing_months
        assert (2022, 9) in result.missing_months
        assert (2022, 1) not in result.missing_months

    def test_sem_dados_comex_retorna_todos_os_meses(self, gap_detector, mock_supabase):
        _configure_paginated_response(mock_supabase, [])

        result = gap_detector.detect_comex_gaps(
            fertilizer_id=8, min_year=2023, max_year=2023
        )

        assert len(result.missing_months) == 12


class TestGapDetectorFred:

    def test_detecta_gap_mensal_em_price_records(self, gap_detector, mock_supabase):
        present = [{"price_date": f"2021-{m:02d}-01"} for m in range(1, 7)]
        _configure_paginated_response(mock_supabase, present)

        result = gap_detector.detect_fred_gaps(
            fertilizer_id=1, min_year=2021, max_year=2021
        )

        assert result.source == "fred"
        assert (2021, 7) in result.missing_months
        assert (2021, 12) in result.missing_months
        assert (2021, 1) not in result.missing_months


class TestGapDetectorComtrade:

    def test_detecta_gap_anual_em_trade_flows(self, gap_detector, mock_supabase):
        _configure_paginated_response(mock_supabase, [{"period": 2018}, {"period": 2022}])

        result = gap_detector.detect_comtrade_gaps(
            fertilizer_id=1, min_year=2018, max_year=2022
        )

        assert result.source == "comtrade"
        assert 2019 in result.missing_years
        assert 2020 in result.missing_years
        assert 2021 in result.missing_years
        assert 2018 not in result.missing_years


# ---------------------------------------------------------------------------
# DatasetGapResult — propriedades derivadas
# ---------------------------------------------------------------------------

class TestDatasetGapResult:

    def test_has_gaps_true_quando_ha_anos_faltando(self):
        result = DatasetGapResult(
            source="faostat",
            fertilizer_id=1,
            missing_years=[2020, 2021],
            missing_months=[],
        )
        assert result.has_gaps is True

    def test_has_gaps_false_quando_nao_ha_gaps(self):
        result = DatasetGapResult(
            source="faostat",
            fertilizer_id=1,
            missing_years=[],
            missing_months=[],
        )
        assert result.has_gaps is False

    def test_has_gaps_true_quando_ha_meses_faltando(self):
        result = DatasetGapResult(
            source="comex",
            fertilizer_id=8,
            missing_years=[],
            missing_months=[(2022, 7), (2022, 8)],
        )
        assert result.has_gaps is True

    def test_total_periods_soma_anos_e_meses(self):
        result = DatasetGapResult(
            source="comex",
            fertilizer_id=1,
            missing_years=[2020],
            missing_months=[(2021, 3), (2021, 4)],
        )
        assert result.total_periods == 3

    def test_granularity_label_retorna_annual_para_faostat(self):
        result = DatasetGapResult(source="faostat", fertilizer_id=1)
        assert result.granularity_label == "annual"

    def test_granularity_label_retorna_monthly_para_comex(self):
        result = DatasetGapResult(source="comex", fertilizer_id=1)
        assert result.granularity_label == "monthly"

    def test_granularity_label_padrao_annual_se_fonte_desconhecida(self):
        result = DatasetGapResult(source="unknown_source", fertilizer_id=1)
        assert result.granularity_label == "annual"


# ---------------------------------------------------------------------------
# Extração segura de registros Supabase
# ---------------------------------------------------------------------------

class TestExtractRows:

    def test_extract_rows_com_none_ou_nao_lista(self):
        assert _extract_rows(None) == []
        assert _extract_rows("not a list") == []
        assert _extract_rows(123) == []

    def test_extract_rows_filtra_elementos_nao_dicionario(self):
        data = [{"a": 1}, "string", 42, None, {"b": 2}]
        assert _extract_rows(data) == [{"a": 1}, {"b": 2}]

    def test_extract_rows_com_lista_valida(self):
        data = [{"year": 2021}, {"year": 2022}]
        assert _extract_rows(data) == [{"year": 2021}, {"year": 2022}]



# ---------------------------------------------------------------------------
# CollectionReport — geração de Markdown
# ---------------------------------------------------------------------------

class TestCollectionReport:

    def test_to_markdown_contem_cabecalho(self):
        report = CollectionReport(results=[])
        md = report.to_markdown()
        assert "FertiPartner" in md or "Coleta" in md

    def test_to_markdown_indica_sem_gaps_quando_vazio(self):
        results = [
            DatasetGapResult("faostat", 1, [], []),
            DatasetGapResult("comex", 1, [], []),
        ]
        report = CollectionReport(results=results)
        md = report.to_markdown()
        assert "gap" in md.lower() or "sem gaps" in md.lower() or "0" in md

    def test_to_markdown_lista_gaps_encontrados(self):
        results = [
            DatasetGapResult("faostat", 8, [2021, 2022], []),
        ]
        report = CollectionReport(results=results, collected=[])
        md = report.to_markdown()
        assert "2021" in md
        assert "2022" in md

    def test_to_markdown_retorna_string_nao_vazia(self):
        report = CollectionReport(results=[])
        assert len(report.to_markdown()) > 0

    def test_summary_counts_gaps_and_collected(self):
        results = [
            DatasetGapResult("faostat", 1, [2020, 2021], []),
            DatasetGapResult("comex", 1, [], [(2022, 5)]),
        ]
        report = CollectionReport(results=results, collected=[
            {"source": "faostat", "year": 2020, "status": "SUCESSO", "records": 10},
        ])
        assert report.total_gaps == 3   # 2 anos + 1 mês
        assert report.total_collected == 1


# ---------------------------------------------------------------------------
# SOURCE_CONFIGS — validação de configuração estática
# ---------------------------------------------------------------------------

class TestSourceConfigs:

    def test_todas_as_fontes_conhecidas_estao_configuradas(self):
        sources = {cfg.name for cfg in SOURCE_CONFIGS}
        assert "comex" in sources
        assert "faostat" in sources
        assert "fred" in sources
        assert "comtrade" in sources
        assert "worldbank" in sources
        assert "faostat_prices" in sources

    def test_cada_fonte_tem_min_year_valido(self):
        for cfg in SOURCE_CONFIGS:
            assert isinstance(cfg.min_year, int)
            assert cfg.min_year >= 1990

    def test_granularidade_correta_por_fonte(self):
        cfg_by_name = {cfg.name: cfg for cfg in SOURCE_CONFIGS}
        assert cfg_by_name["comex"].granularity == "monthly"
        assert cfg_by_name["fred"].granularity == "monthly"
        assert cfg_by_name["faostat"].granularity == "annual"
        assert cfg_by_name["comtrade"].granularity == "annual"
        assert cfg_by_name["worldbank"].granularity == "annual"
        assert cfg_by_name["faostat_prices"].granularity == "annual"


# ---------------------------------------------------------------------------
# SmartCollector.decide_strategy — lógica de decisão de modo
# ---------------------------------------------------------------------------

class TestSmartCollectorDecideStrategy:

    def test_retorna_gap_fill_quando_ha_gaps(self, mock_supabase):
        collector = SmartCollector(supabase_client=mock_supabase)
        gap_result = DatasetGapResult("faostat", 1, [2020, 2021], [])
        strategy = collector.decide_strategy(gap_result, mode="auto")
        assert strategy == "gap-fill"

    def test_retorna_expand_quando_sem_gaps_e_modo_auto(self, mock_supabase):
        collector = SmartCollector(supabase_client=mock_supabase)
        gap_result = DatasetGapResult("faostat", 1, [], [])
        strategy = collector.decide_strategy(gap_result, mode="auto")
        assert strategy == "expand"

    def test_modo_forcado_sobrescreve_auto(self, mock_supabase):
        collector = SmartCollector(supabase_client=mock_supabase)
        # mesmo com gaps, se modo for 'expand-forward', deve respeitar
        gap_result = DatasetGapResult("faostat", 1, [2020], [])
        strategy = collector.decide_strategy(gap_result, mode="expand-forward")
        assert strategy == "expand-forward"

    def test_modo_gap_fill_forcado_quando_sem_gaps_nao_expande(self, mock_supabase):
        collector = SmartCollector(supabase_client=mock_supabase)
        gap_result = DatasetGapResult("faostat", 1, [], [])
        strategy = collector.decide_strategy(gap_result, mode="gap-fill")
        assert strategy == "gap-fill"


class TestGapDetectorNewSources:

    def test_detect_worldbank_gaps(self, gap_detector, mock_supabase):
        _configure_paginated_response(mock_supabase, [{"year": 2018}, {"year": 2020}])

        result = gap_detector.detect_worldbank_gaps(min_year=2018, max_year=2020)
        assert result.source == "worldbank"
        assert 2019 in result.missing_years
        assert 2018 not in result.missing_years
        assert 2020 not in result.missing_years

    def test_detect_faostat_prices_gaps(self, gap_detector, mock_supabase):
        _configure_paginated_response(
            mock_supabase, [{"price_date": "2020-12-01"}, {"price_date": "2022-12-01"}]
        )

        result = gap_detector.detect_faostat_prices_gaps(fertilizer_id=1, min_year=2020, max_year=2022)
        assert result.source == "faostat_prices"
        assert 2021 in result.missing_years
        assert 2020 not in result.missing_years
        assert 2022 not in result.missing_years

    def test_detect_worldbank_gaps_handles_error_gracefully(self, gap_detector, mock_supabase):
        mock_supabase.table.side_effect = Exception("Table not found")
        result = gap_detector.detect_worldbank_gaps(min_year=2020, max_year=2022)
        assert result.source == "worldbank"
        assert result.missing_years == [2020, 2021, 2022]

    def test_detect_faostat_prices_gaps_handles_error_gracefully(self, gap_detector, mock_supabase):
        mock_supabase.table.side_effect = Exception("DB error")
        result = gap_detector.detect_faostat_prices_gaps(fertilizer_id=1, min_year=2020, max_year=2022)
        assert result.source == "faostat_prices"
        assert result.missing_years == [2020, 2021, 2022]


class TestGapDetector4NFSchema:

    def test_faostat_detecta_gaps_via_period_start_date(self, gap_detector, mock_supabase):
        _configure_paginated_response(
            mock_supabase,
            [{"period_start_date": "2020-01-01"}, {"period_start_date": "2023-01-01"}],
        )

        result = gap_detector.detect_faostat_gaps(fertilizer_id=1, min_year=2020, max_year=2023)
        assert result.missing_years == [2021, 2022]
        assert result.present_years == [2020, 2023]

    def test_comex_detecta_gaps_via_period_start_date_e_period_type(self, gap_detector, mock_supabase):
        _configure_paginated_response(
            mock_supabase,
            [
                {"period_start_date": "2022-01-01", "period_type": "MONTH"},
                {"period_start_date": "2022-02-01", "period_type": "MONTH"},
                {"period_start_date": "2022-01-01", "period_type": "YEAR"},
            ],
        )

        result = gap_detector.detect_comex_gaps(fertilizer_id=1, min_year=2022, max_year=2022)
        assert (2022, 1) not in result.missing_months
        assert (2022, 2) not in result.missing_months
        assert (2022, 3) in result.missing_months
        assert len(result.missing_months) == 10

    def test_comtrade_detecta_gaps_via_period_start_date_e_period_type(self, gap_detector, mock_supabase):
        _configure_paginated_response(
            mock_supabase,
            [
                {"period_start_date": "2020-01-01", "period_type": "YEAR"},
                {"period_start_date": "2022-01-01", "period_type": "YEAR"},
                {"period_start_date": "2021-05-01", "period_type": "MONTH"},
            ],
        )

        result = gap_detector.detect_comtrade_gaps(fertilizer_id=1, min_year=2020, max_year=2022)
        assert result.missing_years == [2021]
        assert result.present_years == [2020, 2022]

    def test_compute_missing_months_respeita_max_month_in_max_year(self):
        present = [(2026, m) for m in range(1, 10)]
        gaps = _compute_missing_months(
            present, min_year=2026, max_year=2026, max_month_in_max_year=10
        )
        assert gaps == [(2026, 10)]
        assert (2026, 11) not in gaps
        assert (2026, 12) not in gaps

    def test_detect_fred_gaps_ignora_fertilizante_sem_serie_configurada(self, gap_detector, mock_supabase):
        result = gap_detector.detect_fred_gaps(fertilizer_id=4, min_year=2020, max_year=2023)
        assert result.missing_months == []
        assert result.has_gaps is False

    def test_detect_faostat_gaps_ignora_fertilizante_nao_mapeado(self, gap_detector, mock_supabase):
        result = gap_detector.detect_faostat_gaps(fertilizer_id=13, min_year=2020, max_year=2022)
        assert result.missing_years == []
        assert result.has_gaps is False

    def test_smart_collector_executa_worldbank_apenas_uma_vez_para_multiplos_fertilizantes(self, mock_supabase):
        _configure_paginated_response(mock_supabase, [{"year": 2022}])

        collector = SmartCollector(supabase_client=mock_supabase)
        with patch.object(collector, "_collect_year", return_value={"status": "SUCESSO", "records": 5}) as mock_collect:
            report = collector.run(
                sources=["worldbank"],
                fertilizer_ids=[1, 2, 3],
                mode="gap-fill",
                min_year_override=2022,
                max_year_override=2023,
            )
            wb_results = [r for r in report.results if r.source == "worldbank"]
            assert len(wb_results) == 1
            mock_collect.assert_called_once_with("worldbank", 0, 2023, dry_run=False)

    def test_smart_collector_consolida_coleta_fred_no_menor_ano_faltante(self, mock_supabase):
        _configure_paginated_response(mock_supabase, [])

        collector = SmartCollector(supabase_client=mock_supabase)
        with patch.object(collector, "_collect_year", return_value={"status": "SUCESSO", "records": 24}) as mock_collect:
            collector.run(
                sources=["fred"],
                fertilizer_ids=[1],
                mode="gap-fill",
                min_year_override=2021,
                max_year_override=2023,
            )
            mock_collect.assert_called_once_with("fred", 1, 2021, dry_run=False)


class TestGapDetectorPaginationAndSqlFilters:
    """Garante paginação completa (>1.000 linhas) e filtros SQL corretos no GapDetector."""

    def test_comex_gap_detector_paginates_beyond_1000_rows_and_filters_period_type_in_sql(self):
        mock_sb = MagicMock()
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

        detector = GapDetector(supabase_client=mock_sb)
        res = detector.detect_comex_gaps(fertilizer_id=1, min_year=2022, max_year=2023)

        assert res.missing_months == []
        assert res.present_years == [2022, 2023]
        eq_calls = [c.args for c in query.eq.call_args_list]
        assert ("period_type", "MONTH") in eq_calls

    def test_comtrade_and_fred_sql_filters(self):
        mock_sb = MagicMock()
        query = MagicMock()
        query.eq.return_value = query
        query.order.return_value = query
        query.range.return_value.execute.return_value = MagicMock(
            data=[{"period_start_date": "2023-01-01", "period_type": "YEAR", "price_date": "2023-01-01"}]
        )
        mock_sb.table.return_value.select.return_value = query

        detector = GapDetector(supabase_client=mock_sb)
        res_ct = detector.detect_comtrade_gaps(fertilizer_id=1, min_year=2022, max_year=2023)
        assert res_ct.missing_years == [2022]
        assert ("period_type", "YEAR") in [c.args for c in query.eq.call_args_list]

        detector.detect_fred_gaps(fertilizer_id=1, min_year=2023, max_year=2023)
        assert ("source_id", 7) in [c.args for c in query.eq.call_args_list]


class TestSmartCollectorPrioritiesAndBudgets:
    """Garante prioridades recentes, janela exata de meses Comex, orçamento Comtrade e código de saída CLI."""

    def test_faostat_prices_is_disabled_by_default_in_smart_collect(self):
        default_names = [c.name for c in SOURCE_CONFIGS if c.enabled_by_default]
        assert "faostat_prices" not in default_names
        assert {"comex", "faostat", "fred", "comtrade", "worldbank"} <= set(default_names)

    def test_collects_most_recent_years_first(self):
        mock_sb = MagicMock()
        _configure_paginated_response(mock_sb, [])
        collector = SmartCollector(supabase_client=mock_sb)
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

    def test_comex_month_window_worldbank_range_and_comtrade_budget(self):
        mock_sb = MagicMock()
        _configure_paginated_response(
            mock_sb,
            [{"period_start_date": f"2024-{m:02d}-01", "period_type": "MONTH"} for m in range(1, 10)],
        )
        collector = SmartCollector(supabase_client=mock_sb)
        with patch("scripts.collect_fertilizer_all_sources.run_comex_stat_pipeline", return_value={"status": "SUCESSO", "records": 10}) as mock_comex:
            collector.run(sources=["comex"], fertilizer_ids=[1], mode="gap-fill", min_year_override=2024, max_year_override=2024)
        assert mock_comex.call_args[1]["month_start"] == 10
        assert mock_comex.call_args[1]["month_end"] == 12

        _configure_paginated_response(mock_sb, [])
        with patch("scripts.collect_fertilizer_all_sources.run_worldbank_pipeline", return_value={"status": "SUCESSO", "records": 40}) as mock_wb:
            collector.run(sources=["worldbank"], fertilizer_ids=[1, 2], mode="gap-fill", min_year_override=2020, max_year_override=2023)
        mock_wb.assert_called_once_with(year=2020, end_year=2023, dry_run=False)

        collector_budget = SmartCollector(supabase_client=mock_sb, max_comtrade_requests=25)
        with patch.object(
            collector_budget,
            "_collect_year",
            return_value={"source": "comtrade", "fertilizer_id": 1, "year": 2024, "status": "SUCESSO", "records": 10, "requests_made": 25},
        ) as mock_ct:
            collector_budget.run(sources=["comtrade"], fertilizer_ids=[1], mode="gap-fill", min_year_override=2020, max_year_override=2024)
            assert mock_ct.call_count == 1

    def test_main_exits_nonzero_when_all_attempted_collections_fail(self, monkeypatch):
        import scripts.smart_collect as sc_mod

        monkeypatch.setattr("sys.argv", ["smart_collect.py", "--source", "faostat", "--fertilizer-id", "1"])
        failed_report = CollectionReport(
            results=[DatasetGapResult("faostat", 1, [2024], [])],
            collected=[{"source": "faostat", "fertilizer_id": 1, "year": 2024, "status": "FALHA", "records": 0}],
        )
        with patch("scripts.smart_collect.SmartCollector") as MockSC:
            MockSC.return_value.run.return_value = failed_report
            with pytest.raises(SystemExit) as exc:
                sc_mod.main()
            assert exc.value.code == 1


