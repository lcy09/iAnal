#!/usr/bin/env python3
"""Opencode Go connectivity smoke test for iAnal / evident-research (P1).

- Reads project-root `.env` (LLM_BASE_URL / LLM_API_KEY / LLM_MODEL / LLM_TIMEOUT_SECONDS).
- Sends ONE minimal OpenAI-compatible Chat Completions request.
- Never prints the API key or Authorization header.
- Uses only the Python standard library (works before `pip install -r requirements.txt`).

Usage (from project root):
    python scripts/smoke_llm.py
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

USER_AGENT = "iAnal-demo/0.1"
SYSTEM_PROMPT = "You are a connectivity probe. Reply with a tiny JSON object."
USER_PROMPT = 'Return exactly this JSON and nothing else: {"ok": true}'


def load_dotenv(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        values[key] = val
    return values


def sanitize(text: str, secret: str) -> str:
    if secret:
        text = text.replace(secret, "[REDACTED]")
    return text.replace("\n", " ").strip()[:300]


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    root = Path(__file__).resolve().parents[1]
    env_path = root / ".env"
    values = load_dotenv(env_path)

    def get(name: str, default: str = "") -> str:
        return os.environ.get(name) or values.get(name) or default

    if not env_path.exists():
        print(f"[FAIL] .env not found at {env_path}")
        print("       Run: Copy-Item .env.example .env  (then edit .env locally; never share the key)")
        return 2

    base_url = get("LLM_BASE_URL").rstrip("/")
    api_key = get("LLM_API_KEY")
    model = get("LLM_MODEL")
    timeout_raw = get("LLM_TIMEOUT_SECONDS", "90")

    missing = [k for k, v in (("LLM_BASE_URL", base_url), ("LLM_API_KEY", api_key), ("LLM_MODEL", model)) if not v]
    if missing:
        print("[FAIL] missing required value(s) in .env: " + ", ".join(missing))
        return 2
    if api_key.startswith("oc_sk_replace"):
        print("[FAIL] LLM_API_KEY is still the placeholder. Paste your real key into local .env only.")
        return 2
    try:
        timeout = float(timeout_raw)
    except ValueError:
        timeout = 90.0

    url = base_url + "/chat/completions"
    session_id = "smoke-" + time.strftime("%Y%m%d-%H%M%S")
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": USER_PROMPT},
        ],
        "max_tokens": 64,
        "temperature": 0,
    }
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "Authorization": "Bearer " + api_key,
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
        "x-opencode-session": session_id,
    }

    print(f"POST {url}")
    print(f"model={model} timeout={timeout:g}s session={session_id} user_agent={USER_AGENT}")
    started = time.perf_counter()
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            status = resp.status
    except urllib.error.HTTPError as exc:
        elapsed = time.perf_counter() - started
        raw = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
        detail = sanitize(raw, api_key)
        hint = {
            400: "bad request (check LLM_MODEL / required headers like x-opencode-session)",
            401: "invalid/expired key or missing auth",
            402: "insufficient balance (Console balance route)",
            403: "forbidden: permission/Privacy Region Global/Go entitlement/-free model not allowed for external clients",
            404: "not found: check LLM_BASE_URL and LLM_MODEL",
            429: "rate/usage limit or budget reached",
        }.get(exc.code, "unexpected HTTP error")
        print(f"[FAIL] HTTP {exc.code} after {elapsed:.1f}s: {hint}")
        if detail:
            print(f"       server: {detail}")
        return 1
    except Exception as exc:  # timeout, DNS, network, etc.
        elapsed = time.perf_counter() - started
        print(f"[FAIL] network/timeout error after {elapsed:.1f}s: {sanitize(str(exc), api_key)}")
        return 1

    elapsed = time.perf_counter() - started
    try:
        parsed = json.loads(body)
    except json.JSONDecodeError:
        print(f"[FAIL] HTTP {status} but response is not JSON (len={len(body)})")
        return 1

    choices = parsed.get("choices") or []
    content = ""
    if choices:
        content = ((choices[0] or {}).get("message") or {}).get("content") or ""
    usage = parsed.get("usage") or {}
    usage_brief = {k: usage.get(k) for k in ("prompt_tokens", "completion_tokens", "total_tokens", "cost") if k in usage}
    opencode = usage.get("opencode") or {}
    if isinstance(opencode, dict):
        for k in ("billing_source", "allowance", "list_cost"):
            if k in opencode:
                usage_brief[k] = opencode.get(k)
    print(f"OK status={status} model={parsed.get('model', model)} elapsed={elapsed:.2f}s")
    print(f"   response_model={parsed.get('model', model)} content_len={len(content)} usage={json.dumps(usage_brief, ensure_ascii=False)}")
    print(f"   response_preview={content[:120]!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
