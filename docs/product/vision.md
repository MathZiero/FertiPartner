# Visão de Produto — FertiPartner

## 1. Visão Geral

O **FertiPartner** é uma plataforma web em produção ([https://fertipartner.streamlit.app](https://fertipartner.streamlit.app)) dedicada à centralização, padronização e análise de dados reais sobre o mercado global e brasileiro de fertilizantes.

A plataforma organiza a inteligência de mercado sob duas perspectivas complementares:
- **Visão por Fertilizante (13 painéis dedicados):** concentra produção mundial, rotas bilaterais de comércio, séries históricas de preços/índices, balanço nacional brasileiro, diagnóstico estratégico por IA e ficha técnica agronômica em uma única tela por produto.
- **Visão Transversal de Inteligência:** oferece análises comparativas multidimensionais (Base 100, paridades `±1σ`, concentração HHI, distribuição UF, correlação de Pearson e volatilidade CV %), Radar de Notícias NPK com barômetros de sentimento e o assistente conversacional **FertiPartner.AI**.

O sistema atua exclusivamente como **plataforma de inteligência de mercado baseada em dados reais** — não realiza intermediação comercial, compra/venda ou gestão ERP.

---

## 2. Problema Resolvido

Dados essenciais sobre fertilizantes encontram-se dispersos entre órgãos governamentais e multilaterais com formatos, frequências, classificações tarifárias e unidades incompatíveis (Comex Stat, UN Comtrade, FAOSTAT, FRED, World Bank e imprensa setorial).

O FertiPartner resolve essa fragmentação ao:
- ingerir, validar e normalizar esses dados em um banco relacional 4NF auditável;
- preservar unidades originais (`USD/MT`, `Índice PPI Base 100`, `USD/MMBtu`) e evitar comparações inválidas;
- diferenciar explicitamente valor `0` de **"Dados insuficientes"**;
- disponibilizar exploração visual interativa e consultas em linguagem natural fundamentadas diretamente na base real.

---

## 3. Capacidades Entregues na Versão Atual

### Catálogo de Fertilizantes (13 Painéis)
- **Macronutrientes Primários — Nitrogenados:** Ureia, Amônia Anidra, Nitrato de Amônio e Sulfato de Amônio.
- **Macronutrientes Primários — Fosfatados:** MAP, DAP, SSP, TSP e Rocha Fosfática.
- **Macronutrientes Primários — Potássicos:** Cloreto de Potássio (KCl) e Sulfato de Potássio (SOP).
- **Macronutrientes Secundários:** Enxofre Elementar.
- **Micronutrientes:** painel técnico agronômico de Zinco (Zn), Boro (B), Cobre (Cu), Manganês (Mn), Molibdênio (Mo) e Cobalto (Co).

### Inteligência de Mercado e IA
- **Análises & Comparações NPK:** comparador nominal e Base 100, calculadora de paridades com faixas `±1σ`, matriz de dependência externa brasileira, índice HHI de risco geopolítico, participação por UF no Brasil, matriz de correlação de Pearson e ranking de volatilidade (`CV %`).
- **Radar de Notícias NPK:** feed real de 180 dias (Google News RSS), 5 barômetros de sentimento léxico (-10 a +10 pts) e Briefing Semanal estruturado por IA (recorte de 7 dias).
- **FertiPartner.AI:** copiloto analítico conectado a 9 ferramentas determinísticas sobre o banco e notícias, com guardrails multi-turno, proteção contra injeção indireta, cache/telemetria e suporte opcional a chave própria de API (BYOK).

### Infraestrutura & Governança
- **Saúde dos Pipelines:** status do banco, cards por fonte oficial e histórico filtrável de coletas.
- **Cobertura do Banco:** volume real por tabela e heatmap visual `Fertilizante × Ano`.
- **Observabilidade de IA:** monitoramento de chamadas, latência média, cache hit, fallbacks, guardrails e ferramentas acionadas.

---

## 4. Fora de Escopo

- Marketplace, compra e venda direta de fertilizantes ou processamento de pagamentos.
- Gestão de estoque corporativo, rastreamento de entregas ou ERP agrícola.

---

## 5. Roadmap de Evolução Futura

Com a fundação de dados reais 4NF, análises comparativas, observabilidade e IA operacional já entregues, as próximas frentes naturais de evolução incluem:
1. **Expansão de cobertura de fontes de cotações em `USD/MT` e micronutrientes** (ex.: novas séries de benchmarks FOB/CFR e dados aduaneiros específicos de micronutrientes).
2. **Alertas proativos pós-coleta** (detecção automatizada de anomalias de preço, queda abrupta de importações ou picos de concentração HHI ao término do `smart_collect.py`).
3. **Modelagem preditiva / sazonalidade avançada** (baselines estatísticos auditáveis antes de qualquer modelo de Machine Learning).
