"""Script CLI de Coleta Inteligente com Detecção de Gaps Temporais (FertiPartner).

Detecta lacunas temporais no banco de dados Supabase para todos os datasets ativos
de fertilizantes com paginação completa, prioriza os anos mais recentes primeiro e
respeita orçamentos seguros de requisições (cota UN Comtrade) e tempo de execução.

Usage:
    python scripts/smart_collect.py --dry-run
    python scripts/smart_collect.py --source faostat --fertilizer-id 8
    python scripts/smart_collect.py --source all --max-comtrade-requests 400 --max-runtime-minutes 70
"""

from __future__ import annotations

import argparse
import logging
import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
import sys
import time
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Garante execução no ambiente virtual do projeto
venv_python = PROJECT_ROOT / ".venv" / (
    "Scripts/python.exe" if sys.platform == "win32" else "bin/python"
)
if venv_python.is_file() and Path(sys.executable).resolve() != venv_python.resolve():
    import subprocess
    sys.exit(subprocess.call([str(venv_python)] + sys.argv))

sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

try:
    from dotenv import load_dotenv
    load_dotenv(PROJECT_ROOT / ".env")
except ImportError:
    pass

from domain.fertilizers import FERTILIZERS_CATALOG

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("smart_collect")


# ---------------------------------------------------------------------------
# Configuração estática das fontes
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SourceConfig:
    """Configuração imutável de uma fonte de dados."""

    name: str
    table: str
    year_column: str
    month_column: str | None
    granularity: str
    min_year: int
    max_year_offset: int = 0
    enabled_by_default: bool = True


SOURCE_CONFIGS: list[SourceConfig] = [
    SourceConfig(
        name="comex",
        table="trade_records",
        year_column="period_start_date",
        month_column="period_start_date",
        granularity="monthly",
        min_year=2010,
        max_year_offset=0,
        enabled_by_default=True,
    ),
    SourceConfig(
        name="faostat",
        table="production_records",
        year_column="period_start_date",
        month_column=None,
        granularity="annual",
        min_year=2010,
        max_year_offset=1,
        enabled_by_default=True,
    ),
    SourceConfig(
        name="fred",
        table="price_records",
        year_column="price_date",
        month_column="price_date",
        granularity="monthly",
        min_year=2010,
        max_year_offset=0,
        enabled_by_default=True,
    ),
    SourceConfig(
        name="comtrade",
        table="trade_records",
        year_column="period_start_date",
        month_column=None,
        granularity="annual",
        min_year=2018,
        max_year_offset=1,
        enabled_by_default=True,
    ),
    SourceConfig(
        name="worldbank",
        table="country_indicators",
        year_column="year",
        month_column=None,
        granularity="annual",
        min_year=2015,
        max_year_offset=1,
        enabled_by_default=True,
    ),
    SourceConfig(
        name="faostat_prices",
        table="price_records",
        year_column="price_date",
        month_column=None,
        granularity="annual",
        min_year=2015,
        max_year_offset=1,
        enabled_by_default=False,  # Domínio PP da FAOSTAT não publica códigos de fertilizantes (0 itens)
    ),
]


# ---------------------------------------------------------------------------
# Funções puras de cálculo de gaps
# ---------------------------------------------------------------------------

def _compute_missing_years(
    present: list[int],
    min_year: int,
    max_year: int,
) -> list[int]:
    """Retorna anos ausentes na janela [min_year, max_year] dados os anos presentes."""
    full_range = set(range(min_year, max_year + 1))
    present_set = {y for y in present if min_year <= y <= max_year}
    return sorted(full_range - present_set)


def _compute_missing_months(
    present: list[tuple[int, int]],
    min_year: int,
    max_year: int,
    max_month_in_max_year: int = 12,
) -> list[tuple[int, int]]:
    """Retorna tuplas (ano, mês) ausentes na janela [min_year, max_year]."""
    full_set: set[tuple[int, int]] = set()
    for year in range(min_year, max_year + 1):
        month_limit = max_month_in_max_year if year == max_year else 12
        for month in range(1, month_limit + 1):
            full_set.add((year, month))

    present_filtered = {(y, m) for y, m in present if min_year <= y <= max_year}
    return sorted(full_set - present_filtered)


def _extract_rows(data: Any) -> list[dict[str, Any]]:
    """Extrai com segurança uma lista de dicionários a partir do payload de resposta Supabase."""
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    return []


# ---------------------------------------------------------------------------
# Estrutura de dados para resultado de gap
# ---------------------------------------------------------------------------

@dataclass
class DatasetGapResult:
    """Resultado da detecção de gaps para um dataset/fertilizante."""

    source: str
    fertilizer_id: int
    missing_years: list[int] = field(default_factory=list)
    missing_months: list[tuple[int, int]] = field(default_factory=list)
    present_years: list[int] = field(default_factory=list)
    min_year_used: int = 0
    max_year_used: int = 0

    @property
    def has_gaps(self) -> bool:
        return bool(self.missing_years or self.missing_months)

    @property
    def total_periods(self) -> int:
        return len(self.missing_years) + len(self.missing_months)

    @property
    def granularity_label(self) -> str:
        cfg = next((c for c in SOURCE_CONFIGS if c.name == self.source), None)
        return cfg.granularity if cfg else "annual"


