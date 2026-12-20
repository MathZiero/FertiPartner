"""Adaptador HTTP resiliente para a API Gemini (header auth, circuit breaker, streaming SSE e structured outputs)."""

from __future__ import annotations

import json
import logging
import os
import random
import time
from typing import Any, Iterator
import httpx

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

from app.domain.ai.credentials import mask_secret, scrub_secret
from app.domain.ai.entities import AIResponse, ChatMessage, ChatRole, ToolCall

logger = logging.getLogger(__name__)


class ModelCircuitBreaker:
    """Circuit breaker em memória com cooldown por modelo após HTTP 429 ou 404."""

    def __init__(self, cooldown_seconds: float = 120.0) -> None:
        self.cooldown_seconds = cooldown_seconds
        self._tripped_until: dict[str, float] = {}

    def trip(self, model_name: str, cooldown_override: float | None = None) -> None:
        duration = cooldown_override if cooldown_override is not None else self.cooldown_seconds
        self._tripped_until[model_name] = time.monotonic() + duration

    def is_open(self, model_name: str) -> bool:
        until = self._tripped_until.get(model_name)
        if until is None:
            return False
        if time.monotonic() >= until:
            self._tripped_until.pop(model_name, None)
            return False
        return True

    def reset(self) -> None:
        self._tripped_until.clear()


_GLOBAL_CIRCUIT_BREAKER = ModelCircuitBreaker(cooldown_seconds=120.0)


