"""Tab↔audio synchronization (hybrid charting, plan §3 / phase B2).

Hand-made Guitar Pro tabs arrive in arbitrary notation: half-time tempos,
double-time notations, cut time, occasionally abbreviated sections (measured
across our corpus: the same song appears at 90 bpm notated vs ~172 real, at
72 bpm yielding 604 s vs the real 340 s, etc.). A single global offset is
therefore NOT enough — but the mapping is a LINE:

    audio_time = a + b * tab_time

The sync finds (a, b) in principled stages:

1. ratio anchor: b0 = measured_audio_bpm / tab_bpm, with half/double-time
   notation candidates b0 × {0.5, 1, 2} (the tab may notate the same music
   in cut time or half time);
2. length agreement: (tab_len × b) must match the audio length within 25 %
   — the cheapest and most robust wrong-ratio filter;
3. offset scan per surviving ratio: coarse (50 ms bins, ±30 s) scored by
   matched fraction of TAB onsets against audio onsets within ±60 ms —
   scored by tab-coverage because audio onsets are plentiful and would
   otherwise reward compressed mappings;
4. linear re-fit: collect matched (tab, audio) pairs and least-squares fit
   (a, b), then re-match at ±60 ms — one iteration absorbs all
   constant-ratio drift (e.g. a 156 bpm tab for a 166 bpm song: b ≈ 1.064);
5. confidence = final matched fraction + drift stats per 30 s window
   (median local offset deviation from the global line).

Pure python + numpy/librosa (both core deps) — no GPL at runtime.
"""

from __future__ import annotations

import numpy as np

MATCH_TOL = 0.06         # a tab onset matches an audio onset within ±60 ms
OFFSET_SPAN = 45.0  # tabs often skip long intros — the tab start maps deep into the audio
COARSE_BIN = 0.05
NOTATION_MULTS = (0.5, 1.0, 2.0)   # cut time / as-written / half-time tabs
MIN_TAB_ONSETS = 8


def audio_onsets(stem_path: str, delta: float = 0.015) -> np.ndarray:
    """Detected onsets of a stem (librosa, de-duplicated)."""
    import librosa
    y, sr = librosa.load(stem_path, mono=True)
    onset_env = librosa.onset.onset_strength(y=y, sr=sr)
    times = librosa.onset.onset_detect(
        onset_envelope=onset_env, sr=sr, delta=delta, wait=1,
        units="time")
    return np.asarray(sorted(times))


def tab_onsets(track: dict) -> np.ndarray:
    return np.asarray(sorted({round(n["t"], 3) for n in track["notes"]}))


def _match_pairs(tab_t: np.ndarray, audio_t: np.ndarray,
                 a: float, b: float, tol: float = MATCH_TOL):
    """Two-pointer match of tab→audio under audio = a + b*tab (sorted)."""
    j = 0
    pairs = []
    n_a = len(audio_t)
    for t in tab_t:
        at = a + b * t
        while j < n_a and audio_t[j] < at - tol:
            j += 1
        if j >= n_a:
            break
        if audio_t[j] <= at + tol:
            pairs.append((t, audio_t[j]))
            j += 1
    return pairs


def _fit_line(pairs) -> tuple[float, float]:
    """Least-squares audio = a + b*tab over matched pairs."""
    if len(pairs) < 4:
        return None
    xs = np.asarray([p[0] for p in pairs])
    ys = np.asarray([p[1] for p in pairs])
    b, a = np.polyfit(xs, ys, 1)
    return float(a), float(b)


def _score(tab_t, audio_t, a, b):
    pairs = _match_pairs(tab_t, audio_t, a, b)
    return (len(pairs) / max(1, len(tab_t))), pairs