# ---------------------------------------------------------------------------
# Detecção de gaps — GapDetector (com paginação completa e filtros SQL)
# ---------------------------------------------------------------------------

class GapDetector:
    """Analisa o banco de dados Supabase com paginação completa e detecta gaps temporais."""

    def __init__(self, supabase_client: Any | None = None) -> None:
        if supabase_client is not None:
            self.supabase = supabase_client
        else:
            from app.infrastructure.supabase import SupabaseClientManager, SupabaseConfig
            config = SupabaseConfig.from_env()
            self.supabase = SupabaseClientManager.get_admin_client(config)

    def _current_year(self) -> int:
        return datetime.now().year

    def _resolve_max_year(self, cfg: SourceConfig) -> int:
        return self._current_year() - cfg.max_year_offset

    def _resolve_max_month_for_year(self, target_max_year: int) -> int:
        if target_max_year >= self._current_year():
            return max(1, datetime.now().month - 1)
        return 12

    def _fetch_all_rows(
        self,
        table: str,
        select_cols: str,
        eq_filters: list[tuple[str, Any]] | None = None,
        batch_size: int = 1000,
        max_rows: int = 200000,
    ) -> list[dict[str, Any]]:
        """Busca todas as linhas de uma tabela via paginação .range() superando o limite de 1.000 linhas."""
        collected: list[dict[str, Any]] = []
        offset = 0
        while len(collected) < max_rows:
            query = self.supabase.table(table).select(select_cols)
            for col, val in eq_filters or []:
                query = query.eq(col, val)
            query = query.order("id", desc=False)
            resp = query.range(offset, offset + batch_size - 1).execute()
            rows = _extract_rows(resp.data)
            collected.extend(rows)
            if len(rows) < batch_size:
                break
            offset += batch_size
        return collected

    @staticmethod
    def _is_fertilizer_supported(source: str, fertilizer_id: int) -> bool:
        """Verifica se o fertilizante possui mapeamento ativo na fonte especificada."""
        if source == "faostat":
            from app.infrastructure.collectors.faostat_collector import FAO_ITEM_FERTILIZER_MAP
            return fertilizer_id in set(FAO_ITEM_FERTILIZER_MAP.values())
        if source == "faostat_prices":
            from app.infrastructure.collectors.faostat_prices_collector import FAO_PRICE_ITEM_FERTILIZER_MAP
            return fertilizer_id in set(FAO_PRICE_ITEM_FERTILIZER_MAP.values())
        if source == "comex":
            from app.infrastructure.collectors.comex_stat_collector import NCM_FERTILIZER_MAP
            return fertilizer_id in set(NCM_FERTILIZER_MAP.values())
        if source == "comtrade":
            from app.infrastructure.collectors.comtrade_collector import DEFAULT_HS_FERTILIZER_MAP
            return fertilizer_id in set(DEFAULT_HS_FERTILIZER_MAP.values())
        if source == "fred":
            from app.infrastructure.collectors.fred_collector import DEFAULT_FRED_SERIES
            fert = next((f for f in FERTILIZERS_CATALOG if f["id"] == fertilizer_id), None)
            if not fert:
                return False
            slug = str(fert.get("slug", "")).lower()
            return any(str(s.get("fertilizer_slug", "")).lower() == slug for s in DEFAULT_FRED_SERIES)
        return True

    # --- FAOSTAT ---

    def detect_faostat_gaps(
        self,
        fertilizer_id: int,
        min_year: int | None = None,
        max_year: int | None = None,
    ) -> DatasetGapResult:
        """Detecta anos ausentes em production_records para o fertilizante."""
        cfg = next(c for c in SOURCE_CONFIGS if c.name == "faostat")
        min_y = min_year if min_year is not None else cfg.min_year
        max_y = max_year if max_year is not None else self._resolve_max_year(cfg)

        if not self._is_fertilizer_supported("faostat", fertilizer_id):
            return DatasetGapResult(
                source="faostat",
                fertilizer_id=fertilizer_id,
                min_year_used=min_y,
                max_year_used=max_y,
            )

        try:
            rows = self._fetch_all_rows(
                cfg.table,
                "id, period_start_date",
                eq_filters=[("fertilizer_id", fertilizer_id)],
            )
            present: list[int] = []
            for row in rows:
                if "year" in row and row["year"] is not None:
                    present.append(int(row["year"]))
                elif row.get("period_start_date"):
                    psd = str(row["period_start_date"])
                    if len(psd) >= 4:
                        try:
                            present.append(int(psd[:4]))
                        except ValueError:
                            pass
        except Exception as exc:
            logger.warning("Erro ao consultar %s (faostat): %s", cfg.table, exc)
            present = []

        missing = _compute_missing_years(present, min_y, max_y)
        return DatasetGapResult(
            source="faostat",
            fertilizer_id=fertilizer_id,
            missing_years=missing,
            missing_months=[],
            present_years=sorted(set(present)),
            min_year_used=min_y,
            max_year_used=max_y,
        )

    # --- Comex Stat ---

    def detect_comex_gaps(
        self,
        fertilizer_id: int,
        min_year: int | None = None,
        max_year: int | None = None,
    ) -> DatasetGapResult:
        """Detecta meses ausentes em trade_records (period_type='MONTH') para o fertilizante."""
        cfg = next(c for c in SOURCE_CONFIGS if c.name == "comex")
        min_y = min_year if min_year is not None else cfg.min_year
        max_y = max_year if max_year is not None else self._resolve_max_year(cfg)

        if not self._is_fertilizer_supported("comex", fertilizer_id):
            return DatasetGapResult(
                source="comex",
                fertilizer_id=fertilizer_id,
                min_year_used=min_y,
                max_year_used=max_y,
            )

        try:
            rows = self._fetch_all_rows(
                cfg.table,
                "id, period_start_date, period_type",
                eq_filters=[("fertilizer_id", fertilizer_id), ("period_type", "MONTH")],
            )
            present: list[tuple[int, int]] = []
            for row in rows:
                if row.get("period_type") and row.get("period_type") != "MONTH":
                    continue
                if "year" in row and "month" in row and row["year"] and row["month"]:
                    present.append((int(row["year"]), int(row["month"])))
                elif row.get("period_start_date"):
                    psd = str(row["period_start_date"])
                    if len(psd) >= 7:
                        try:
                            present.append((int(psd[:4]), int(psd[5:7])))
                        except (ValueError, IndexError):
                            pass
        except Exception as exc:
            logger.warning("Erro ao consultar %s (comex): %s", cfg.table, exc)
            present = []

        max_m = self._resolve_max_month_for_year(max_y)
        missing = _compute_missing_months(present, min_y, max_y, max_month_in_max_year=max_m)
        present_years = sorted({y for y, _ in present})
        return DatasetGapResult(
            source="comex",
            fertilizer_id=fertilizer_id,
            missing_years=[],
            missing_months=missing,
            present_years=present_years,
            min_year_used=min_y,
            max_year_used=max_y,
        )

    # --- FRED ---

    def detect_fred_gaps(
        self,
        fertilizer_id: int,
        min_year: int | None = None,
        max_year: int | None = None,
    ) -> DatasetGapResult:
        """Detecta meses ausentes em price_records (source_id=7, FRED) para o fertilizante."""
        cfg = next(c for c in SOURCE_CONFIGS if c.name == "fred")
        min_y = min_year if min_year is not None else cfg.min_year
        max_y = max_year if max_year is not None else self._resolve_max_year(cfg)

        if not self._is_fertilizer_supported("fred", fertilizer_id):
            return DatasetGapResult(
                source="fred",
                fertilizer_id=fertilizer_id,
                min_year_used=min_y,
                max_year_used=max_y,
            )

        try:
            rows = self._fetch_all_rows(
                "price_records",
                "id, price_date",
                eq_filters=[("fertilizer_id", fertilizer_id), ("source_id", 7)],
            )
            present: list[tuple[int, int]] = []
            for row in rows:
                pd_str = str(row.get("price_date") or "")
                if pd_str and len(pd_str) >= 7:
                    try:
                        present.append((int(pd_str[:4]), int(pd_str[5:7])))
                    except (ValueError, IndexError):
                        pass
        except Exception as exc:
            logger.warning("Erro ao consultar price_records (fred): %s", exc)
            present = []

        max_m = self._resolve_max_month_for_year(max_y)
        missing = _compute_missing_months(present, min_y, max_y, max_month_in_max_year=max_m)
        present_years = sorted({y for y, _ in present})
        return DatasetGapResult(
            source="fred",
            fertilizer_id=fertilizer_id,
            missing_years=[],
            missing_months=missing,
            present_years=present_years,
            min_year_used=min_y,
            max_year_used=max_y,
        )

    # --- UN Comtrade ---

    def detect_comtrade_gaps(
        self,
        fertilizer_id: int,
        min_year: int | None = None,
        max_year: int | None = None,
    ) -> DatasetGapResult:
        """Detecta anos ausentes em trade_records (period_type='YEAR', Comtrade) para o fertilizante."""
        cfg = next(c for c in SOURCE_CONFIGS if c.name == "comtrade")
        min_y = min_year if min_year is not None else cfg.min_year
        max_y = max_year if max_year is not None else self._resolve_max_year(cfg)

        if not self._is_fertilizer_supported("comtrade", fertilizer_id):
            return DatasetGapResult(
                source="comtrade",
                fertilizer_id=fertilizer_id,
                min_year_used=min_y,
                max_year_used=max_y,
            )

        try:
            rows = self._fetch_all_rows(
                cfg.table,
                "id, period_start_date, period_type",
                eq_filters=[("fertilizer_id", fertilizer_id), ("period_type", "YEAR")],
            )
            present: list[int] = []
            for row in rows:
                if row.get("period_type") and row.get("period_type") != "YEAR":
                    continue
                if "period" in row and row["period"] is not None:
                    present.append(int(row["period"]))
                elif "year" in row and row["year"] is not None:
                    present.append(int(row["year"]))
                elif row.get("period_start_date"):
                    psd = str(row["period_start_date"])
                    if len(psd) >= 4:
                        try:
                            present.append(int(psd[:4]))
                        except ValueError:
                            pass
        except Exception as exc:
            logger.warning("Erro ao consultar %s (comtrade): %s", cfg.table, exc)
            present = []

        missing = _compute_missing_years(present, min_y, max_y)
        return DatasetGapResult(
            source="comtrade",
            fertilizer_id=fertilizer_id,
            missing_years=missing,
            missing_months=[],
            present_years=sorted(set(present)),
            min_year_used=min_y,
            max_year_used=max_y,
        )

    def detect_worldbank_gaps(
        self,
        fertilizer_id: int | None = None,
        min_year: int | None = None,
        max_year: int | None = None,
    ) -> DatasetGapResult:
        """Detecta lacunas em country_indicators (World Bank)."""
        cfg = next(c for c in SOURCE_CONFIGS if c.name == "worldbank")
        min_y = min_year if min_year is not None else cfg.min_year
        max_y = max_year if max_year is not None else self._resolve_max_year(cfg)

        try:
            rows = self._fetch_all_rows(cfg.table, "id, year")
            present = [int(r["year"]) for r in rows if r.get("year") is not None]
        except Exception as exc:
            logger.warning("Erro ao consultar %s (worldbank): %s", cfg.table, exc)
            present = []

        missing = _compute_missing_years(present, min_y, max_y)
        return DatasetGapResult(
            source="worldbank",
            fertilizer_id=fertilizer_id or 0,
            missing_years=missing,
            missing_months=[],
            present_years=sorted(set(present)),
            min_year_used=min_y,
            max_year_used=max_y,
        )

    def detect_faostat_prices_gaps(
        self,
        fertilizer_id: int,
        min_year: int | None = None,
        max_year: int | None = None,
    ) -> DatasetGapResult:
        """Detecta lacunas em price_records para FAOSTAT PP (source_id=9)."""
        cfg = next(c for c in SOURCE_CONFIGS if c.name == "faostat_prices")
        min_y = min_year if min_year is not None else cfg.min_year
        max_y = max_year if max_year is not None else self._resolve_max_year(cfg)

        if not self._is_fertilizer_supported("faostat_prices", fertilizer_id):
            return DatasetGapResult(
                source="faostat_prices",
                fertilizer_id=fertilizer_id,
                min_year_used=min_y,
                max_year_used=max_y,
            )

        try:
            rows = self._fetch_all_rows(
                cfg.table,
                "id, price_date",
                eq_filters=[("fertilizer_id", fertilizer_id), ("source_id", 9)],
            )
            present = []
            for r in rows:
                pd_str = str(r.get("price_date") or "")
                if pd_str and len(pd_str) >= 4:
                    try:
                        present.append(int(pd_str[:4]))
                    except ValueError:
                        pass
        except Exception as exc:
            logger.warning("Erro ao consultar %s (faostat_prices): %s", cfg.table, exc)
            present = []

        missing = _compute_missing_years(present, min_y, max_y)
        return DatasetGapResult(
            source="faostat_prices",
            fertilizer_id=fertilizer_id,
            missing_years=missing,
            missing_months=[],
            present_years=sorted(set(present)),
            min_year_used=min_y,
            max_year_used=max_y,
        )

    def detect_all(
        self,
        fertilizer_id: int,
        sources: list[str] | None = None,
        min_year_override: int | None = None,
        max_year_override: int | None = None,
    ) -> list[DatasetGapResult]:
        """Executa detecção de gaps nas fontes ativas configuradas."""
        active_sources = sources or [c.name for c in SOURCE_CONFIGS if c.enabled_by_default]
        results: list[DatasetGapResult] = []

        detectors = {
            "faostat": self.detect_faostat_gaps,
            "comex": self.detect_comex_gaps,
            "fred": self.detect_fred_gaps,
            "comtrade": self.detect_comtrade_gaps,
            "worldbank": self.detect_worldbank_gaps,
            "faostat_prices": self.detect_faostat_prices_gaps,
        }

        for source_name in active_sources:
            if source_name not in detectors:
                logger.warning("Fonte desconhecida: %s — ignorada.", source_name)
                continue
            logger.info("Detectando gaps em '%s' para fertilizer_id=%d...", source_name, fertilizer_id)
            result = detectors[source_name](
                fertilizer_id=fertilizer_id,
                min_year=min_year_override,
                max_year=max_year_override,
            )
            results.append(result)
            if result.has_gaps:
                logger.info("  -> %d período(s) ausente(s) em '%s'", result.total_periods, source_name)
            else:
                logger.info("  -> Sem gaps em '%s'.", source_name)

        return results


