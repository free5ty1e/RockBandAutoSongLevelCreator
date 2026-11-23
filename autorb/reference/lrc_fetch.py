"""Synced-lyrics (.lrc) fetch from lrclib.net (v0.1.49 → shipped).

The core fetch used by tools/fetch_lrc.py (standalone CLI) and by the
pipeline's `--auto-lrc` stage (the web UI's "Auto-download lyrics" checkbox):
when the user supplies no LRC, the pipeline fetches the best synced record
from lrclib.net and writes a real .lrc into the output folder.

lrclib notes (learned the hard way): the search API returns a JSON ARRAY;
records without `syncedLyrics` are plain-text only (unusable for charting);
their rate limiter answers 503 aggressively — retry with ramping backoff;
never fabricate — no synced record means an error, not an empty file.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

UA = "AutoRB-Research/1.0 (synced-lyrics fetch; contact: dev@autorb.local)"
SEARCH_URL = "https://lrclib.net/api/search?{q}"
RETRIES = 6


def _get_json(url: str, timeout: int = 20):
    """GET JSON with retries on lrclib's transient 503 'server busy'."""
    for attempt in range(RETRIES):
        req = urllib.request.Request(url, headers={"User-Agent": UA,
                                                   "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as e:
            if e.code == 503 and attempt < RETRIES - 1:
                time.sleep(min(30.0, 3.0 * (attempt + 1) ** 2))
                continue
            if e.code == 404:
                return None
            raise
        except urllib.error.URLError:
            if attempt < RETRIES - 1:
                time.sleep(min(30.0, 3.0 * (attempt + 1) ** 2))
                continue
            raise
    return None


def _norm(s: str) -> str:
    s = re.sub(r"\(.*?\)", "", s.lower())
    return " ".join(re.sub(r"[^a-z0-9']+", " ", s).split())


def fetch_synced(artist: str, title: str, duration: int | None = None,
                 http_json=None) -> dict | None:
    """Return the best lrclib record with synced lyrics, or None.

    Selection: only records WITH synced lyrics; exact artist+title first,
    then nearest duration when given."""
    fetch = http_json or _get_json
    q = urllib.parse.urlencode({"track_name": title, "artist_name": artist})
    records = fetch(SEARCH_URL.format(q=q))
    if not records:
        return None
    if isinstance(records, dict):
        records = [records]
    synced = [r for r in records if r.get("syncedLyrics")]
    if not synced:
        return None
    na, nt = _norm(artist), _norm(title)
    for r in synced:
        if _norm(r.get("artistName", "")) == na and _norm(r.get("trackName", "")) == nt:
            if duration is None or r.get("duration") in (None, duration):
                return r
    if duration is not None:
        synced.sort(key=lambda r: abs((r.get("duration") or 0) - duration))
        return synced[0]
    synced.sort(key=lambda r: (_norm(r.get("trackName", "")) != nt,
                               -(r.get("duration") or 0)))
    return synced[0]


def fetch_and_write(artist: str, title: str, out_path: Path,
                    duration: int | None = None,
                    force: bool = False, http_json=None) -> Path | None:
    """Fetch the synced lyrics and write a real .lrc file. Returns the path
    or None (no synced record). Existing files are kept unless force."""
    out_path = Path(out_path)
    if out_path.exists() and not force:
        return out_path
    rec = fetch_synced(artist, title, duration, http_json=http_json)
    if not rec:
        return None
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(rec["syncedLyrics"], encoding="utf-8")
    return out_path