def sync_track(track: dict, audio_t: np.ndarray,
               audio_bpm: float | None = None,
               audio_len: float | None = None) -> dict:
    """Sync ONE instrument track; returns the sync block."""
    tab_t = tab_onsets(track)
    if len(tab_t) < MIN_TAB_ONSETS or len(audio_t) < MIN_TAB_ONSETS:
        return {"status": "insufficient_data", "a": 0.0, "b": 1.0,
                "confidence": 0.0}
    t0 = float(tab_t.min())
    tab_len = float(tab_t.max() - t0)
    a_len = float(audio_t.max() - audio_t.min()) if audio_len is None else audio_len

    # --- ratio candidates: bpm anchor × notation multipliers, length-filtered
    cands = [1.0]
    if audio_bpm and track.get("tempo_bpm") is None and ref_bpm(track):
        cands = [audio_bpm / ref_bpm(track) * m for m in NOTATION_MULTS]
    elif audio_bpm and ref_bpm(track):
        base = audio_bpm / ref_bpm(track)
        cands = [base * m for m in NOTATION_MULTS]
    good = []
    for b in cands:
        if b <= 0:
            continue
        mapped_len = tab_len * b
        if abs(mapped_len - a_len) <= 0.35 * max(a_len, 1.0):
            good.append(b)
    if not good:  # fall back to the bpm anchor unfiltered
        good = [c for c in cands if c > 0] or [1.0]

    # --- coarse offset scan per surviving ratio
    best = None  # (score, a, b)
    for b in good:
        o = -OFFSET_SPAN
        while o <= OFFSET_SPAN + 1e-9:
            s, _ = _score(tab_t, audio_t, o, b)
            if best is None or s > best[0]:
                best = (s, o, b)
            o += COARSE_BIN
        # also try anchoring the tab start to the audio start exactly
        s, _ = _score(tab_t, audio_t, audio_t.min() - t0 * b, b)
        if best is None or s > best[0]:
            best = (s, audio_t.min() - t0 * b, b)
    _, a, b = best

    # --- linear re-fit on matched pairs (one iteration absorbs drift)
    conf, pairs = _score(tab_t, audio_t, a, b)
    fit = _fit_line(pairs)
    if fit is not None:
        a2, b2 = fit
        conf2, pairs2 = _score(tab_t, audio_t, a2, b2)
        if conf2 >= conf:
            a, b, conf, pairs = a2, b2, conf2, pairs2

    # --- drift stats per 30 s window (how linear was the fit?)
    drift = []
    if pairs:
        xs = sorted(pairs)
        win = 30.0
        import collections
        buckets = collections.defaultdict(list)
        for t, at in xs:
            buckets[int((at - a) // (win * b))].append(at - (a + b * t))
        for k in sorted(buckets):
            dev = buckets[k]
            drift.append({
                "window": k * win,
                "median_ms": round(float(np.median(dev)) * 1000, 1),
                "n": len(dev),
            })

    status = ("ok" if conf >= 0.5 else "weak" if conf >= 0.3 else "failed")
    return {
        "status": status,
        "a": round(a, 4), "b": round(b, 4),
        "confidence": round(conf, 4),
        "matched": len(pairs),
        "drift": drift[:40],
    }


def ref_bpm(track: dict) -> float | None:
    return track.get("_ref_bpm")


def sync_reference(ref: dict, stems: dict[str, str],
                   audio_bpm: float | None = None,
                   audio_len: float | None = None,
                   audio_onsets_fn=audio_onsets) -> dict:
    """Sync every track of a reference against its stem. `stems` maps our
    instrument family -> stem wav path (guitar/bass/drums/keys/other)."""
    stem_for = {"guitar": "guitar", "bass": "bass", "drums": "drums",
                "keys": "piano"}
    onset_cache: dict[str, np.ndarray] = {}
    results = {}
    for track in ref.get("tracks", []):
        fam = track["instrument"]
        stem_key = stem_for.get(fam)
        stem = stems.get(stem_key) or stems.get("other")
        if not stem:
            results[fam] = {"status": "no_stem"}
            continue
        if stem not in onset_cache:
            onset_cache[stem] = audio_onsets_fn(stem)
        track["_ref_bpm"] = ref.get("tempo_bpm")
        results[fam] = sync_track(track, onset_cache[stem],
                                  audio_bpm=audio_bpm, audio_len=audio_len)
        results[fam].pop("_ref_bpm", None)
    return results
