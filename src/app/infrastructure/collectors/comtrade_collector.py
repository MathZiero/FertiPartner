"""Coletor de fluxos de comércio bilateral global de fertilizantes (UN Comtrade).

Suporta descoberta dinâmica de fertilizantes via banco de dados, filtragem estrita de totais
bilaterais (partner2Code=0, motCode=0, customsCode=C00), agregação por soma sem sobrescrita
e controle de orçamento de requisições para respeitar a cota diária da API da ONU.
"""

from __future__ import annotations

import logging
import os
from typing import Any, cast
from supabase import Client
from app.infrastructure.collectors.base import BaseCollector
from app.infrastructure.http import ResilientHttpClient

logger = logging.getLogger(__name__)

COMTRADE_DATA_URL = "https://comtradeapi.un.org/data/v1/get/C/A/HS"
COMTRADE_PREVIEW_URL = "https://comtradeapi.un.org/public/v1/preview/C/A/HS"
COMTRADE_REFERENCE_URL = "https://comtradeapi.un.org/files/v1/app/reference/partnerAreas.json"
COMTRADE_SOURCE_ID = 3  # UN_COMTRADE in data_sources

# Mapeamento canônico padrão (usado como fallback seguro se o banco estiver indisponível)
DEFAULT_HS_FERTILIZER_MAP: dict[str, int] = {
    "310210": 1,   # Ureia
    "310540": 2,   # MAP
    "310520": 2,   # MAP / NPK
    "310530": 3,   # DAP
    "310420": 4,   # Cloreto de Potássio (KCl / MOP)
    "281410": 5,   # Amônia Anidra
    "310230": 6,   # Nitrato de Amônio
    "310221": 7,   # Sulfato de Amônio
    "310319": 8,   # Superfosfato Simples (SSP)
    "310311": 9,   # Superfosfato Triplo (TSP)
    "251010": 10,  # Rocha Fosfática Concentrada
    "251020": 10,  # Rocha Fosfática Descalcificada
    "310430": 11,  # Sulfato de Potássio (SOP)
    "250300": 12,  # Enxofre Elementar
}

