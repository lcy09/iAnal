"""Synchronous LLM client for iAnal / evident-research (Opencode Go route).

The client talks to an OpenAI-compatible ``POST {base_url}/chat/completions``
endpoint.  It reads configuration from the process environment first and from
``<root>/.env`` second.  API keys are never printed, logged, or embedded in
error messages or object reprs.
"""

from __future__ import annotations

import json
import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from dotenv import dotenv_values

__all__ = [
    "LLMError",
    "LLMConfigError",
    "LLMTimeoutError",
    "LLMHTTPError",
    "LLMParseError",
    "LLMConfig",
    "load_llm_config",
    "sanitize_text",
    "LLMClient",
]

_DEFAULT_TIMEOUT_SECONDS = 90.0
_DEFAULT_USER_AGENT = "iAnal-demo/0.1"

_HTTP_HINTS: dict[int, str] = {
    400: "bad request (check LLM_MODEL and required headers such as x-opencode-session)",
    401: "invalid/expired API key or missing authentication",
    402: "insufficient balance (Console balance route)",
    403: "forbidden (check key permissions, Privacy Region Global, Go entitlement/model access)",
    404: "not found (check LLM_BASE_URL and LLM_MODEL)",
    429: "rate/usage limit or budget reached",
}

_SK_TOKEN_RE = re.compile(r"(oc_sk_|sk-)[A-Za-z0-9_\-]{4,}")
_BEARER_TOKEN_RE = re.compile(r"(?i)\b(Bearer)\s+[A-Za-z0-9._\-]{4,}")
_FENCED_BLOCK_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.IGNORECASE | re.DOTALL)


