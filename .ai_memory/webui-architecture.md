---
name: webui-architecture
description: "Web UI engine internals — two-tier benchmark songs, local/ git-ignored ORS, output-folder browse, batch JSON, headless reveal"
metadata:
  node_type: memory
  type: project
  originSessionId: 1da62c8c-2a31-4d74-867a-5910bdb836b9
  modified: 2026-10-23T23:01:33.073Z
---

**webui/ package** (engine = FastAPI, `python -m webui.server` / `autorb-webui`, default 127.0.0.1:7860; env `AUTORB_WEBUI_PORT/HOST/JOBS`): wraps the REAL CLI as a subprocess (never re-implements pipeline logic). Jobs one-at-a-time via a single worker thread (`webui/jobs.py`); progress parsed from CLI stage markers + Demucs strip counters (`webui/progress.py`). Batches (`webui/batch.py`): stage songs → durable `batch_store/` → save/load `batch_store/batches/<name>.json` (format `autorb-batch/1`) → run each song → package all CONs via `--package-con-dir` into ONE multi-song CON + ONE PS4 PKG (stable PKG ID field for re-deploys).

**Key endpoints**: `/api/upload` (multipart; `output_dir` form field = user-chosen output root, validated writable), `/api/jobs/{id}/start|reveal|cancel|files`, `/api/browse?path=&roots=` (engine-filesystem directory listing for the output-folder picker — directories only, never file names/contents), `/api/batch/songs|save|load|run`, `/api/capabilities`.

**UI contract** (`webui/static/index.html`, single file, inline CSS/JS): section 0 = output folder (display shows `<folder>/<job>`, Browse… dialog navigates engine fs, "Select this folder" picks where you're standing, ↺ Auto resets; click-to-copy output-path chip appears on job finish). File drop zones are native `<label for=…>` + off-screen `.fileinp` inputs (the v0.1.24 bug: inputs nested INSIDE click-forwarding divs → browser re-entrancy guard suppressed everything; also the results text's raw `<title>` swallowed the entire script block — escape angle brackets in HTML text). CMD/CTRL+V paste fallback (armed-flag guard, native paste wins). `busy` state greys Chart/Add/Run/Save/Clear for the WHOLE run (released when poll sees a terminal state, not when the fetch resolves). Drums/bass/guitar/keys + separators + FT knobs + solo-charting (EXPERIMENTAL) all exposed.

**Reveal (Show in Explorer)**: `webui/reveal.py` — headless detection (no DISPLAY/WAYLAND_DISPLAY on Linux → `ok: False` + copyable path, never a silent no-op); openers checked for exit code AND stderr (`gio` exits 0 while failing!); `gio` needs the `open` SUBCOMMAND (bare `gio <path>` prints usage). Batch jobs reveal `con_pack/` (where the PKG lives).

**Local test songs**: `tools/test_data/local/` (git-ignored) — ORS mp3+lrc copies there are auto-converted by audit stage 5b AND by any local `audit_release.py` run. See [[release-validation-workflow]].

**drums.py note**: madmom/scikit-learn were removed from requirements (same fresh-install breakage class as crepe); the madmom call site is a guarded import with a librosa fallback, itself only a fallback since ADTOF is the primary drum transcriber. Wheel-only installs therefore exercise the librosa path — a behavior difference the devcontainer never sees.
