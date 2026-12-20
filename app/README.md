# app/ — P2+ implementation skeleton

This directory is intentionally a **placeholder in P1**. Per `task.md` (build order P2–P5), the implementation will add:

- `main.py` — FastAPI entry (page routes, API, static assets)
- `api/routes.py` — REST endpoints (`/api/runs`, pause/resume/approve/reject/cancel, artifacts)
- `core/` — state machine, controller, budget, artifacts/hashing, gates, recovery, manifest, updates, versioning
- `agents/` — LLM client, orchestrator, researcher, reviewer
- `tools/` — evidence, pit, finance, report (bilingual), wording, citations
- `templates/` — Jinja2 pages + `memo.zh.html.j2`, `memo.en.html.j2`
- `static/` — CSS/JS (polling, buttons, evidence popover, zh/en switch)

H1/H2 sign-off is recorded in `docs/owner-log.md` §3 (approved by the Owner on 2026-12-20), and the E-07 smoke test returned `OK`. P2+ implementation starts after the first manual `git push` succeeds; see `task.md` §11 build order.
