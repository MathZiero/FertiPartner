"""Registro injetável de ferramentas analíticas de IA (100% desacoplado da camada de apresentação)."""

from __future__ import annotations

from typing import Any
import pandas as pd

from app.application.use_cases.market.market_query_service import MarketQueryService
from app.application.use_cases.news.news_service import NewsQueryService
from app.domain.ai.guardrails import AIGuardrails
from app.domain.ai.ports import MarketDataPort, NewsDataPort
from app.domain.analytics.comparative import compute_hhi_concentration
from app.domain.analytics.market_rules import (
    filter_by_fertilizer,
    find_fertilizer_in_catalog,
)


class ToolRegistry:
    """Despacha ferramentas analíticas conectadas a dados reais via ports de aplicação."""

    def __init__(
        self,
        market_port: MarketDataPort | None = None,
        news_port: NewsDataPort | None = None,
    ) -> None:
        self.market = market_port or MarketQueryService()
        self.news = news_port or NewsQueryService()

    def execute(self, tool_name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        """Executa a ferramenta requisitada com tratamento isolado de exceções."""
        handlers = {
            "get_fertilizer_technical_spec": self._tool_get_fertilizer_technical_spec,
            "get_price_trends": self._tool_get_price_trends,
            "get_trade_and_import_flows": self._tool_get_trade_and_import_flows,
            "get_brazil_supply_balance": self._tool_get_brazil_supply_balance,
            "get_global_production_rankings": self._tool_get_global_production_rankings,
            "get_brazil_uf_distribution": self._tool_get_brazil_uf_distribution,
            "get_data_coverage": self._tool_get_data_coverage,
            "get_recent_news_7d": self._tool_get_recent_news,
            "get_recent_news_180d": self._tool_get_recent_news,
            "get_recent_news_30d": self._tool_get_recent_news,
            "get_recent_news": self._tool_get_recent_news,
            "get_market_sentiment_barometers": self._tool_get_market_sentiment_barometers,
        }
        handler = handlers.get(tool_name)
        if not handler:
            return {"error": f"Ferramenta desconhecida: {tool_name}"}
        try:
            return handler(args or {})
        except Exception as exc:
            return {"error": f"Erro na execução da ferramenta {tool_name}: {str(exc)}"}

    @staticmethod
    def _filter_strict_or_insufficient(
        df: pd.DataFrame,
        fert: dict[str, Any] | None,
        query_name: str,
    ) -> tuple[pd.DataFrame, dict[str, Any] | None]:
        """Aplica filtro estrito sem jamais vazar dados de outro fertilizante."""
        if not fert and not query_name:
            return df, None

        available = (
            sorted(df["fertilizer_name"].dropna().astype(str).unique().tolist())
            if "fertilizer_name" in df.columns
            else []
        )

        if fert is not None:
            canon = str(fert.get("canonical_name", ""))
            fid = fert.get("id")
            filtered = filter_by_fertilizer(df, fertilizer_name=canon, fertilizer_id=fid)
            if filtered.empty:
                filtered = filter_by_fertilizer(df, fertilizer_name=canon, fertilizer_id=None)
            if filtered.empty:
                return pd.DataFrame(), {
                    "status": "insufficient_data",
                    "fertilizer_consulted": canon,
                    "message": f"Dados insuficientes no Supabase para '{canon}'.",
                    "available_fertilizers_with_data": available,
                }
            return filtered, None

        filtered = filter_by_fertilizer(df, fertilizer_name=query_name)
        if filtered.empty:
            return pd.DataFrame(), {
                "status": "insufficient_data",
                "fertilizer_consulted": query_name,
                "message": f"Dados insuficientes no Supabase para '{query_name}'.",
                "available_fertilizers_with_data": available,
            }
        return filtered, None

    def _tool_get_fertilizer_technical_spec(self, args: dict[str, Any]) -> dict[str, Any]:
        fert_name = str(args.get("fertilizer_name", "")).strip()
        fert = find_fertilizer_in_catalog(fert_name)
        if not fert:
            return {
                "status": "not_found",
                "message": f"Fertilizante '{fert_name}' não encontrado no catálogo oficial.",
            }

        return {
            "status": "success",
            "fertilizer_name": fert.get("canonical_name"),
            "category": fert.get("category_name"),
            "chemical_formula": fert.get("chemical_formula"),
            "ncm_code": fert.get("hs_ncm_codes"),
            "cas_number": fert.get("cas_rn"),
            "guarantees": fert.get("typical_nutrients"),
            "physical_properties": fert.get("physical_properties"),
            "agronomic_usage": fert.get("agronomic_usage"),
            "handling_storage": fert.get("handling_storage"),
            "description": fert.get("detailed_description", fert.get("description")),
        }

    def _tool_get_price_trends(self, args: dict[str, Any]) -> dict[str, Any]:
        fert_name = str(args.get("fertilizer_name", "")).strip()
        fert = find_fertilizer_in_catalog(fert_name) if fert_name else None

        df_prices = self.market.get_price_benchmark_trends()
        if df_prices.empty:
            return {
                "status": "insufficient_data",
                "fertilizer_consulted": fert.get("canonical_name") if fert else fert_name,
                "message": f"Sem séries reais de cotações registradas para '{fert_name}'.",
            }

        df_filtered, missing_resp = self._filter_strict_or_insufficient(df_prices, fert, fert_name)
        if missing_resp is not None:
            return missing_resp

        df_work = df_filtered.copy()
        if "price_date" in df_work.columns:
            df_work["_dt_sort"] = pd.to_datetime(df_work["price_date"], errors="coerce")
            df_work = df_work.sort_values(by="_dt_sort", ascending=True)

        # Garante representatividade por benchmark (últimos 4 pontos de cada série)
        if "benchmark_name" in df_work.columns:
            df_recent = df_work.groupby("benchmark_name", group_keys=False).tail(4)
        else:
            df_recent = df_work.tail(8)

        recent_records: list[dict[str, Any]] = []
        for _, row in df_recent.iterrows():
            unit_label = str(row.get("unit_label", "USD/MT"))
            raw_std = row.get("standard_price_usd_per_mt")
            raw_metric = row.get("metric_value", raw_std)
            mom_val = row.get("month_over_month_pct_change")
            recent_records.append({
                "date": str(row.get("price_date", ""))[:10],
                "benchmark": str(row.get("benchmark_name", "")),
                "incoterm": str(row.get("incoterm", "")),
                "unit": unit_label,
                "value": float(raw_metric) if pd.notna(raw_metric) else None,
                "price_usd_per_mt": float(raw_std) if pd.notna(raw_std) else None,
                "mom_pct_change": float(mom_val) if pd.notna(mom_val) else None,
            })

        return {
            "status": "success",
            "fertilizer_consulted": fert.get("canonical_name") if fert else fert_name,
            "total_records": len(df_work),
            "units_present": sorted({r["unit"] for r in recent_records}),
            "recent_prices": recent_records,
        }

    def _tool_get_trade_and_import_flows(self, args: dict[str, Any]) -> dict[str, Any]:
        fert_name = str(args.get("fertilizer_name", "")).strip()
        flow_type = str(args.get("flow_type", "IMPORT") or "IMPORT").strip().upper()
        year_arg = args.get("year")
        fert = find_fertilizer_in_catalog(fert_name) if fert_name else None

        df_trade = self.market.get_bilateral_trade_flows()
        if df_trade.empty:
            return {
                "status": "insufficient_data",
                "message": "Nenhum fluxo comercial real encontrado no Supabase.",
            }

        df_filtered, missing_resp = self._filter_strict_or_insufficient(df_trade, fert, fert_name)
        if missing_resp is not None:
            return missing_resp

        df_work = df_filtered.copy()

        if flow_type in ("IMPORT", "EXPORT") and "flow_type" in df_work.columns:
            flow_mask = df_work["flow_type"].astype(str).str.upper() == flow_type
            if flow_mask.any():
                df_work = df_work[flow_mask]
            else:
                return {
                    "status": "insufficient_data",
                    "fertilizer_consulted": fert.get("canonical_name") if fert else fert_name,
                    "message": f"Sem fluxos reais do tipo '{flow_type}' registrados.",
                }

        available_years = (
            sorted(df_work["trade_year"].dropna().astype(int).unique().tolist(), reverse=True)
            if "trade_year" in df_work.columns
            else []
        )

        target_year = int(year_arg) if year_arg is not None else (available_years[0] if available_years else None)
        if target_year is not None and "trade_year" in df_work.columns:
            df_year = df_work[df_work["trade_year"] == target_year]
            if df_year.empty:
                return {
                    "status": "insufficient_data",
                    "fertilizer_consulted": fert.get("canonical_name") if fert else fert_name,
                    "requested_year": target_year,
                    "available_years": available_years,
                    "message": f"Sem fluxos comerciais para o ano {target_year}.",
                }
            df_work = df_year

        if "total_quantity_mt" in df_work.columns:
            df_work = df_work.sort_values(by="total_quantity_mt", ascending=False)

        top_flows: list[dict[str, Any]] = []
        for _, row in df_work.head(10).iterrows():
            top_flows.append({
                "year": int(row["trade_year"]) if "trade_year" in row and pd.notna(row["trade_year"]) else None,
                "flow_type": str(row.get("flow_type", flow_type)),
                "fertilizer": str(row.get("fertilizer_name", "")),
                "exporter": str(row.get("exporter_country", "")),
                "importer": str(row.get("importer_country", "")),
                "volume_mt": float(row["total_quantity_mt"]) if pd.notna(row.get("total_quantity_mt")) else None,
                "value_usd": float(row["total_value_usd"]) if pd.notna(row.get("total_value_usd")) else None,
                "avg_usd_mt": float(row["avg_usd_per_mt"]) if pd.notna(row.get("avg_usd_per_mt")) else None,
            })

        return {
            "status": "success",
            "fertilizer_consulted": fert.get("canonical_name") if fert else fert_name,
            "year_used": target_year,
            "available_years": available_years,
            "flow_type": flow_type,
            "total_volume_mt": float(df_work["total_quantity_mt"].fillna(0).sum()) if "total_quantity_mt" in df_work.columns else None,
            "top_trade_flows": top_flows,
        }

    def _tool_get_brazil_supply_balance(self, args: dict[str, Any]) -> dict[str, Any]:
        fert_name = str(args.get("fertilizer_name", "") or "").strip()
        fert = find_fertilizer_in_catalog(fert_name) if fert_name else None

        df_dep = self.market.get_brazil_external_dependency()
        if df_dep.empty:
            return {
                "status": "insufficient_data",
                "message": "Dados reais de balanço nacional brasileiro não disponíveis no Supabase.",
            }

        df_filtered, missing_resp = self._filter_strict_or_insufficient(df_dep, fert, fert_name)
        if missing_resp is not None:
            return missing_resp

        df_work = df_filtered.copy()
        if "ref_year" in df_work.columns:
            df_work = df_work.sort_values(by="ref_year", ascending=False)

        balances: list[dict[str, Any]] = []
        for _, row in df_work.head(12).iterrows():
            app_cons = row.get("apparent_consumption_mt")
            nat_prod = row.get("national_production_mt")
            tot_imp = row.get("total_imports_mt")
            ext_dep = row.get("external_dependency_pct")
            balances.append({
                "fertilizer": str(row.get("fertilizer_name", "")),
                "year": int(row["ref_year"]) if pd.notna(row.get("ref_year")) else None,
                "data_status": str(row.get("data_status", "CONSOLIDATED" if pd.notna(nat_prod) else "PENDING_PRODUCTION")),
                "apparent_consumption_mt": float(app_cons) if pd.notna(app_cons) else None,
                "national_production_mt": float(nat_prod) if pd.notna(nat_prod) else None,
                "total_imports_mt": float(tot_imp) if pd.notna(tot_imp) else None,
                "external_dependency_pct": float(ext_dep) if pd.notna(ext_dep) else None,
            })

        return {
            "status": "success",
            "brazil_balances": balances,
        }

    def _tool_get_global_production_rankings(self, args: dict[str, Any]) -> dict[str, Any]:
        fert_name = str(args.get("fertilizer_name", "")).strip()
        year_arg = args.get("year")
        fert = find_fertilizer_in_catalog(fert_name) if fert_name else None

        df_prod = self.market.get_global_production_rankings()
        if df_prod.empty:
            return {
                "status": "insufficient_data",
                "message": "Ainda não há registros reais de produção global no Supabase.",
            }

        df_filtered, missing_resp = self._filter_strict_or_insufficient(df_prod, fert, fert_name)
        if missing_resp is not None:
            return missing_resp

        available_years = sorted(df_filtered["production_year"].dropna().astype(int).unique().tolist(), reverse=True)
        target_year = int(year_arg) if year_arg is not None else available_years[0]
        df_y = df_filtered[df_filtered["production_year"] == target_year].sort_values(
            by="standard_quantity_mt", ascending=False
        )
        if df_y.empty:
            return {
                "status": "insufficient_data",
                "fertilizer_consulted": fert.get("canonical_name") if fert else fert_name,
                "requested_year": target_year,
                "available_years": available_years,
                "message": f"Sem registros de produção para o ano {target_year}.",
            }

        fert_col_name = str(df_y["fertilizer_name"].iloc[0])
        hhi_info = compute_hhi_concentration(df_filtered, fert_col_name, year=target_year)

        rankings = [
            {
                "rank": int(row["rank_position"]) if pd.notna(row.get("rank_position")) else idx + 1,
                "country": str(row.get("country_name", "")),
                "quantity_mt": float(row["standard_quantity_mt"]) if pd.notna(row.get("standard_quantity_mt")) else None,
                "market_share_pct": float(row["global_market_share_pct"]) if pd.notna(row.get("global_market_share_pct")) else None,
            }
            for idx, (_, row) in enumerate(df_y.head(10).iterrows())
        ]

        return {
            "status": "success",
            "fertilizer_consulted": fert_col_name,
            "year": target_year,
            "available_years": available_years,
            "hhi_score": round(hhi_info["hhi_score"], 1) if hhi_info else None,
            "hhi_classification": hhi_info["hhi_class"] if hhi_info else None,
            "rankings": rankings,
        }

    def _tool_get_brazil_uf_distribution(self, args: dict[str, Any]) -> dict[str, Any]:
        top_n = max(1, min(27, int(args.get("top_n", 10) or 10)))
        df_uf = self.market.get_brazil_uf_distribution()
        if df_uf.empty:
            return {
                "status": "insufficient_data",
                "message": "Sem registros reais por UF disponíveis em brazil_trade_details.",
            }

        items = []
        for _, row in df_uf.head(top_n).iterrows():
            qty = row.get("quantity_mt")
            items.append({
                "uf": str(row.get("uf", "")),
                "state_name": str(row.get("state_name", "")),
                "share_pct": round(float(row["share_pct"]), 2) if pd.notna(row.get("share_pct")) else None,
                "quantity_mt": float(qty) if pd.notna(qty) else None,
                "records": int(row["records"]) if pd.notna(row.get("records")) else None,
            })

        return {
            "status": "success",
            "total_states": len(df_uf),
            "uf_distribution": items,
        }

    def _tool_get_data_coverage(self, args: dict[str, Any]) -> dict[str, Any]:
        summary = self.market.get_database_coverage_summary()
        return {
            "status": "success",
            **summary,
        }

    def _tool_get_recent_news(self, args: dict[str, Any]) -> dict[str, Any]:
        df_news = self.news.fetch_fertilizer_news()
        if df_news.empty:
            return {
                "status": "no_news",
                "message": "Nenhuma notícia real capturada no feed RSS no momento.",
            }

        topic_filter = args.get("topic")
        nutrient_filter = args.get("nutrient")
        days_arg = args.get("days")
        max_days = int(days_arg) if days_arg is not None else None

        df_filtered = self.news.filter_news(
            df_news,
            topic=topic_filter,
            nutrient=nutrient_filter,
            max_days=max_days,
        )

        recent_items: list[dict[str, Any]] = []
        for _, row in df_filtered.head(8).iterrows():
            recent_items.append({
                "title": AIGuardrails.sanitize_untrusted_text(str(row.get("title", ""))),
                "source": AIGuardrails.sanitize_untrusted_text(str(row.get("source", ""))),
                "published_at": str(row.get("published_at", "")),
                "published_relative": str(row.get("pub_date_relative", "")),
                "topic": str(row.get("topic", "")),
                "nutrient": str(row.get("nutrient", "")),
                "snippet": AIGuardrails.sanitize_untrusted_text(str(row.get("snippet", ""))[:180]),
            })

        return {
            "status": "success" if recent_items else "no_news",
            "window_days": max_days or 180,
            "total_news_found": len(df_filtered),
            "recent_articles": recent_items,
        }

    def _tool_get_market_sentiment_barometers(self, args: dict[str, Any]) -> dict[str, Any]:
        df_news = self.news.fetch_fertilizer_news()
        sentiments = self.news.analyze_sentiment_by_topic(df_news)

        formatted = [
            {
                "topic": s.get("topic", ""),
                "short_name": s.get("short_name", ""),
                "sentiment_score": s.get("score", ""),
                "classification": s.get("classification", ""),
                "status_label": s.get("status_label", ""),
                "news_analyzed": s.get("news_count", 0),
            }
            for s in sentiments
        ]

        return {
            "status": "success",
            "market_barometers": formatted,
        }
