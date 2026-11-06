"""Hybrid charting: apply a synced reference track (Guitar Pro tab) to the
audio-derived Expert charts (plan §4 Mode B).

The audio transcription remains the backbone — its timing is drum-anchored
and its precision is high (0.65-0.99). The tab supplies what detection
cannot:

1. **Lanes from real frets.** Detected pitches map unreliably to lanes on
   distorted guitars (measured lane agreement vs official: ~0.1-0.3). The
   tab's per-string frets map through position-aware bands (v0.1.43 KB §2:
   G 1-4 / R 5-8 / Y 9-12 / B 13-16 / O 17+ — the community convention,
   TO-VERIFY against the RBN text) — within the note's hand POSITION window
   (the median fret of the surrounding tab section), so hand shifts move the
   bands instead of wrapping notes to wrong lanes.
2. **Missing-note recovery.** Tab notes ≥ `RECOVER_MIN_GAP` from any charted
   note are added when the stem actually sounds there (RMS over the note's
   duration above a fraction of the stem's active floor) — tabs are often
   incomplete, so unverified notes are NOT blindly added.
3. **Sustain shaping.** Charted sustains cap to the tab's duration when the
   tab is shorter (tabs notate palm mutes/chord changes detection misses).

Bass: single-note (the lowest-fret tab note at each time wins) — the RBN
single-note bass rule.

Pure python; consumes the JSON reference + sync block from
`autorb.reference.sync`.
"""

from __future__ import annotations

from collections import defaultdict
import bisect

import numpy as np

RECOVER_MIN_GAP = 0.10      # a tab note closer than this to a charted note
                            # is "the same note" (lane-correction only)
RECOVER_ENERGY_FRAC = 0.25  # stem RMS over the note must exceed this fraction
                            # of the stem's 75th-percentile active level
LANE_BANDS = (1, 5, 9, 13, 17)   # fret >= band[i] -> lane i (G R Y B O)


def contour_lanes(track_notes: list[dict], window_s: float = 4.0) -> dict:
    """Lanes from the pitch CONTOUR: within each sliding window, rank the
    distinct sounding pitches; lane = rank position spread over 0-4 (lowest
    -> lane 0).

    Measured (v0.1.45): the official charts' lane choices are hand-authored
    playability decisions — neither fret bands nor pitch bands reproduce
    them better than ~0.2 agreement (fret->lane and pitch->lane are both
    many-to-many in the matched-pair data). What a lane mapping CAN get
    right, and what playability actually needs, is the musical DIRECTION:
    lanes must move with the pitch contour. Tab pitches are far more
    reliable than detected pitches for this.
    """
    notes = sorted(((n["t"], n["midi"], i) for i, n in enumerate(track_notes)
                    if n.get("midi") is not None))
    lanes = {}
    times = [t for t, _, _ in notes]
    for t, midi, i in notes:
        lo = bisect.bisect_left(times, t - window_s)
        hi = bisect.bisect_right(times, t + window_s)
        pitches = sorted(set(m for _, m, _ in notes[lo:hi]))
        if len(pitches) == 1:
            lanes[i] = 2
            continue
        rank = pitches.index(midi) / (len(pitches) - 1)
        lanes[i] = int(round(rank * 4))
    return lanes


def position_windows(track_notes: list[dict], window_s: float = 8.0) -> dict:
    """Per-time-position hand window: the median sounding fret in each
    `window_s` slice (a robust hand-position estimate per section)."""
    times = [n["t"] for n in track_notes if n.get("fret") is not None]
    frets = [n["fret"] for n in track_notes if n.get("fret") is not None]
    if not frets:
        return {}
    tmax = max(times)
    wins = {}
    import math
    n_buckets = max(1, math.ceil(tmax / window_s))
    buckets = defaultdict(list)
    for t, f in zip(times, frets):
        buckets[min(int(t / window_s), n_buckets - 1)].append(f)
    for k, fl in buckets.items():
        wins[k] = int(np.median(fl))
    return wins


def _window_fret(wins: dict, t: float, window_s: float = 8.0) -> int:
    k = int(t / window_s)
    if k in wins:
        return wins[k]
    # nearest bucket with data
    if not wins:
        return 0
    best_k = min(wins, key=lambda kk: abs(kk - k))
    return wins[best_k]


