#!/usr/bin/env python3
"""Download synced lyrics (.lrc) for a song from lrclib.net.

The ground-truth song sets (see llm-wiki-kb/dlc_song_sets.md) need a synced
LRC per song. lrclib's API returns JSON — a SEARCH call returns an ARRAY of
records and a GET call needs artist_name+track_name+album_name+duration —
so this tool does the work and writes a proper `<Artist> - <Title>.lrc`
directly (the pipeline also accepts lrclib JSON as the --lyrics input since
v0.1.42, but a real .lrc is the cleanest form).

Usage:
    python tools/fetch_lrc.py --artist "Weezer" --title "Say It Ain't So" \
        [--duration 259] [--out "input/rockbanddlc/Weezer - Say It Aint So/Weezer - Say It Aint So.lrc"]

Selection: only records WITH synced lyrics; exact artist+title match first,
then nearest duration when --duration is given. Retries on lrclib's transient
"server busy" (503). Never fabricates: no synced lyrics -> error, exit 1.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

UA = "AutoRB-Research/1.0 (synced-lyrics fetch; contact: dev@autorb.local)"
SEARCH_URL = "https://lrclib.net/api/search?{q}"
GET_URL = ("https://lrclib.net/api/get?artist_name={a}&track_name={t}"
           "&album_name={al}&duration={d}")
RETRIES = 6

def _get_json(url: str, timeout: int = 20):
    """GET JSON with retries on lrclib's transient 503 'server busy'
    (their rate limiter is aggressive: waits ramp to ~30 s)."""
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
    """Return the best lrclib record with synced lyrics, or None."""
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
    # fall back: closest duration, then exact-title
    if duration is not None:
        synced.sort(key=lambda r: abs((r.get("duration") or 0) - duration))
        return synced[0]
    synced.sort(key=lambda r: (_norm(r.get("trackName", "")) != nt,
                               -(r.get("duration") or 0)))
    return synced[0]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--artist", required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--duration", type=int, default=None,
                    help="expected song length in seconds (disambiguates)")
    ap.add_argument("--out", type=Path, required=True, help="output .lrc path")
    ap.add_argument("--json-out", type=Path, default=None,
                    help="also save the raw lrclib JSON record")
    ap.add_argument("--force", action="store_true",
                    help="overwrite an existing .lrc")
    a = ap.parse_args()

    if a.out.exists() and not a.force:
        print(f"already exists: {a.out} (use --force to re-fetch)")
        return 0

    rec = fetch_synced(a.artist, a.title, a.duration)
    if not rec:
        print(f"ERROR: no synced lyrics on lrclib for "
              f"{a.artist} - {a.title}", file=sys.stderr)
        return 1
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(rec["syncedLyrics"], encoding="utf-8")
    n_lines = sum(1 for line in rec["syncedLyrics"].splitlines()
                  if re.match(r"\[\d+:\d+\.\d+\]", line))
    print(f"wrote {a.out} ({n_lines} synced lines, "
          f"lrclib id {rec.get('id')}, duration {rec.get('duration')}s)")
    if a.json_out:
        a.json_out.parent.mkdir(parents=True, exist_ok=True)
        a.json_out.write_text(json.dumps(rec, indent=1), encoding="utf-8")
        print(f"wrote {a.json_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
