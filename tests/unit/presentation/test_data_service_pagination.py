"""Testes unitários de paginação, dependência externa e classificação real de preços do FertiDataService."""

from unittest.mock import MagicMock, patch

from app.presentation.streamlit.services.data_service import FertiDataService


def test_fetch_all_paginated_multiple_batches():
    """Verifica se _fetch_all_paginated realiza paginação em múltiplos lotes."""
    mock_client = MagicMock()
    mock_table = MagicMock()
    mock_select = MagicMock()

    batch_1 = [{"id": i, "val": f"v_{i}"} for i in range(1000)]
    batch_2 = [{"id": i, "val": f"v_{i}"} for i in range(1000, 1450)]

    res_1 = MagicMock(data=batch_1)
    res_2 = MagicMock(data=batch_2)

    mock_client.table.return_value = mock_table
    mock_table.select.return_value = mock_select
    mock_select.range.side_effect = [
        MagicMock(execute=MagicMock(return_value=res_1)),
        MagicMock(execute=MagicMock(return_value=res_2)),
    ]

    with patch.object(FertiDataService, "_get_client", return_value=mock_client):
        result = FertiDataService._fetch_all_paginated("test_view", batch_size=1000)

    assert len(result) == 1450
    assert result[0]["id"] == 0
    assert result[-1]["id"] == 1449


def test_brazil_external_dependency_includes_zero_production():
    """Verifica que produtos com produção nacional legítima igual a 0.0 (como DAP, SOP e Enxofre)
    são consolidados e preservam a taxa de dependência calculada (100%)."""
    mock_data = [
        {
            "fertilizer_id": 3,
            "fertilizer_name": "Fosfato Diamônico (DAP)",
            "ref_year": 2024,
            "national_production_mt": 0.0,
            "total_imports_mt": 387389.0,
            "total_exports_mt": 0.0,
            "apparent_consumption_mt": 387389.0,
            "external_dependency_pct": 100.0,
        },
        {
            "fertilizer_id": 1,
            "fertilizer_name": "Ureia",
            "ref_year": 2023,
            "national_production_mt": 437680.0,
            "total_imports_mt": 14078513.0,
            "total_exports_mt": 21018.0,
            "apparent_consumption_mt": 14495175.0,
            "external_dependency_pct": 97.13,
        },
    ]

    with patch.object(FertiDataService, "_get_client", return_value=MagicMock()), \
         patch.object(FertiDataService, "_fetch_all_paginated", return_value=mock_data):
        FertiDataService.get_brazil_external_dependency.clear()
        df = FertiDataService.get_brazil_external_dependency()

    dap_row = df[df["fertilizer_name"] == "Fosfato Diamônico (DAP)"].iloc[0]
    assert dap_row["is_consolidated"] is True or dap_row["is_consolidated"] == 1
    assert dap_row["data_status"] == "CONSOLIDATED"
    assert dap_row["external_dependency_pct"] == 100.0
    assert dap_row["apparent_consumption_mt"] == 387389.0


def test_price_benchmark_trends_preserves_real_units_and_nutrients():
    """Verifica classificação nutricional e unidades reais retornadas pelo banco sem dados sintéticos."""
    real_rows = [
        {
            "fertilizer_id": 1,
            "fertilizer_name": "Ureia",
            "benchmark_id": 2,
            "benchmark_name": "Índice PPI EUA — Ureia",
            "price_date": "2024-01-01",
            "original_price": 310.0,
            "original_unit_code": "INDEX_PTS",
            "standard_price_usd_per_mt": None,
        },
        {
            "fertilizer_id": 2,
            "fertilizer_name": "Fosfato Monoamônico (MAP)",
            "benchmark_id": 11,
            "benchmark_name": "Índice PPI EUA — Fosfatos de Amônio (MAP)",
            "price_date": "2024-01-01",
            "original_price": 295.0,
            "original_unit_code": "INDEX_PTS",
            "standard_price_usd_per_mt": None,
        },
        {
            "fertilizer_id": 5,
            "fertilizer_name": "Amônia Anidra",
            "benchmark_id": 8,
            "benchmark_name": "Gás Natural Henry Hub Spot FOB",
            "price_date": "2024-01-01",
            "original_price": 2.85,
            "original_unit_code": "MMBTU",
            "standard_price_usd_per_mt": None,
        },
    ]

    with patch.object(FertiDataService, "_get_client", return_value=MagicMock()), \
         patch.object(FertiDataService, "_fetch_all_paginated", return_value=real_rows):
        FertiDataService.get_price_benchmark_trends.clear()
        df = FertiDataService.get_price_benchmark_trends()

    assert len(df) == 3
    assert set(df["nutrient_type"].unique()) == {"Nitrogenados", "Fosfatados"}
    assert set(df["unit_label"].unique()) == {"Índice PPI (Base 100)", "USD/MMBtu"}
    map_rows = df[df["fertilizer_id"] == 2]
    assert len(map_rows) == 1
    assert map_rows.iloc[0]["fertilizer_name"] == "Fosfato Monoamônico (MAP)"
