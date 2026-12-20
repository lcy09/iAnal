"""P3 tests for app.agents.llm_client (unittest + httpx.MockTransport, no real LLM)."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx

from app.agents.llm_client import (
    LLMClient,
    LLMConfig,
    LLMConfigError,
    LLMError,
    LLMHTTPError,
    LLMParseError,
    LLMTimeoutError,
    load_llm_config,
    sanitize_text,
)

DUMMY_KEY = "oc_sk_unit_test_dummy_12345"
BASE_URL = "https://llm.example.test/v1"
MODEL = "deepseek-v4.1-flash"
SESSION_ID = "run-test-session-001"
ENV_KEYS = ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL", "LLM_TIMEOUT_SECONDS")


def make_config(**overrides) -> LLMConfig:
    values = {"base_url": BASE_URL, "api_key": DUMMY_KEY, "model": MODEL}
    values.update(overrides)
    return LLMConfig(**values)


def chat_response(
    content: str,
    *,
    usage: dict | None = None,
    model: str | None = MODEL,
    request: httpx.Request | None = None,
    status: int = 200,
) -> httpx.Response:
    payload: dict = {
        "id": "chatcmpl-test",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
    }
    if model is not None:
        payload["model"] = model
    if usage is not None:
        payload["usage"] = usage
    return httpx.Response(status, json=payload, request=request)


def make_client(
    handler,
    *,
    config: LLMConfig | None = None,
    session_id: str = SESSION_ID,
) -> LLMClient:
    return LLMClient(
        config or make_config(),
        session_id=session_id,
        transport=httpx.MockTransport(handler),
    )


def make_content_client(
    content: str,
    *,
    usage: dict | None = None,
    model: str | None = MODEL,
) -> LLMClient:
    def handler(request: httpx.Request) -> httpx.Response:
        return chat_response(content, usage=usage, model=model, request=request)

    return make_client(handler)


def env_text(**overrides) -> str:
    values = {
        "LLM_BASE_URL": BASE_URL,
        "LLM_API_KEY": DUMMY_KEY,
        "LLM_MODEL": MODEL,
        "LLM_TIMEOUT_SECONDS": "42.5",
    }
    values.update(overrides)
    return "".join(f"{key}={value}\n" for key, value in values.items() if value is not None)


class EnvIsolatedTestCase(unittest.TestCase):
    """Run each test with temp root and without real LLM_* process env vars."""

    def setUp(self) -> None:
        saved: dict[str, str] = {}
        for key in ENV_KEYS:
            if key in os.environ:
                saved[key] = os.environ.pop(key)
        self.addCleanup(self._restore_env, saved)
        self._tmp = tempfile.TemporaryDirectory(prefix="ianal-llm-test-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    @staticmethod
    def _restore_env(saved: dict[str, str]) -> None:
        for key in ENV_KEYS:
            os.environ.pop(key, None)
        os.environ.update(saved)

    def write_env(self, content: str) -> Path:
        path = self.root / ".env"
        path.write_text(content, encoding="utf-8")
        return path


class TestSanitizeText(unittest.TestCase):
    def test_replaces_explicit_secret_everywhere(self):
        out = sanitize_text(f"first {DUMMY_KEY} second {DUMMY_KEY}", DUMMY_KEY)
        self.assertNotIn(DUMMY_KEY, out)
        self.assertEqual(out.count("[REDACTED]"), 2)

    def test_redacts_sk_like_tokens_by_default(self):
        out = sanitize_text("keys: oc_sk_abcdef123456 and sk-proj-abcdef123456")
        self.assertNotIn("oc_sk_abcdef123456", out)
        self.assertNotIn("sk-proj-abcdef123456", out)
        self.assertIn("[REDACTED]", out)

    def test_redacts_authorization_bearer_tokens(self):
        out = sanitize_text("Authorization: Bearer abcdef1234567890")
        self.assertNotIn("abcdef1234567890", out)
        self.assertIn("Bearer [REDACTED]", out)

    def test_collapses_newlines_and_truncates(self):
        out = sanitize_text("a\r\nb\nc\n\n" + "x" * 500)
        self.assertNotIn("\n", out)
        self.assertNotIn("\r", out)
        self.assertEqual(len(out), 300)
        self.assertTrue(out.startswith("a b c"))

    def test_empty_text(self):
        self.assertEqual(sanitize_text(""), "")


class TestLoadLLMConfig(EnvIsolatedTestCase):
    def test_loads_valid_dotenv(self):
        self.write_env(env_text())
        config = load_llm_config(self.root)
        self.assertIsInstance(config, LLMConfig)
        self.assertEqual(config.base_url, BASE_URL)
        self.assertEqual(config.api_key, DUMMY_KEY)
        self.assertEqual(config.model, MODEL)
        self.assertEqual(config.timeout_seconds, 42.5)
        self.assertEqual(config.user_agent, "iAnal-demo/0.1")

    def test_accepts_root_as_string(self):
        self.write_env(env_text())
        config = load_llm_config(str(self.root))
        self.assertEqual(config.model, MODEL)

    def test_repr_and_str_hide_api_key(self):
        self.write_env(env_text())
        config = load_llm_config(self.root)
        for rendered in (repr(config), str(config), f"{config}"):
            self.assertNotIn(DUMMY_KEY, rendered)
            self.assertNotIn("oc_sk_", rendered)
            self.assertNotIn("api_key", rendered)
        self.assertIn("LLMConfig(", repr(config))
        self.assertIn(MODEL, repr(config))

    def test_defaults_timeout_and_user_agent(self):
        self.write_env(env_text(LLM_TIMEOUT_SECONDS=None))
        config = load_llm_config(self.root)
        self.assertEqual(config.timeout_seconds, 90.0)
        self.assertEqual(config.user_agent, "iAnal-demo/0.1")

    def test_environment_overrides_dotenv(self):
        self.write_env(env_text())
        override = {
            "LLM_BASE_URL": "http://localhost:8123/v1",
            "LLM_API_KEY": "oc_sk_env_override_99999",
            "LLM_MODEL": "env-override-model",
            "LLM_TIMEOUT_SECONDS": "12.5",
        }
        with mock.patch.dict(os.environ, override):
            config = load_llm_config(self.root)
        self.assertEqual(config.base_url, "http://localhost:8123/v1")
        self.assertEqual(config.api_key, "oc_sk_env_override_99999")
        self.assertEqual(config.model, "env-override-model")
        self.assertEqual(config.timeout_seconds, 12.5)

    def test_partial_environment_override_keeps_dotenv_values(self):
        self.write_env(env_text())
        with mock.patch.dict(os.environ, {"LLM_MODEL": "only-model-overridden"}):
            config = load_llm_config(self.root)
        self.assertEqual(config.base_url, BASE_URL)
        self.assertEqual(config.api_key, DUMMY_KEY)
        self.assertEqual(config.model, "only-model-overridden")
        self.assertEqual(config.timeout_seconds, 42.5)

    def test_placeholder_keys_rejected_without_echoing_key(self):
        placeholders = [
            "oc_sk_replace_with_your_key",
            "oc_sk_replace_me_12345",
            "my_replace_with_your_key_token",
            "oc_sk_你的key",
            "oc_sk_...",
        ]
        for placeholder in placeholders:
            with self.subTest(placeholder=placeholder):
                self.write_env(env_text(LLM_API_KEY=placeholder))
                with self.assertRaises(LLMConfigError) as ctx:
                    load_llm_config(self.root)
                message = str(ctx.exception)
                self.assertIn("LLM_API_KEY", message)
                self.assertNotIn(placeholder, message)
                self.assertNotIn("oc_sk_", message)

    def test_missing_fields_list_only_names(self):
        with self.assertRaises(LLMConfigError) as ctx:
            load_llm_config(self.root)
        message = str(ctx.exception)
        for name in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"):
            self.assertIn(name, message)
        self.assertNotIn(DUMMY_KEY, message)

    def test_missing_single_field_does_not_echo_other_values(self):
        secret = "oc_sk_should_not_appear_12345"
        self.write_env(env_text(LLM_MODEL=None, LLM_API_KEY=secret))
        with self.assertRaises(LLMConfigError) as ctx:
            load_llm_config(self.root)
        message = str(ctx.exception)
        self.assertIn("LLM_MODEL", message)
        self.assertNotIn("LLM_BASE_URL", message)
        self.assertNotIn(secret, message)
        self.assertNotIn("oc_sk_", message)

    def test_empty_env_value_is_missing(self):
        self.write_env(env_text(LLM_API_KEY=""))
        with self.assertRaises(LLMConfigError) as ctx:
            load_llm_config(self.root)
        message = str(ctx.exception)
        self.assertIn("LLM_API_KEY", message)
        self.assertNotIn("LLM_BASE_URL", message)

    def test_empty_api_key_in_environ_overrides_dotenv(self):
        self.write_env(env_text())
        with mock.patch.dict(os.environ, {"LLM_API_KEY": ""}):
            with self.assertRaises(LLMConfigError) as ctx:
                load_llm_config(self.root)
        self.assertIn("LLM_API_KEY", str(ctx.exception))

    def test_none_dotenv_values_treated_as_missing(self):
        self.write_env("LLM_BASE_URL\nLLM_API_KEY\nLLM_MODEL\n")
        with self.assertRaises(LLMConfigError) as ctx:
            load_llm_config(self.root)
        message = str(ctx.exception)
        for name in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"):
            self.assertIn(name, message)

    def test_invalid_base_url_rejected(self):
        for bad in ("ftp://llm.example.test/v1", "llm.example.test/v1", "https://", "not a url"):
            with self.subTest(base_url=bad):
                self.write_env(env_text(LLM_BASE_URL=bad))
                with self.assertRaises(LLMConfigError) as ctx:
                    load_llm_config(self.root)
                self.assertIn("LLM_BASE_URL", str(ctx.exception))
                self.assertNotIn(DUMMY_KEY, str(ctx.exception))

    def test_invalid_timeout_rejected(self):
        for bad in ("abc", "0", "-5", "nan", "inf"):
            with self.subTest(timeout=bad):
                self.write_env(env_text(LLM_TIMEOUT_SECONDS=bad))
                with self.assertRaises(LLMConfigError) as ctx:
                    load_llm_config(self.root)
                self.assertIn("LLM_TIMEOUT_SECONDS", str(ctx.exception))
                self.assertNotIn(DUMMY_KEY, str(ctx.exception))

    def test_empty_timeout_uses_default(self):
        self.write_env(env_text(LLM_TIMEOUT_SECONDS=""))
        config = load_llm_config(self.root)
        self.assertEqual(config.timeout_seconds, 90.0)


class TestRequestAndSuccess(EnvIsolatedTestCase):
    def test_request_construction_headers_and_body(self):
        captured: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            captured.append(request)
            return chat_response(
                '{"ok": true}',
                usage={
                    "prompt_tokens": 11,
                    "completion_tokens": 7,
                    "total_tokens": 18,
                    "cost": 0.0012,
                    "ignored": "x",
                },
                request=request,
            )

        client = make_client(handler, config=make_config(base_url=BASE_URL + "/"))
        obj, usage = client.complete_json(
            "系统提示：只输出 JSON",
            "用户问题：你好",
            task="unit.request",
            max_tokens=321,
            temperature=0.1,
            timeout=17.0,
        )

        self.assertEqual(obj, {"ok": True})
        self.assertEqual(
            usage,
            {
                "prompt_tokens": 11,
                "completion_tokens": 7,
                "total_tokens": 18,
                "cost": 0.0012,
                "model": MODEL,
            },
        )

        self.assertEqual(len(captured), 1)
        request = captured[0]
        self.assertEqual(request.method, "POST")
        self.assertEqual(str(request.url), BASE_URL + "/chat/completions")
        self.assertEqual(request.headers["authorization"], f"Bearer {DUMMY_KEY}")
        self.assertEqual(request.headers["content-type"], "application/json")
        self.assertEqual(request.headers["user-agent"], "iAnal-demo/0.1")
        self.assertEqual(request.headers["x-opencode-session"], SESSION_ID)
        self.assertEqual(request.extensions["timeout"]["read"], 17.0)
        self.assertEqual(
            json.loads(request.content.decode("utf-8")),
            {
                "model": MODEL,
                "messages": [
                    {"role": "system", "content": "系统提示：只输出 JSON"},
                    {"role": "user", "content": "用户问题：你好"},
                ],
                "max_tokens": 321,
                "temperature": 0.1,
                "thinking": {"type": "disabled"},
            },
        )
        self.assertIn("系统提示".encode("utf-8"), request.content)
        self.assertNotIn(b"\\u7cfb", request.content)

    def test_session_header_stable_across_calls_and_defaults(self):
        captured: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            captured.append(request)
            return chat_response('{"n": 1}', request=request)

        client = make_client(handler)
        for idx in range(2):
            obj, usage = client.complete_json("sys", f"user-{idx}")
            self.assertEqual(obj, {"n": 1})
            self.assertEqual(usage, {"model": MODEL})

        self.assertEqual(len(captured), 2)
        for request in captured:
            self.assertEqual(request.headers["x-opencode-session"], SESSION_ID)
            self.assertEqual(request.headers["authorization"], f"Bearer {DUMMY_KEY}")
            body = json.loads(request.content.decode("utf-8"))
            self.assertEqual(body["max_tokens"], 2500)
            self.assertEqual(body["temperature"], 0.2)
            self.assertEqual(request.extensions["timeout"]["read"], 90.0)
        users = [
            json.loads(request.content.decode("utf-8"))["messages"][1]["content"]
            for request in captured
        ]
        self.assertEqual(users, ["user-0", "user-1"])

    def test_usage_flattens_opencode_and_ignores_unknowns(self):
        raw_usage = {
            "prompt_tokens": 100,
            "completion_tokens": 50,
            "total_tokens": 150,
            "cost": 0.05,
            "prompt_tokens_details": {"cached_tokens": 10},
            "opencode": {
                "allowance": {"remaining": 0.82, "limit": 1.0},
                "billing_source": "go",
                "list_cost": 0.04,
                "cost": 0.03,
                "extra": "ignored",
            },
        }

        def handler(request: httpx.Request) -> httpx.Response:
            return chat_response('{"ok": true}', usage=raw_usage, request=request)

        obj, usage = make_client(handler).complete_json("s", "u")
        self.assertEqual(obj, {"ok": True})
        self.assertEqual(
            usage,
            {
                "prompt_tokens": 100,
                "completion_tokens": 50,
                "total_tokens": 150,
                "cost": 0.03,
                "allowance": {"remaining": 0.82, "limit": 1.0},
                "billing_source": "go",
                "list_cost": 0.04,
                "model": MODEL,
            },
        )
        self.assertNotIn("prompt_tokens_details", usage)
        self.assertNotIn("extra", usage)
        self.assertNotIn("opencode", usage)

    def test_usage_without_opencode_cost_keeps_top_level_cost(self):
        raw_usage = {
            "prompt_tokens": 3,
            "cost": 0.07,
            "opencode": {
                "allowance": 0.5,
                "billing_source": "go",
                "list_cost": 0.06,
                "cost": None,
            },
        }

        def handler(request: httpx.Request) -> httpx.Response:
            return chat_response('{"ok": true}', usage=raw_usage, request=request)

        _, usage = make_client(handler).complete_json("s", "u")
        self.assertEqual(
            usage,
            {
                "prompt_tokens": 3,
                "cost": 0.07,
                "allowance": 0.5,
                "billing_source": "go",
                "list_cost": 0.06,
                "model": MODEL,
            },
        )

    def test_usage_falls_back_to_config_model(self):
        for model in (None, ""):
            with self.subTest(model=model):
                client = make_content_client('{"ok": true}', usage=None, model=model)
                obj, usage = client.complete_json("s", "u")
                self.assertEqual(obj, {"ok": True})
                self.assertEqual(usage, {"model": MODEL})

    def test_usage_uses_response_model_when_present(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return chat_response(
                '{"ok": true}',
                usage={"prompt_tokens": 1},
                model="response-model-99",
                request=request,
            )

        _, usage = make_client(handler).complete_json("s", "u")
        self.assertEqual(usage, {"prompt_tokens": 1, "model": "response-model-99"})

    def test_fenced_json_variants(self):
        cases = [
            ('```json\n{"a": 1, "zh": "中文"}\n```', {"a": 1, "zh": "中文"}),
            ('```\n{"a": 2}\n```', {"a": 2}),
            ('  ```JSON\n{"a": 3}\n```  ', {"a": 3}),
            ('```json {"a": 4}```', {"a": 4}),
        ]
        for content, expected in cases:
            with self.subTest(content=content):
                obj, _ = make_content_client(content).complete_json("s", "u")
                self.assertEqual(obj, expected)

    def test_json_embedded_in_surrounding_text(self):
        cases = [
            (
                'Here is the result:\n{"verdict": "clean", "findings": []}\nThanks.',
                {"verdict": "clean", "findings": []},
            ),
            ('prefix {"a": {"b": [1, 2]}} suffix', {"a": {"b": [1, 2]}}),
            ('{"ok": true} trailing commentary', {"ok": True}),
            (
                '{\n  "pretty": true,\n  "nested": {"x": 1}\n}',
                {"pretty": True, "nested": {"x": 1}},
            ),
        ]
        for content, expected in cases:
            with self.subTest(content=content):
                obj, _ = make_content_client(content).complete_json("s", "u")
                self.assertEqual(obj, expected)


class TestCompleteJsonErrors(EnvIsolatedTestCase):
    def test_http_401_is_sanitized_http_error(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                401,
                json={"error": {"message": f"Invalid API key: {DUMMY_KEY}"}},
                request=request,
            )

        with self.assertRaises(LLMHTTPError) as ctx:
            make_client(handler).complete_json("s", "u", task="unit.401")
        exc = ctx.exception
        self.assertIsInstance(exc, LLMError)
        self.assertEqual(exc.status_code, 401)
        self.assertIsNone(exc.usage)
        message = str(exc)
        self.assertIn("401", message)
        self.assertIn("invalid", message.lower())
        self.assertIn("key", message.lower())
        self.assertNotIn(DUMMY_KEY, message)
        self.assertNotIn("oc_sk_", message)
        self.assertIn("[REDACTED]", message)

    def test_http_400_hint_and_truncated_sanitized_body(self):
        body = f'{{"error":"MissingSessionID","leak":"{DUMMY_KEY}"}}' + " " + "z" * 600

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(400, text=body, request=request)

        with self.assertRaises(LLMHTTPError) as ctx:
            make_client(handler).complete_json("s", "u", task="unit.400")
        exc = ctx.exception
        message = str(exc)
        self.assertEqual(exc.status_code, 400)
        self.assertIn("bad request", message.lower())
        self.assertIn("MissingSessionID", message)
        self.assertNotIn(DUMMY_KEY, message)
        self.assertNotIn("oc_sk_", message)
        self.assertIn("[REDACTED]", message)
        self.assertLess(len(message), 520)
        self.assertLessEqual(message.count("z"), 300)

    def test_http_402_403_404_429_have_hints_and_no_key(self):
        cases = [
            (402, "balance"),
            (403, "forbidden"),
            (404, "not found"),
            (429, "rate"),
        ]
        for status, keyword in cases:
            with self.subTest(status=status):

                def handler(request: httpx.Request, _status: int = status) -> httpx.Response:
                    return httpx.Response(
                        _status,
                        json={"error": f"status {_status} for {DUMMY_KEY}"},
                        request=request,
                    )

                with self.assertRaises(LLMHTTPError) as ctx:
                    make_client(handler).complete_json("s", "u")
                exc = ctx.exception
                message = str(exc)
                self.assertEqual(exc.status_code, status)
                self.assertIn(str(status), message)
                self.assertIn(keyword, message.lower())
                self.assertNotIn(DUMMY_KEY, message)
                self.assertNotIn("oc_sk_", message)
                self.assertIsNone(exc.usage)

    def test_timeout_raises_timeout_error(self):
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("simulated read timeout", request=request)

        with self.assertRaises(LLMTimeoutError) as ctx:
            make_client(handler).complete_json(
                "s", "u", task="researcher.draft", timeout=12.5
            )
        exc = ctx.exception
        self.assertIsInstance(exc, LLMError)
        self.assertEqual(
            str(exc), "LLM request timed out after 12.5s (task=researcher.draft)"
        )
        self.assertIsNone(exc.status_code)
        self.assertIsNone(exc.usage)
        self.assertNotIn(DUMMY_KEY, str(exc))

    def test_timeout_uses_config_timeout(self):
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectTimeout("connect timeout", request=request)

        client = make_client(handler, config=make_config(timeout_seconds=7.5))
        with self.assertRaises(LLMTimeoutError) as ctx:
            client.complete_json("s", "u", task="unit.config-timeout")
        self.assertEqual(
            str(ctx.exception),
            "LLM request timed out after 7.5s (task=unit.config-timeout)",
        )

    def test_network_error_raises_sanitized_base_llm_error(self):
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError(f"cannot connect using key {DUMMY_KEY}", request=request)

        with self.assertRaises(LLMError) as ctx:
            make_client(handler).complete_json("s", "u", task="unit.network")
        exc = ctx.exception
        self.assertNotIsInstance(exc, LLMHTTPError)
        self.assertNotIsInstance(exc, LLMTimeoutError)
        self.assertNotIsInstance(exc, LLMParseError)
        self.assertIsNone(exc.status_code)
        self.assertIsNone(exc.usage)
        message = str(exc)
        self.assertIn("cannot connect", message)
        self.assertNotIn(DUMMY_KEY, message)
        self.assertNotIn("oc_sk_", message)
        self.assertIn("[REDACTED]", message)

    def test_non_json_content_raises_parse_error_with_usage(self):
        raw_usage = {
            "prompt_tokens": 5,
            "completion_tokens": 6,
            "total_tokens": 11,
            "cost": 0.01,
        }
        client = make_content_client("This is not JSON at all.", usage=raw_usage)
        with self.assertRaises(LLMParseError) as ctx:
            client.complete_json("s", "u", task="unit.parse")
        exc = ctx.exception
        self.assertIsInstance(exc, LLMError)
        self.assertIsNone(exc.status_code)
        self.assertEqual(
            exc.usage,
            {
                "prompt_tokens": 5,
                "completion_tokens": 6,
                "total_tokens": 11,
                "cost": 0.01,
                "model": MODEL,
            },
        )
        message = str(exc)
        self.assertIn("This is not JSON at all.", message)
        self.assertIn("JSON object", message)
        self.assertNotIn(DUMMY_KEY, message)

    def test_parse_error_preview_is_sanitized_and_short(self):
        content = f"no json here {DUMMY_KEY} " + "x" * 500
        client = make_content_client(content)
        with self.assertRaises(LLMParseError) as ctx:
            client.complete_json("s", "u")
        message = str(ctx.exception)
        self.assertNotIn(DUMMY_KEY, message)
        self.assertNotIn("oc_sk_", message)
        self.assertIn("[REDACTED]", message)
        prefix = "LLM content is not a JSON object (task=): "
        self.assertTrue(message.startswith(prefix))
        self.assertLessEqual(len(message[len(prefix) :]), 200)
        self.assertLessEqual(message.count("x"), 200)
        self.assertIsNotNone(ctx.exception.usage)

    def test_json_array_content_raises_parse_error(self):
        cases = ['[{"a": 1}]', "```json\n[1, 2, 3]\n```", "[]"]
        for content in cases:
            with self.subTest(content=content):
                client = make_content_client(content, usage={"total_tokens": 9})
                with self.assertRaises(LLMParseError) as ctx:
                    client.complete_json("s", "u")
                self.assertEqual(
                    ctx.exception.usage, {"total_tokens": 9, "model": MODEL}
                )
                self.assertNotIn("oc_sk_", str(ctx.exception))

    def test_invalid_or_scalar_json_content_raises_parse_error(self):
        cases = [
            '"just a string"',
            "42",
            "true",
            "null",
            "",
            '{"unclosed": 1',
            'prefix {"bad": } suffix',
            "```json\nnot json\n```",
        ]
        for content in cases:
            with self.subTest(content=content):
                client = make_content_client(content, usage={"prompt_tokens": 2})
                with self.assertRaises(LLMParseError) as ctx:
                    client.complete_json("s", "u")
                self.assertIsInstance(ctx.exception.usage, dict)
                self.assertEqual(ctx.exception.usage["model"], MODEL)

    def test_missing_or_non_string_content_raises_parse_error(self):
        payloads = [
            {"choices": [], "usage": {"prompt_tokens": 1}, "model": MODEL},
            {
                "choices": [{"message": {"content": None}}],
                "usage": {"prompt_tokens": 1},
                "model": MODEL,
            },
            {
                "choices": [
                    {"message": {"content": [{"type": "text", "text": "{}"}]}}
                ],
                "usage": {"prompt_tokens": 1},
                "model": MODEL,
            },
            {"usage": {"prompt_tokens": 1}, "model": MODEL},
            {
                "choices": ["not-a-dict"],
                "usage": {"prompt_tokens": 1},
                "model": MODEL,
            },
        ]
        for payload in payloads:
            with self.subTest(payload=payload):

                def handler(
                    request: httpx.Request, _payload: dict = payload
                ) -> httpx.Response:
                    return httpx.Response(200, json=_payload, request=request)

                with self.assertRaises(LLMParseError) as ctx:
                    make_client(handler).complete_json("s", "u", task="unit.choice")
                exc = ctx.exception
                self.assertIn("choices[0].message.content", str(exc))
                self.assertEqual(exc.usage, {"prompt_tokens": 1, "model": MODEL})
                self.assertNotIn(DUMMY_KEY, str(exc))

    def test_outer_response_not_json_raises_parse_error(self):
        secret = "oc_sk_outer_response_secret_999"
        body = f"<html>oops {secret}</html>" + "y" * 500

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, text=body, request=request)

        with self.assertRaises(LLMParseError) as ctx:
            make_client(handler).complete_json("s", "u", task="unit.outer")
        exc = ctx.exception
        self.assertIsNone(exc.usage)
        message = str(exc)
        self.assertIn("oops", message)
        self.assertNotIn(secret, message)
        self.assertNotIn("oc_sk_", message)
        self.assertIn("[REDACTED]", message)
        self.assertLessEqual(message.count("y"), 200)

    def test_outer_response_json_not_object_raises_parse_error(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=[1, 2, 3], request=request)

        with self.assertRaises(LLMParseError) as ctx:
            make_client(handler).complete_json("s", "u")
        exc = ctx.exception
        self.assertIsNone(exc.usage)
        self.assertIn("not an object", str(exc))


class TestClientInitAndFromEnv(EnvIsolatedTestCase):
    def test_empty_or_blank_session_id_rejected(self):
        for bad in ("", "   ", "\t\n"):
            with self.subTest(session_id=bad):
                with self.assertRaises(LLMConfigError) as ctx:
                    LLMClient(make_config(), session_id=bad)
                self.assertIn("session_id", str(ctx.exception))
                self.assertNotIn(DUMMY_KEY, str(ctx.exception))

    def test_init_does_not_call_transport(self):
        called = False

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal called
            called = True
            raise AssertionError("transport must not be called during init")

        config = make_config()
        client = LLMClient(
            config, session_id=SESSION_ID, transport=httpx.MockTransport(handler)
        )
        self.assertIs(client.config, config)
        self.assertEqual(client.session_id, SESSION_ID)
        self.assertFalse(called)

    def test_complete_json_invalid_timeout_rejected_before_network(self):
        called = False

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal called
            called = True
            return chat_response('{"ok": true}', request=request)

        client = make_client(handler)
        for bad in (0, -2, "nope"):
            with self.subTest(timeout=bad):
                with self.assertRaises(LLMConfigError):
                    client.complete_json("s", "u", timeout=bad)
        self.assertFalse(called)

    def test_from_env_uses_dotenv_and_transport(self):
        self.write_env(env_text(LLM_TIMEOUT_SECONDS="33.5"))
        captured: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            captured.append(request)
            return chat_response('{"from_env": true}', request=request)

        client = LLMClient.from_env(
            self.root, "run-from-env-1", transport=httpx.MockTransport(handler)
        )
        self.assertEqual(client.config.timeout_seconds, 33.5)
        obj, usage = client.complete_json("sys", "usr", task="unit.from_env")
        self.assertEqual(obj, {"from_env": True})
        self.assertEqual(usage, {"model": MODEL})
        self.assertEqual(len(captured), 1)
        request = captured[0]
        self.assertEqual(str(request.url), BASE_URL + "/chat/completions")
        self.assertEqual(request.headers["authorization"], f"Bearer {DUMMY_KEY}")
        self.assertEqual(request.headers["x-opencode-session"], "run-from-env-1")
        self.assertEqual(request.extensions["timeout"]["read"], 33.5)
        body = json.loads(request.content.decode("utf-8"))
        self.assertEqual(body["model"], MODEL)

    def test_from_env_timeout_override(self):
        self.write_env(env_text(LLM_TIMEOUT_SECONDS="33.5"))
        captured: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            captured.append(request)
            return chat_response('{"ok": true}', request=request)

        client = LLMClient.from_env(
            self.root,
            "run-timeout-override",
            transport=httpx.MockTransport(handler),
            timeout=19.5,
        )
        self.assertEqual(client.config.timeout_seconds, 19.5)
        client.complete_json("s", "u")
        self.assertEqual(captured[0].extensions["timeout"]["read"], 19.5)

    def test_from_env_invalid_timeout_override_rejected(self):
        self.write_env(env_text())
        for bad in (0, -1, "abc", float("nan"), float("inf")):
            with self.subTest(timeout=bad):
                with self.assertRaises(LLMConfigError):
                    LLMClient.from_env(self.root, "run-bad-timeout", timeout=bad)

    def test_from_env_respects_environment_override(self):
        self.write_env(env_text())
        override = {
            "LLM_BASE_URL": "http://127.0.0.1:9999/v1",
            "LLM_API_KEY": "oc_sk_env_from_env_77777",
            "LLM_MODEL": "env-model",
        }
        captured: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            captured.append(request)
            return chat_response('{"ok": true}', request=request)

        with mock.patch.dict(os.environ, override):
            client = LLMClient.from_env(
                self.root,
                "run-env-override",
                transport=httpx.MockTransport(handler),
            )
            client.complete_json("s", "u")
        request = captured[0]
        self.assertEqual(str(request.url), "http://127.0.0.1:9999/v1/chat/completions")
        self.assertEqual(
            request.headers["authorization"], "Bearer oc_sk_env_from_env_77777"
        )
        self.assertEqual(
            json.loads(request.content.decode("utf-8"))["model"], "env-model"
        )

    def test_from_env_missing_config_raises(self):
        with self.assertRaises(LLMConfigError) as ctx:
            LLMClient.from_env(self.root, "run-missing")
        message = str(ctx.exception)
        self.assertIn("LLM_API_KEY", message)
        self.assertNotIn(DUMMY_KEY, message)


if __name__ == "__main__":
    unittest.main()
