"""Batch store: stage songs once, re-run the same batch over and over.

The user's workflow (verbatim intent): package several test songs (Open Road
Song, Brian Wilson, future additions) into ONE multi-song CON and ONE PS4
PKG, re-deploying repeatedly while iterating on the charting algorithms —
so a batch must be SAVABLE to a JSON file and RELOADABLE later with all
files and metadata ready to go.

v0.1.48 — SELF-CONTAINED batches in a dedicated workspace folder:

    <saved_root>/<slug>.json        the batch definition
    <saved_root>/<slug>_files/      the batch's OWN copies of audio/lrc/stems

`saved_root` defaults to ``<workspace>/saved_batches/`` — a stable location
the user can see, back up, and re-run from, decoupled from the ephemeral
jobs area (the DevTestPack batch "disappeared" once when the jobs-area
contents were lost; the batches now own their files outright).

Legacy format 1 batches (``webui_jobs/batch_store/batches/*.json`` with
jobs-root-relative file paths) are MIGRATED automatically on engine start —
copied into the new layout, with the legacy files left in place untouched.

Formats:
    autorb-batch/2  files relative to ``saved_root/<slug>_files/``
    autorb-batch/1  files relative to the jobs root (legacy, still loads)
"""

from __future__ import annotations

import json
import re
import shutil
import time
import uuid
from pathlib import Path

from .jobs import JobError

BATCH_FORMAT = "autorb-batch/2"
LEGACY_BATCH_FORMAT = "autorb-batch/1"