# Mapeamento M49 (incluindo códigos históricos da UN Comtrade) -> (ISO2, ISO3, Nome)
M49_ISO_FALLBACK: dict[int, tuple[str, str, str]] = {
    12: ("DZ", "DZA", "Argélia"),
    32: ("AR", "ARG", "Argentina"),
    36: ("AU", "AUS", "Austrália"),
    40: ("AT", "AUT", "Áustria"),
    48: ("BH", "BHR", "Bahrein"),
    50: ("BD", "BGD", "Bangladesh"),
    56: ("BE", "BEL", "Bélgica"),
    68: ("BO", "BOL", "Bolívia"),
    76: ("BR", "BRA", "Brasil"),
    100: ("BG", "BGR", "Bulgária"),
    112: ("BY", "BLR", "Belarus"),
    124: ("CA", "CAN", "Canadá"),
    152: ("CL", "CHL", "Chile"),
    156: ("CN", "CHN", "China"),
    170: ("CO", "COL", "Colômbia"),
    203: ("CZ", "CZE", "República Tcheca"),
    208: ("DK", "DNK", "Dinamarca"),
    218: ("EC", "ECU", "Equador"),
    233: ("EE", "EST", "Estônia"),
    246: ("FI", "FIN", "Finlândia"),
    250: ("FR", "FRA", "França"),
    251: ("FR", "FRA", "França"),
    276: ("DE", "DEU", "Alemanha"),
    300: ("GR", "GRC", "Grécia"),
    344: ("HK", "HKG", "Hong Kong"),
    348: ("HU", "HUN", "Hungria"),
    356: ("IN", "IND", "Índia"),
    360: ("ID", "IDN", "Indonésia"),
    364: ("IR", "IRN", "Irã"),
    368: ("IQ", "IRQ", "Iraque"),
    372: ("IE", "IRL", "Irlanda"),
    376: ("IL", "ISR", "Israel"),
    380: ("IT", "ITA", "Itália"),
    381: ("IT", "ITA", "Itália"),
    392: ("JP", "JPN", "Japão"),
    398: ("KZ", "KAZ", "Cazaquistão"),
    400: ("JO", "JOR", "Jordânia"),
    410: ("KR", "KOR", "Coreia do Sul"),
    414: ("KW", "KWT", "Kuwait"),
    428: ("LV", "LVA", "Letônia"),
    434: ("LY", "LBY", "Líbia"),
    440: ("LT", "LTU", "Lituânia"),
    458: ("MY", "MYS", "Malásia"),
    484: ("MX", "MEX", "México"),
    504: ("MA", "MAR", "Marrocos"),
    512: ("OM", "OMN", "Omã"),
    528: ("NL", "NLD", "Países Baixos"),
    554: ("NZ", "NZL", "Nova Zelândia"),
    566: ("NG", "NGA", "Nigéria"),
    578: ("NO", "NOR", "Noruega"),
    579: ("NO", "NOR", "Noruega"),
    586: ("PK", "PAK", "Paquistão"),
    600: ("PY", "PRY", "Paraguai"),
    604: ("PE", "PER", "Peru"),
    608: ("PH", "PHL", "Filipinas"),
    616: ("PL", "POL", "Polônia"),
    620: ("PT", "PRT", "Portugal"),
    634: ("QA", "QAT", "Catar"),
    642: ("RO", "ROU", "Romênia"),
    643: ("RU", "RUS", "Rússia"),
    682: ("SA", "SAU", "Arábia Saudita"),
    686: ("SN", "SEN", "Senegal"),
    699: ("IN", "IND", "Índia"),
    702: ("SG", "SGP", "Singapura"),
    704: ("VN", "VNM", "Vietnã"),
    710: ("ZA", "ZAF", "África do Sul"),
    724: ("ES", "ESP", "Espanha"),
    752: ("SE", "SWE", "Suécia"),
    756: ("CH", "CHE", "Suíça"),
    757: ("CH", "CHE", "Suíça"),
    764: ("TH", "THA", "Tailândia"),
    768: ("TG", "TGO", "Togo"),
    780: ("TT", "TTO", "Trinidad e Tobago"),
    784: ("AE", "ARE", "Emirados Árabes Unidos"),
    788: ("TN", "TUN", "Tunísia"),
    792: ("TR", "TUR", "Turquia"),
    795: ("TM", "TKM", "Turcomenistão"),
    804: ("UA", "UKR", "Ucrânia"),
    818: ("EG", "EGY", "Egito"),
    826: ("GB", "GBR", "Reino Unido"),
    840: ("US", "USA", "Estados Unidos"),
    842: ("US", "USA", "Estados Unidos"),
    858: ("UY", "URY", "Uruguai"),
    860: ("UZ", "UZB", "Uzbequistão"),
    862: ("VE", "VEN", "Venezuela"),
}


