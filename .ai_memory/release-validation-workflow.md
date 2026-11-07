---
name: release-validation-workflow
description: "How releases are tagged, validated, and audited in AutoRB (audit tool, benchmark songs, PNA lesson) — the release/PR/Pages workflow I must follow"
metadata:
  node_type: memory
  type: project
  originSessionId: 1da62c8c-2a31-4d74-867a-5910bdb836b9
  modified: 2026-10-23T23:01:02.967Z
---

**Release workflow (user-driven, hook-enforced):** I NEVER commit/push/tag (CLAUDE.md FORBIDDEN list). Cycle: I stage changes + suggest a commit message → user commits/pushes/tags (`v0.1.33`-style, or `vX-alphaNN` test tags) → user says "monitor and thoroughly validate" → I (1) pre-verify the tag contents (`git show vX:file`), (2) set a `Monitor` on the run id (`gh run list`), (3) when green, pull `release-audit-report` artifact + run `python tools/audit_release.py --tag vX --work-dir /tmp/auditX --strict` locally (in background — takes ~25 min because stage 5b converts songs), (4) report PASS/FAIL tables.

**The release audit (`tools/audit_release.py`)**: 6 stages (CI state / release assets / wheel source-parity / notes contract / fresh-venv smoke + **5b functional conversion** / tag hygiene). Stage 5b converts real songs through the wheel-installed CLI and validates artifacts (instrument note counts ≥10, CON/MOGG sizes). Two tiers: (1) committed FREE benchmark "Tisk Tisk Sadness" by Trans Atlantic Rage (CC BY-NC-ND, `tools/test_data/`, re-fetch via `fetch_benchmark.sh`) — runs in CI; (2) `tools/test_data/local/` is git-ignored — ORS mp3+lrc live there, converted in LOCAL audits only. **Never commit copyrighted material** — enforced by `test_no_copyrighted_material_in_committed_tree`. Full docs: `llm-wiki-kb/release_process.md` + CLAUDE.md Release Rules (incl. "never claim a release is good without a green CI audit job or passing local --strict audit").

**History of what the audit caught** (all "works in devcontainer ≠ works in release" class): crepe/madmom/scikit-learn build-time pkg_resources breaks, `autorb.transcribe.instruments` missing from `[tool.setuptools].packages` (wheels shipped with NO instrument charting), `webui/static/index.html` missing package-data, wheel filename dash in PEP 440 local segment (pip "Invalid build number"), external `basic_pitch` import instead of vendored `autorb.pitch`, missing httpx2, instrumentals crashing step4_sync (two `[-1]`-on-empty IndexErrors). Green releases: v0.1.32-alpha01, v0.1.33(-alpha01).

**GitHub Pages (v0.1.34 lesson — PR #4)**: a public https Pages page CANNOT call a loopback engine — Chrome Private Network Access denies the loopback address space, and uvicorn answers the PNA preflight with `400 Disallowed CORS private-network`. So `docs/index.html` is a LANDING page (install → `python -m webui.server` → open http://127.0.0.1:7860); the engine serves the real control panel same-origin. Guard: `tests/check_pages_landing.py` (runs in pages.yml + pytest; landing must instruct, must contain NO engine-calling code, docs/ must DIFFER from webui/static). pages.yml uses `configure-pages@v5` with `enablement: true` (self-heals a missing Pages site). pages.yml triggers ONLY on main pushes (paths: docs/**, webui/static/**, the yml) + workflow_dispatch — so **the Pages fix can only be fully tested by merging to main**, then I validate the live site in-browser.

**PR workflow**: PR #3 (merged 2026-10-22) = the big branch (full-band charting, web UI, release audit). PR #4 = the Pages landing-page fix (branch `feature/github-pages-web-app-landing-page-getting-started`). I may edit PR titles/bodies via `gh pr edit` (allowed); never create/merge. After merge: validate the deployed Pages site (curl content == docs/index.html, in-browser Playwright checks of the landing page's links/instructions).

Related: [[guitar-strum-backbone-approach]], [[bn-pipeline-oom-avoidance]], [[strip-merge-position-aware]]