class LLMError(Exception):
    """Base class for sanitized LLM client failures."""

    def __init__(
        self,
        message: str = "",
        *,
        usage: dict[str, Any] | None = None,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.usage: dict[str, Any] | None = usage
        self.status_code: int | None = status_code


class LLMConfigError(LLMError):
    """Invalid or missing LLM configuration / client arguments."""


class LLMTimeoutError(LLMError):
    """The LLM request exceeded its timeout."""


class LLMHTTPError(LLMError):
    """The LLM endpoint returned a non-2xx HTTP status."""


class LLMParseError(LLMError):
    """The response (or its message content) was not a valid JSON object."""


@dataclass
class LLMConfig:
    """Resolved LLM client configuration.  ``api_key`` is excluded from reprs."""

    base_url: str
    api_key: str = field(repr=False)
    model: str
    timeout_seconds: float = _DEFAULT_TIMEOUT_SECONDS
    user_agent: str = _DEFAULT_USER_AGENT


def _is_placeholder_key(key: str) -> bool:
    lowered = key.lower()
    return (
        "replace_with_your_key" in lowered
        or "你的key" in lowered
        or lowered.startswith("oc_sk_replace")
        or lowered == "oc_sk_..."
    )


def load_llm_config(root: str | Path) -> LLMConfig:
    """Load LLM configuration from ``os.environ`` (preferred) and ``<root>/.env``."""

    env_path = Path(root) / ".env"
    try:
        dotenv_data: dict[str, str | None] = dotenv_values(env_path) or {}
    except Exception:
        raise LLMConfigError("failed to read .env configuration") from None

    def get(name: str) -> str:
        raw: object
        if name in os.environ:
            raw = os.environ[name]
        else:
            raw = dotenv_data.get(name)
        return str(raw).strip() if raw is not None else ""

    base_url = get("LLM_BASE_URL")
    api_key = get("LLM_API_KEY")
    model = get("LLM_MODEL")

    missing = [
        name
        for name, value in (
            ("LLM_BASE_URL", base_url),
            ("LLM_API_KEY", api_key),
            ("LLM_MODEL", model),
        )
        if not value
    ]
    if missing:
        raise LLMConfigError("missing required LLM configuration: " + ", ".join(missing))

    parts = urlsplit(base_url)
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        raise LLMConfigError("LLM_BASE_URL must be an http(s) URL")

    if _is_placeholder_key(api_key):
        raise LLMConfigError(
            "LLM_API_KEY looks like a placeholder; set a real key in local .env only"
        )

    timeout_seconds = _DEFAULT_TIMEOUT_SECONDS
    timeout_raw = get("LLM_TIMEOUT_SECONDS")
    if timeout_raw:
        try:
            timeout_seconds = float(timeout_raw)
        except ValueError:
            raise LLMConfigError("LLM_TIMEOUT_SECONDS must be a positive number") from None
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise LLMConfigError("LLM_TIMEOUT_SECONDS must be a positive number")

    return LLMConfig(
        base_url=base_url,
        api_key=api_key,
        model=model,
        timeout_seconds=timeout_seconds,
    )


def sanitize_text(text: str, secret: str = "") -> str:
    """Redact secrets/sk-like tokens, flatten newlines, and cap at 300 chars."""

    value = str(text)
    if secret:
        value = value.replace(secret, "[REDACTED]")
    value = _SK_TOKEN_RE.sub("[REDACTED]", value)
    value = _BEARER_TOKEN_RE.sub(r"\1 [REDACTED]", value)
    value = re.sub(r"[\r\n]+", " ", value).strip()
    return value[:300]


def _extract_json_object(content: str) -> dict[str, Any]:
    """Extract one JSON object from model content, or raise ``ValueError``."""

    text = content.strip()
    fenced = _FENCED_BLOCK_RE.fullmatch(text)
    if fenced:
        text = fenced.group(1).strip()

    try:
        parsed = json.loads(text)
    except ValueError:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("no JSON object found") from None
        try:
            parsed = json.loads(text[start : end + 1])
        except ValueError:
            raise ValueError("invalid JSON object") from None

    if not isinstance(parsed, dict):
        raise ValueError("JSON value is not an object")
    return parsed


class LLMClient:
    """Minimal synchronous Chat Completions client returning a JSON object."""

    def __init__(
        self,
        config: LLMConfig,
        *,
        session_id: str,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not isinstance(session_id, str) or not session_id.strip():
            raise LLMConfigError("session_id must be a non-empty string")
        self.config = config
        self.session_id = session_id.strip()
        self._transport = transport

    @classmethod
    def from_env(
        cls,
        root: str | Path,
        session_id: str,
        *,
        transport: httpx.BaseTransport | None = None,
        timeout: float | None = None,
    ) -> "LLMClient":
        config = load_llm_config(root)
        if timeout is not None:
            try:
                override = float(timeout)
            except (TypeError, ValueError):
                raise LLMConfigError("timeout must be a positive number") from None
            if not math.isfinite(override) or override <= 0:
                raise LLMConfigError("timeout must be a positive number")
            config.timeout_seconds = override
        return cls(config, session_id=session_id, transport=transport)

    def _extract_usage(self, data: dict[str, Any]) -> dict[str, Any]:
        raw_usage = data.get("usage")
        usage: dict[str, Any] = {}
        if isinstance(raw_usage, dict):
            for key in ("prompt_tokens", "completion_tokens", "total_tokens", "cost"):
                if key in raw_usage and raw_usage[key] is not None:
                    usage[key] = raw_usage[key]
            opencode = raw_usage.get("opencode")
            if isinstance(opencode, dict):
                for key in ("allowance", "billing_source", "list_cost", "cost"):
                    if key in opencode and opencode[key] is not None:
                        usage[key] = opencode[key]
        raw_model = data.get("model")
        usage["model"] = (
            raw_model if isinstance(raw_model, str) and raw_model else self.config.model
        )
        return usage

    def _preview(self, text: str, limit: int = 200) -> str:
        return sanitize_text(text, self.config.api_key)[:limit]

    def complete_json(
        self,
        system: str,
        user: str,
        *,
        task: str = "",
        max_tokens: int = 2500,
        temperature: float = 0.2,
        timeout: float | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Send a chat completion request and parse the reply content as a JSON object.

        Returns ``(parsed_object, usage)``.  All raised errors are sanitized.
        """

        if timeout is not None:
            try:
                effective_timeout = float(timeout)
            except (TypeError, ValueError):
                raise LLMConfigError("timeout must be a positive number") from None
        else:
            effective_timeout = float(self.config.timeout_seconds)
        if not math.isfinite(effective_timeout) or effective_timeout <= 0:
            raise LLMConfigError("timeout must be a positive number")

        url = self.config.base_url.rstrip("/") + "/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
            "User-Agent": self.config.user_agent,
            "x-opencode-session": self.session_id,
        }
        payload = {
            "model": self.config.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "max_tokens": max_tokens,
            "temperature": temperature,
            # DeepSeek V4.x Flash returns an explicit JSON answer without spending the
            # completion budget on hidden reasoning (verified against Opencode Go).
            "thinking": {"type": "disabled"},
        }
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

        try:
            with httpx.Client(
                timeout=httpx.Timeout(effective_timeout),
                transport=self._transport,
            ) as client:
                response = client.post(url, headers=headers, content=body)
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError(
                f"LLM request timed out after {effective_timeout:g}s (task={task})"
            ) from exc
        except httpx.HTTPError as exc:
            detail = sanitize_text(str(exc), self.config.api_key)
            raise LLMError(f"LLM request failed (task={task}): {detail}") from exc

        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            status_code = exc.response.status_code
            hint = _HTTP_HINTS.get(status_code, "unexpected HTTP error")
            snippet = sanitize_text(exc.response.text, self.config.api_key)
            message = f"LLM request failed with HTTP {status_code}: {hint} (task={task})"
            if snippet:
                message += f"; response: {snippet}"
            raise LLMHTTPError(message, status_code=status_code) from None

        raw_text = response.text
        try:
            data = json.loads(raw_text)
        except ValueError:
            raise LLMParseError(
                f"LLM response is not valid JSON (task={task}): {self._preview(raw_text)}"
            ) from None
        if not isinstance(data, dict):
            raise LLMParseError(
                f"LLM response JSON is not an object (task={task}): {self._preview(raw_text)}"
            ) from None

        usage = self._extract_usage(data)

        choices = data.get("choices")
        content: object = None
        if isinstance(choices, list) and choices and isinstance(choices[0], dict):
            message_obj = choices[0].get("message")
            if isinstance(message_obj, dict):
                content = message_obj.get("content")
        if not isinstance(content, str):
            raise LLMParseError(
                f"LLM response missing text choices[0].message.content (task={task})",
                usage=usage,
            )

        try:
            obj = _extract_json_object(content)
        except ValueError:
            raise LLMParseError(
                f"LLM content is not a JSON object (task={task}): {self._preview(content)}",
                usage=usage,
            ) from None

        return obj, usage
