import base64
import binascii
from dataclasses import dataclass
from datetime import UTC, datetime
import re
from typing import Any
from urllib.parse import quote

import httpx


class ProviderAdapterError(Exception):
    def __init__(self, kind: str, message: str, status_code: int | None = None):
        super().__init__(message)
        self.kind = kind
        self.status_code = status_code


@dataclass(frozen=True)
class ProviderModel:
    model_id: str
    display_name: str | None = None
    context_window: int | None = None
    input_modalities: tuple[str, ...] = ("text",)
    supports_tools: bool | None = None
    supports_structured_output: bool | None = None


@dataclass(frozen=True)
class ProviderCompletion:
    text: str
    input_tokens: int | None
    output_tokens: int | None
    estimated_cost_usd: float | None
    model_id: str


@dataclass(frozen=True)
class GeneratedImage:
    data: bytes
    model_id: str


def _safe_error(response: httpx.Response) -> ProviderAdapterError:
    try:
        payload = response.json()
        error = payload.get("error") if isinstance(payload, dict) else None
        message = str(
            (error.get("message") if isinstance(error, dict) else None)
            or (payload.get("message") if isinstance(payload, dict) else None)
            or response.text
        )
    except ValueError:
        message = response.text or "Provider returned an invalid response"
    if response.status_code == 401:
        kind = "invalid_key"
    elif response.status_code == 429:
        kind = "rate_limited"
    elif response.status_code >= 500:
        kind = "provider_unavailable"
    else:
        kind = "provider_error"
    return ProviderAdapterError(kind, message[:500], response.status_code)


class BaseProviderAdapter:
    timeout_seconds = 30.0

    def __init__(self, api_key: str):
        self.api_key = api_key

    def list_models(self) -> list[ProviderModel]:
        raise NotImplementedError

    def complete(
        self,
        model_id: str,
        system_prompt: str,
        prompt: str,
        max_tokens: int,
    ) -> ProviderCompletion:
        raise NotImplementedError

    def test_connection(self) -> list[ProviderModel]:
        return self.list_models()

    def _transport_error(self, exc: httpx.HTTPError) -> ProviderAdapterError:
        if isinstance(exc, httpx.TimeoutException):
            return ProviderAdapterError("timeout", "Provider request timed out")
        return ProviderAdapterError("provider_unavailable", "Could not reach the provider")


class OpenAICompatibleAdapter(BaseProviderAdapter):
    def __init__(
        self,
        api_key: str,
        base_url: str,
        *,
        extra_headers: dict[str, str] | None = None,
    ):
        super().__init__(api_key)
        self.base_url = base_url.rstrip("/")
        self.extra_headers = extra_headers or {}

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            **self.extra_headers,
        }

    def list_models(self) -> list[ProviderModel]:
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.get(f"{self.base_url}/models", headers=self._headers())
        except httpx.HTTPError as exc:
            raise self._transport_error(exc) from exc
        if not response.is_success:
            raise _safe_error(response)
        payload = response.json()
        rows = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise ProviderAdapterError("provider_error", "Provider returned an invalid model catalog")
        return [
            ProviderModel(
                model_id=str(row["id"]),
                display_name=str(row.get("name") or row["id"]),
            )
            for row in rows
            if isinstance(row, dict) and isinstance(row.get("id"), str)
        ]

    def complete(
        self,
        model_id: str,
        system_prompt: str,
        prompt: str,
        max_tokens: int,
    ) -> ProviderCompletion:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        body = {"model": model_id, "messages": messages, "max_tokens": max_tokens}
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.post(
                    f"{self.base_url}/chat/completions",
                    headers=self._headers(),
                    json=body,
                )
        except httpx.HTTPError as exc:
            raise self._transport_error(exc) from exc
        if not response.is_success:
            raise _safe_error(response)
        payload = response.json()
        choices = payload.get("choices") if isinstance(payload, dict) else None
        if not isinstance(choices, list) or not choices:
            raise ProviderAdapterError("provider_error", "Provider returned no completion")
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        text = message.get("content") if isinstance(message, dict) else None
        if not isinstance(text, str):
            raise ProviderAdapterError("provider_error", "Provider returned an invalid completion")
        usage = payload.get("usage") if isinstance(payload, dict) else None
        input_tokens = usage.get("prompt_tokens") if isinstance(usage, dict) else None
        output_tokens = usage.get("completion_tokens") if isinstance(usage, dict) else None
        return ProviderCompletion(
            text=text,
            input_tokens=input_tokens if isinstance(input_tokens, int) else None,
            output_tokens=output_tokens if isinstance(output_tokens, int) else None,
            estimated_cost_usd=None,
            model_id=str(payload.get("model") or model_id),
        )