# ---------------------------------------------------------------------------
# Relatório de coleta
# ---------------------------------------------------------------------------

@dataclass
class CollectedPeriod:
    source: str
    fertilizer_id: int
    year: int
    month: int | None = None
    status: str = "SUCESSO"
    records: int = 0
    details: str = ""
    elapsed_s: float = 0.0


@dataclass
class CollectionReport:
    """Relatório consolidado de gaps detectados e coletas executadas."""

    results: list[DatasetGapResult] = field(default_factory=list)
    collected: list[dict[str, Any]] = field(default_factory=list)
    run_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    @property
    def total_gaps(self) -> int:
        return sum(r.total_periods for r in self.results)

    @property
    def total_collected(self) -> int:
        return len(self.collected)

    @property
    def failed_count(self) -> int:
        return sum(1 for c in self.collected if c.get("status") == "FALHA")

    @property
    def succeeded_count(self) -> int:
        return sum(1 for c in self.collected if c.get("status") != "FALHA")

    def to_markdown(self) -> str:
        """Gera relatório Markdown para o GitHub Actions Job Summary."""
        lines: list[str] = []
        lines.append("## FertiPartner — Relatório de Coleta Inteligente")
        lines.append(f"\n**Executado em:** {self.run_at}")
        lines.append(f"**Total de gaps detectados:** {self.total_gaps}")
        lines.append(
            f"**Coletas executadas:** {self.total_collected} "
            f"(Sucesso: {self.succeeded_count} | Falhas: {self.failed_count})"
        )
        lines.append("")

        lines.append("### Gaps Detectados por Dataset")
        lines.append("")
        lines.append("| Fonte | Fertilizante ID | Períodos Ausentes | Janela |")
        lines.append("|-------|----------------|-------------------|--------|")

        for r in self.results:
            if r.granularity_label == "annual":
                periods_str = ", ".join(str(y) for y in r.missing_years) or "Nenhum"
            else:
                if r.missing_months:
                    periods_str = (
                        f"{len(r.missing_months)} meses"
                        f" (ex: {r.missing_months[-1][0]}-{r.missing_months[-1][1]:02d})"
                    )
                else:
                    periods_str = "Nenhum"
            janela = f"{r.min_year_used}–{r.max_year_used}"
            lines.append(f"| {r.source} | {r.fertilizer_id} | {periods_str} | {janela} |")

        lines.append("")

        if self.collected:
            lines.append("### Coletas Executadas")
            lines.append("")
            lines.append("| Fonte | Fertilizante ID | Ano | Mês | Status | Registros | Detalhes |")
            lines.append("|-------|----------------|-----|-----|--------|-----------|----------|")
            for c in self.collected:
                mes = c.get("month") or "–"
                details = str(c.get("details", "")).replace("|", "/")[:120]
                lines.append(
                    f"| {c.get('source', '')} | {c.get('fertilizer_id', '')} "
                    f"| {c.get('year', '')} | {mes} "
                    f"| {c.get('status', '')} | {c.get('records', 0):,} | {details} |"
                )
        else:
            lines.append("*Nenhuma coleta executada nesta execução.*")

        lines.append("")
        lines.append("---")
        lines.append("*Gerado automaticamente pelo FertiPartner Smart Collect.*")

        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Orquestrador de coleta — SmartCollector
