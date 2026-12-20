"""Frozen subject inputs (brief, config, data manifest, optional update event)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from .artifacts import sha256_file

PROJECT_ID = "evident-research"
COMPANY_ID = "ianal"
DATA_DIR_REL = "data/companies/moore_threads"
UPDATE_DIR_REL = "data/updates/moore_2026q3"
INITIAL_CUTOFF = "2026-09-30"
PROMPT_VERSION = "v1.0"
PACKAGE_VERSION = "0.2.0"

_AS_OF_ROW_RE = re.compile(r"^\|\s*`as_of`\s*\|\s*([^|\n]*)\|", re.M)
_DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")
_AS_OF_FALLBACK_RE = re.compile(r"`as_of`\s*(?:=|为|是|\|)\s*\*{0,2}(\d{4}-\d{2}-\d{2})")


class InputLoadError(ValueError):
    pass


def parse_brief_as_of(brief_text: str) -> str | None:
    """Parse the ``as_of`` date from the brief metadata row (or explicit as_of=...)."""

    text = brief_text or ""
    row = _AS_OF_ROW_RE.search(text)
    if row:
        m = _DATE_RE.search(row.group(1))
        return m.group(1) if m else None
    m = _AS_OF_FALLBACK_RE.search(text)
    return m.group(1) if m else None


def update_event_available_at(update_manifest: dict) -> str | None:
    if not isinstance(update_manifest, dict):
        return None
    event = update_manifest.get("event")
    if isinstance(event, dict) and event.get("available_at"):
        return str(event["available_at"])
    if update_manifest.get("available_at"):
        return str(update_manifest["available_at"])
    return None


@dataclass(frozen=True)
class SubjectInputs:
    root: Path
    project_id: str
    company_id: str
    subject: dict
    as_of: str
    report_languages: tuple[str, ...]
    config: dict
    brief_text: str
    data_manifest: dict
    update_manifest: dict | None
    brief_hash: str
    config_hash: str
    data_manifest_hash: str
    update_manifest_hash: str | None
    sources_by_id: dict
    initial_source_ids: tuple[str, ...]
    update_source_ids: tuple[str, ...]
    is_update_run: bool

    @property
    def limits(self) -> dict:
        return dict(self.config.get("budgets", {}))

    @property
    def policy(self) -> dict:
        return dict(self.config.get("policy", {}))

    def source_ids_for(self, *, include_update: bool | None = None) -> set[str]:
        include = self.is_update_run if include_update is None else include_update
        ids = set(self.initial_source_ids)
        if include:
            ids.update(self.update_source_ids)
        return ids

    def sources_for(self, *, include_update: bool | None = None) -> dict:
        include = self.is_update_run if include_update is None else include_update
        ids = self.source_ids_for(include_update=include)
        return {k: v for k, v in self.sources_by_id.items() if k in ids}


def config_path(root: str | Path) -> Path:
    return Path(root) / DATA_DIR_REL / "config.json"


def brief_path(root: str | Path) -> Path:
    return Path(root) / DATA_DIR_REL / "brief.md"


def data_manifest_path(root: str | Path) -> Path:
    return Path(root) / DATA_DIR_REL / "manifest.json"


def update_manifest_path(root: str | Path) -> Path:
    return Path(root) / UPDATE_DIR_REL / "manifest.json"


def load_subject_inputs(root: str | Path, *, for_update: bool = False) -> SubjectInputs:
    """Load frozen inputs without applying gate policy (gates do validation)."""

    root = Path(root)
    cpath = config_path(root)
    bpath = brief_path(root)
    mpath = data_manifest_path(root)
    for p in (cpath, bpath, mpath):
        if not p.is_file():
            raise InputLoadError(f"missing input file: {p}")
    config = json.loads(cpath.read_text(encoding="utf-8"))
    brief_text = bpath.read_text(encoding="utf-8")
    data_manifest = json.loads(mpath.read_text(encoding="utf-8"))

    update_manifest = None
    update_hash = None
    update_sources: list[dict] = []
    if for_update:
        upath = update_manifest_path(root)
        if not upath.is_file():
            raise InputLoadError(f"missing update manifest: {upath}")
        update_manifest = json.loads(upath.read_text(encoding="utf-8"))
        update_hash = sha256_file(upath)
        raw_sources = update_manifest.get("sources")
        if isinstance(raw_sources, list):
            update_sources = [s for s in raw_sources if isinstance(s, dict) and isinstance(s.get("source_id"), str)]

    initial_sources = [s for s in data_manifest.get("sources", []) if isinstance(s, dict) and s.get("source_id")]
    sources_by_id: dict[str, dict] = {}
    for src in initial_sources:
        sources_by_id[src["source_id"]] = src
    if update_manifest is not None:
        for src in update_sources:
            sources_by_id[src["source_id"]] = src

    as_of = parse_brief_as_of(brief_text)
    if for_update:
        event_as_of = update_event_available_at(update_manifest or {})
        if event_as_of:
            as_of = event_as_of
    if not as_of:
        raise InputLoadError("cannot parse as_of from brief.md / update manifest")

    return SubjectInputs(
        root=root,
        project_id=str(config.get("project_id", PROJECT_ID)),
        company_id=str(config.get("company_id", COMPANY_ID)),
        subject=dict(config.get("subject", {})),
        as_of=as_of,
        report_languages=tuple(config.get("report_languages", [])),
        config=config,
        brief_text=brief_text,
        data_manifest=data_manifest,
        update_manifest=update_manifest,
        brief_hash=sha256_file(bpath),
        config_hash=sha256_file(cpath),
        data_manifest_hash=sha256_file(mpath),
        update_manifest_hash=update_hash,
        sources_by_id=sources_by_id,
        initial_source_ids=tuple(s["source_id"] for s in initial_sources),
        update_source_ids=tuple(s["source_id"] for s in update_sources),
        is_update_run=for_update,
    )