def stem_rms_series(stem_path: str, hop: float = 0.01) -> tuple[np.ndarray, float]:
    """RMS envelope of a stem (RMS per `hop` seconds) + the hop."""
    import librosa
    y, sr = librosa.load(stem_path, mono=True)
    hop_len = int(hop * sr)
    rms = librosa.feature.rms(y=y, frame_length=hop_len, hop_length=hop_len)[0]
    return rms, hop


def _stem_active(rms: np.ndarray, hop: float, t: float, dur: float,
                 floor: float, frac: float) -> bool:
    i0 = max(0, int(t / hop))
    i1 = min(len(rms), int((t + max(dur, 0.05)) / hop) + 1)
    if i1 <= i0:
        return False
    return float(np.max(rms[i0:i1])) >= floor * frac


def apply_hybrid_guitar(expert_notes: list, ref_track: dict, sync: dict,
                        stem_path: str | None = None,
                        instrument: str = "guitar") -> tuple[list, dict]:
    """Apply the synced tab to an Expert chart (in place on a copy).

    Returns (new_notes, stats). `expert_notes` is a list of ChartNote with
    .time/.lane/.length/.is_chord; timing is AUDIO time; the sync maps
    audio = a + b * tab_t.
    """
    a, b = sync.get("a", 0.0), sync.get("b", 1.0)
    tab_notes = [n for n in ref_track["notes"] if n.get("midi") is not None]
    if instrument == "bass":
        # single-note bass: at each tab onset keep the LOWEST-pitch note
        by_t = defaultdict(list)
        for n in tab_notes:
            by_t[round(n["t"], 3)].append(n)
        tab_notes = [min(v, key=lambda n: n["midi"]) for _, v in sorted(by_t.items())]
    lanes_by_idx = contour_lanes(tab_notes)
    # index tab notes by mapped audio time for matching (with their tab index
    # so the contour lane can be looked up)
    mapped = sorted(((a + b * n["t"], i, n) for i, n in enumerate(tab_notes)),
                    key=lambda p: (p[0], p[1]))
    mapped_times = [t for t, _, _ in mapped]

    import bisect
    chart = sorted(expert_notes, key=lambda n: n.time)
    chart_times = [n.time for n in chart]

    stats = {"lane_corrected": 0, "recovered": 0, "total_tab": len(tab_notes)}
    out = []
    for n in chart:
        n2 = n
        # 1) lane correction from the nearest tab note (±RECOVER_MIN_GAP)
        i = bisect.bisect_left(mapped_times, n.time - RECOVER_MIN_GAP * 2)
        best = None
        for k in range(i, min(i + 6, len(mapped))):
            tt, ti, tn = mapped[k]
            if tt > n.time + RECOVER_MIN_GAP * 2:
                break
            d = abs(tt - n.time)
            if best is None or d < best[0]:
                best = (d, tn, ti)
        if best is not None and best[0] <= RECOVER_MIN_GAP * 2 and \
                best[1].get("midi") is not None:
            lane = lanes_by_idx.get(best[2], n2.lane)
            if lane != n2.lane:
                n2.lane = lane
                stats["lane_corrected"] += 1
            # 3) sustain shaping: cap the charted sustain to the tab's
            if n2.length > best[1].get("dur", 99) > 0:
                n2.length = best[1]["dur"]
        out.append(n2)

    # 2) missing-note recovery (needs the stem's energy to confirm)
    if stem_path:
        rms, hop = stem_rms_series(stem_path)
        floor = float(np.percentile(rms[rms > 0], 75)) if np.any(rms > 0) else 0.0
        for tt, ti, tn in mapped:
            if tn.get("midi") is None:
                continue
            i = bisect.bisect_left(chart_times, tt - RECOVER_MIN_GAP)
            near = (i < len(chart_times) and chart_times[i] <= tt + RECOVER_MIN_GAP) or \
                   (i > 0 and chart_times[i - 1] >= tt - RECOVER_MIN_GAP)
            if near:
                continue
            if not _stem_active(rms, hop, tt, tn.get("dur", 0.1), floor,
                                RECOVER_ENERGY_FRAC):
                continue
            lane = lanes_by_idx.get(ti, 2)
            from autorb.transcribe.instruments.difficulty import ChartNote
            out.append(ChartNote(
                time=tt, lane=lane,
                length=min(tn.get("dur", 0.1), 2.0 if instrument == "guitar" else 8.0),
                is_open=False, is_hopo=False, velocity=100,
                difficulty_pitch=60 + lane,
            ))
            stats["recovered"] += 1

    out.sort(key=lambda n: (n.time, n.lane))
    return out, stats
