"""Lyrical order/content audit: output lyric events vs the input LRC.

Catches the class of bug the Brian Wilson playtest exposed (v0.1.45 session):
syllable texts assigned to wrong time slots (phrases interleaved, words
garbled — "So meb help ody me"), repeated fragments, and progressive
scrambling. The audio-accuracy metrics (recall/precision on NOTES) do NOT
catch this — the note times were fine while the lyric TEXTS were scrambled.

The audit compares the lyric event sequence in the chart (validation MIDI or
SRT) against the input LRC's word sequence:
  1. word-sequence similarity (difflib ratio on normalized words),
  2. out-of-vocabulary fragments (output words that are not input words and
     not prefixes/suffixes of input words — i.e. syllable-split debris),
  3. input words missing from the output (dropped lines).

Usage:
    python tools/audit_lyrics.py <lyrics.srt-or-mid> <input.lrc> [--min-ratio 0.85]
Exits 1 when below --min-ratio (pipeline gate).
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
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


def srt_words(srt_path: Path) -> list[str]:
    txt = srt_path.read_text(encoding="utf-8", errors="replace")
    out = []
    for m in re.finditer(r"-->.*?\n(.*?)(?:\n\n|\n*$)", txt, re.S):
        for w in m.group(1).split():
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
    """Merge consecutive output fragments that concatenate to an input word.

    The chart emits one lyric event per note segment, so multi-syllable words
    legitimately arrive as pieces ("im"+"puls"+"ive"). Compare at the WORD
    level via dynamic programming: dp[i] = best (score, backpointer) covering
    output[0:i]; a transition either emits output[i] alone or merges
    output[i:j] when the concatenation is an input word. Merging scores
    slightly higher than alone-words, so genuine splits resolve to their
    parent word while coincidental short-word matches ("in") don't block a
    merge. Unresolvable pieces survive for the fragment report.
    """
    vocab_max = max((len(x) for x in input_vocab), default=8)
    n = len(output_words)
    INF = float("-inf")
    dp = [(INF, None)] * (n + 1)  # (score, (prev_i, emitted_word | None))
    dp[0] = (0.0, None)
    for i in range(n):
        if dp[i][0] == INF:
            continue
        # single-piece emission
        s = dp[i][0] + (1.0 if output_words[i] in input_vocab else 0.2)
        if s > dp[i + 1][0]:
            dp[i + 1] = (s, (i, output_words[i]))
        # merges: output[i:j] concatenating to an input word
        acc = ""
        j = i
        while j < n and len(acc) < vocab_max + 1:
            acc += output_words[j]
            j += 1
            if acc in input_vocab:
                s = dp[i][0] + 1.2  # prefer the merged parent word
                if s > dp[j][0]:
                    dp[j] = (s, (i, acc))
    # walk back
    out = []
    i = n
    while i > 0:
        prev, word = dp[i][1]
        if word is None:  # unmatched piece (gap in dp coverage)
            word = output_words[i - 1]
        out.append(word)
        i = prev
    out.reverse()
    return out


def audit(output_words: list[str], input_words: list[str]) -> dict:
    input_vocab = set(input_words)
    reconciled = _reconcile_pieces(output_words, input_vocab)
    # PRIMARY metric: the character-stream ratio (word separators removed).
    # Split events ("bri"+"an" for "brian") do not affect it, while scrambled
    # piece order ("bri wi lson an" vs "brian wilson") and garbled fragments
    # ("meb") do — exactly the failure modes that matter on the lyric bar.
    import unicodedata
    def _latin_stream(words):
        s = "".join(words).replace("'", "")
        s = unicodedata.normalize("NFKD", s)
        return "".join(c for c in s if not unicodedata.combining(c) and ord(c) < 128)
    char_stream_out = _latin_stream(reconciled)
    char_stream_in = _latin_stream(input_words)
    ratio = difflib.SequenceMatcher(None, char_stream_in,
                                    char_stream_out).ratio()
    word_ratio = difflib.SequenceMatcher(None, input_words, reconciled).ratio()
    # a fragment is debris when reconciling could not fold it into an input
    # word (the "meb" of a mis-split "So meb ody" — a genuinely wrong split)
    reconciled_set = set(reconciled)
    fragments = [w for w in reconciled if w not in input_vocab and len(w) > 2]
    missing = [w for w in input_words if w not in reconciled_set]
    return {
        "input_words": len(input_words),
        "output_words": len(output_words),
        "reconciled_words": len(reconciled),
        "similarity": round(ratio, 4),
        "fragments": len(fragments),
        "fragment_examples": fragments[:10],
        "missing_input_words": len(missing),
        "missing_examples": missing[:10],
        "word_similarity": round(word_ratio, 4),
        # pass = the character stream matches (order + integrity). The
        # remaining "fragments" are legitimate per-segment display syllables
        # (RB renders one lyric piece per note) — informational only.
        "pass": ratio >= 0.92,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("output", type=Path, help="lyrics .srt or notes .mid")
    ap.add_argument("lrc", type=Path)
    ap.add_argument("--min-ratio", type=float, default=0.85)
    ap.add_argument("--json", type=Path, default=None)
    a = ap.parse_args()

    in_words = lrc_words(a.lrc)
    if a.output.suffix == ".mid":
        out_words = midi_lyric_words(a.output)
    else:
        out_words = srt_words(a.output)
    result = audit(out_words, in_words)
    result["pass"] = result["pass"] and result["similarity"] >= a.min_ratio
    print(json.dumps(result, indent=1))
    if a.json:
        a.json.write_text(json.dumps(result, indent=1))
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