class BatchStore:
    def __init__(self, jobs_root: Path, saved_root: Path | None = None):
        self.jobs_root = Path(jobs_root)
        self.store_root = self.jobs_root / "batch_store"
        self.batches_dir = self.store_root / "batches"  # legacy location
        # v0.1.48: the persistent, self-contained batch home
        self.saved_root = (Path(saved_root) if saved_root
                           else self.jobs_root.parent / "saved_batches")
        self.saved_root.mkdir(parents=True, exist_ok=True)
        self.batches_dir.mkdir(parents=True, exist_ok=True)
        self.migrate_legacy()

    def new_song_dir(self) -> Path:
        song_id = uuid.uuid4().hex[:8]
        d = self.store_root / song_id / "uploads"
        d.mkdir(parents=True, exist_ok=True)
        return d.parent

    def song_record(self, song_id: str, options: dict,
                    files: dict[str, str]) -> dict:
        """Serialize one staged song; file paths relative to jobs root."""
        rel_files = {}
        for role, p in files.items():
            if p:
                rp = Path(p).resolve().relative_to(self.jobs_root.resolve())
                rel_files[role] = rp.as_posix()
            else:
                rel_files[role] = None
        return {"song_id": song_id, "options": options, "files": rel_files}

    # ---- save / load ----
    def _slug(self, name: str) -> str:
        s = re.sub(r"[^a-zA-Z0-9_-]+", "_", name.strip()).strip("_")
        return (s or "batch")[:60]

    def _files_dir(self, slug: str) -> Path:
        d = self.saved_root / f"{slug}_files"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def save(self, name: str, songs: list[dict],
             ps4_pkg_id: str | None = None) -> Path:
        """Validate songs + copy their staged files into the batch's own
        folder (self-contained) + write the batch JSON. Returns its path."""
        if not name or not str(name).strip():
            raise JobError("Batch name is required")
        if not songs:
            raise JobError("Batch has no songs")
        seen = set()
        slug = self._slug(str(name))
        files_dir = self._files_dir(slug)
        stored: list[dict] = []
        for s in songs:
            sid = s.get("song_id")
            if not sid:
                raise JobError("batch song missing song_id")
            if sid in seen:
                raise JobError(f"duplicate song_id in batch: {sid}")
            seen.add(sid)
            resolved = self.resolve_song_files(s)  # raises if files vanished
            # copy the staged files into the batch's own folder
            new_files = {}
            for role, p in resolved.items():
                if not p:
                    new_files[role] = None
                    continue
                if p.is_dir():
                    # multi-file roles (e.g. stems/): copy the whole folder
                    dest = files_dir / f"{sid}_{role}"
                    if p.resolve() != dest.resolve():
                        if dest.exists():
                            shutil.rmtree(dest)
                        shutil.copytree(p, dest)
                    new_files[role] = f"{sid}_{role}"  # relative to files_dir
                else:
                    ext = p.suffix.lower() or ".bin"
                    dest = files_dir / f"{sid}_{role}{ext}"
                    if p.resolve() != dest.resolve():
                        shutil.copy2(p, dest)
                    new_files[role] = f"{sid}_{role}{ext}"  # relative to files_dir
            stored.append({
                "song_id": sid,
                "options": s.get("options") or {},
                "files": new_files,
            })
        doc = {
            "format": BATCH_FORMAT,
            "name": str(name).strip(),
            "ps4_pkg_id": ps4_pkg_id or None,
            "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "songs": stored,
        }
        path = self.saved_root / f"{slug}.json"
        path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
        return path

    def resolve_song_files(self, song: dict, batch_dir: Path | None = None) -> dict[str, Path | None]:
        """Resolve a song record's files to absolute paths, verifying each
        exists. v0.1.48: format-2 batches resolve relative to the batch's
        own ``_files`` folder; legacy format 1 resolves against the jobs
        root. Raises JobError naming the missing file otherwise."""
        files: dict[str, Path | None] = {}
        base = batch_dir if batch_dir is not None else self.jobs_root
        base = Path(base).resolve()
        for role, rel in (song.get("files") or {}).items():
            if not rel:
                files[role] = None
                continue
            p = (base / rel).resolve()
            if not p.exists():
                raise JobError(
                    f"batch song '{song.get('song_id')}' is missing its "
                    f"{role} file ({rel}) — stage the files again or pick a "
                    f"batch whose files are still present")
            if not str(p).startswith(str(base)):
                raise JobError(f"{role} path escapes the batch folder: {rel}")
            files[role] = p
        if not (files.get("audio") or files.get("stems")):
            raise JobError(
                f"batch song '{song.get('song_id')}' has neither audio nor "
                f"stems staged")
        return files

    def load(self, json_path: Path) -> dict:
        """Load + validate a batch JSON (server-side path or uploaded)."""
        json_path = Path(json_path)
        try:
            doc = json.loads(json_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            raise JobError(f"could not read batch file: {e}")
        fmt = doc.get("format")
        if fmt not in (BATCH_FORMAT, LEGACY_BATCH_FORMAT):
            raise JobError(
                f"not an AutoRB batch file (format={fmt!r}, "
                f"expected {BATCH_FORMAT!r})")
        if not isinstance(doc.get("songs"), list) or not doc["songs"]:
            raise JobError("batch file contains no songs")
        if fmt == BATCH_FORMAT:
            # files relative to the batch's own _files folder
            files_dir = json_path.parent / f"{json_path.stem}_files"
            for s in doc["songs"]:
                self.resolve_song_files(s, batch_dir=files_dir)
        else:
            for s in doc["songs"]:
                self.resolve_song_files(s)  # legacy: jobs-root relative
        return doc

    def list_saved(self) -> list[dict]:
        out = []
        for p in sorted(self.saved_root.glob("*.json")):
            try:
                doc = json.loads(p.read_text(encoding="utf-8"))
                out.append({
                    "name": doc.get("name", p.stem),
                    "file": p.name,
                    "songs": len(doc.get("songs", [])),
                    "created": doc.get("created"),
                    "path": str(p),
                })
            except Exception:
                continue
        return out

    # ---- legacy migration (webui_jobs/batch_store -> saved_batches/) ----
    def migrate_legacy(self) -> int:
        """Migrate legacy format-1 batches (and their referenced files) into
        the self-contained saved layout. Copies only; never deletes the
        legacy files. Returns the number of batches migrated."""
        migrated = 0
        for legacy in sorted(self.batches_dir.glob("*.json")):
            slug = legacy.stem
            target = self.saved_root / f"{slug}.json"
            if target.exists():
                continue  # already migrated (or a newer save took the name)
            try:
                doc = json.loads(legacy.read_text(encoding="utf-8"))
                if doc.get("format") != LEGACY_BATCH_FORMAT:
                    continue
                files_dir = self._files_dir(slug)
                for s in doc.get("songs", []):
                    for role, rel in (s.get("files") or {}).items():
                        if not rel:
                            continue
                        src = (self.jobs_root / rel).resolve()
                        if not src.exists():
                            continue  # a lost file stays lost; load() will report it
                        sid = s.get("song_id", "song")
                        dest = files_dir / f"{sid}_{role}{src.suffix.lower() or '.bin'}"
                        if src.resolve() != dest.resolve():
                            shutil.copy2(src, dest)
                        s["files"] = {
                            **(s.get("files") or {}),
                            role: dest.name,
                        }
                    s["files"] = {k: (Path(v).name if v else None)
                                  for k, v in (s.get("files") or {}).items()}
                doc["format"] = BATCH_FORMAT
                doc["migrated_from"] = str(legacy)
                target.write_text(json.dumps(doc, indent=2), encoding="utf-8")
                migrated += 1
            except Exception:
                continue  # a broken legacy batch must never block startup
        return migrated
