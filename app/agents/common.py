"""Shared helpers for the P3 LLM agents (prompt loading, output errors)."""

from __future__ import annotations

import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PROMPTS_DIR = REPO_ROOT / "prompts"
REFERENCES_DIR = REPO_ROOT / "references"


class AgentOutputError(ValueError):
    """The LLM returned schema-invalid or non-compliant output (retryable)."""


def load_prompt(name: str, *, subdir: str = "prompts") -> str:
    base = PROMPTS_DIR if subdir == "prompts" else REFERENCES_DIR
    path = base / name
    if not path.is_file():
        raise FileNotFoundError(f"prompt file missing: {path}")
    return path.read_text(encoding="utf-8")


def with_output_spec(system_prompt: str, output_spec: str) -> str:
    return (
        system_prompt.rstrip()
        + "\n\n---\n## 本次任务输出要求（只输出一个严格 JSON object，不要 Markdown 代码围栏）\n"
        + output_spec.strip()
        + "\n"
    )


def json_user(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def strip_code_fence(text: str) -> str:
    """Strip a single outer ```markdown / ``` fence if the LLM wrapped the draft."""

    s = (text or "").strip()
    if s.startswith("```"):
        lines = s.splitlines()
        if len(lines) >= 2 and lines[-1].strip().startswith("```"):
            return "\n".join(lines[1:-1]).strip()
    return s