class OpenAIImageAdapter(BaseProviderAdapter):
    timeout_seconds = 180.0
    supported_models = ("gpt-image-2.6-flare", "gpt-image-2.6-sunburst")

    def generate(
        self,
        *,
        model_id: str,
        prompt: str,
        size: str,
        quality: str,
        safety_identifier: str,
    ) -> GeneratedImage:
        if model_id not in self.supported_models:
            raise ProviderAdapterError("unsupported_model", "The selected image model is not supported.")
        body = {
            "model": model_id,
            "prompt": prompt,
            "size": size,
            "quality": quality,
            "output_format": "webp",
            "output_compression": 85,
            "n": 1,
            "safety_identifier": safety_identifier,
        }
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.post(
                    "https://api.openai.com/v1/images/generations",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json=body,
                )
        except httpx.HTTPError as exc:
            raise self._transport_error(exc) from exc
        if not response.is_success:
            raise _safe_error(response)
        try:
            payload = response.json()
        except ValueError as exc:
            raise ProviderAdapterError("provider_error", "Image provider returned invalid JSON") from exc
        rows = payload.get("data") if isinstance(payload, dict) else None
        encoded = rows[0].get("b64_json") if isinstance(rows, list) and rows and isinstance(rows[0], dict) else None
        if not isinstance(encoded, str):
            raise ProviderAdapterError("provider_error", "Image provider returned no image data")
        try:
            image_data = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ProviderAdapterError("provider_error", "Image provider returned invalid image data") from exc
        if not image_data or len(image_data) > 30 * 1024 * 1024:
            raise ProviderAdapterError("provider_error", "Image provider returned an unsupported image size")
        return GeneratedImage(
            data=image_data,
            model_id=str(payload.get("model") or model_id),
        )


