"""Testes unitários das funções puras de formatação e guardas de renderização das views ativas."""

from __future__ import annotations

from unittest.mock import MagicMock, patch
import pandas as pd

from app.presentation.streamlit.views import (
    v02_documentacao_readme,
    v09_system_health,
    v10_market_news,
    v11_fertipartner_ai,
    v13_data_coverage,
    v14_ai_observability,
    v_fertilizer_detail,
    v_micronutrients,
)


class TestActiveViewsHelpersAndGuardsUnit:
    def test_v09_format_ts_br_handles_empty_iso_and_invalid(self):
        assert v09_system_health._format_ts_br(None) == "Sem execução"
        assert v09_system_health._format_ts_br("Sem execução registrada") == "Sem execução"
        assert v09_system_health._format_ts_br("2026-12-19T14:30:00Z") == "19/12/2026 14:30"
        assert v09_system_health._format_ts_br("texto_livre") == "texto_livre"

    def test_v10_gauge_indicator_colors_positive_negative_and_neutral(self):
        fig_pos = v10_market_news._create_gauge_indicator(5.0)
        fig_neg = v10_market_news._create_gauge_indicator(-5.0)
        fig_neu = v10_market_news._create_gauge_indicator(0.0)
        assert fig_pos.to_dict()["data"][0]["gauge"]["bar"]["color"] == "#10B981"
        assert fig_neg.to_dict()["data"][0]["gauge"]["bar"]["color"] == "#EF4444"
        assert fig_neu.to_dict()["data"][0]["gauge"]["bar"]["color"] == "#3B82F6"

    def test_v11_format_tools_caption_maps_human_labels_and_model(self):
        caption = v11_fertipartner_ai._format_tools_caption(
            ["get_price_trends", "get_data_coverage"],
            model_used="gemini-3.5-flash-lite",
        )
        assert "Fontes consultadas:" in caption
        assert "Modelo: gemini-3.5-flash-lite" in caption
        assert v11_fertipartner_ai._format_tools_caption([], None) == ""

    def test_v_fertilizer_detail_format_price_by_unit_never_mislabels_non_mt(self):
        assert v_fertilizer_detail._format_price_by_unit(340.5, "USD/MT") == "$ 340.50 / MT"
        assert v_fertilizer_detail._format_price_by_unit(3.15, "USD/MMBtu") == "$ 3.15 / MMBtu"
        assert v_fertilizer_detail._format_price_by_unit(210.0, "Índice PPI (Base 100)") == "210.00 (Índice PPI (Base 100))"

    def test_views_render_insufficient_data_notices_cleanly_when_empty(self):
        # 1. v02_documentacao_readme quando README_PATH está ausente -> st.error sem quebrar
        with patch.object(v02_documentacao_readme, "README_PATH", MagicMock(exists=lambda: False)), \
             patch("app.presentation.streamlit.views.v02_documentacao_readme.render_header"), \
             patch("app.presentation.streamlit.views.v02_documentacao_readme.st.error") as mock_err:
            v02_documentacao_readme.render_view()
            mock_err.assert_called_once()

        # 2. v10_market_news com feed vazio -> exibe aviso explícito de dados insuficientes
        with patch("app.presentation.streamlit.views.v10_market_news.render_header"), \
             patch("app.presentation.streamlit.views.v10_market_news.st.columns", return_value=[MagicMock(), MagicMock()]), \
             patch("app.presentation.streamlit.views.v10_market_news.st.button", return_value=False), \
             patch("app.presentation.streamlit.views.v10_market_news.GoogleNewsService.fetch_fertilizer_news", return_value=pd.DataFrame()), \
             patch("app.presentation.streamlit.views.v10_market_news.st.info") as mock_info:
            v10_market_news.render_view()
            assert "dados insuficientes" in mock_info.call_args[0][0].lower()

        # 3. v11_fertipartner_ai sem chave -> renderiza card de configuração BYOK
        with patch("app.presentation.streamlit.views.v11_fertipartner_ai.render_header"), \
             patch("app.presentation.streamlit.views.v11_fertipartner_ai.FertiAIService.get_api_key", return_value=""), \
             patch("app.presentation.streamlit.views.v11_fertipartner_ai.FertiAIService.render_api_key_setup_card") as mock_card:
            v11_fertipartner_ai.render_view()
            mock_card.assert_called_once()

        # 4. v13_data_coverage desconectado e matriz vazia -> exibe avisos explícitos
        with patch("app.presentation.streamlit.views.v13_data_coverage.render_header"), \
             patch("app.presentation.streamlit.views.v13_data_coverage.FertiDataService.get_database_coverage_summary", return_value={"connected": False, "tables": []}), \
             patch("app.presentation.streamlit.views.v13_data_coverage.FertiDataService.get_database_consistency_matrix", return_value=pd.DataFrame()), \
             patch("app.presentation.streamlit.views.v13_data_coverage.st.info") as mock_cov_info, \
             patch("app.presentation.streamlit.views.v13_data_coverage.st.markdown"), \
             patch("app.presentation.streamlit.views.v13_data_coverage.st.divider"), \
             patch("app.presentation.streamlit.views.v13_data_coverage.st.write"):
            v13_data_coverage.render_view()
            assert mock_cov_info.call_count == 2

        # 5. v14_ai_observability com zero chamadas -> exibe aviso explícito
        with patch("app.presentation.streamlit.views.v14_ai_observability.render_header"), \
             patch("app.presentation.streamlit.views.v14_ai_observability.FertiAIService.get_telemetry_summary", return_value={"total_calls": 0}), \
             patch("app.presentation.streamlit.views.v14_ai_observability.FertiAIService.get_recent_telemetry_events", return_value=[]), \
             patch("app.presentation.streamlit.views.v14_ai_observability.st.write"), \
             patch("app.presentation.streamlit.views.v14_ai_observability.st.info") as mock_obs_info:
            v14_ai_observability.render_view()
            assert "dados insuficientes" in mock_obs_info.call_args[0][0].lower()

        # 6. v_micronutrients renderiza aviso real-data-only e os 6 micronutrientes
        with patch("app.presentation.streamlit.views.v_micronutrients.render_header"), \
             patch("app.presentation.streamlit.views.v_micronutrients.st.markdown"), \
             patch("app.presentation.streamlit.views.v_micronutrients.st.divider"), \
             patch("app.presentation.streamlit.views.v_micronutrients.st.expander") as mock_exp, \
             patch("app.presentation.streamlit.views.v_micronutrients.st.info") as mock_micro_info:
            mock_exp.return_value.__enter__.return_value = MagicMock()
            v_micronutrients.render_page()
            assert "dados insuficientes" in mock_micro_info.call_args[0][0].lower()
            assert mock_exp.call_count == 6
