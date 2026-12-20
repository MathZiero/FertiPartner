"""Testes unitários rigorosos para o catálogo de fertilizantes, micronutrientes e benchmarks globais."""

from __future__ import annotations

import re
import pytest

from domain.benchmarks import PRODUCTION_BENCHMARKS
from domain.fertilizers import FERTILIZERS_CATALOG, MICRONUTRIENTS_TECHNICAL_SPECS


class TestFertilizersCatalogDomain:
    """Validações estritas de integridade do catálogo de fertilizantes NPK."""

    REQUIRED_FIELDS = {
        "id",
        "slug",
        "canonical_name",
        "category_name",
        "chemical_formula",
        "cas_rn",
        "description",
        "detailed_description",
        "agronomic_usage",
        "physical_properties",
        "handling_storage",
        "typical_nutrients",
        "synonyms",
        "hs_ncm_codes",
    }

    EXPECTED_SLUGS = {
        "ureia",
        "map",
        "dap",
        "cloreto-de-potassio",
        "amonia-anidra",
        "nitrato-de-amonio",
        "sulfato-de-amonio",
        "ssp",
        "tsp",
        "rocha-fosfatica",
        "sulfato-de-potassio",
        "enxofre-elementar",
    }

    def test_catalog_size_and_slugs(self):
        assert len(FERTILIZERS_CATALOG) == 12
        actual_slugs = {f["slug"] for f in FERTILIZERS_CATALOG}
        assert actual_slugs == self.EXPECTED_SLUGS

    def test_catalog_unique_and_valid_ids(self):
        ids = [f["id"] for f in FERTILIZERS_CATALOG]
        assert ids == list(range(1, 13))

    def test_required_fields_present_and_non_empty(self):
        for fert in FERTILIZERS_CATALOG:
            slug = fert.get("slug", "unknown")
            for field_name in self.REQUIRED_FIELDS:
                assert field_name in fert, f"Campo obrigatório '{field_name}' ausente em '{slug}'."
                val = fert[field_name]
                if isinstance(val, (str, list, dict)):
                    assert len(val) > 0, f"Campo '{field_name}' não pode ser vazio em '{slug}'."

    def test_chemical_formula_and_cas_format(self):
        cas_pattern = re.compile(r"^\d{2,7}-\d{2}-\d$")
        for fert in FERTILIZERS_CATALOG:
            cas = fert["cas_rn"]
            formula = fert["chemical_formula"]
            assert len(formula.strip()) > 0
            assert cas_pattern.match(cas), f"CAS RN '{cas}' inválido para {fert['slug']}."

    def test_typical_nutrients_percentages(self):
        for fert in FERTILIZERS_CATALOG:
            nutrients = fert["typical_nutrients"]
            assert isinstance(nutrients, dict)
            for nutrient_label, percentage in nutrients.items():
                assert isinstance(percentage, (int, float))
                assert 0.0 < percentage <= 100.0, (
                    f"Teor {percentage}% de {nutrient_label} fora dos limites agronômicos (0..100) em {fert['slug']}."
                )

    def test_hs_ncm_codes_validity_and_uniqueness_per_item(self):
        for fert in FERTILIZERS_CATALOG:
            codes = fert["hs_ncm_codes"]
            assert isinstance(codes, list) and len(codes) >= 1
            assert len(codes) == len(set(codes)), f"Códigos NCM/HS duplicados em {fert['slug']}."
            for code in codes:
                assert isinstance(code, str) and code.isdigit()
                assert len(code) in (6, 8)


class TestMicronutrientsSpecsDomain:
    """Garante integridade das fichas técnicas dos 6 micronutrientes estratégicos para o Cerrado."""

    EXPECTED_ELEMENTS = {"(Zn)", "(B)", "(Cu)", "(Mn)", "(Mo)", "(Co)"}

    def test_all_essential_micronutrients_present_with_complete_specs(self):
        assert len(MICRONUTRIENTS_TECHNICAL_SPECS) == 6
        elements_text = " ".join(spec["element"] for spec in MICRONUTRIENTS_TECHNICAL_SPECS)
        for symbol in self.EXPECTED_ELEMENTS:
            assert symbol in elements_text

        for spec in MICRONUTRIENTS_TECHNICAL_SPECS:
            for key in ("element", "role", "deficiency_cerrado", "sources"):
                assert isinstance(spec.get(key), str)
                min_len = 5 if key == "element" else 15
                assert len(spec[key].strip()) >= min_len


class TestProductionBenchmarksDomain:
    """Valida invariantes da matriz de benchmarks consolidados de produção mundial."""

    def test_benchmarks_reference_valid_catalog_ids_and_unique_country_pairs(self):
        valid_ids = {f["id"] for f in FERTILIZERS_CATALOG}
        iso2_pattern = re.compile(r"^[A-Z]{2}$")
        seen_pairs: set[tuple[int, str]] = set()
        covered_ids: set[int] = set()
        brazil_covered_ids: set[int] = set()

        for entry in PRODUCTION_BENCHMARKS:
            fert_id = entry["fert_id"]
            iso2 = entry["iso2"]
            years = entry["years"]

            assert fert_id in valid_ids, f"fert_id {fert_id} inexistente no catálogo canônico."
            assert iso2_pattern.match(iso2), f"Código ISO-2 inválido: {iso2!r}."
            assert (fert_id, iso2) not in seen_pairs, f"Par duplicado em PRODUCTION_BENCHMARKS: {(fert_id, iso2)}"
            seen_pairs.add((fert_id, iso2))
            covered_ids.add(fert_id)
            if iso2 == "BR":
                brazil_covered_ids.add(fert_id)

            assert set(years.keys()) >= {2022, 2023, 2024}
            for yr, qty_mt in years.items():
                assert 1990 <= int(yr) <= 2100
                assert isinstance(qty_mt, (int, float))
                assert qty_mt > 0.0, f"Produção deve ser estritamente positiva para ({fert_id}, {iso2}, {yr})."

        assert covered_ids == valid_ids, "Todos os 12 fertilizantes devem possuir benchmarks globais."
        assert brazil_covered_ids == valid_ids, "O Brasil ('BR') deve estar mapeado nos 12 fertilizantes."