class CloudflareWorkersAIImageAdapter:
    timeout_seconds = 180.0
    model_id = "@cf/black-forest-labs/flux-1-schnell"
    quality_steps = {"low": 2, "medium": 4, "high": 8}

    def __init__(self, account_id: str, api_token: str):
        if not re.fullmatch(r"[a-fA-F0-9]{32}", account_id):
            raise ProviderAdapterError("configuration_error", "Cloudflare Account ID is not configured correctly.")
        if not api_token.strip():
            raise ProviderAdapterError("configuration_error", "Cloudflare Workers AI token is not configured.")
        self.account_id = account_id
        self.api_token = api_token
        self.base_url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai"

    def test_connection(self) -> None:
        try:
            with httpx.Client(timeout=30.0) as client:
                response = client.get(
                    f"{self.base_url}/models/search",
                    headers={"Authorization": f"Bearer {self.api_token}"},
                    params={"search": self.model_id, "per_page": "100"},
                )
        except httpx.HTTPError as exc:
            if isinstance(exc, httpx.TimeoutException):
                raise ProviderAdapterError("timeout", "Cloudflare API request timed out.") from exc
            raise ProviderAdapterError("provider_unavailable", "Could not reach the Cloudflare API.") from exc

        self._raise_for_status(response)
        try:
            payload = response.json()
        except ValueError as exc:
            raise ProviderAdapterError("provider_error", "Cloudflare returned invalid JSON.") from exc
        if not isinstance(payload, dict) or payload.get("success") is not True:
            raise ProviderAdapterError("provider_error", "Cloudflare could not validate the Workers AI account.")
        models = payload.get("result")
        if not isinstance(models, list) or not models:
            raise ProviderAdapterError("unsupported_model", "Cloudflare did not return the configured image model.")

    def generate(
        self,
        *,
        prompt: str,
        quality: str,
    ) -> GeneratedImage:
        if quality not in self.quality_steps:
            raise ProviderAdapterError("unsupported_quality", "The selected Cloudflare inference setting is unsupported.")
        if len(prompt) > 2048:
            raise ProviderAdapterError("invalid_prompt", "Cloudflare image prompts must be 2048 characters or fewer.")
        model_path = quote(self.model_id, safe="/@-_.")
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.post(
                    f"{self.base_url}/run/{model_path}",
                    headers={
                        "Authorization": f"Bearer {self.api_token}",
                        "Content-Type": "application/json",
                    },
                    json={"prompt": prompt, "steps": self.quality_steps[quality]},
                )
        except httpx.HTTPError as exc:
            if isinstance(exc, httpx.TimeoutException):
                raise ProviderAdapterError("timeout", "Cloudflare image generation timed out.") from exc
            raise ProviderAdapterError("provider_unavailable", "Could not reach Cloudflare Workers AI.") from exc

        self._raise_for_status(response)
        try:
            payload = response.json()
        except ValueError as exc:
            raise ProviderAdapterError("provider_error", "Cloudflare returned invalid image JSON.") from exc
        if not isinstance(payload, dict):
            raise ProviderAdapterError("provider_error", "Cloudflare returned an invalid image response.")
        result = payload.get("result")
        encoded = result.get("image") if isinstance(result, dict) else None
        if payload.get("success") is not True or not isinstance(encoded, str):
            raise ProviderAdapterError("provider_error", "Cloudflare returned no generated image.")
        try:
            image_data = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ProviderAdapterError("provider_error", "Cloudflare returned invalid image data.") from exc
        if not image_data or len(image_data) > 30 * 1024 * 1024:
            raise ProviderAdapterError("provider_error", "Cloudflare returned an unsupported image size.")
        return GeneratedImage(data=image_data, model_id=self.model_id)

    @staticmethod
    def _raise_for_status(response: httpx.Response) -> None:
        if response.status_code == 401:
            raise ProviderAdapterError("invalid_key", "Cloudflare rejected the Workers AI token.", 401)
        if response.status_code == 403:
            raise ProviderAdapterError("insufficient_permissions", "The Cloudflare token lacks Workers AI permissions.", 403)
        if response.status_code == 429:
            raise ProviderAdapterError("rate_limited", "Cloudflare Workers AI rate limit was reached.", 429)
        if response.status_code >= 500:
            raise ProviderAdapterError("provider_unavailable", "Cloudflare Workers AI is temporarily unavailable.", response.status_code)
        if not response.is_success:
            raise ProviderAdapterError("provider_error", f"Cloudflare API request failed (HTTP {response.status_code}).", response.status_code)


class AnthropicAdapter(BaseProviderAdapter):
    def list_models(self) -> list[ProviderModel]:
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.get(
                    "https://api.anthropic.com/v1/models",
                    headers={
                        "x-api-key": self.api_key,
                        "anthropic-version": "2023-06-01",
                    },
                )
        except httpx.HTTPError as exc:
            raise self._transport_error(exc) from exc
        if not response.is_success:
            raise _safe_error(response)
        data = response.json().get("data")
        if not isinstance(data, list):
            raise ProviderAdapterError("provider_error", "Provider returned an invalid model catalog")
        return [
            ProviderModel(
                model_id=str(row["id"]),
                display_name=str(row.get("display_name") or row["id"]),
            )
            for row in data
            if isinstance(row, dict) and isinstance(row.get("id"), str)
        ]

    def complete(
        self,
        model_id: str,
        system_prompt: str,
        prompt: str,
        max_tokens: int,
    ) -> ProviderCompletion:
        body: dict[str, Any] = {
            "model": model_id,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens,
        }
        if system_prompt:
            body["system"] = system_prompt
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.post(
                    "https://api.anthropic.com/v1/messages",
                    headers={
                        "x-api-key": self.api_key,
                        "anthropic-version": "2023-06-01",
                        "Content-Type": "application/json",
                    },
                    json=body,
                )
        except httpx.HTTPError as exc:
            raise self._transport_error(exc) from exc
        if not response.is_success:
            raise _safe_error(response)
        payload = response.json()
        content = payload.get("content")
        text = "".join(
            block.get("text", "")
            for block in content
            if isinstance(block, dict) and block.get("type") == "text"
        ) if isinstance(content, list) else ""
        if not text:
            raise ProviderAdapterError("provider_error", "Provider returned an invalid completion")
        usage = payload.get("usage") if isinstance(payload, dict) else None
        input_tokens = usage.get("input_tokens") if isinstance(usage, dict) else None
        output_tokens = usage.get("output_tokens") if isinstance(usage, dict) else None
        return ProviderCompletion(
            text=text,
            input_tokens=input_tokens if isinstance(input_tokens, int) else None,
            output_tokens=output_tokens if isinstance(output_tokens, int) else None,
            estimated_cost_usd=None,
            model_id=str(payload.get("model") or model_id),
        )