# ---------------------------------------------------------------------------

class SmartCollector:
    """Orquestra detecção de gaps e execução de coletas com prioridade recente e controle de orçamento."""

    VALID_MODES = {"auto", "gap-fill", "expand", "expand-back", "expand-forward"}

    def __init__(
        self,
        supabase_client: Any | None = None,
        max_comtrade_requests: int = 400,
        max_runtime_minutes: float = 70.0,
    ) -> None:
        self._supabase_client = supabase_client
        self._detector = GapDetector(supabase_client=supabase_client)
        self.max_comtrade_requests = max_comtrade_requests
        self.max_runtime_minutes = max_runtime_minutes
        self._comtrade_requests_used = 0

    def decide_strategy(
        self,
        gap_result: DatasetGapResult,
        mode: str = "auto",
    ) -> str:
        """Decide a estratégia de coleta com base nos gaps e no modo solicitado."""
        if mode in ("expand-back", "expand-forward"):
            return mode
        if mode == "expand":
            return "expand"
        if mode == "gap-fill":
            return "gap-fill"
        if gap_result.has_gaps:
            return "gap-fill"
        return "expand"

    def _collect_year(
        self,
        source: str,
        fertilizer_id: int,
        year: int,
        month: int | None = None,
        month_start: int | None = None,
        month_end: int | None = None,
        end_year: int | None = None,
        dry_run: bool = False,
        max_requests: int | None = None,
    ) -> dict[str, Any]:
        """Executa a coleta de um período específico para uma fonte."""
        from scripts.collect_fertilizer_all_sources import (
            run_comex_stat_pipeline,
            run_faostat_pipeline,
            run_fred_pipeline,
            run_comtrade_pipeline,
            run_worldbank_pipeline,
            run_faostat_prices_pipeline,
        )

        t_start = time.time()
        try:
            if source == "comex":
                m_start = month_start if month_start is not None else (month or 1)
                m_end = month_end if month_end is not None else (month or 12)
                res = run_comex_stat_pipeline(
                    fertilizer_id=fertilizer_id,
                    year=year,
                    dry_run=dry_run,
                    month_start=m_start,
                    month_end=m_end,
                )
            elif source == "faostat":
                res = run_faostat_pipeline(
                    fertilizer_id=fertilizer_id,
                    year=year,
                    dry_run=dry_run,
                )
            elif source == "fred":
                res = run_fred_pipeline(
                    fertilizer_id=fertilizer_id,
                    year=year,
                    dry_run=dry_run,
                )
            elif source == "comtrade":
                res = run_comtrade_pipeline(
                    fertilizer_id=fertilizer_id,
                    year=year,
                    dry_run=dry_run,
                    max_requests=max_requests,
                )
            elif source == "worldbank":
                res = run_worldbank_pipeline(
                    year=year,
                    end_year=end_year or year,
                    dry_run=dry_run,
                )
            elif source == "faostat_prices":
                res = run_faostat_prices_pipeline(
                    fertilizer_id=fertilizer_id,
                    year=year,
                    dry_run=dry_run,
                )
            else:
                return {"source": source, "year": year, "status": "IGNORADO", "records": 0}

            elapsed = time.time() - t_start
            out = {
                "source": source,
                "fertilizer_id": fertilizer_id,
                "year": year,
                "month": (
                    f"{month_start:02d}-{month_end:02d}"
                    if month_start is not None and month_end is not None
                    else month
                ),
                "status": res.get("status", "SUCESSO"),
                "records": res.get("records", 0),
                "details": res.get("details", ""),
                "elapsed_s": round(elapsed, 1),
            }
            if "requests_made" in res:
                out["requests_made"] = res["requests_made"]
            return out
        except Exception as exc:
            elapsed = time.time() - t_start
            logger.error("Erro na coleta %s/%d/%s: %s", source, fertilizer_id, year, exc)
            return {
                "source": source,
                "fertilizer_id": fertilizer_id,
                "year": year,
                "month": month,
                "status": "FALHA",
                "records": 0,
                "details": str(exc),
                "elapsed_s": round(elapsed, 1),
            }

    def _expand_years(
        self,
        gap_result: DatasetGapResult,
        strategy: str,
    ) -> list[int]:
        """Calcula anos a coletar na estratégia de expansão (mais recente primeiro)."""
        cfg = next((c for c in SOURCE_CONFIGS if c.name == gap_result.source), None)
        if not cfg:
            return []

        current_year = datetime.now().year
        max_y = current_year - cfg.max_year_offset
        min_y = cfg.min_year

        present = gap_result.present_years
        if not present:
            return [max_y]

        years: list[int] = []
        if strategy in ("expand", "expand-forward"):
            forward_target = max(present) + 1
            if forward_target <= max_y:
                years.append(forward_target)
        if strategy in ("expand", "expand-back"):
            back_target = min(present) - 1
            if back_target >= min_y:
                years.append(back_target)
        return years

    def _runtime_budget_exceeded(self, start_monotonic: float) -> bool:
        if self.max_runtime_minutes <= 0:
            return False
        return (time.monotonic() - start_monotonic) >= (self.max_runtime_minutes * 60.0)

    def _comtrade_budget_remaining(self) -> int:
        return max(0, self.max_comtrade_requests - self._comtrade_requests_used)

    def run(
        self,
        sources: list[str] | None = None,
        fertilizer_ids: list[int] | None = None,
        mode: str = "auto",
        dry_run: bool = False,
        min_year_override: int | None = None,
        max_year_override: int | None = None,
    ) -> CollectionReport:
        """Executa o ciclo completo: detecta gaps e coleta priorizando anos recentes dentro dos orçamentos."""
        start_monotonic = time.monotonic()
        self._comtrade_requests_used = 0

        active_ferts = fertilizer_ids or [f["id"] for f in FERTILIZERS_CATALOG]
        active_sources = sources or [c.name for c in SOURCE_CONFIGS if c.enabled_by_default]

        all_gap_results: list[DatasetGapResult] = []
        all_collected: list[dict[str, Any]] = []

        # Fontes globais (sem vínculo por fertilizante, ex: worldbank) rodam 1 única vez consolidando o intervalo
        global_sources = [s for s in active_sources if s == "worldbank"]
        fert_sources = [s for s in active_sources if s != "worldbank"]

        if global_sources and not self._runtime_budget_exceeded(start_monotonic):
            wb_gap = self._detector.detect_worldbank_gaps(
                fertilizer_id=0,
                min_year=min_year_override,
                max_year=max_year_override,
            )
            all_gap_results.append(wb_gap)
            wb_strategy = self.decide_strategy(wb_gap, mode=mode)
            target_wb_years = (
                wb_gap.missing_years
                if wb_strategy == "gap-fill"
                else self._expand_years(wb_gap, wb_strategy)
            )
            if target_wb_years:
                start_wb = min(target_wb_years)
                end_wb = max(target_wb_years)
                if start_wb == end_wb:
                    result = self._collect_year("worldbank", 0, start_wb, dry_run=dry_run)
                else:
                    result = self._collect_year(
                        "worldbank", 0, start_wb, end_year=end_wb, dry_run=dry_run
                    )
                all_collected.append(result)

        if not fert_sources:
            return CollectionReport(results=all_gap_results, collected=all_collected)

        budget_stopped = False
        for fert_id in active_ferts:
            if self._runtime_budget_exceeded(start_monotonic):
                logger.warning(
                    "Orçamento de tempo (%.1f min) atingido. Encerrando coleta com segurança.",
                    self.max_runtime_minutes,
                )
                break

            fert = next((f for f in FERTILIZERS_CATALOG if f["id"] == fert_id), None)
            fert_name = fert["canonical_name"] if fert else f"ID {fert_id}"
            logger.info("=== Processando fertilizante: %s ===", fert_name)

            gap_results = self._detector.detect_all(
                fertilizer_id=fert_id,
                sources=fert_sources,
                min_year_override=min_year_override,
                max_year_override=max_year_override,
            )
            all_gap_results.extend(gap_results)

            for gap_result in gap_results:
                if self._runtime_budget_exceeded(start_monotonic):
                    budget_stopped = True
                    break

                strategy = self.decide_strategy(gap_result, mode=mode)
                logger.info(
                    "Estratégia '%s' para %s/%s (%d gaps)",
                    strategy, gap_result.source, fert_name, gap_result.total_periods,
                )

                if strategy == "gap-fill":
                    if gap_result.granularity_label == "annual":
                        # Prioriza anos mais recentes primeiro
                        for year in sorted(gap_result.missing_years, reverse=True):
                            if self._runtime_budget_exceeded(start_monotonic):
                                budget_stopped = True
                                break
                            if gap_result.source == "comtrade":
                                remaining_req = self._comtrade_budget_remaining()
                                if remaining_req <= 0:
                                    logger.warning(
                                        "Orçamento diário do UN Comtrade (%d req) atingido; pulando demais chamadas.",
                                        self.max_comtrade_requests,
                                    )
                                    break
                                result = self._collect_year(
                                    gap_result.source,
                                    fert_id,
                                    year,
                                    dry_run=dry_run,
                                    max_requests=remaining_req,
                                )
                                self._comtrade_requests_used += int(result.get("requests_made", 1))
                            else:
                                result = self._collect_year(
                                    gap_result.source, fert_id, year, dry_run=dry_run
                                )
                            all_collected.append(result)
                            status_icon = "OK" if result["status"] != "FALHA" else "FALHA"
                            logger.info(
                                "  [%s] %s/%d: %d registros",
                                status_icon, gap_result.source, year, result["records"],
                            )
                    else:
                        # Mensal: agrupa por ano
                        months_by_year: dict[int, list[int]] = {}
                        for y, m in gap_result.missing_months:
                            months_by_year.setdefault(y, []).append(m)

                        if gap_result.source == "fred" and months_by_year:
                            # FRED busca de start_date até hoje em 1 chamada
                            min_y_fred = min(months_by_year.keys())
                            result = self._collect_year(
                                gap_result.source, fert_id, min_y_fred, dry_run=dry_run
                            )
                            all_collected.append(result)
                            logger.info(
                                "  [%s] %s/%d: %d registros",
                                result["status"], gap_result.source, min_y_fred, result["records"],
                            )
                        else:
                            # Comex: anos mais recentes primeiro, passando janela exata de meses ausentes
                            for year in sorted(months_by_year.keys(), reverse=True):
                                if self._runtime_budget_exceeded(start_monotonic):
                                    budget_stopped = True
                                    break
                                ms = months_by_year[year]
                                result = self._collect_year(
                                    gap_result.source,
                                    fert_id,
                                    year,
                                    month_start=min(ms),
                                    month_end=max(ms),
                                    dry_run=dry_run,
                                )
                                all_collected.append(result)
                                logger.info(
                                    "  [%s] %s/%d (%02d-%02d): %d registros",
                                    result["status"], gap_result.source, year, min(ms), max(ms), result["records"],
                                )

                elif strategy in ("expand", "expand-back", "expand-forward"):
                    years = self._expand_years(gap_result, strategy)
                    for year in years:
                        if self._runtime_budget_exceeded(start_monotonic):
                            budget_stopped = True
                            break
                        if gap_result.source == "comtrade":
                            remaining_req = self._comtrade_budget_remaining()
                            if remaining_req <= 0:
                                break
                            result = self._collect_year(
                                gap_result.source,
                                fert_id,
                                year,
                                dry_run=dry_run,
                                max_requests=remaining_req,
                            )
                            self._comtrade_requests_used += int(result.get("requests_made", 1))
                        else:
                            result = self._collect_year(
                                gap_result.source, fert_id, year, dry_run=dry_run
                            )
                        all_collected.append(result)
                        logger.info(
                            "  [EXPAND] %s/%d: %d registros",
                            gap_result.source, year, result["records"],
                        )

            if budget_stopped:
                break

        return CollectionReport(
            results=all_gap_results,
            collected=all_collected,
        )


