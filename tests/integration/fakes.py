"""Dublês stateful em memória compatíveis com PostgREST/Supabase 4NF para testes de integração e E2E."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable
import uuid

from domain.fertilizers import FERTILIZERS_CATALOG


@dataclass
class FakePostgRESTResponse:
    data: list[dict[str, Any]]
    count: int | None = None


class _NotFilterProxy:
    def __init__(self, builder: "FakeQueryBuilder") -> None:
        self._builder = builder

    def is_(self, col: str, val: Any) -> "FakeQueryBuilder":
        if str(val).lower() == "null":
            self._builder._filters.append(lambda r: r.get(col) is not None)
        else:
            self._builder._filters.append(lambda r: r.get(col) != val)
        return self._builder

    def eq(self, col: str, val: Any) -> "FakeQueryBuilder":
        self._builder._filters.append(lambda r: r.get(col) != val)
        return self._builder


class FakeQueryBuilder:
    """Implementa a interface fluente do PostgREST (.select, .insert, .upsert, .update, .delete)."""

    def __init__(self, db: "FakePostgRESTClient", table_name: str) -> None:
        self._db = db
        self._table = table_name
        self._op = "select"
        self._select_cols = "*"
        self._count_mode: str | None = None
        self._payload: Any = None
        self._on_conflict: str | None = None
        self._filters: list[Callable[[dict[str, Any]], bool]] = []
        self._orders: list[tuple[str, bool]] = []
        self._range: tuple[int, int] | None = None
        self._limit: int | None = None

    @property
    def not_(self) -> _NotFilterProxy:
        return _NotFilterProxy(self)

    def select(self, cols: str = "*", count: str | None = None) -> "FakeQueryBuilder":
        self._op = "select"
        self._select_cols = cols
        self._count_mode = count
        return self

    def insert(self, rows: dict[str, Any] | list[dict[str, Any]]) -> "FakeQueryBuilder":
        self._op = "insert"
        self._payload = rows if isinstance(rows, list) else [rows]
        return self

    def upsert(
        self,
        rows: dict[str, Any] | list[dict[str, Any]],
        on_conflict: str | None = None,
    ) -> "FakeQueryBuilder":
        self._op = "upsert"
        self._payload = rows if isinstance(rows, list) else [rows]
        self._on_conflict = on_conflict
        return self

    def update(self, patch_data: dict[str, Any]) -> "FakeQueryBuilder":
        self._op = "update"
        self._payload = patch_data
        return self

    def delete(self) -> "FakeQueryBuilder":
        self._op = "delete"
        return self

    def eq(self, col: str, val: Any) -> "FakeQueryBuilder":
        self._filters.append(lambda r, c=col, v=val: r.get(c) == v)
        return self

    def neq(self, col: str, val: Any) -> "FakeQueryBuilder":
        self._filters.append(lambda r, c=col, v=val: r.get(c) != v)
        return self

    def in_(self, col: str, values: list[Any]) -> "FakeQueryBuilder":
        val_set = set(values)
        self._filters.append(lambda r, c=col, vs=val_set: r.get(c) in vs)
        return self

    def is_(self, col: str, val: Any) -> "FakeQueryBuilder":
        if str(val).lower() == "null":
            self._filters.append(lambda r, c=col: r.get(c) is None)
        else:
            self._filters.append(lambda r, c=col, v=val: r.get(c) == v)
        return self

    def gte(self, col: str, val: Any) -> "FakeQueryBuilder":
        self._filters.append(lambda r, c=col, v=val: r.get(c) is not None and r.get(c) >= v)
        return self

    def lte(self, col: str, val: Any) -> "FakeQueryBuilder":
        self._filters.append(lambda r, c=col, v=val: r.get(c) is not None and r.get(c) <= v)
        return self

    def order(self, col: str, desc: bool = False) -> "FakeQueryBuilder":
        if self._table in self._db.disabled_views:
            raise RuntimeError(f"relation {self._table} does not exist")
        self._orders.append((col, desc))
        return self

    def range(self, start: int, end: int) -> "FakeQueryBuilder":
        self._range = (start, end)
        return self

    def limit(self, n: int) -> "FakeQueryBuilder":
        self._limit = n
        return self

    def execute(self) -> FakePostgRESTResponse:
        if self._table in self._db.disabled_views:
            raise RuntimeError(f"relation {self._table} does not exist")

        if self._op == "select":
            rows = self._db.resolve_relation(self._table, self._select_cols)
            filtered = [r for r in rows if all(fn(r) for fn in self._filters)]
            total_count = len(filtered) if self._count_mode == "exact" else None

            for col, is_desc in reversed(self._orders):
                if filtered and all(col not in r for r in filtered):
                    raise RuntimeError(f"column {self._table}.{col} does not exist")
                filtered.sort(
                    key=lambda r, c=col: (r.get(c) is None, str(r.get(c)) if isinstance(r.get(c), dict) else r.get(c)),
                    reverse=is_desc,
                )

            if self._range is not None:
                start, end = self._range
                filtered = filtered[start : end + 1]
            if self._limit is not None:
                filtered = filtered[: self._limit]
            return FakePostgRESTResponse(data=deepcopy(filtered), count=total_count)

        if self._op == "insert":
            inserted = self._db._insert_rows(self._table, self._payload)
            return FakePostgRESTResponse(data=deepcopy(inserted))

        if self._op == "upsert":
            upserted = self._db._upsert_rows(self._table, self._payload, self._on_conflict)
            return FakePostgRESTResponse(data=deepcopy(upserted))

        if self._op == "update":
            updated = self._db._update_rows(self._table, self._filters, self._payload)
            return FakePostgRESTResponse(data=deepcopy(updated))

        if self._op == "delete":
            deleted = self._db._delete_rows(self._table, self._filters)
            return FakePostgRESTResponse(data=deepcopy(deleted))

        raise RuntimeError(f"Operação PostgREST não suportada: {self._op}")


class FakePostgRESTClient:
    """Banco relacional 4NF em memória com projeção fiel das views analíticas do FertiPartner."""

    def __init__(self, seed_reference_data: bool = True) -> None:
        self.tables: dict[str, list[dict[str, Any]]] = {
            "countries": [],
            "fertilizer_categories": [],
            "fertilizers": [],
            "fertilizer_classifications": [],
            "price_benchmarks": [],
            "data_sources": [],
            "data_collection_runs": [],
            "raw_data": [],
            "trade_records": [],
            "brazil_trade_details": [],
            "production_records": [],
            "consumption_records": [],
            "price_records": [],
            "country_indicators": [],
            "ai_insights_cache": [],
            "ai_telemetry_logs": [],
        }
        self._id_counters: dict[str, int] = {k: 1 for k in self.tables}
        self.disabled_views: set[str] = set()

        if seed_reference_data:
            self._seed_defaults()

    def _seed_defaults(self) -> None:
        countries = [
            {"id": 1, "iso2": "BR", "iso3": "BRA", "name": "Brasil", "numeric_code": 76},
            {"id": 2, "iso2": "CN", "iso3": "CHN", "name": "China", "numeric_code": 156},
            {"id": 3, "iso2": "IN", "iso3": "IND", "name": "Índia", "numeric_code": 356},
            {"id": 4, "iso2": "US", "iso3": "USA", "name": "Estados Unidos", "numeric_code": 840},
            {"id": 5, "iso2": "RU", "iso3": "RUS", "name": "Rússia", "numeric_code": 643},
            {"id": 6, "iso2": "CA", "iso3": "CAN", "name": "Canadá", "numeric_code": 124},
            {"id": 7, "iso2": "MA", "iso3": "MAR", "name": "Marrocos", "numeric_code": 504},
            {"id": 8, "iso2": "QA", "iso3": "QAT", "name": "Catar", "numeric_code": 634},
            {"id": 9, "iso2": "SA", "iso3": "SAU", "name": "Arábia Saudita", "numeric_code": 682},
            {"id": 10, "iso2": "EG", "iso3": "EGY", "name": "Egito", "numeric_code": 818},
            {"id": 11, "iso2": "DE", "iso3": "DEU", "name": "Alemanha", "numeric_code": 276},
            {"id": 12, "iso2": "BY", "iso3": "BLR", "name": "Belarus", "numeric_code": 112},
        ]
        self.tables["countries"] = deepcopy(countries)
        self._id_counters["countries"] = 100

        ferts = []
        classifs = []
        cid = 1
        for f in FERTILIZERS_CATALOG:
            ferts.append(deepcopy(f))
            for code in f.get("hs_ncm_codes", []):
                sys_type = "HS6" if len(code) == 6 else "NCM8"
                classifs.append({
                    "id": cid,
                    "fertilizer_id": f["id"],
                    "classification_system": sys_type,
                    "classification_code": code,
                })
                cid += 1
        self.tables["fertilizers"] = ferts
        self._id_counters["fertilizers"] = 20
        self.tables["fertilizer_classifications"] = classifs
        self._id_counters["fertilizer_classifications"] = cid + 1

        self.tables["price_benchmarks"] = [
            {"id": 1, "code": "FRED_PPI_UREA", "name": "PPI EUA — Ureia", "incoterm": "FOB", "hub_port_name": "EUA"},
            {"id": 2, "code": "US_GULF_UREA_FOB", "name": "Ureia FOB US Gulf", "incoterm": "FOB", "hub_port_name": "New Orleans"},
            {"id": 3, "code": "BRAZIL_UREA_CFR", "name": "Ureia CFR Brasil", "incoterm": "CFR", "hub_port_name": "Paranaguá"},
            {"id": 4, "code": "US_GULF_DAP_FOB", "name": "DAP FOB US Gulf", "incoterm": "FOB", "hub_port_name": "Tampa"},
            {"id": 5, "code": "MOROCCO_DAP_FOB", "name": "DAP FOB Marrocos", "incoterm": "FOB", "hub_port_name": "Jorf Lasfar"},
            {"id": 6, "code": "VANCOUVER_POTASH_FOB", "name": "KCl FOB Vancouver", "incoterm": "FOB", "hub_port_name": "Vancouver"},
            {"id": 7, "code": "BRAZIL_POTASH_CFR", "name": "KCl CFR Brasil", "incoterm": "CFR", "hub_port_name": "Santos"},
            {"id": 8, "code": "HENRY_HUB_NG", "name": "Gás Natural Henry Hub", "incoterm": "SPOT", "hub_port_name": "Louisiana"},
            {"id": 9, "code": "FRED_PPI_PHOSPHATE", "name": "PPI EUA — Fosfatados", "incoterm": "FOB", "hub_port_name": "EUA"},
            {"id": 10, "code": "FRED_PPI_NITROGEN", "name": "PPI EUA — Nitrogenados", "incoterm": "FOB", "hub_port_name": "EUA"},
        ]
        self._id_counters["price_benchmarks"] = 20

        self.tables["data_sources"] = [
            {"id": 2, "code": "FAOSTAT_RFB", "name": "FAOSTAT Produção (RFB)", "update_frequency": "ANUAL", "is_active": True},
            {"id": 3, "code": "UN_COMTRADE", "name": "UN Comtrade", "update_frequency": "ANUAL", "is_active": True},
            {"id": 4, "code": "MDIC_COMEX", "name": "MDIC Comex Stat", "update_frequency": "MENSAL", "is_active": True},
            {"id": 7, "code": "FRED", "name": "FRED St. Louis Fed", "update_frequency": "MENSAL", "is_active": True},
            {"id": 8, "code": "WORLDBANK", "name": "Banco Mundial (WDI)", "update_frequency": "ANUAL", "is_active": True},
            {"id": 9, "code": "FAOSTAT_PP", "name": "FAOSTAT Preços (PP)", "update_frequency": "ANUAL", "is_active": True},
        ]

    def table(self, name: str) -> FakeQueryBuilder:
        return FakeQueryBuilder(self, name)

    def _next_id(self, table_name: str) -> int | str:
        if table_name == "data_collection_runs":
            return f"run-{uuid.uuid4().hex[:10]}"
        val = self._id_counters.get(table_name, 1)
        self._id_counters[table_name] = val + 1
        return val

    def _insert_rows(self, table_name: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        tbl = self.tables.setdefault(table_name, [])
        inserted: list[dict[str, Any]] = []
        for raw_r in rows:
            r = deepcopy(raw_r)
            if "id" not in r or r["id"] is None:
                if table_name not in ("brazil_trade_details", "ai_insights_cache"):
                    r["id"] = self._next_id(table_name)
            if table_name == "data_collection_runs":
                r.setdefault("started_at", datetime.now(timezone.utc).isoformat())
            tbl.append(r)
            inserted.append(r)
        return inserted

    def _upsert_rows(
        self,
        table_name: str,
        rows: list[dict[str, Any]],
        on_conflict: str | None,
    ) -> list[dict[str, Any]]:
        if not on_conflict:
            return self._insert_rows(table_name, rows)

        conflict_cols = [c.strip() for c in on_conflict.split(",") if c.strip()]
        # Garante a mesma regra do PostgreSQL: não permite duas linhas com a mesma chave de conflito no mesmo lote!
        seen_batch_keys: set[tuple[Any, ...]] = set()
        for r in rows:
            key = tuple(r.get(c) for c in conflict_cols)
            if key in seen_batch_keys:
                raise RuntimeError(
                    f"ON CONFLICT DO UPDATE command cannot affect row a second time in {table_name}: {key}"
                )
            seen_batch_keys.add(key)

        tbl = self.tables.setdefault(table_name, [])
        out: list[dict[str, Any]] = []
        for raw_r in rows:
            r = deepcopy(raw_r)
            key = tuple(r.get(c) for c in conflict_cols)
            existing = next((er for er in tbl if tuple(er.get(c) for c in conflict_cols) == key), None)
            if existing is not None:
                existing.update(r)
                out.append(existing)
            else:
                if "id" not in r or r["id"] is None:
                    if table_name not in ("brazil_trade_details", "ai_insights_cache"):
                        r["id"] = self._next_id(table_name)
                tbl.append(r)
                out.append(r)
        return out

    def _update_rows(
        self,
        table_name: str,
        filters: list[Callable[[dict[str, Any]], bool]],
        patch_data: dict[str, Any],
    ) -> list[dict[str, Any]]:
        tbl = self.tables.get(table_name, [])
        updated: list[dict[str, Any]] = []
        for r in tbl:
            if all(fn(r) for fn in filters):
                r.update(deepcopy(patch_data))
                updated.append(r)
        return updated

    def _delete_rows(
        self,
        table_name: str,
        filters: list[Callable[[dict[str, Any]], bool]],
    ) -> list[dict[str, Any]]:
        tbl = self.tables.get(table_name, [])
        kept: list[dict[str, Any]] = []
        deleted: list[dict[str, Any]] = []
        for r in tbl:
            if all(fn(r) for fn in filters):
                deleted.append(r)
            else:
                kept.append(r)
        self.tables[table_name] = kept
        return deleted

    def resolve_relation(self, name: str, select_cols: str = "*") -> list[dict[str, Any]]:
        if name == "v_fertilizer_profiles":
            return deepcopy(self.tables["fertilizers"])
        if name == "v_global_production_rankings":
            return self._view_global_production_rankings()
        if name == "v_bilateral_trade_flows":
            return self._view_bilateral_trade_flows()
        if name == "v_brazil_external_dependency":
            return self._view_brazil_external_dependency()
        if name == "v_price_benchmark_trends":
            return self._view_price_benchmark_trends()
        if name == "v_data_consistency_matrix":
            return self._view_data_consistency_matrix()

        base_rows = deepcopy(self.tables.get(name, []))

        # Joins aninhados usados pelo repositório (PostgREST embeds)
        if name == "data_collection_runs" and "data_sources(" in select_cols:
            src_by_id = {s["id"]: s for s in self.tables["data_sources"]}
            for r in base_rows:
                src = src_by_id.get(r.get("source_id"))
                r["data_sources"] = {"name": src["name"], "code": src["code"]} if src else None

        if name == "brazil_trade_details" and "trade_records(" in select_cols:
            tr_by_id = {t["id"]: t for t in self.tables["trade_records"]}
            for r in base_rows:
                tr = tr_by_id.get(r.get("trade_record_id"))
                r["trade_records"] = (
                    {"standard_quantity_mt": tr.get("standard_quantity_mt")} if tr else None
                )

        return base_rows

    def _fert_map(self) -> dict[int, dict[str, Any]]:
        return {int(f["id"]): f for f in self.tables["fertilizers"]}

    def _country_map(self) -> dict[int, dict[str, Any]]:
        return {int(c["id"]): c for c in self.tables["countries"]}

    def _view_global_production_rankings(self) -> list[dict[str, Any]]:
        ferts = self._fert_map()
        countries = self._country_map()
        grouped: dict[tuple[int, int, int], float] = {}
        for r in self.tables["production_records"]:
            fid = int(r["fertilizer_id"])
            cid = int(r["country_id"])
            yr = int(str(r["period_start_date"])[:4])
            grouped[(fid, yr, cid)] = grouped.get((fid, yr, cid), 0.0) + float(r["standard_quantity_mt"])

        totals_by_fy: dict[tuple[int, int], float] = {}
        for (fid, yr, _), qty in grouped.items():
            totals_by_fy[(fid, yr)] = totals_by_fy.get((fid, yr), 0.0) + qty

        out: list[dict[str, Any]] = []
        by_fy: dict[tuple[int, int], list[tuple[int, float]]] = {}
        for (fid, yr, cid), qty in grouped.items():
            by_fy.setdefault((fid, yr), []).append((cid, qty))

        for (fid, yr), entries in by_fy.items():
            entries.sort(key=lambda x: x[1], reverse=True)
            g_tot = totals_by_fy[(fid, yr)]
            f_obj = ferts.get(fid, {})
            for idx, (cid, qty) in enumerate(entries, start=1):
                c_obj = countries.get(cid, {})
                out.append({
                    "fertilizer_id": fid,
                    "fertilizer_name": f_obj.get("canonical_name", f"ID {fid}"),
                    "country_id": cid,
                    "country_name": c_obj.get("name", f"Country {cid}"),
                    "country_iso3": c_obj.get("iso3", "UNK"),
                    "production_year": yr,
                    "standard_quantity_mt": qty,
                    "global_total_mt": g_tot,
                    "global_market_share_pct": (qty / g_tot * 100.0) if g_tot > 0 else 0.0,
                    "rank_position": idx,
                })
        return out

    def _view_bilateral_trade_flows(self) -> list[dict[str, Any]]:
        ferts = self._fert_map()
        countries = self._country_map()
        grouped: dict[tuple[int, int, str, int, int], tuple[float, float]] = {}
        for r in self.tables["trade_records"]:
            fid = int(r["fertilizer_id"])
            yr = int(str(r["period_start_date"])[:4])
            fl = str(r["flow_type"])
            exp_id = int(r["exporter_country_id"])
            imp_id = int(r["importer_country_id"])
            key = (fid, yr, fl, exp_id, imp_id)
            q_prev, v_prev = grouped.get(key, (0.0, 0.0))
            grouped[key] = (
                q_prev + float(r.get("standard_quantity_mt") or 0.0),
                v_prev + float(r.get("standard_value_usd") or 0.0),
            )

        out: list[dict[str, Any]] = []
        for (fid, yr, fl, exp_id, imp_id), (qty, val_usd) in grouped.items():
            f_obj = ferts.get(fid, {})
            exp_c = countries.get(exp_id, {})
            imp_c = countries.get(imp_id, {})
            out.append({
                "fertilizer_id": fid,
                "fertilizer_name": f_obj.get("canonical_name", f"ID {fid}"),
                "trade_year": yr,
                "flow_type": fl,
                "exporter_id": exp_id,
                "exporter_country": exp_c.get("name", f"C{exp_id}"),
                "exporter_iso3": exp_c.get("iso3", "UNK"),
                "importer_id": imp_id,
                "importer_country": imp_c.get("name", f"C{imp_id}"),
                "importer_iso3": imp_c.get("iso3", "UNK"),
                "total_quantity_mt": qty,
                "total_value_usd": val_usd,
                "avg_usd_per_mt": (val_usd / qty) if qty > 0 else None,
            })
        return out

    def _view_brazil_external_dependency(self) -> list[dict[str, Any]]:
        ferts = self._fert_map()
        br_id = next((int(c["id"]) for c in self.tables["countries"] if c.get("iso2") == "BR"), 1)
        years_ferts: set[tuple[int, int]] = set()

        prod_by_fy: dict[tuple[int, int], float] = {}
        for p in self.tables["production_records"]:
            if int(p["country_id"]) == br_id:
                key = (int(p["fertilizer_id"]), int(str(p["period_start_date"])[:4]))
                years_ferts.add(key)
                prod_by_fy[key] = prod_by_fy.get(key, 0.0) + float(p["standard_quantity_mt"])

        imp_by_fy: dict[tuple[int, int], float] = {}
        exp_by_fy: dict[tuple[int, int], float] = {}
        for t in self.tables["trade_records"]:
            fid = int(t["fertilizer_id"])
            yr = int(str(t["period_start_date"])[:4])
            qty = float(t.get("standard_quantity_mt") or 0.0)
            if t.get("flow_type") == "IMPORT" and int(t["importer_country_id"]) == br_id:
                years_ferts.add((fid, yr))
                imp_by_fy[(fid, yr)] = imp_by_fy.get((fid, yr), 0.0) + qty
            elif t.get("flow_type") == "EXPORT" and int(t["exporter_country_id"]) == br_id:
                years_ferts.add((fid, yr))
                exp_by_fy[(fid, yr)] = exp_by_fy.get((fid, yr), 0.0) + qty

        out: list[dict[str, Any]] = []
        for fid, yr in sorted(years_ferts):
            nat_prod = prod_by_fy.get((fid, yr))
            tot_imp = imp_by_fy.get((fid, yr), 0.0)
            tot_exp = exp_by_fy.get((fid, yr), 0.0)
            app_cons = (nat_prod + tot_imp - tot_exp) if nat_prod is not None else None
            dep_pct = (tot_imp / app_cons * 100.0) if (app_cons and app_cons > 0) else None
            out.append({
                "fertilizer_id": fid,
                "fertilizer_name": ferts.get(fid, {}).get("canonical_name", f"ID {fid}"),
                "ref_year": yr,
                "national_production_mt": nat_prod,
                "total_imports_mt": tot_imp,
                "total_exports_mt": tot_exp,
                "apparent_consumption_mt": app_cons,
                "external_dependency_pct": dep_pct,
            })
        return out

    def _view_price_benchmark_trends(self) -> list[dict[str, Any]]:
        ferts = self._fert_map()
        benches = {int(b["id"]): b for b in self.tables["price_benchmarks"]}
        rows = sorted(
            self.tables["price_records"],
            key=lambda r: (r.get("fertilizer_id", 0), r.get("benchmark_id", 0), str(r.get("price_date", ""))),
        )

        out: list[dict[str, Any]] = []
        history_by_series: dict[tuple[int, int], list[float]] = {}
        for r in rows:
            fid = int(r["fertilizer_id"])
            bid = int(r["benchmark_id"])
            b_obj = benches.get(bid, {})
            val = float(
                r["standard_price_usd_per_mt"]
                if r.get("standard_price_usd_per_mt") is not None
                else r["original_price"]
            )
            hist = history_by_series.setdefault((fid, bid), [])
            prev_val = hist[-1] if hist else None
            mom_pct = ((val - prev_val) / prev_val * 100.0) if (prev_val and prev_val > 0) else None
            hist.append(val)
            window3 = hist[-3:]
            ma3 = sum(window3) / len(window3)

            out.append({
                "fertilizer_id": fid,
                "fertilizer_name": ferts.get(fid, {}).get("canonical_name", f"ID {fid}"),
                "benchmark_id": bid,
                "benchmark_name": b_obj.get("name", f"Benchmark {bid}"),
                "incoterm": b_obj.get("incoterm", "FOB"),
                "hub_port_name": b_obj.get("hub_port_name", "Global"),
                "price_date": r["price_date"],
                "frequency": r.get("frequency", "MONTHLY"),
                "price_type": r.get("price_type", "BENCHMARK"),
                "original_price": r.get("original_price"),
                "original_unit_code": r.get("original_unit_code", "MT"),
                "standard_price_usd_per_mt": r.get("standard_price_usd_per_mt"),
                "prev_price_usd_per_mt": prev_val,
                "month_over_month_pct_change": mom_pct,
                "moving_avg_3m_usd": ma3,
                "source_id": r.get("source_id"),
            })
        return out

    def _view_data_consistency_matrix(self) -> list[dict[str, Any]]:
        from app.domain.analytics.market_rules import compute_consistency_matrix

        fert_map = {int(f["id"]): f["canonical_name"] for f in self.tables["fertilizers"]}
        df = compute_consistency_matrix(
            self.tables["trade_records"],
            self.tables["production_records"],
            self.tables["price_records"],
            fert_map,
        )
        return df.to_dict(orient="records") if not df.empty else []
