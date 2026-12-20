"""Coletor de dados de comércio exterior brasileiro (MDIC Comex Stat) para fertilizantes."""

from __future__ import annotations

import calendar
import logging
import unicodedata
from typing import Any, cast
from supabase import Client
from app.infrastructure.collectors.base import BaseCollector
from app.infrastructure.http import ResilientHttpClient

logger = logging.getLogger(__name__)

COMEX_API_URL = "https://api-comexstat.mdic.gov.br/general"
COMEX_IMP_SOURCE_ID = 4  # COMEXSTAT_IMP
COMEX_EXP_SOURCE_ID = 5  # COMEXSTAT_EXP

# Canonical NCM to Fertilizer ID mapping
NCM_FERTILIZER_MAP = {
    "31021010": 1,   # Ureia
    "31054000": 2,   # Fosfato Monoamônico (MAP)
    "31052000": 2,   # MAP / Formulações fosfatadas
    "31053000": 3,   # Fosfato Diamônico (DAP)
    "31042090": 4,   # Cloreto de Potássio (KCl / MOP)
    "28141000": 5,   # Amônia Anidra
    "31023000": 6,   # Nitrato de Amônio
    "31022100": 7,   # Sulfato de Amônio
    "31031900": 8,   # Superfosfato Simples (SSP)
    "31031100": 9,   # Superfosfato Triplo (TSP)
    "25101010": 10,  # Rocha Fosfática Concentrada
    "25102010": 10,  # Rocha Fosfática Descalcificada
    "31043000": 11,  # Sulfato de Potássio (SOP)
    "25030090": 12,  # Enxofre Elementar Pastilhado / Industrial
}

# Brazilian State Name to UF code
UF_MAP = {
    "acre": "AC", "alagoas": "AL", "amapa": "AP", "amazonas": "AM", "bahia": "BA",
    "ceara": "CE", "distrito federal": "DF", "espirito santo": "ES", "goias": "GO",
    "maranhao": "MA", "mato grosso": "MT", "mato grosso do sul": "MS", "minas gerais": "MG",
    "para": "PA", "paraiba": "PB", "parana": "PR", "pernambuco": "PE", "piaui": "PI",
    "rio de janeiro": "RJ", "rio grande do norte": "RN", "rio grande do sul": "RS",
    "rondonia": "RO", "roraima": "RR", "santa catarina": "SC", "sao paulo": "SP",
    "sergipe": "SE", "tocantins": "TO", "nao declarada": "ND", "exterior": "EX",
}