class GeminiClient:
    """Adaptador de infraestrutura que implementa LLMGateway para a família Gemini."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"
    DEFAULT_MODEL = "gemini-3.5-flash-lite"
    DEFAULT_FALLBACK_MODELS = [
        "gemini-3.5-flash-lite",
        "gemini-3.5-flash",
        "gemini-3.6-flash",
        "gemini-3.7-flash",
        "gemini-3.8-flash",
        "gemini-3.1-flash-lite",
        "gemini-3.1-flash",
        "gemini-3.0-flash",
        "gemini-2.5-flash-lite",
    ]

    def __init__(
        self,
        api_key: str | None = None,
        model_name: str | None = None,
        fallback_models: list[str] | None = None,
        circuit_breaker: ModelCircuitBreaker | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.api_key = (api_key if api_key is not None else self._resolve_env_key()).strip()
        self.model_name = (model_name or self.DEFAULT_MODEL).removeprefix("models/")
        if fallback_models is not None:
            self.fallback_models = [m.removeprefix("models/") for m in fallback_models]
        elif model_name is not None:
            self.fallback_models = [self.model_name]
        else:
            self.fallback_models = list(self.DEFAULT_FALLBACK_MODELS)

        self._circuit_breaker = circuit_breaker if circuit_breaker is not None else _GLOBAL_CIRCUIT_BREAKER
        self._owns_http_client = http_client is None
        self._http_client = http_client or httpx.Client(
            timeout=httpx.Timeout(90.0, connect=20.0, read=90.0, write=30.0)
        )

    def close(self) -> None:
        """Fecha o pool HTTP se pertencer a esta instância."""
        if self._owns_http_client:
            try:
                self._http_client.close()
            except Exception:
                pass

    def _auth_headers(self) -> dict[str, str]:
        return {
            "Content-Type": "application/json",
            "x-goog-api-key": self.api_key,
        }

    @classmethod
    def _resolve_env_key(cls) -> str:
        """Resolve a chave exclusivamente a partir do ambiente (.env / SO), sem acoplamento com UI."""
        try:
            if load_dotenv is not None:
                load_dotenv(override=False)
        except Exception:
            pass

        for alias in ("GEMINI_API", "GEMINI_API_KEY", "GOOGLE_API_KEY", "GEMINI_KEY"):
            val = os.environ.get(alias, "").strip().strip("\"'")
            if val and len(val) > 10:
                return val

        return ""

    @classmethod
    def list_available_models(cls, api_key: str) -> list[str]:
        """Lista modelos compatíveis via API usando autenticação por header x-goog-api-key."""
        fallback = list(cls.DEFAULT_FALLBACK_MODELS)
        if not api_key or len(api_key.strip()) < 10:
            return fallback

        url = cls.BASE_URL
        headers = {"x-goog-api-key": api_key.strip()}
        try:
            with httpx.Client(timeout=8.0) as client:
                resp = client.get(url, headers=headers)
                if resp.status_code == 200:
                    data = resp.json()
                    models = data.get("models", [])
                    valid_models: list[str] = []
                    deprecated_tokens = [
                        "1.0", "1.5", "2.0", "gemini-2.5-flash", "gemini-2.5-pro",
                        "vision", "text-bison", "chat-bison", "embedding", "aqa", "preview-tts",
                    ]
                    for m in models:
                        name = m.get("name", "").removeprefix("models/")
                        supported = m.get("supportedGenerationMethods", [])
                        if "generateContent" in supported and name.startswith("gemini-"):
                            if not any(dep in name for dep in deprecated_tokens):
                                valid_models.append(name)

                    if valid_models:
                        if cls.DEFAULT_MODEL in valid_models:
                            valid_models.remove(cls.DEFAULT_MODEL)
                            valid_models.insert(0, cls.DEFAULT_MODEL)
                        elif "gemini-3.6-flash" in valid_models:
                            valid_models.remove("gemini-3.6-flash")
                            valid_models.insert(0, "gemini-3.6-flash")
                        return valid_models
        except Exception as exc:
            logger.warning("Falha na descoberta de modelos via API: %s", scrub_secret(str(exc), api_key))

        return fallback

    def is_configured(self) -> bool:
        """Verifica se a chave da API está devidamente configurada."""
        return bool(self.api_key and len(self.api_key.strip()) > 10)

    def _convert_messages_to_gemini_contents(
        self, messages: list[ChatMessage]
    ) -> list[dict[str, Any]]:
        """Converte mensagens do domínio para o wire-format da API Gemini."""
        contents: list[dict[str, Any]] = []

        for msg in messages:
            if msg.role == ChatRole.USER:
                contents.append({"role": "user", "parts": [{"text": msg.content}]})
            elif msg.role == ChatRole.MODEL:
                raw_parts = msg.raw_parts or msg.provider_metadata.get("raw_parts")
                if raw_parts:
                    contents.append({"role": "model", "parts": raw_parts})
                else:
                    parts: list[dict[str, Any]] = []
                    if msg.content:
                        parts.append({"text": msg.content})
                    for tc in msg.tool_calls:
                        call_obj: dict[str, Any] = {
                            "functionCall": {
                                "name": tc.name,
                                "args": tc.args,
                            }
                        }
                        if tc.id:
                            call_obj["functionCall"]["id"] = tc.id
                        sig = tc.thought_signature or tc.provider_metadata.get("thought_signature")
                        if sig:
                            call_obj["thoughtSignature"] = sig
                        parts.append(call_obj)
                    if parts:
                        contents.append({"role": "model", "parts": parts})
            elif msg.role == ChatRole.TOOL:
                parts = []
                for tr in msg.tool_results:
                    resp_obj: dict[str, Any] = {
                        "functionResponse": {
                            "name": tr.name,
                            "response": {"output": tr.content},
                        }
                    }
                    if tr.id:
                        resp_obj["functionResponse"]["id"] = tr.id
                    parts.append(resp_obj)
                if parts:
                    contents.append({"role": "user", "parts": parts})

        return contents

    def _build_payload(
        self,
        contents: list[dict[str, Any]],
        current_model: str,
        system_instruction: str | None = None,
        tools_declarations: list[dict[str, Any]] | None = None,
        temperature: float = 0.2,
        response_schema: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        gen_config: dict[str, Any] = {
            "maxOutputTokens": 2048,
        }
        if current_model.startswith("gemini-3"):
            gen_config["thinkingConfig"] = {"thinkingLevel": "LOW"}
        elif temperature is not None:
            gen_config["temperature"] = temperature

        if response_schema is not None:
            gen_config["responseMimeType"] = "application/json"
            gen_config["responseSchema"] = response_schema

        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": gen_config,
        }
        if system_instruction:
            payload["systemInstruction"] = {"parts": [{"text": system_instruction}]}
        if tools_declarations:
            payload["tools"] = [{"functionDeclarations": tools_declarations}]
        return payload

    def _ordered_models_cascade(self) -> list[str]:
        cascade: list[str] = [self.model_name]
        for m in self.fallback_models:
            if m not in cascade:
                cascade.append(m)

        available = [m for m in cascade if not self._circuit_breaker.is_open(m)]
        return available if available else cascade

    def generate_content(
        self,
        messages: list[ChatMessage],
        system_instruction: str | None = None,
        tools_declarations: list[dict[str, Any]] | None = None,
        temperature: float = 0.2,
        response_schema: dict[str, Any] | None = None,
    ) -> AIResponse:
        """Executa geração de conteúdo com failover por circuit breaker e autenticação em header."""
        if not self.is_configured():
            return AIResponse(
                content="",
                is_success=False,
                error_message="Chave de API de IA não configurada. Informe sua chave em Configurações para utilizar o assistente.",
            )

        contents = self._convert_messages_to_gemini_contents(messages)
        if not contents:
            return AIResponse(content="", is_success=False, error_message="Nenhuma mensagem para envio.")

        models_cascade = self._ordered_models_cascade()
        hit_quota_429 = False
        last_error_detail = ""
        t0 = time.monotonic()

        for model_idx, current_model in enumerate(models_cascade):
            url = f"{self.BASE_URL}/{current_model}:generateContent"
            payload = self._build_payload(
                contents=contents,
                current_model=current_model,
                system_instruction=system_instruction,
                tools_declarations=tools_declarations,
                temperature=temperature,
                response_schema=response_schema,
            )

            has_more_models = model_idx < len(models_cascade) - 1
            max_retries = 2 if not has_more_models else 0
            switch_to_next_model = False

            for attempt in range(max_retries + 1):
                try:
                    resp = self._http_client.post(
                        url,
                        headers=self._auth_headers(),
                        json=payload,
                    )

                    if resp.status_code == 200:
                        data = resp.json()
                        usage = data.get("usageMetadata") or {}
                        tokens_in = usage.get("promptTokenCount")
                        tokens_out = usage.get("candidatesTokenCount")
                        latency_ms = (time.monotonic() - t0) * 1000.0
                        fallback_triggered = current_model != self.model_name

                        candidates = data.get("candidates", [])
                        if not candidates:
                            return AIResponse(
                                content="Não foi possível gerar uma resposta para esta consulta.",
                                is_success=True,
                                model_used=current_model,
                                fallback_triggered=fallback_triggered,
                                tokens_in=tokens_in,
                                tokens_out=tokens_out,
                                latency_ms=latency_ms,
                            )

                        first_candidate = candidates[0]
                        content_obj = first_candidate.get("content", {})
                        parts = content_obj.get("parts", [])

                        text_fragments: list[str] = []
                        tool_calls: list[ToolCall] = []

                        for part in parts:
                            if part.get("thought", False):
                                continue
                            if "text" in part and part["text"]:
                                text_fragments.append(part["text"])
                            if "functionCall" in part:
                                fc = part["functionCall"]
                                sig = (
                                    part.get("thoughtSignature")
                                    or part.get("thought_signature")
                                    or fc.get("thoughtSignature")
                                    or fc.get("thought_signature")
                                )
                                tool_calls.append(
                                    ToolCall(
                                        name=fc.get("name", ""),
                                        args=fc.get("args", {}),
                                        id=fc.get("id"),
                                        thought_signature=sig,
                                        provider_metadata={"thought_signature": sig} if sig else {},
                                    )
                                )

                        finish_reason = first_candidate.get("finishReason", "STOP")
                        full_text = "".join(text_fragments).strip()

                        return AIResponse(
                            content=full_text,
                            tool_calls=tool_calls,
                            is_success=True,
                            finish_reason=finish_reason,
                            raw_parts=parts,
                            provider_metadata={"raw_parts": parts},
                            model_used=current_model,
                            fallback_triggered=fallback_triggered,
                            tokens_in=tokens_in,
                            tokens_out=tokens_out,
                            latency_ms=latency_ms,
                        )

                    elif resp.status_code == 429:
                        hit_quota_429 = True
                        self._circuit_breaker.trip(current_model)
                        logger.warning("Modelo '%s' atingiu cota/rate limit (HTTP 429).", current_model)
                        if has_more_models:
                            switch_to_next_model = True
                            break
                        last_error_detail = "Limite de taxa ou cota atingido na API de IA."
                        switch_to_next_model = True
                        break

                    elif resp.status_code == 503:
                        if attempt < max_retries:
                            base_wait = (2 ** attempt) * 1.5
                            wait_seconds = base_wait + random.uniform(0.1, 0.5)
                            logger.warning(
                                "HTTP 503 (alta demanda temporária). Nova tentativa em %.2fs...",
                                wait_seconds,
                            )
                            time.sleep(wait_seconds)
                            continue
                        if has_more_models:
                            switch_to_next_model = True
                            break
                        last_error_detail = (
                            f"O modelo '{current_model}' está temporariamente sob alta demanda (HTTP 503). "
                            "Aguarde alguns segundos ou selecione outro modelo em Configurações."
                        )
                        switch_to_next_model = True
                        break

                    elif resp.status_code == 404:
                        self._circuit_breaker.trip(current_model, cooldown_override=600.0)
                        logger.warning("Modelo '%s' indisponível (HTTP 404).", current_model)
                        if has_more_models:
                            switch_to_next_model = True
                            break
                        err_data = resp.json().get("error", {})
                        err_msg = scrub_secret(
                            err_data.get("message", f"Modelo '{current_model}' indisponível."),
                            self.api_key,
                        )
                        last_error_detail = f"Modelo indisponível: {err_msg}"
                        switch_to_next_model = True
                        break

                    elif resp.status_code in (400, 401, 403):
                        err_data = resp.json().get("error", {})
                        err_msg = scrub_secret(
                            err_data.get("message", "Chave de API inválida ou parâmetros incorretos."),
                            self.api_key,
                        )
                        logger.warning("Falha de autenticação/parâmetros (%s): %s", mask_secret(self.api_key), err_msg)
                        return AIResponse(
                            content="",
                            is_success=False,
                            error_message=f"Erro na API de IA: {err_msg}",
                            model_used=current_model,
                            latency_ms=(time.monotonic() - t0) * 1000.0,
                        )

                    else:
                        err_msg = ""
                        try:
                            err_msg = scrub_secret(resp.json().get("error", {}).get("message", ""), self.api_key)
                        except Exception:
                            pass
                        detail = f": {err_msg}" if err_msg else f" (HTTP {resp.status_code})."
                        if has_more_models:
                            switch_to_next_model = True
                            break
                        last_error_detail = f"Falha na comunicação com a API de IA{detail}"
                        switch_to_next_model = True
                        break

                except httpx.TimeoutException:
                    logger.warning("Timeout ao consultar modelo '%s'.", current_model)
                    if has_more_models:
                        switch_to_next_model = True
                        break
                    last_error_detail = "Tempo limite de resposta esgotado na API de IA. Tente enviar a pergunta novamente."
                    switch_to_next_model = True
                    break
                except Exception as exc:
                    safe_exc = scrub_secret(str(exc), self.api_key)
                    logger.warning("Exceção inesperada para modelo '%s': %s", current_model, safe_exc)
                    if has_more_models:
                        switch_to_next_model = True
                        break
                    last_error_detail = f"Erro ao conectar com a API de IA: {safe_exc}"
                    switch_to_next_model = True
                    break

            if not switch_to_next_model:
                break

        latency_ms = (time.monotonic() - t0) * 1000.0
        if hit_quota_429:
            return AIResponse(
                content="",
                is_success=False,
                error_message=(
                    f"Limite de taxa ou cota esgotado nos modelos ({', '.join(models_cascade)}). "
                    "Aguarde alguns segundos ou utilize sua chave pessoal em Configurações."
                ),
                latency_ms=latency_ms,
            )

        return AIResponse(
            content="",
            is_success=False,
            error_message=last_error_detail or "Não foi possível obter resposta da API de IA.",
            latency_ms=latency_ms,
        )

    def stream_content(
        self,
        messages: list[ChatMessage],
        system_instruction: str | None = None,
        temperature: float = 0.2,
    ) -> Iterator[str]:
        """Envia consulta em modo streaming SSE (:streamGenerateContent?alt=sse)."""
        if not self.is_configured():
            return

        contents = self._convert_messages_to_gemini_contents(messages)
        if not contents:
            return

        models_cascade = self._ordered_models_cascade()
        for current_model in models_cascade:
            url = f"{self.BASE_URL}/{current_model}:streamGenerateContent?alt=sse"
            payload = self._build_payload(
                contents=contents,
                current_model=current_model,
                system_instruction=system_instruction,
                tools_declarations=None,
                temperature=temperature,
            )
            try:
                with self._http_client.stream(
                    "POST",
                    url,
                    headers=self._auth_headers(),
                    json=payload,
                ) as resp:
                    if resp.status_code == 429:
                        self._circuit_breaker.trip(current_model)
                        continue
                    if resp.status_code != 200:
                        continue
                    yielded = False
                    for line in resp.iter_lines():
                        if not line or not line.startswith("data:"):
                            continue
                        raw_json = line[5:].strip()
                        if not raw_json or raw_json == "[DONE]":
                            continue
                        try:
                            chunk = json.loads(raw_json)
                        except json.JSONDecodeError:
                            continue
                        for cand in chunk.get("candidates", []):
                            for part in cand.get("content", {}).get("parts", []):
                                if not part.get("thought", False) and part.get("text"):
                                    yielded = True
                                    yield str(part["text"])
                    if yielded:
                        return
            except Exception as exc:
                logger.warning("Falha em streaming no modelo '%s': %s", current_model, scrub_secret(str(exc), self.api_key))
                continue
