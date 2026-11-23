"""Pipeline-stage wrapper for the lyrical order/content audit.

Thin adapter over tools/audit_lyrics.py so the CLI can run the audit without
a tools/ import (the testing package ships in the wheel; the audit logic is
pure stdlib).
"""

from __future__ import annotations

import json
import re
import difflib
from pathlib import Path


def _norm_word(w: str) -> str:
    return re.sub(r"[^\w']", "", w.lower())


def lrc_words(lrc_path: Path) -> list[str]:
    out = []
    for line in lrc_path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"\[(\d+):(\d+\.\d+)\](.*)", line.strip())
        if not m:
            continue
        for w in m.group(3).split():
            nw = _norm_word(w)
            if nw:
                out.append(nw)
    return out


def midi_lyric_words(mid_path: Path) -> list[str]:
    from mido import MidiFile
    mid = MidiFile(str(mid_path))
    out = []
    for tr in mid.tracks:
        name = next((m.name for m in tr if m.type == "track_name"), "")
        if name.upper() not in ("PART VOCALS", "HARM1"):
            continue
        for m in tr:
            if m.type == "lyrics":
                w = _norm_word(m.text.strip())
                if w:
                    out.append(w)
    return out


def _reconcile_pieces(output_words: list[str], input_vocab: set) -> list[str]:
    """DP word-reconciliation: merge consecutive lyric fragments that
    concatenate to an input word (splits are by-design; scrambles are not)."""
    vocab_max = max((len(x) for x in input_vocab), default=8)
    n = len(output_words)
    INF = float("-inf")
    dp = [(INF, None)] * (n + 1)
    dp[0] = (0.0, None)
    for i in range(n):
        if dp[i][0] == INF:
            continue
        s = dp[i][0] + (1.0 if output_words[i] in input_vocab else 0.2)
        if s > dp[i + 1][0]:
            dp[i + 1] = (s, (i, output_words[i]))
        acc = ""
        j = i
        while j < n and len(acc) < vocab_max + 1:
            acc += output_words[j]
            j += 1
            if acc in input_vocab:
                s = dp[i][0] + 1.2
                if s > dp[j][0]:
                    dp[j] = (s, (i, acc))
    out = []
    i = n
    while i > 0:
        prev, word = dp[i][1]
        if word is None:
            word = output_words[i - 1]
        out.append(word)
        i = prev
    out.reverse()
    return out


def run_lyrics_audit(val_midi: Path, lrc_path: Path, json_out: Path) -> dict:
    """Audit the chart's lyric events against the input LRC; write the JSON
    report; return the result dict (with 'pass')."""
    in_words = lrc_words(lrc_path)
    out_words = midi_lyric_words(val_midi)
    vocab = set(in_words)
    reconciled = _reconcile_pieces(out_words, vocab)
    # character-stream comparison, Latin-normalized on BOTH sides (the chart
    # transliterates non-Latin lyric events — v0.1.50 — so the audit must
    # normalize the input stream identically or every non-Latin syllable
    # counts as a mismatch)
    import unicodedata
    def _latin_stream(words):
        s = "".join(words).replace("'", "")
        s = unicodedata.normalize("NFKD", s)
        return "".join(c for c in s if not unicodedata.combining(c) and ord(c) < 128)
    ratio = difflib.SequenceMatcher(None, _latin_stream(in_words),
                                    _latin_stream(reconciled)).ratio()
    fragments = [w for w in reconciled if w not in vocab and len(w) > 2]
    missing = [w for w in in_words if w not in set(reconciled)]
    result = {
        "input_words": len(in_words),
        "output_words": len(out_words),
        "similarity": round(ratio, 4),
        "fragments": len(fragments),
        "fragment_examples": fragments[:10],
        "missing_input_words": len(missing),
        "missing_examples": missing[:10],
        "pass": ratio >= 0.92,
    }
    json_out.parent.mkdir(parents=True, exist_ok=True)
    json_out.write_text(json.dumps(result, indent=1))
    return result