# Mapeamento abrangente de países parceiros do MDIC Comex Stat (normalizados sem acento) para (ISO2, ISO3, M49)
PARTNER_COUNTRIES_MAP: dict[str, tuple[str, str, int]] = {
    # Principais fornecedores de fertilizantes
    "catar": ("QA", "QAT", 634),
    "russia": ("RU", "RUS", 643),
    "federacao russa": ("RU", "RUS", 643),
    "oma": ("OM", "OMN", 512),
    "nigeria": ("NG", "NGA", 566),
    "canada": ("CA", "CAN", 124),
    "egito": ("EG", "EGY", 818),
    "estados unidos": ("US", "USA", 840),
    "marrocos": ("MA", "MAR", 504),
    "china": ("CN", "CHN", 156),
    "belarus": ("BY", "BLR", 112),
    "bielorrussia": ("BY", "BLR", 112),
    "alemanha": ("DE", "DEU", 276),
    "argelia": ("DZ", "DZA", 12),
    "israel": ("IL", "ISR", 376),
    "jordania": ("JO", "JOR", 400),
    "arabia saudita": ("SA", "SAU", 682),
    "trinidad e tobago": ("TT", "TTO", 780),
    "argentina": ("AR", "ARG", 32),
    "emirados arabes unidos": ("AE", "ARE", 784),
    # Europa
    "paises baixos (holanda)": ("NL", "NLD", 528),
    "paises baixos": ("NL", "NLD", 528),
    "holanda": ("NL", "NLD", 528),
    "belgica": ("BE", "BEL", 56),
    "lituania": ("LT", "LTU", 440),
    "letonia": ("LV", "LVA", 428),
    "estonia": ("EE", "EST", 233),
    "finlandia": ("FI", "FIN", 246),
    "noruega": ("NO", "NOR", 578),
    "suecia": ("SE", "SWE", 752),
    "dinamarca": ("DK", "DNK", 208),
    "reino unido": ("GB", "GBR", 826),
    "franca": ("FR", "FRA", 250),
    "espanha": ("ES", "ESP", 724),
    "italia": ("IT", "ITA", 380),
    "portugal": ("PT", "PRT", 620),
    "polonia": ("PL", "POL", 616),
    "suica": ("CH", "CHE", 756),
    "austria": ("AT", "AUT", 40),
    "irlanda": ("IE", "IRL", 372),
    "grecia": ("GR", "GRC", 300),
    "romenia": ("RO", "ROU", 642),
    "bulgaria": ("BG", "BGR", 100),
    "hungria": ("HU", "HUN", 348),
    "republica tcheca": ("CZ", "CZE", 203),
    "tchequia": ("CZ", "CZE", 203),
    "eslovaquia": ("SK", "SVK", 703),
    "eslovenia": ("SI", "SVN", 705),
    "croacia": ("HR", "HRV", 191),
    "servia": ("RS", "SRB", 688),
    "ucrania": ("UA", "UKR", 804),
    "luxemburgo": ("LU", "LUX", 442),
    "islandia": ("IS", "ISL", 352),
    "chipre": ("CY", "CYP", 196),
    "malta": ("MT", "MLT", 470),
    # Oriente Médio e Ásia Central
    "turquia": ("TR", "TUR", 792),
    "ira": ("IR", "IRN", 364),
    "ira, republica islamica do": ("IR", "IRN", 364),
    "iraque": ("IQ", "IRQ", 368),
    "kuwait": ("KW", "KWT", 414),
    "coveite": ("KW", "KWT", 414),
    "bahrein": ("BH", "BHR", 48),
    "barein": ("BH", "BHR", 48),
    "libano": ("LB", "LBN", 422),
    "siria": ("SY", "SYR", 760),
    "iemen": ("YE", "YEM", 887),
    "cazaquistao": ("KZ", "KAZ", 398),
    "uzbequistao": ("UZ", "UZB", 860),
    "turcomenistao": ("TM", "TKM", 795),
    "azerbaijao": ("AZ", "AZE", 31),
    "georgia": ("GE", "GEO", 268),
    "armenia": ("AM", "ARM", 51),
    # Ásia e Oceania
    "india": ("IN", "IND", 356),
    "japao": ("JP", "JPN", 392),
    "coreia do sul": ("KR", "KOR", 410),
    "coreia, republica da": ("KR", "KOR", 410),
    "indonesia": ("ID", "IDN", 360),
    "malasia": ("MY", "MYS", 458),
    "vietna": ("VN", "VNM", 704),
    "tailandia": ("TH", "THA", 764),
    "filipinas": ("PH", "PHL", 608),
    "paquistao": ("PK", "PAK", 586),
    "bangladesh": ("BD", "BGD", 50),
    "singapura": ("SG", "SGP", 702),
    "cingapura": ("SG", "SGP", 702),
    "taiwan (formosa)": ("TW", "TWN", 158),
    "taiwan": ("TW", "TWN", 158),
    "hong kong": ("HK", "HKG", 344),
    "australia": ("AU", "AUS", 36),
    "nova zelandia": ("NZ", "NZL", 554),
    # Américas
    "mexico": ("MX", "MEX", 484),
    "chile": ("CL", "CHL", 152),
    "peru": ("PE", "PER", 604),
    "colombia": ("CO", "COL", 170),
    "equador": ("EC", "ECU", 218),
    "bolivia": ("BO", "BOL", 68),
    "paraguai": ("PY", "PRY", 600),
    "uruguai": ("UY", "URY", 858),
    "venezuela": ("VE", "VEN", 862),
    "guiana": ("GY", "GUY", 328),
    "suriname": ("SR", "SUR", 740),
    "panama": ("PA", "PAN", 591),
    "costa rica": ("CR", "CRI", 188),
    "guatemala": ("GT", "GTM", 320),
    "honduras": ("HN", "HND", 340),
    "el salvador": ("SV", "SLV", 222),
    "nicaragua": ("NI", "NIC", 558),
    "cuba": ("CU", "CUB", 192),
    "republica dominicana": ("DO", "DOM", 214),
    "jamaica": ("JM", "JAM", 388),
    "porto rico": ("PR", "PRI", 630),
    "bahamas": ("BS", "BHS", 44),
    "barbados": ("BB", "BRB", 52),
    # África
    "tunisia": ("TN", "TUN", 788),
    "libia": ("LY", "LBY", 434),
    "africa do sul": ("ZA", "ZAF", 710),
    "senegal": ("SN", "SEN", 686),
    "togo": ("TG", "TGO", 768),
    "gana": ("GH", "GHA", 288),
    "costa do marfim": ("CI", "CIV", 384),
    "camaroes": ("CM", "CMR", 120),
    "angola": ("AO", "AGO", 24),
    "mocambique": ("MZ", "MOZ", 508),
    "quenia": ("KE", "KEN", 404),
    "tanzania": ("TZ", "TZA", 834),
    "etiopia": ("ET", "ETH", 231),
    "namibia": ("NA", "NAM", 516),
    "zimbabue": ("ZW", "ZWE", 716),
    "zambia": ("ZM", "ZMB", 894),
    "mauricio": ("MU", "MUS", 480),
}