class GeminiAdapter(BaseProviderAdapter):
    def list_models(self) -> list[ProviderModel]:
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.get(
                    "https://generativelanguage.googleapis.com/v1beta/models",
                    params={"key": self.api_key, "pageSize": 100},
                )
        except httpx.HTTPError as exc:
            raise self._transport_error(exc) from exc
        if not response.is_success:
            raise _safe_error(response)
        models = response.json().get("models")
        if not isinstance(models, list):
            raise ProviderAdapterError("provider_error", "Provider returned an invalid model catalog")
        result = []
        for row in models:
            if not isinstance(row, dict) or not isinstance(row.get("name"), str):
                continue
            methods = row.get("supportedGenerationMethods")
            if isinstance(methods, list) and "generateContent" not in methods:
                continue
            model_id = row["name"].removeprefix("models/")
            result.append(
                ProviderModel(
                    model_id=model_id,
                    display_name=row.get("displayName"),
                    context_window=row.get("inputTokenLimit"),
                    supports_tools="functionCalling" in methods if isinstance(methods, list) else None,
                )
            )
        return result

    def complete(
        self,
        model_id: str,
        system_prompt: str,
        prompt: str,
        max_tokens: int,
    ) -> ProviderCompletion:
        body: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": max_tokens},
        }
        if system_prompt:
            body["systemInstruction"] = {"parts": [{"text": system_prompt}]}
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent",
                    params={"key": self.api_key},
                    json=body,
                )
        except httpx.HTTPError as exc:
            raise self._transport_error(exc) from exc
        if not response.is_success:
            raise _safe_error(response)
        payload = response.json()
        candidates = payload.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            raise ProviderAdapterError("provider_error", "Provider returned no completion")
        parts = candidates[0].get("content", {}).get("parts")
        text = "".join(part.get("text", "") for part in parts if isinstance(part, dict)) if isinstance(parts, list) else ""
        if not text:
            raise ProviderAdapterError("provider_error", "Provider returned an invalid completion")
        usage = payload.get("usageMetadata")
        input_tokens = usage.get("promptTokenCount") if isinstance(usage, dict) else None
        output_tokens = usage.get("candidatesTokenCount") if isinstance(usage, dict) else None
        return ProviderCompletion(
            text=text,
            input_tokens=input_tokens if isinstance(input_tokens, int) else None,
            output_tokens=output_tokens if isinstance(output_tokens, int) else None,
            estimated_cost_usd=None,
            model_id=model_id,
        )


def create_adapter(provider: str, api_key: str) -> BaseProviderAdapter:
    if provider == "anthropic":
        return AnthropicAdapter(api_key)
    if provider == "gemini":
        return GeminiAdapter(api_key)
    if provider == "openai":
        return OpenAICompatibleAdapter(api_key, "https://api.openai.com/v1")
    if provider == "groq":
        return OpenAICompatibleAdapter(api_key, "https://api.groq.com/openai/v1")
    if provider == "openrouter":
        return OpenAICompatibleAdapter(api_key, "https://openrouter.ai/api/v1")
    if provider == "mistral":
        return OpenAICompatibleAdapter(api_key, "https://api.mistral.ai/v1")
    raise ProviderAdapterError("unsupported_provider", "No adapter is available for this provider")
