"""Tests for the lrclib integration (v0.1.42).

- tools/fetch_lrc.py: selection + retry logic (injected HTTP, offline)
- autorb.audio.vocals._load_lrc_text: accepts classic .lrc, single lrclib
  JSON records, and SEARCH-response arrays (the file users get by saving the
  lrclib search endpoint's response — the v0.1.41 KB links produced exactly
  those .json files)
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from fetch_lrc import fetch_synced  # noqa: E402

from autorb.audio.vocals import _load_lrc_text  # noqa: E402

REC_A = {"id": 1, "artistName": "Weezer", "trackName": "Say It Ain't So",
         "duration": 259, "syncedLyrics": "[00:13.19] Oh, yeah\n[00:21.60] line2"}
REC_B = {"id": 2, "artistName": "Weezer", "trackName": "Say It Ain't So (Live)",
         "duration": 300, "syncedLyrics": "[00:01.00] live"}
REC_C = {"id": 3, "artistName": "Other", "trackName": "Say It Ain't So",
         "duration": 250, "syncedLyrics": "[00:01.00] other artist"}
NO_SYNC = {"id": 4, "artistName": "Weezer", "trackName": "Say It Ain't So",
           "duration": 259, "plainLyrics": "oh yeah"}


def _http(records):
    """Injected http_json: returns PARSED JSON (same contract as the real
    urllib wrapper in fetch_lrc._get_json)."""
    return lambda url, timeout=20: records


def test_exact_match_preferred_over_live_and_other_artist():
    rec = fetch_synced("Weezer", "Say It Ain't So", 259,
                       http_json=_http([REC_B, REC_C, REC_A]))
    assert rec["id"] == 1


def test_duration_disambiguates_when_no_exact():
    rec = fetch_synced("Weezer", "Missing Title", 300,
                       http_json=_http([REC_A, REC_B]))
    assert rec["id"] == 2  # closest duration to 300


def test_records_without_synced_lyrics_are_ignored():
    assert fetch_synced("Weezer", "Say It Ain't So", 259,
                        http_json=_http([NO_SYNC])) is None


def test_single_dict_response_accepted():
    rec = fetch_synced("Weezer", "Say It Ain't So",
                       http_json=_http(REC_A))  # /api/get returns one object
    assert rec["id"] == 1


# ------------------------------------------------- _load_lrc_text (pipeline)

def test_classic_lrc_passes_through(tmp_path):
    p = tmp_path / "song.lrc"
    p.write_text("[00:13.19] Oh, yeah\n[01:02.03] Second line")
    text = _load_lrc_text(p)
    assert text.startswith("[00:13.19]")
    assert "Second line" in text


def test_lrclib_json_object_accepted(tmp_path):
    p = tmp_path / "song.json"
    p.write_text(json.dumps(REC_A))
    text = _load_lrc_text(p)
    assert "[00:13.19] Oh, yeah" in text and "[00:21.60] line2" in text


def test_lrclib_search_array_exact_filename_match_wins(tmp_path):
    p = tmp_path / "Weezer - Say It Ain't So.json"   # a saved search response
    p.write_text(json.dumps([REC_B, REC_C, REC_A]))   # API order, exact hit last
    text = _load_lrc_text(p)
    assert "line2" in text and "live" not in text  # filename match won


def test_lrclib_search_array_generic_name_keeps_api_order(tmp_path):
    p = tmp_path / "lyrics.json"                     # no name to match against
    p.write_text(json.dumps([NO_SYNC, REC_B, REC_A]))
    text = _load_lrc_text(p)
    assert "live" in text  # first SYNCED record in lrclib's relevance order


def test_json_without_synced_lyrics_falls_back_to_raw(tmp_path):
    p = tmp_path / "song.json"
    p.write_text(json.dumps([NO_SYNC]))
    assert "oh yeah" in _load_lrc_text(p)  # plainLyrics text passes through
