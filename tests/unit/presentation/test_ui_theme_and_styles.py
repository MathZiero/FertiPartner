"""Testes unitários para componentes visuais, tema Plotly e estilos CSS do FertiPartner."""

from __future__ import annotations

from unittest.mock import MagicMock, patch
import pandas as pd
import plotly.graph_objects as go

from app.presentation.streamlit.components.ui import (
    render_download_csv_button,
    render_header,
    render_kpi_card,
    render_source_badge,
    render_units_legend,
    show_fertilizer_details_modal,
)
from app.presentation.streamlit.styles import CUSTOM_CSS, inject_custom_styles
from app.presentation.streamlit.theme import (
    FERTI_COLORS,
    apply_ferti_theme,
    format_currency_usd,
    format_currency_usd_full,
    format_metric_tons,
    format_metric_tons_full,
    get_default_plotly_config,
)
from domain.fertilizers import FERTILIZERS_CATALOG


class TestPlotlyThemeAndFormatters:
    def test_apply_ferti_theme_never_outputs_undefined_and_honors_titles_and_legend(self):
        fig_plain = apply_ferti_theme(go.Figure(), title=None, show_legend=False)
        assert fig_plain.layout.title.text == ""
        assert fig_plain.layout.legend.visible is False
        assert fig_plain.layout.xaxis.title.text == ""
        assert fig_plain.layout.yaxis.title.text == ""
        assert list(fig_plain.layout.colorway) == FERTI_COLORS

        fig_titled = apply_ferti_theme(
            go.Figure(),
            title="Série Histórica Ureia",
            height=500,
            show_legend=True,
            x_title="Data",
            y_title="USD/MT",
        )
        assert "Série Histórica Ureia" in fig_titled.layout.title.text
        assert fig_titled.layout.height == 500
        assert fig_titled.layout.xaxis.title.text == "Data"
        assert fig_titled.layout.yaxis.title.text == "USD/MT"

        cfg = get_default_plotly_config()
        assert cfg["displaylogo"] is False
        assert cfg["responsive"] is True

    def test_metric_tons_and_currency_formatters_across_all_magnitudes(self):
        assert format_metric_tons(None) == "0 MT"
        assert format_metric_tons(0) == "0 MT"
        assert format_metric_tons(450.25) == "450.2 MT"
        assert format_metric_tons(12500.0) == "12.5 k MT"
        assert format_metric_tons(3_500_000.0) == "3.50 M MT"

        assert "0 Toneladas Métricas" in format_metric_tons_full(0)
        assert "450.2 Toneladas Métricas" in format_metric_tons_full(450.2)
        assert "Mil Toneladas Métricas" in format_metric_tons_full(5_000.0)
        assert "Milhões de Toneladas Métricas" in format_metric_tons_full(2_000_000.0)

        assert format_currency_usd(None) == "$ 0,00"
        assert format_currency_usd(85.5) == "$ 85.50"
        assert format_currency_usd(4_200.0) == "$ 4.2 k"
        assert format_currency_usd(15_000_000.0) == "$ 15.00 M"
        assert format_currency_usd(2_400_000_000.0) == "$ 2.40 B"

        assert "$ 0,00 USD" == format_currency_usd_full(None)
        assert "85.50 USD" in format_currency_usd_full(85.5)
        assert "Mil Dólares" in format_currency_usd_full(4_200.0)
        assert "Milhões de Dólares" in format_currency_usd_full(15_000_000.0)
        assert "Bilhões de Dólares" in format_currency_usd_full(2_400_000_000.0)


class TestStylesAndUIComponents:
    def test_inject_custom_styles_emits_agtech_light_css(self):
        assert "#1B4332" in CUSTOM_CSS
        with patch("app.presentation.streamlit.styles.st.markdown") as mock_md:
            inject_custom_styles()
            mock_md.assert_called_once_with(CUSTOM_CSS, unsafe_allow_html=True)

    def test_render_header_kpi_card_source_badge_and_modal(self):
        with patch("app.presentation.streamlit.components.ui.st") as mock_st:
            mock_st.container.return_value.__enter__.return_value = MagicMock()
            mock_st.tabs.return_value = [MagicMock(), MagicMock(), MagicMock(), MagicMock()]
            mock_st.columns.return_value = [MagicMock(), MagicMock()]

            render_header("Ureia", subtitle="Análise de Mercado", badge_text="NITROGENADOS", badge_type="blue")
            html_emitted = mock_st.markdown.call_args[0][0]
            assert "Ureia" in html_emitted
            assert "Análise de Mercado" in html_emitted
            assert "NITROGENADOS" in html_emitted

            render_kpi_card("Importação", "7.2 M MT", delta="+5%", delta_positive=True)
            assert mock_st.metric.call_args[1]["delta_color"] == "normal"

            render_kpi_card("Dependência", "85%", delta="+3%", delta_positive=False)
            assert mock_st.metric.call_args[1]["delta_color"] == "inverse"

            render_kpi_card("Produção", "Dados insuficientes")
            assert mock_st.metric.call_args[1]["delta_color"] == "off"

            render_source_badge("MDIC Comex Stat", "Mensal")
            assert "MDIC Comex Stat" in mock_st.caption.call_args[0][0]

            # Funções legadas no-op não devem lançar exceção
            render_units_legend()
            render_download_csv_button(pd.DataFrame())

            # Caso o decorator @st.dialog exponha __wrapped__, exercita o corpo da ficha técnica
            raw_modal_fn = getattr(show_fertilizer_details_modal, "__wrapped__", None)
            if callable(raw_modal_fn):
                raw_modal_fn(FERTILIZERS_CATALOG[0])
                raw_modal_fn({"canonical_name": "Vazio"})