class UNComtradeCollector(BaseCollector):
    """Ingestion collector for UN Comtrade global trade records with dynamic Top Traders discovery."""

    def __init__(
        self,
        api_key: str | None = None,
        supabase_client: Client | None = None,
        http_client: ResilientHttpClient | None = None,
    ) -> None:
        super().__init__(
            supabase_client=supabase_client,
            http_client=http_client or ResilientHttpClient(min_interval_seconds=1.5),
            source_id=COMTRADE_SOURCE_ID,
        )
        resolved_key = api_key or os.environ.get("COMTRADE_API_KEY")
        if not resolved_key:
            raise ValueError("COMTRADE_API_KEY must be provided or configured in .env")
        self.api_key: str = resolved_key

        self._countries_by_numeric: dict[int, int | None] = {}
        self._countries_by_iso2: dict[str, int] = {}
        self._partner_areas_ref: dict[int, dict[str, Any]] | None = None
        self.hs_fertilizer_map: dict[str, int] = {}
        self.requests_made: int = 0

        self._load_numeric_codes()
        self._load_fertilizer_classifications()

    def _load_numeric_codes(self) -> None:
        """Cache numeric country codes (M49/UN) and ISO2 from database."""
        try:
            res = self.supabase.table("countries").select("id, numeric_code, iso2").execute()
            rows = cast(list[dict[str, Any]], res.data)
            if rows:
                for c in rows:
                    cid = int(c["id"])
                    num = c.get("numeric_code")
                    if num is not None:
                        self._countries_by_numeric[int(num)] = cid
                    iso2 = c.get("iso2")
                    if iso2:
                        self._countries_by_iso2[str(iso2).upper()] = cid
        except Exception as exc:
            logger.warning("Failed to load numeric country codes: %s", exc)

    def _load_fertilizer_classifications(self) -> None:
        """Carrega mapeamento dinâmico de códigos HS6 a partir da tabela fertilizer_classifications."""
        self.hs_fertilizer_map = dict(DEFAULT_HS_FERTILIZER_MAP)
        try:
            res = (
                self.supabase.table("fertilizer_classifications")
                .select("fertilizer_id, classification_code")
                .eq("classification_system", "HS6")
                .execute()
            )
            rows = cast(list[dict[str, Any]], res.data)
            if rows:
                for row in rows:
                    code = str(row.get("classification_code", "")).strip()
                    fert_id = row.get("fertilizer_id")
                    if code and fert_id:
                        self.hs_fertilizer_map[code] = int(fert_id)
                logger.info("Loaded %d dynamic HS6 classifications from database.", len(rows))
        except Exception as exc:
            logger.warning("Failed to load fertilizer classifications from database, using defaults: %s", exc)

    def _load_partner_areas_reference(self) -> dict[int, dict[str, Any]]:
        """Carrega a base de referência M49 da ONU para auto-cadastro de países."""
        if self._partner_areas_ref is not None:
            return self._partner_areas_ref

        ref_map: dict[int, dict[str, Any]] = {}
        try:
            resp = self.http.get(COMTRADE_REFERENCE_URL)
            if resp.status_code == 200:
                data = resp.json().get("results", [])
                for item in data:
                    pid = item.get("id") or item.get("PartnerCode")
                    if pid is not None and str(pid).isdigit() and not item.get("isGroup", False):
                        ref_map[int(pid)] = item
                logger.info("Loaded %d reference countries from UN Comtrade partnerAreas.", len(ref_map))
        except Exception as exc:
            logger.warning("Could not fetch UN partnerAreas reference: %s", exc)

        self._partner_areas_ref = ref_map
        return ref_map

    def _ensure_country_exists(self, numeric_code: int) -> int | None:
        """Verifica se o país existe no banco ou insere com códigos ISO2/ISO3 reais (nunca colidentes)."""
        if numeric_code in self._countries_by_numeric:
            return self._countries_by_numeric[numeric_code]

        iso2: str | None = None
        iso3: str | None = None
        name: str | None = None

        if numeric_code in M49_ISO_FALLBACK:
            iso2, iso3, name = M49_ISO_FALLBACK[numeric_code]
        else:
            ref_areas = self._load_partner_areas_reference()
            ref = ref_areas.get(numeric_code, {})
            raw_iso2 = str(ref.get("PartnerCodeIsoAlpha2") or ref.get("iso2") or "").strip().upper()
            raw_iso3 = str(ref.get("PartnerCodeIsoAlpha3") or ref.get("iso3") or "").strip().upper()
            if len(raw_iso2) == 2 and raw_iso2.isalpha() and len(raw_iso3) == 3 and raw_iso3.isalpha():
                iso2 = raw_iso2
                iso3 = raw_iso3
                name = str(ref.get("PartnerDesc") or ref.get("text") or f"Country {numeric_code}").strip()

        # Áreas especiais da ONU sem ISO2/ISO3 válidos (ex.: 899 "Areas, nes") são ignoradas com segurança
        if not iso2 or not iso3:
            logger.debug("UN Comtrade M49=%d sem código ISO2/ISO3 válido; ignorando área especial.", numeric_code)
            self._countries_by_numeric[numeric_code] = None
            return None

        if iso2 in self._countries_by_iso2:
            cid = self._countries_by_iso2[iso2]
            self._countries_by_numeric[numeric_code] = cid
            return cid

        try:
            res = (
                self.supabase.table("countries")
                .insert({
                    "numeric_code": int(numeric_code),
                    "iso2": iso2,
                    "iso3": iso3,
                    "name": name or f"Country {numeric_code}",
                    "region_id": 1,
                })
                .execute()
            )
            rows = cast(list[dict[str, Any]], res.data)
            if rows:
                new_id = int(rows[0]["id"])
                self._countries_by_numeric[numeric_code] = new_id
                self._countries_by_iso2[iso2] = new_id
                logger.info("Auto-registered country ID=%d: %s (%s, M49=%d)", new_id, name, iso2, numeric_code)
                return new_id
        except Exception as exc:
            logger.debug("Country insertion ignored/conflict for M49=%d (%s): %s", numeric_code, iso2, exc)
            try:
                check_res = (
                    self.supabase.table("countries")
                    .select("id, numeric_code, iso2")
                    .or_(f"numeric_code.eq.{numeric_code},iso2.eq.{iso2}")
                    .execute()
                )
                c_rows = cast(list[dict[str, Any]], check_res.data)
                if c_rows:
                    new_id = int(c_rows[0]["id"])
                    self._countries_by_numeric[numeric_code] = new_id
                    self._countries_by_iso2[iso2] = new_id
                    return new_id
            except Exception as search_exc:
                logger.debug("Fallback query failed for country M49=%d: %s", numeric_code, search_exc)

        self._countries_by_numeric[numeric_code] = None
        return None

    @staticmethod
    def _is_total_trade_item(item: dict[str, Any]) -> bool:
        """Retorna True apenas para linhas consolidadas (sem desagregação de modal/aduana/2º parceiro)."""
        p2 = item.get("partner2Code")
        if p2 is not None and str(p2).strip() not in ("", "0"):
            return False
        mot = item.get("motCode")
        if mot is not None and str(mot).strip() not in ("", "0"):
            return False
        customs = item.get("customsCode")
        if customs is not None and str(customs).strip().upper() not in ("", "C00"):
            return False
        return True

    @staticmethod
    def _aggregate_trade_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Agrega linhas pela chave natural 4NF somando volumes e valores (evita sobrescrita silenciosa)."""
        unique_rows: dict[tuple, dict[str, Any]] = {}
        for r in rows:
            key = (
                r["fertilizer_id"],
                r["flow_type"],
                r["exporter_country_id"],
                r["importer_country_id"],
                r["period_start_date"],
                r["period_type"],
                r["source_id"],
            )
            if key not in unique_rows:
                unique_rows[key] = dict(r)
            else:
                acc = unique_rows[key]
                acc["original_quantity"] = float(acc.get("original_quantity") or 0.0) + float(r.get("original_quantity") or 0.0)
                acc["standard_quantity_mt"] = round(
                    float(acc.get("standard_quantity_mt") or 0.0) + float(r.get("standard_quantity_mt") or 0.0), 4
                )
                acc["original_value"] = float(acc.get("original_value") or 0.0) + float(r.get("original_value") or 0.0)
                acc["standard_value_usd"] = round(
                    float(acc.get("standard_value_usd") or 0.0) + float(r.get("standard_value_usd") or 0.0), 4
                )
        return list(unique_rows.values())

    def _fetch_comtrade(self, params: dict[str, str], headers: dict[str, str]) -> tuple[str, list[dict[str, Any]]]:
        """Executa chamada à API UN Comtrade contabilizando no orçamento de requisições."""
        endpoint = COMTRADE_DATA_URL
        self.requests_made += 1
        response = self.http.get(endpoint, headers=headers, params=params)
        if response.status_code != 200:
            logger.warning("Data endpoint failed with %d, falling back to preview", response.status_code)
            endpoint = COMTRADE_PREVIEW_URL
            self.requests_made += 1
            response = self.http.get(endpoint, headers=headers, params=params)
        data = response.json()
        return endpoint, data.get("data", [])

    def discover_top_traders(
        self,
        cmd_code: str,
        period: int = 2023,
        top_n: int = 10,
    ) -> dict[str, list[dict[str, Any]]]:
        """Descobre os Top N países exportadores e Top N importadores para um código HS na ONU."""
        headers = {"Ocp-Apim-Subscription-Key": self.api_key}
        params = {
            "period": str(period),
            "cmdCode": str(cmd_code),
            "partnerCode": "0",
            "partner2Code": "0",
            "motCode": "0",
            "customsCode": "C00",
        }

        _, items = self._fetch_comtrade(params=params, headers=headers)

        imports: dict[int, dict[str, Any]] = {}
        exports: dict[int, dict[str, Any]] = {}

        for item in items:
            if not self._is_total_trade_item(item):
                continue
            rep = item.get("reporterCode")
            if not rep or int(rep) == 0:
                continue

            rep_int = int(rep)
            flow = str(item.get("flowCode", "")).upper()
            qty = float(item.get("netWgt") or 0.0)
            val = float(item.get("primaryValue") or 0.0)
            qty_mt = qty / 1000.0

            if flow == "M":
                if rep_int not in imports:
                    imports[rep_int] = {"reporterCode": rep_int, "qty_mt": 0.0, "val_usd": 0.0}
                imports[rep_int]["qty_mt"] += qty_mt
                imports[rep_int]["val_usd"] += val
            elif flow == "X":
                if rep_int not in exports:
                    exports[rep_int] = {"reporterCode": rep_int, "qty_mt": 0.0, "val_usd": 0.0}
                exports[rep_int]["qty_mt"] += qty_mt
                exports[rep_int]["val_usd"] += val

        top_importers = sorted(imports.values(), key=lambda x: x["qty_mt"], reverse=True)[:top_n]
        top_exporters = sorted(exports.values(), key=lambda x: x["qty_mt"], reverse=True)[:top_n]

        logger.info(
            "Discovered %d top importers and %d top exporters for HS %s (year %d)",
            len(top_importers),
            len(top_exporters),
            cmd_code,
            period,
        )
        return {"importers": top_importers, "exporters": top_exporters}

    def run_auto_top_flows(
        self,
        period: int = 2023,
        top_n: int = 10,
        cmd_codes: list[str] | None = None,
        max_requests: int | None = None,
    ) -> dict[str, Any]:
        """Executa a descoberta automática de Top traders e coleta de fluxos bilaterais respeitando o orçamento."""
        commodities = cmd_codes or list(self.hs_fertilizer_map.keys())
        start_req_count = self.requests_made

        def _budget_remaining() -> bool:
            if max_requests is None:
                return True
            return (self.requests_made - start_req_count) < max_requests

        run_id = self.start_collection_run(
            trigger_type="AUTOMATIC",
            metadata={
                "mode": "auto_top_traders",
                "period": period,
                "top_n": top_n,
                "commodities": commodities,
                "max_requests": max_requests,
            },
        )

        headers = {"Ocp-Apim-Subscription-Key": self.api_key}
        total_fetched = 0
        total_inserted = 0

        try:
            # Agrupa códigos HS por fertilizante para somar corretamente produtos com múltiplos HS6 (ex: MAP, Rocha)
            cmds_by_fert: dict[int, list[str]] = {}
            for cmd in commodities:
                fid = self.hs_fertilizer_map.get(cmd)
                if fid:
                    cmds_by_fert.setdefault(fid, []).append(cmd)

            for fert_id, fert_cmds in cmds_by_fert.items():
                if not _budget_remaining():
                    logger.info("Orçamento de requisições UN Comtrade atingido (%s). Encerrando lote.", max_requests)
                    break

                fert_rows: list[dict[str, Any]] = []

                for cmd in fert_cmds:
                    if not _budget_remaining():
                        break

                    logger.info("=== Processando descoberta de Top %d para Fertilizante ID=%d (HS %s) ===", top_n, fert_id, cmd)
                    top_traders = self.discover_top_traders(cmd_code=cmd, period=period, top_n=top_n)

                    target_reporters = {76}  # Brasil sempre monitorado
                    for imp in top_traders["importers"]:
                        target_reporters.add(imp["reporterCode"])
                    for exp in top_traders["exporters"]:
                        target_reporters.add(exp["reporterCode"])

                    logger.info(
                        "Fertilizante ID=%d: Coletando fluxos bilaterais entre %d países chave",
                        fert_id,
                        len(target_reporters),
                    )

                    for rep_code in sorted(target_reporters):
                        if not _budget_remaining():
                            logger.info("Orçamento de requisições UN Comtrade atingido (%s) durante coleta.", max_requests)
                            break

                        rep_country_id = self._ensure_country_exists(rep_code)
                        if not rep_country_id:
                            logger.warning("Could not resolve reporter code %d, skipping", rep_code)
                            continue

                        params = {
                            "period": str(period),
                            "reporterCode": str(rep_code),
                            "cmdCode": cmd,
                            "partner2Code": "0",
                            "motCode": "0",
                            "customsCode": "C00",
                        }

                        endpoint, items = self._fetch_comtrade(params=params, headers=headers)
                        total_fetched += len(items)

                        if not items:
                            continue

                        compact_items: list[dict[str, Any]] = []
                        rep_rows: list[dict[str, Any]] = []
                        for item in items:
                            if not self._is_total_trade_item(item):
                                continue
                            partner_num = item.get("partnerCode")
                            if not partner_num or int(partner_num) in (0, rep_code):
                                continue

                            partner_country_id = self._ensure_country_exists(int(partner_num))
                            if not partner_country_id:
                                continue

                            flow_code = str(item.get("flowCode", "")).upper()
                            if flow_code == "M":
                                flow_type = "IMPORT"
                                exporter_id = partner_country_id
                                importer_id = rep_country_id
                            elif flow_code == "X":
                                flow_type = "EXPORT"
                                exporter_id = rep_country_id
                                importer_id = partner_country_id
                            else:
                                continue

                            if exporter_id == importer_id:
                                continue

                            val_usd = float(item.get("primaryValue") or 0.0)
                            net_wgt_kg = float(item.get("netWgt") or 0.0)
                            mt_val = round(net_wgt_kg / 1000.0, 4)

                            compact_items.append({
                                "period": item.get("period"),
                                "reporterCode": rep_code,
                                "partnerCode": int(partner_num),
                                "cmdCode": cmd,
                                "flowCode": flow_code,
                                "netWgt": net_wgt_kg,
                                "primaryValue": val_usd,
                            })
                            rep_rows.append({
                                "fertilizer_id": fert_id,
                                "flow_type": flow_type,
                                "exporter_country_id": exporter_id,
                                "importer_country_id": importer_id,
                                "period_start_date": f"{period}-01-01",
                                "period_end_date": f"{period}-12-31",
                                "period_type": "YEAR",
                                "original_quantity": net_wgt_kg,
                                "original_unit_code": "KG",
                                "standard_quantity_mt": mt_val,
                                "original_value": val_usd,
                                "currency_code": "USD",
                                "standard_value_usd": val_usd,
                                "incoterm": "FOB" if flow_type == "EXPORT" else "CIF",
                                "source_id": self.source_id,
                            })

                        if rep_rows:
                            raw_id = self.store_raw_payload(
                                endpoint_url=f"{endpoint}?period={period}&reporterCode={rep_code}&cmdCode={cmd}",
                                payload_data={"data": compact_items, "count": len(compact_items)},
                                collection_run_id=run_id,
                                reference_date=f"{period}-12-31",
                            )
                            for r in rep_rows:
                                r["raw_data_id"] = raw_id
                            fert_rows.extend(rep_rows)

                if fert_rows:
                    deduped_list = self._aggregate_trade_rows(fert_rows)
                    chunk_size = 200
                    for i in range(0, len(deduped_list), chunk_size):
                        batch = deduped_list[i : i + chunk_size]
                        res = (
                            self.supabase.table("trade_records")
                            .upsert(
                                batch,
                                on_conflict="fertilizer_id, flow_type, exporter_country_id, importer_country_id, period_start_date, period_type, source_id",
                            )
                            .execute()
                        )
                        total_inserted += len(res.data) if res.data else len(batch)

            reqs_used = self.requests_made - start_req_count
            self.finish_collection_run(
                run_id=run_id,
                records_fetched=total_fetched,
                records_inserted=total_inserted,
                status="SUCCESS",
            )
            return {
                "status": "SUCCESS",
                "run_id": run_id,
                "records_fetched": total_fetched,
                "records_inserted": total_inserted,
                "requests_made": reqs_used,
            }

        except Exception as exc:
            logger.exception("Error in auto top trade flows collection: %s", exc)
            self.finish_collection_run(
                run_id=run_id,
                records_fetched=total_fetched,
                records_inserted=total_inserted,
                status="FAILED",
                error_message=str(exc),
            )
            raise

    def run(
        self,
        period: int = 2023,
        reporter_codes: list[int] | None = None,
        cmd_codes: list[str] | None = None,
        max_requests: int | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Execute UN Comtrade collection for fertilizers with explicit reporter codes."""
        reporters = reporter_codes or [76]  # Brazil
        commodities = cmd_codes or list(self.hs_fertilizer_map.keys())
        start_req_count = self.requests_made

        def _budget_remaining() -> bool:
            if max_requests is None:
                return True
            return (self.requests_made - start_req_count) < max_requests

        run_id = self.start_collection_run(
            trigger_type="MANUAL",
            metadata={"period": period, "reporters": reporters, "commodities": commodities},
        )

        headers = {"Ocp-Apim-Subscription-Key": self.api_key}
        total_fetched = 0
        total_inserted = 0

        try:
            all_rows: list[dict[str, Any]] = []

            for rep_code in reporters:
                if not _budget_remaining():
                    break
                rep_country_id = self._ensure_country_exists(rep_code)
                if not rep_country_id:
                    logger.warning("Reporter code %d could not be resolved. Skipping.", rep_code)
                    continue

                for cmd in commodities:
                    if not _budget_remaining():
                        break
                    fert_id = self.hs_fertilizer_map.get(cmd)
                    if not fert_id:
                        continue

                    logger.info("Fetching UN Comtrade for reporter=%d, cmd=%s, period=%d...", rep_code, cmd, period)
                    params = {
                        "period": str(period),
                        "reporterCode": str(rep_code),
                        "cmdCode": cmd,
                        "partner2Code": "0",
                        "motCode": "0",
                        "customsCode": "C00",
                    }

                    endpoint, items = self._fetch_comtrade(params=params, headers=headers)
                    total_fetched += len(items)

                    if not items:
                        continue

                    compact_items: list[dict[str, Any]] = []
                    rows_to_insert: list[dict[str, Any]] = []
                    for item in items:
                        if not self._is_total_trade_item(item):
                            continue
                        partner_num = item.get("partnerCode")
                        if not partner_num or int(partner_num) in (0, rep_code):
                            continue

                        partner_country_id = self._ensure_country_exists(int(partner_num))
                        if not partner_country_id:
                            continue

                        flow_code = str(item.get("flowCode", "")).upper()
                        if flow_code == "M":
                            flow_type = "IMPORT"
                            exporter_id = partner_country_id
                            importer_id = rep_country_id
                        elif flow_code == "X":
                            flow_type = "EXPORT"
                            exporter_id = rep_country_id
                            importer_id = partner_country_id
                        else:
                            continue

                        if exporter_id == importer_id:
                            continue

                        val_usd = float(item.get("primaryValue") or 0.0)
                        net_wgt_kg = float(item.get("netWgt") or 0.0)
                        mt_val = round(net_wgt_kg / 1000.0, 4)

                        compact_items.append({
                            "period": item.get("period"),
                            "reporterCode": rep_code,
                            "partnerCode": int(partner_num),
                            "cmdCode": cmd,
                            "flowCode": flow_code,
                            "netWgt": net_wgt_kg,
                            "primaryValue": val_usd,
                        })
                        rows_to_insert.append({
                            "fertilizer_id": fert_id,
                            "flow_type": flow_type,
                            "exporter_country_id": exporter_id,
                            "importer_country_id": importer_id,
                            "period_start_date": f"{period}-01-01",
                            "period_end_date": f"{period}-12-31",
                            "period_type": "YEAR",
                            "original_quantity": net_wgt_kg,
                            "original_unit_code": "KG",
                            "standard_quantity_mt": mt_val,
                            "original_value": val_usd,
                            "currency_code": "USD",
                            "standard_value_usd": val_usd,
                            "incoterm": "FOB" if flow_type == "EXPORT" else "CIF",
                            "source_id": self.source_id,
                        })

                    if rows_to_insert:
                        raw_id = self.store_raw_payload(
                            endpoint_url=f"{endpoint}?period={period}&reporterCode={rep_code}&cmdCode={cmd}",
                            payload_data={"data": compact_items, "count": len(compact_items)},
                            collection_run_id=run_id,
                            reference_date=f"{period}-12-31",
                        )
                        for r in rows_to_insert:
                            r["raw_data_id"] = raw_id
                        all_rows.extend(rows_to_insert)

            if all_rows:
                deduped_list = self._aggregate_trade_rows(all_rows)
                chunk_size = 200
                for i in range(0, len(deduped_list), chunk_size):
                    batch = deduped_list[i : i + chunk_size]
                    res = (
                        self.supabase.table("trade_records")
                        .upsert(
                            batch,
                            on_conflict="fertilizer_id, flow_type, exporter_country_id, importer_country_id, period_start_date, period_type, source_id",
                        )
                        .execute()
                    )
                    total_inserted += len(res.data) if res.data else len(batch)

            reqs_used = self.requests_made - start_req_count
            self.finish_collection_run(
                run_id=run_id,
                records_fetched=total_fetched,
                records_inserted=total_inserted,
                status="SUCCESS",
            )
            return {
                "status": "SUCCESS",
                "run_id": run_id,
                "records_fetched": total_fetched,
                "records_inserted": total_inserted,
                "requests_made": reqs_used,
            }

        except Exception as exc:
            logger.exception("Error executing UN Comtrade collector: %s", exc)
            self.finish_collection_run(
                run_id=run_id,
                records_fetched=total_fetched,
                records_inserted=total_inserted,
                status="FAILED",
                error_message=str(exc),
            )
            raise
