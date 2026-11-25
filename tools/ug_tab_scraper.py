#!/usr/bin/env python3
"""Search Ultimate Guitar for a song's tab, fetch the text tab, parse it.

The UG search page embeds tab URLs in an escaped JSON blob (the search page
itself is fetchable — the tab PAGES are too, with the content embedded in
`[tab]...` blocks using literal `\\r\\n` newlines). This tool does the full
chain: search → tab page → extract → parse → strum columns.

Usage:
    python tools/ug_tab_scraper.py --artist "Eve 6" --title "Open Road Song"
    python tools/ug_tab_scraper.py --artist "Eve 6" --title "Open Road Song" \\
        --out reference_track.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")


def search_ug(artist: str, title: str) -> list[dict]:
    """Search UG and return the tab records (url, type, path).

    The search page embeds the results in a &quot;-escaped JSON blob —
    html.unescape reveals the tab URLs; the type comes from the URL path
    (the last path component before the numeric ID: 'tabs', 'chords',
    'guitar-pro', 'bass', 'drums')."""
    import html as H
    query = f"{artist} {title}"
    url = (f"https://www.ultimate-guitar.com/search.php"
           f"?search_type=title&value={urllib.parse.quote(query)}")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    body = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", errors="replace")
    unescaped = H.unescape(body)
    # extract all tab URLs for the artist slug
    artist_slug = re.sub(r"[^a-z0-9]", "", artist.lower().replace(" the ", " "))
    urls = sorted(set(re.findall(r"tabs.ultimate-guitar.com/tab/([^\"\s]+)", unescaped)))
    # also try without the double backslash (the raw page may have clean URLs)
    seen = set()
    records = []
    for path in urls:
        path = path.replace("\\u002F", "/").replace("\\", "")
        if path in seen or artist_slug not in path.replace("-", "").replace("_", ""):
            continue
        seen.add(path)
        # type from the last path component: open-road-song-tabs-14261 → "tabs"
        kind_m = re.search(r"-([a-z]+)-\d+$", path)
        kind = kind_m.group(1) if kind_m else "unknown"
        records.append({"path": path, "type": kind,
                        "url": f"https://tabs.ultimate-guitar.com/tab/{path}"})
    return records


def pick_best_tab(records: list[dict]) -> dict | None:
    """Pick the best guitar tab: 'tabs' type first (full text tab), then
    'guitar-pro' (has the content but may need auth)."""
    for kind in ("tabs", "guitar-pro"):
        for r in records:
            if r["type"] == kind:
                return r
    return None


def fetch_tab_page(url: str) -> str | None:
    """Fetch a UG tab page and extract the [tab] content blocks."""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    body = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", errors="replace")
    blocks = re.findall(r'\[tab\](.*?)(?:\[/tab\]|(?=\[tab\])|$)', body, re.S)
    if not blocks:
        return None
    # unescape: \r\n → newlines (the HTML carries literal backslash sequences)
    full = "\n\n".join(b.replace("\\r\\n", "\n") for b in blocks)
    return full


def main():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--artist", required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--out", type=Path, default=None,
                    help="save the raw tab text here")
    ap.add_argument("--list-only", action="store_true",
                    help="just list the UG tabs found, don't fetch")
    a = ap.parse_args()

    records = search_ug(a.artist, a.title)
    print(f"UG search: {len(records)} tab(s) found for {a.artist} - {a.title}")
    for r in records:
        print(f"  [{r['type']:>11}] {r['url']}")

    if a.list_only:
        return 0

    best = pick_best_tab(records)
    if not best:
        print("ERROR: no guitar tab found on UG", file=sys.stderr)
        return 1

    print(f"\nFetching: {best['url']} (type: {best['type']})")
    tab_text = fetch_tab_page(best["url"])
    if not tab_text:
        print("ERROR: could not extract tab content from the page", file=sys.stderr)
        return 1

    print(f"Tab content: {len(tab_text)} chars, {tab_text.count(chr(10))} lines")

    if a.out:
        a.out.write_text(tab_text, encoding="utf-8")
        print(f"Saved: {a.out}")

    # parse into columns
    sys.path.insert(0, str(Path(__file__).resolve().parent / "guitar_tab_alignment"))
    from tab_parser import parse_tab
    columns = parse_tab(tab_text)
    print(f"Parsed: {len(columns)} strum columns")
    for c in columns[:6]:
        print(f"  col {c['index']}: {c['strings']} root={c['root_midi']}")
    if len(columns) > 6:
        print(f"  ... ({len(columns) - 6} more)")
    return 0


if __name__ == "__main__":
    import urllib.parse
    sys.exit(main())