# ---------------------------------------------------------------------------
# CLI entrypoint
# ---------------------------------------------------------------------------

def _publish_job_summary(markdown: str) -> None:
    """Publica o relatório no GitHub Actions Job Summary se disponível."""
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        try:
            with open(summary_path, "a", encoding="utf-8") as f:
                f.write(markdown + "\n")
            logger.info("Relatório publicado em GITHUB_STEP_SUMMARY.")
        except OSError as exc:
            logger.warning("Não foi possível escrever em GITHUB_STEP_SUMMARY: %s", exc)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="FertiPartner — Coleta Inteligente com Detecção de Gaps Temporais"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Modo de inspeção: detecta gaps e simula coleta sem gravar no banco",
    )
    parser.add_argument(
        "--source",
        choices=["all", "comex", "faostat", "fred", "comtrade", "worldbank", "faostat_prices"],
        default="all",
        help="Fonte de dados a processar (padrão: all, exceto faostat_prices desativado por padrão)",
    )
    parser.add_argument(
        "--fertilizer-id",
        "--id",
        dest="fertilizer_id",
        type=int,
        default=None,
        help="ID do fertilizante específico (padrão: todos)",
    )
    parser.add_argument(
        "--min-year",
        type=int,
        default=None,
        help="Sobrescreve o ano mínimo histórico para todas as fontes",
    )
    parser.add_argument(
        "--max-year",
        type=int,
        default=None,
        help="Sobrescreve o ano máximo para todas as fontes",
    )
    parser.add_argument(
        "--mode",
        choices=["auto", "gap-fill", "expand", "expand-back", "expand-forward"],
        default="auto",
        help="Estratégia de coleta (padrão: auto)",
    )
    parser.add_argument(
        "--max-comtrade-requests",
        type=int,
        default=400,
        help="Teto máximo de requisições à API UN Comtrade por execução (padrão: 400)",
    )
    parser.add_argument(
        "--max-runtime-minutes",
        type=float,
        default=70.0,
        help="Tempo máximo de execução antes de encerrar com segurança (padrão: 70 min)",
    )

    args = parser.parse_args()

    sources = None if args.source == "all" else [args.source]
    fert_ids = [args.fertilizer_id] if args.fertilizer_id else None

    print("\n" + "=" * 75)
    print("FERTIPARTNER — COLETA INTELIGENTE COM DETECÇÃO DE GAPS")
    print(f"Modo             : {'DRY-RUN (Inspeção)' if args.dry_run else 'COLETA ATIVA'}")
    print(f"Fontes           : {args.source.upper()}")
    print(f"Estratégia       : {args.mode}")
    print(f"Fertilizante     : {args.fertilizer_id or 'Todos'}")
    print(f"Orçamento ONU    : {args.max_comtrade_requests} reqs | Tempo máx: {args.max_runtime_minutes:.0f} min")
    print("=" * 75 + "\n")

    try:
        collector = SmartCollector(
            max_comtrade_requests=args.max_comtrade_requests,
            max_runtime_minutes=args.max_runtime_minutes,
        )
    except Exception as exc:
        print("\n" + "!" * 75)
        print(f"ERRO DE INICIALIZAÇÃO DO COLETOR: {exc}")
        print("Verifique se as credenciais do Supabase estão configuradas:")
        print("  - SUPABASE_URL")
        print("  - SUPABASE_KEY (ou SUPABASE_ANON_KEY)")
        print("  - SUPABASE_SERVICE_ROLE_KEY")
        print("!" * 75 + "\n")
        sys.exit(1)

    t0 = time.time()

    report = collector.run(
        sources=sources,
        fertilizer_ids=fert_ids,
        mode=args.mode,
        dry_run=args.dry_run,
        min_year_override=args.min_year,
        max_year_override=args.max_year,
    )

    elapsed = time.time() - t0

    print("\n" + "=" * 75)
    print("FERTIPARTNER — RESUMO DA COLETA INTELIGENTE")
    print("=" * 75)
    print(f"Gaps totais detectados : {report.total_gaps}")
    print(f"Coletas executadas     : {report.total_collected} (Sucesso: {report.succeeded_count} | Falhas: {report.failed_count})")
    print(f"Tempo total            : {elapsed:.1f}s")
    print("-" * 75)

    for r in report.results:
        if r.has_gaps:
            if r.missing_years:
                anos = ", ".join(str(y) for y in r.missing_years[-5:])
                sufixo = f"... (+{len(r.missing_years) - 5} mais)" if len(r.missing_years) > 5 else ""
                print(f"  [{r.source:<10}] Fert {r.fertilizer_id}: {len(r.missing_years)} ano(s) ausente(s) -> {anos}{sufixo}")
            if r.missing_months:
                print(f"  [{r.source:<10}] Fert {r.fertilizer_id}: {len(r.missing_months)} mês(es) ausente(s)")
        else:
            print(f"  [{r.source:<10}] Fert {r.fertilizer_id}: Sem gaps na janela {r.min_year_used}-{r.max_year_used}")

    print("=" * 75 + "\n")

    markdown = report.to_markdown()
    _publish_job_summary(markdown)

    # Falha explícita se 100% das coletas tentadas falharam (evita cron "verde" com banco read-only ou erro geral)
    if report.total_collected > 0 and report.succeeded_count == 0 and report.failed_count > 0:
        logger.error("Todas as %d coletas tentadas falharam. Encerrando com código 1.", report.failed_count)
        sys.exit(1)


if __name__ == "__main__":
    main()