# Alias de retrocompatibilidade
COMMON_PARTNER_COUNTRIES = PARTNER_COUNTRIES_MAP


def normalize_str(s: str) -> str:
    """Normalize string removing accents and lowercase for fuzzy matching."""
    nfkd = unicodedata.normalize("NFKD", s)
    return "".join(c for c in nfkd if not unicodedata.combining(c)).strip().lower()


class ComexStatCollector(BaseCollector):
    """Ingestion collector for Brazilian Comex Stat (MDIC) fertilizer trade microdata."""

    def __init__(
        self,
        supabase_client: Client | None = None,
        http_client: ResilientHttpClient | None = None,
    ) -> None:
        super().__init__(
            supabase_client=supabase_client,
            http_client=http_client or ResilientHttpClient(min_interval_seconds=2.0, verify_ssl=False),
            source_id=COMEX_IMP_SOURCE_ID,
        )
        self.brazil_id = self.resolve_country_id("BR") or 1
        # Garante índice sem acentos no cache de nomes de países
        for existing_name, cid in list(self._countries_by_name.items()):
            self._countries_by_name.setdefault(normalize_str(existing_name), cid)

    def _get_or_create_partner_country(self, country_name: str) -> int | None:
        """Find country ID or create new row in countries table if recognized."""
        clean_name = normalize_str(country_name)
        cid = self.resolve_country_id(country_name) or self.resolve_country_id(clean_name)
        if cid:
            return cid

        if clean_name in PARTNER_COUNTRIES_MAP:
            iso2, iso3, num = PARTNER_COUNTRIES_MAP[clean_name]
            # Verifica se o país já existe pelo código ISO2/ISO3 no cache
            existing_by_iso = self.resolve_country_id(iso2) or self.resolve_country_id(iso3)
            if existing_by_iso:
                self._countries_by_name[clean_name] = existing_by_iso
                return existing_by_iso

            try:
                res = (
                    self.supabase.table("countries")
                    .insert({
                        "iso2": iso2,
                        "iso3": iso3,
                        "numeric_code": num,
                        "name": country_name.strip(),
                        "region_id": 1,
                    })
                    .execute()
                )
                res_data = cast(list[dict[str, Any]], res.data)
                if res_data:
                    new_id = int(res_data[0]["id"])
                    self._countries_by_name[country_name.strip().lower()] = new_id
                    self._countries_by_name[clean_name] = new_id
                    self._countries_by_iso[iso2] = new_id
                    self._countries_by_iso[iso3] = new_id
                    logger.info("Added new country: %s (%s, ID=%d)", country_name, iso2, new_id)
                    return new_id
            except Exception as exc:
                logger.debug("Country insertion ignored/existing: %s", exc)
                try:
                    lookup = (
                        self.supabase.table("countries")
                        .select("id")
                        .eq("iso2", iso2)
                        .limit(1)
                        .execute()
                    )
                    lookup_rows = cast(list[dict[str, Any]], lookup.data) if isinstance(lookup.data, list) else []
                    if lookup_rows and isinstance(lookup_rows[0], dict) and "id" in lookup_rows[0]:
                        found_id = int(lookup_rows[0]["id"])
                        self._countries_by_iso[iso2] = found_id
                        self._countries_by_iso[iso3] = found_id
                        self._countries_by_name[clean_name] = found_id
                        return found_id
                except Exception:
                    pass
                return self.resolve_country_id(iso2)

        return None

    def run(
        self,
        year: int = 2024,
        month_start: int = 1,
        month_end: int = 3,
        flow: str = "import",
        ncms: list[str] | None = None,
        fertilizer_id: int | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Execute Comex Stat collection for fertilizers."""
        source_id = COMEX_IMP_SOURCE_ID if flow == "import" else COMEX_EXP_SOURCE_ID
        flow_type = "IMPORT" if flow == "import" else "EXPORT"

        period_from = f"{year}-{month_start:02d}"
        period_to = f"{year}-{month_end:02d}"

        if ncms:
            active_ncms = ncms
        elif fertilizer_id:
            active_ncms = [n for n, fid in NCM_FERTILIZER_MAP.items() if fid == fertilizer_id]
        else:
            active_ncms = list(NCM_FERTILIZER_MAP.keys())

        run_id = self.start_collection_run(
            source_id=source_id,
            trigger_type="MANUAL",
            metadata={
                "year": year,
                "period": f"{period_from} to {period_to}",
                "flow": flow,
                "ncms": active_ncms,
            },
        )

        payload = {
            "flow": flow,
            "monthDetail": True,
            "period": {"from": period_from, "to": period_to},
            "filters": [{"filter": "ncm", "values": active_ncms}],
            "details": ["ncm", "country", "state"],
            "metrics": ["metricFOB", "metricKG"],
        }

        total_fetched = 0
        total_inserted = 0

        try:
            logger.info("Querying Comex Stat for %s (%s to %s)...", flow, period_from, period_to)
            response = self.http.post(COMEX_API_URL, json=payload)
            data = response.json()
            records = data.get("data", {}).get("list", [])
            total_fetched = len(records)
            logger.info("Received %d records from Comex Stat.", total_fetched)

            if not records:
                self.finish_collection_run(run_id, 0, 0, status="SUCCESS")
                return {"status": "SUCCESS", "run_id": run_id, "records_fetched": 0, "records_inserted": 0}

            aggregated_trades: dict[tuple, dict[str, Any]] = {}
            state_volume_breakdowns: dict[tuple, dict[tuple[str, str], float]] = {}
            matched_raw_records: list[dict[str, Any]] = []
            unresolved_countries: set[str] = set()

            for item in records:
                ncm = str(item.get("coNcm", "")).strip()
                fert_id = NCM_FERTILIZER_MAP.get(ncm)
                if not fert_id:
                    continue

                country_name = str(item.get("country", "")).strip()
                partner_id = self._get_or_create_partner_country(country_name)
                if not partner_id:
                    if country_name and country_name not in unresolved_countries:
                        unresolved_countries.add(country_name)
                        logger.warning(
                            "Comex Stat: país parceiro não reconhecido '%s' — registros ignorados.",
                            country_name,
                        )
                    continue

                exporter_id = partner_id if flow == "import" else self.brazil_id
                importer_id = self.brazil_id if flow == "import" else partner_id

                if exporter_id == importer_id:
                    continue

                matched_raw_records.append(item)

                m_str = str(item.get("monthNumber", "01")).strip()
                m_int = int(m_str) if m_str.isdigit() else 1
                last_day = calendar.monthrange(year, m_int)[1]
                start_date = f"{year}-{m_int:02d}-01"
                end_date = f"{year}-{m_int:02d}-{last_day:02d}"

                kg_val = float(item.get("metricKG") or 0.0)
                fob_val = float(item.get("metricFOB") or 0.0)
                mt_val = round(kg_val / 1000.0, 4)

                key = (fert_id, flow_type, exporter_id, importer_id, start_date, "MONTH", source_id)

                if key not in aggregated_trades:
                    aggregated_trades[key] = {
                        "fertilizer_id": fert_id,
                        "flow_type": flow_type,
                        "exporter_country_id": exporter_id,
                        "importer_country_id": importer_id,
                        "period_start_date": start_date,
                        "period_end_date": end_date,
                        "period_type": "MONTH",
                        "original_quantity": kg_val,
                        "original_unit_code": "KG",
                        "standard_quantity_mt": mt_val,
                        "original_value": fob_val,
                        "currency_code": "USD",
                        "standard_value_usd": fob_val,
                        "incoterm": "FOB",
                        "source_id": source_id,
                    }
                    state_volume_breakdowns[key] = {}
                else:
                    aggregated_trades[key]["original_quantity"] += kg_val
                    aggregated_trades[key]["standard_quantity_mt"] = round(
                        aggregated_trades[key]["standard_quantity_mt"] + mt_val, 4
                    )
                    aggregated_trades[key]["original_value"] += fob_val
                    aggregated_trades[key]["standard_value_usd"] += fob_val

                state_raw = str(item.get("state", ""))
                uf_code = UF_MAP.get(normalize_str(state_raw), "ND")
                uf_ncm_key = (uf_code, ncm)
                state_volume_breakdowns[key][uf_ncm_key] = state_volume_breakdowns[key].get(uf_ncm_key, 0.0) + kg_val

            trade_rows_to_insert = list(aggregated_trades.values())
            if not trade_rows_to_insert:
                self.finish_collection_run(run_id, total_fetched, 0, status="SUCCESS")
                return {"status": "SUCCESS", "run_id": run_id, "records_fetched": total_fetched, "records_inserted": 0}

            ncm_suffix = (
                f"&ncms={','.join(sorted(active_ncms))}"
                if set(active_ncms) != set(NCM_FERTILIZER_MAP.keys())
                else ""
            )
            raw_id = self.store_raw_payload(
                endpoint_url=f"{COMEX_API_URL}?flow={flow}&period={period_from}_{period_to}{ncm_suffix}",
                payload_data={"data": {"list": matched_raw_records}},
                source_id=source_id,
                collection_run_id=run_id,
                reference_date=f"{year}-{month_end:02d}-01",
            )
            for row_dict in trade_rows_to_insert:
                row_dict["raw_data_id"] = raw_id
            logger.info(
                "Aggregated %d microdata records into %d bilateral country-level trade facts.",
                len(records),
                len(trade_rows_to_insert),
            )

            # Batch upsert into trade_records (in chunks of 100)
            chunk_size = 100
            for i in range(0, len(trade_rows_to_insert), chunk_size):
                chunk = trade_rows_to_insert[i : i + chunk_size]
                res = (
                    self.supabase.table("trade_records")
                    .upsert(
                        chunk,
                        on_conflict="fertilizer_id, flow_type, exporter_country_id, importer_country_id, period_start_date, period_type, source_id",
                    )
                    .execute()
                )
                res_data = cast(list[dict[str, Any]], res.data)
                if res_data:
                    total_inserted += len(res_data)

                    details_batch = []
                    for idx, row_created in enumerate(res_data):
                        if not isinstance(row_created, dict) or "id" not in row_created:
                            continue

                        # Casa pela chave natural retornada pelo Postgres (não assume ordem posicional)
                        natural_key: tuple | None = None
                        required_key_cols = (
                            "fertilizer_id",
                            "flow_type",
                            "exporter_country_id",
                            "importer_country_id",
                            "period_start_date",
                            "period_type",
                            "source_id",
                        )
                        if all(k in row_created for k in required_key_cols):
                            natural_key = (
                                int(row_created["fertilizer_id"]),
                                str(row_created["flow_type"]),
                                int(row_created["exporter_country_id"]),
                                int(row_created["importer_country_id"]),
                                str(row_created["period_start_date"]),
                                str(row_created["period_type"]),
                                int(row_created["source_id"]),
                            )
                        elif idx < len(chunk):
                            row_data = chunk[idx]
                            natural_key = (
                                row_data["fertilizer_id"],
                                row_data["flow_type"],
                                row_data["exporter_country_id"],
                                row_data["importer_country_id"],
                                row_data["period_start_date"],
                                row_data["period_type"],
                                row_data["source_id"],
                            )

                        uf_volumes = state_volume_breakdowns.get(natural_key, {}) if natural_key else {}
                        if uf_volumes:
                            primary_uf, primary_ncm = max(uf_volumes.items(), key=lambda kv: kv[1])[0]
                        else:
                            primary_uf, primary_ncm = "ND", active_ncms[0] if active_ncms else "31021010"

                        details_batch.append({
                            "trade_record_id": row_created["id"],
                            "ncm_code": primary_ncm,
                            "brazilian_state_uf": primary_uf,
                            "freight_value_usd": 0.0,
                        })

                    if details_batch:
                        self.supabase.table("brazil_trade_details").upsert(details_batch).execute()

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
            }

        except Exception as exc:
            logger.exception("Error executing Comex Stat collector: %s", exc)
            self.finish_collection_run(
                run_id=run_id,
                records_fetched=total_fetched,
                records_inserted=total_inserted,
                status="FAILED",
                error_message=str(exc),
            )
            raise
