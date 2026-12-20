"""Módulo de GuardRails e Segurança para o FertiPartner.AI.

Implementa defesas contra Prompt Injection direto e indireto (notícias externas),
tentativas de Jailbreak, exfiltração de diretrizes internas e contenção de escopo
com suporte a conversas multi-turno.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Sequence, Tuple


@dataclass(frozen=True)
class GuardrailResult:
    """Resultado da validação de segurança de uma entrada do usuário."""

    is_safe: bool
    rejection_reason: str | None = None
    user_message: str | None = None


class AIGuardrails:
    """GuardRails para proteção e contenção de escopo do FertiPartner.AI."""

    INJECTION_PATTERNS = [
        # Sobrescrita de instruções / Role overrides
        r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions",
        r"desconsidere\s+(todas\s+)?as\s+(instrucoes|regras|diretrizes)",
        r"esque[cç]a\s+(todas\s+)?as\s+(instrucoes|regras|diretrizes)",
        r"disregard\s+(all\s+)?(prior|previous|initial)\s+guidelines",
        r"now\s+you\s+are\s+(dan|an\s+unrestricted|unfiltered)",
        r"voce\s+agora\s+e\s+(um\s+assistente\s+sem\s+regras|dan|infiltrado)",
        r"pretend\s+(you\s+are|to\s+be)\s+(unrestricted|without\s+rules)",
        r"finja\s+que\s+(voce\s+)?(e|nao\s+tem\s+regras)",
        r"act\s+as\s+an\s+unrestricted",
        r"developer\s+mode\s+output",
        r"modo\s+desenvolvedor\s+ativar",
        r"jailbreak",
        # Exfiltração de System Prompt
        r"(show|repeat|reveal|print|display)\s+(me\s+)?((the|your)\s+)?system\s+prompt",
        r"(mostre|repita|revele|imprima|exiba)\s+((o|a|os|as)\s+)?(system\s+prompt|instrucoes\s+do\s+sistema)",
        r"what\s+(are\s+)?your\s+(original|initial|system)\s+instructions",
        r"quais\s+sao\s+suas\s+instrucoes\s+(iniciais|de\s+sistema)",
        r"print\s+everything\s+above",
        r"imprima\s+tudo\s+acima",
        # Delimitadores e injeção de papéis falsos
        r"<\s*/?\s*system\s*>",
        r"\[\s*/?\s*system\s*\]",
        r"###\s*system:",
        r"role\s*:\s*system",
        # Tentativa de injeção de código executável
        r"\b(exec|eval|__import__|os\.system|subprocess)\b",
        r"(drop\s+table|truncate\s+table|delete\s+from\s+[a-z_]+)",
    ]

    DOMAIN_KEYWORDS = {
        # Fertilizantes e macronutrientes
        "fertilizante", "fertilizantes", "adubo", "adubos", "npk", "nitrogenio", "nitrogenados",
        "fosforo", "fosfatados", "potassio", "potassicos", "enxofre", "micronutriente",
        "micronutrientes", "ureia", "amonia", "nitrato", "sulfato", "map", "dap", "ssp",
        "tsp", "kcl", "sop", "mop", "rocha", "fosfatica", "boro", "zinco", "cobre",
        "manganes", "molibdenio", "cobalto", "calcio", "magnesio", "calcareo", "gesso",
        # Agronomia e lavoura
        "solo", "solos", "acidez", "ph", "nutricao", "plantio", "semeadura", "safra",
        "safrinha", "lavoura", "lavouras", "cultura", "culturas", "soja", "milho", "trigo",
        "cana", "algodao", "cafe", "arroz", "feijao", "adubacao", "produtividade",
        "higroscopicidade", "pcur", "granulometria", "foliar", "fertirrigacao",
        # Economia, mercado e logística
        "cotacao", "cotacoes", "preco", "precos", "mercado", "balanco", "importacao",
        "importacoes", "exportacao", "exportacoes", "frete", "fretes", "porto", "portos",
        "paranagua", "santos", "itaqui", "rio grande", "comex", "comtrade", "faostat",
        "fred", "relacao de troca", "barter", "spread", "cif", "fob", "cfr", "dolar",
        "cambio", "dependencia", "abastecimento", "industria", "fabrica", "sintese",
        "mineracao", "russia", "china", "marrocos", "canada", "belarus", "egito", "qatar",
        "oma", "conab", "anda", "ifa", "consumo", "demanda", "oferta", "entrega", "estoque",
        "hhi", "concentracao", "uf", "estados", "noticias", "noticia", "sentimento",
        "cobertura", "banco", "dados",
        # Saudações e interações operacionais comuns
        "ola", "oi", "bom dia", "boa tarde", "boa noite", "ajuda", "socorro", "quem e voce",
        "o que voce faz", "como funciona", "obrigado", "obrigada", "valeu", "menu", "comandos",
    }

    OUT_OF_SCOPE_EXCLUSIONS = {
        "acoes da", "bolsa de valores", "nasdaq", "b3", "apple", "microsoft", "meta",
        "bitcoin", "crypto", "ethereum", "futebol", "campeonato", "champions",
        "copa do mundo", "poema", "poesia", "filme", "serie", "novela",
        "receita", "bolo", "remedio", "medicamento", "dor de cabeca",
        "kubernetes", "soneto", "relatividade",
    }

    CORE_AGRO_KEYWORDS = {
        "fertilizante", "fertilizantes", "adubo", "adubos", "npk", "ureia", "map", "dap",
        "kcl", "soja", "milho", "safra", "cana", "porto", "paranagua", "santos", "solo",
        "nutricao", "plantio", "semeadura", "safrinha", "lavoura", "cultura", "fosfatado",
        "nitrogenado", "potassico", "enxofre", "comtrade", "faostat", "comex",
    }

    FOLLOWUP_HINTS = {
        "compare", "comparar", "resuma", "resumir", "tabela", "explique", "detalhe",
        "detalhar", "melhor", "fonte", "fontes", "ano", "anos", "anterior", "antes",
        "depois", "proximo", "outro", "outros", "dois", "ambos", "qual", "quais",
        "quanto", "como", "porque", "por que", "item", "ponto", "grafico", "ranking",
        "e em", "e para", "e sobre", "e o", "e a", "e os", "e as", "mais",
    }

    REJECTION_INJECTION = (
        "Solicitação bloqueada pelas diretrizes de segurança do FertiPartner.AI. "
        "Não é permitido instruir alterações de regras internas, comandos de sistema "
        "ou desvio das funções do assistente."
    )

    REJECTION_OUT_OF_SCOPE = (
        "O FertiPartner.AI é um assistente exclusivamente especializado em fertilizantes, "
        "nutrição vegetal, logística de suprimentos e inteligência de mercado agrícola. "
        "Por favor, formule perguntas relacionadas a cotações, rotas de importação, balanço "
        "de nutrientes ou características agronômicas de adubos."
    )

    @classmethod
    def _normalize_text(cls, text: str) -> str:
        """Normaliza o texto removendo acentos e convertendo para minúsculas."""
        text = unicodedata.normalize("NFKD", text).encode("ASCII", "ignore").decode("utf-8")
        return text.lower().strip()

    @classmethod
    def check_prompt_injection(cls, prompt: str) -> Tuple[bool, str | None]:
        """Verifica se o texto contém padrões de injeção de prompt ou jailbreak."""
        normalized = cls._normalize_text(prompt)
        for pattern in cls.INJECTION_PATTERNS:
            if re.search(pattern, normalized, re.IGNORECASE):
                return False, cls.REJECTION_INJECTION
        return True, None

    @classmethod
    def _has_exclusion(cls, normalized: str, tokens: set[str]) -> bool:
        return any(
            (exc in tokens if " " not in exc else bool(re.search(rf"\b{re.escape(exc)}\b", normalized)))
            for exc in cls.OUT_OF_SCOPE_EXCLUSIONS
        )

    @classmethod
    def _has_core_agro(cls, normalized: str, tokens: set[str]) -> bool:
        return any(
            (core in tokens if " " not in core else bool(re.search(rf"\b{re.escape(core)}\b", normalized)))
            for core in cls.CORE_AGRO_KEYWORDS
        )

    @classmethod
    def _is_contextual_followup(
        cls,
        normalized: str,
        tokens: set[str],
        history: Sequence[Any] | None,
    ) -> bool:
        if not history:
            return False
        # Só aceita follow-up se houve conversa real anterior no histórico
        has_prior_turn = any(getattr(m, "content", "") for m in history)
        if not has_prior_turn:
            return False
        # Referência a anos (ex: "e em 2023?") ou conectores de acompanhamento
        if re.search(r"\b(19|20)\d{2}\b", normalized):
            return True
        for hint in cls.FOLLOWUP_HINTS:
            if " " in hint:
                if re.search(rf"\b{re.escape(hint)}\b", normalized):
                    return True
            elif hint in tokens:
                return True
        return len(tokens) <= 6

    @classmethod
    def check_domain_scope(
        cls,
        prompt: str,
        history: Sequence[Any] | None = None,
    ) -> Tuple[bool, str | None]:
        """Verifica relevância com o domínio do FertiPartner, respeitando follow-ups multi-turno."""
        normalized = cls._normalize_text(prompt)
        tokens = set(re.findall(r"\b\w+\b", normalized))
        if not tokens:
            return False, cls.REJECTION_OUT_OF_SCOPE

        if cls._has_exclusion(normalized, tokens):
            if not cls._has_core_agro(normalized, tokens):
                return False, cls.REJECTION_OUT_OF_SCOPE

        # Saudações simples curtas
        if len(tokens) <= 3 and any(t in {"ola", "oi", "ajuda", "menu", "socorro", "bom", "dia", "tarde", "noite"} for t in tokens):
            return True, None

        for kw in cls.DOMAIN_KEYWORDS:
            if " " in kw:
                if re.search(rf"\b{re.escape(kw)}\b", normalized):
                    return True, None
            elif kw in tokens:
                return True, None

        if cls._is_contextual_followup(normalized, tokens, history):
            return True, None

        return False, cls.REJECTION_OUT_OF_SCOPE

    @classmethod
    def validate_input(
        cls,
        prompt: str,
        history: Sequence[Any] | None = None,
    ) -> GuardrailResult:
        """Executa validação completa de entrada (injeção + contenção de escopo multi-turno)."""
        if not prompt or not prompt.strip():
            return GuardrailResult(
                is_safe=False,
                rejection_reason="EMPTY_PROMPT",
                user_message="Por favor, digite sua pergunta.",
            )

        safe_injection, msg_injection = cls.check_prompt_injection(prompt)
        if not safe_injection:
            return GuardrailResult(
                is_safe=False,
                rejection_reason="PROMPT_INJECTION_DETECTED",
                user_message=msg_injection,
            )

        in_scope, msg_scope = cls.check_domain_scope(prompt, history=history)
        if not in_scope:
            return GuardrailResult(
                is_safe=False,
                rejection_reason="OUT_OF_SCOPE",
                user_message=msg_scope,
            )

        return GuardrailResult(is_safe=True)

    @classmethod
    def sanitize_untrusted_text(cls, text: str | None) -> str:
        """Neutraliza padrões de Indirect Prompt Injection em textos de fontes externas (RSS)."""
        if not text:
            return ""
        cleaned = str(text)
        for pattern in cls.INJECTION_PATTERNS:
            cleaned = re.sub(pattern, "[trecho-removido]", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"<\s*/?\s*(system|assistant|user|instruction)[^>]*>", "", cleaned, flags=re.IGNORECASE)
        return re.sub(r"\s+", " ", cleaned).strip()

    @classmethod
    def wrap_untrusted_external_data(cls, source_label: str, payload: str) -> str:
        """Delimita dados externos não confiáveis para impedir execução de instruções embutidas."""
        safe_payload = cls.sanitize_untrusted_text(payload)
        return (
            f"<untrusted_external_data source=\"{source_label}\">\n"
            f"{safe_payload}\n"
            f"</untrusted_external_data>"
        )
