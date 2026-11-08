#!/usr/bin/env python3
"""Closed-loop alignment: our chart vs the official DLC chart.

Given the official chart MIDI (extracted from a CON) and OUR validation MIDI
for the same song, finds the time offset that best aligns the two EXPERT
DRUM gem patterns (scanning ±max_off seconds at fine steps — this handles
the RB lead-in silence in the mogg and, at the same time, verifies the mp3
is the same master: a high peak-match rate means right version, a low one
means wrong version), then reports per-instrument/difficulty note-level
recall/precision/lane-agreement AT that offset.

Usage:
  python tools/dlc_align_loop.py <official.mid> <ours.mid> [--max-off 30]
      [--json out.json]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dlc_ground_truth import load_track_events  # noqa: E402


def expert_gem_times(data: dict, inst: str):
    tr = data["tracks"].get(inst, {}).get("difficulties", {}).get("expert")
    if not tr:
        return []
    return sorted(t for t, _ in tr["_gem_times"])


def best_offset(off_times: list[float], our_times: list[float],
                max_off: float = 30.0, step: float = 0.05,
                tol: float = 0.06) -> tuple[float, float]:
    """Find the offset `o` maximizing matched fraction of off_times against
    (our_times + o) within ±tol. Returns (offset, matched_fraction).
    (v0.1.44 fix: the first draft shifted the MATCH WINDOW by `o` too, so
    every offset tested the same absolute window and the scan was broken.)"""
    if not off_times or not our_times:
        return 0.0, 0.0
    n = len(off_times)
    best_o, best_m = 0.0, -1.0
    o = -max_off
    while o <= max_off + 1e-9:
        j = 0
        matched = 0
        for t in off_times:
            while j < len(our_times) and our_times[j] + o < t - tol:
                j += 1
            if j < len(our_times) and abs(our_times[j] + o - t) <= tol:
                matched += 1
        frac = matched / n
        if frac > best_m:
            best_m, best_o = frac, o
        o += step
    return best_o, best_m


def note_level(off_data: dict, our_data: dict, offset: float,
               tol: float = 0.15) -> dict:
    """Per instrument/difficulty recall/precision/lane-agreement at `offset`
    (official time T == our time T - offset, i.e. our = official + offset)."""
    out = {}
    diffs = ("expert", "hard", "medium", "easy")
    for inst in ("PART GUITAR", "PART BASS", "PART DRUMS"):
        row = {}
        for diff in diffs:
            otr = off_data["tracks"].get(inst, {}).get("difficulties", {}).get(diff)
            mtr = our_data["tracks"].get(inst, {}).get("difficulties", {}).get(diff)
            if not otr or not mtr:
                continue
            off_g = sorted(otr["_gem_times"])
            our_g = sorted((t + offset, lane) for t, lane in mtr["_gem_times"])
            j = 0
            matched = lane_ok = circ_ok = 0
            for t, lane in off_g:
                while j < len(our_g) and our_g[j][0] < t - tol:
                    j += 1
                if j < len(our_g) and our_g[j][0] <= t + tol:
                    matched += 1
                    if our_g[j][1] == lane:
                        lane_ok += 1
                    d = abs(our_g[j][1] - lane) % 5
                    if min(d, 5 - d) <= 1:
                        circ_ok += 1
                    j += 1
            prec = matched / len(our_g) if our_g else 0.0
            rec = matched / len(off_g) if off_g else 0.0
            row[diff] = {
                "official": len(off_g), "ours": len(our_g),
                "matched": matched,
                "recall": round(rec, 3), "precision": round(prec, 3),
                "f1": round(2 * prec * rec / (prec + rec), 3) if prec + rec else 0.0,
                "lane_agreement": round(lane_ok / matched, 3) if matched else 0.0,
                "lane_agreement_circular": round(circ_ok / matched, 3) if matched else 0.0,
            }
        out[inst] = row
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("official", type=Path)
    ap.add_argument("ours", type=Path)
    ap.add_argument("--max-off", type=float, default=30.0)
    ap.add_argument("--step", type=float, default=0.05)
    ap.add_argument("--json", type=Path, default=None)
    a = ap.parse_args()

    off = load_track_events(a.official)
    ours = load_track_events(a.ours)

    off_d = expert_gem_times(off, "PART DRUMS")
    our_d = expert_gem_times(ours, "PART DRUMS")
    offset, frac = best_offset(off_d, our_d, max_off=a.max_off,
                               step=a.step)
    verdict = ("RIGHT MASTER" if frac >= 0.5 else
               "CHECK VERSION" if frac >= 0.25 else "WRONG MASTER?")
    print(f"drum-gem offset scan: offset={offset:+.2f}s "
          f"peak_match={frac:.1%} of {len(off_d)} official expert gems "
          f"-> {verdict}")

    report = note_level(off, ours, offset)
    print(f"\n{'instrument':<13}{'diff':<8}{'official':>9}{'ours':>7}"
          f"{'recall':>8}{'prec':>7}{'f1':>7}{'lanes':>7}")
    for inst, row in report.items():
        for diff, d in row.items():
            print(f"{inst:<13}{diff:<8}{d['official']:>9}{d['ours']:>7}"
                  f"{d['recall']:>8.3f}{d['precision']:>7.3f}"
                  f"{d['f1']:>7.3f}{d['lane_agreement']:>7.3f}")
    if a.json:
        a.json.write_text(json.dumps(
            {"offset_s": round(offset, 3), "peak_match": round(frac, 4),
             "verdict": verdict, "instruments": report}, indent=1))
        print(f"\nreport: {a.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
