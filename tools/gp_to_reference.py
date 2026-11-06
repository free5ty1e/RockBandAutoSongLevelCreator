#!/usr/bin/env python3
"""Convert a Guitar Pro tab into an AutoRB reference track (JSON).

DEVCONTAINER-ONLY RESEARCH TOOL (uses the GPL `guitarpro` package — the
shipped pipeline never imports it). The output `reference_track.json` is the
format the pipeline's hybrid charting consumes (`autorb/reference/`): plain
JSON, no tab content beyond note data, stored in the git-ignored job folder.

Timing model (v0.1.45): GP files carry a single global tempo and a tick grid
(960 ticks/quarter, 3840/4-4-measure); seconds = tick_offset / 960 * 60/bpm.
Tempo-CHANGE automation is not exposed for GP3 by pyguitarpro — tabs with
mid-song tempo changes get their drift absorbed by the sync stage's drift
re-fit (B2).

Usage:
    python tools/gp_to_reference.py "input/rockbanddlc/Foo Fighters - Everlong/Foo Fighters - Everlong.gp3" \
        --out "input/rockbanddlc/Foo Fighters - Everlong/reference_track.json"

Notes carry absolute seconds, per-string frets and MIDI pitch — everything
the hybrid lane mapping and missing-note recovery need.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import guitarpro as gp

TICKS_PER_QUARTER = 960
# GP Duration values -> fraction of a whole note (1=whole, 2=half, 4=quarter…)
WHOLE_FRAC = {1: 1.0, 2: 0.5, 4: 0.25, 8: 0.125, 16: 0.0625, 32: 0.03125,
              64: 0.015625, 128: 0.0078125, 256: 0.00390625}

DRUM_PIECES = {
    36: "kick", 38: "snare", 40: "snare", 42: "hat", 44: "hat", 46: "hat_open",
    49: "crash", 51: "ride", 57: "crash2", 41: "tom", 43: "tom", 45: "tom",
    47: "tom", 48: "tom", 50: "tom", 52: "ride", 53: "ride", 55: "crash",
    59: "ride", 62: "tom", 63: "tom",
}


def classify_track(track) -> str | None:
    """Track -> our instrument family ('guitar'|'bass'|'drums'|'keys'|None)."""
    if track.isPercussionTrack:
        return "drums"
    inst = track.channel.instrument
    if 32 <= inst <= 39:
        return "bass"
    if 24 <= inst <= 31:
        return "guitar"
    if inst <= 8 or 16 <= inst <= 23 or 88 <= inst <= 95:
        return "keys"
    return None


def _beat_ticks(beat) -> float:
    """A beat's duration in ticks (dotted/tuplet aware)."""
    d = beat.duration
    frac = WHOLE_FRAC.get(d.value, 0.25)
    frac *= 1.5 if d.isDotted else 1.0
    tup = d.tuplet
    # GP tuplets: 'enters' notes in the time of 'times' (triplet: enters=3,
    # times=2 -> factor 2/3)
    if tup and tup.enters and tup.times:
        frac *= (tup.times / tup.enters)
    return frac * 4.0 * TICKS_PER_QUARTER


def track_notes_seconds(track, t0: int, sec_per_tick: float) -> list[dict]:
    """Flatten one GP track's notes into absolute-second records."""
    out = []
    for measure in track.measures:
        for voice in measure.voices:
            beat_t = voice.beats[0].start if voice.beats else None
            for beat in voice.beats:
                dur_ticks = _beat_ticks(beat)
                start_t = (beat.start - t0) * sec_per_tick
                dur_s = dur_ticks * sec_per_tick
                for note in beat.notes:
                    rec = {"t": round(start_t, 4), "dur": round(dur_s, 4)}
                    if track.isPercussionTrack:
                        piece = DRUM_PIECES.get(note.value)
                        if piece is None:
                            continue
                        rec["piece"] = piece
                        rec["midi"] = note.value
                    else:
                        rec["string"] = note.string
                        rec["fret"] = note.value          # GP3: value == fret
                        # realValue = the computed MIDI pitch (tuning+fret,
                        # effects included); None for dead/tie notes
                        rec["midi"] = note.realValue
                    out.append(rec)
    return out


def convert(gp_path: Path, out_path: Path) -> dict:
    song = gp.parse(str(gp_path))
    bpm = float(song.tempo or 120)
    sec_per_tick = 60.0 / bpm / TICKS_PER_QUARTER
    t0 = min(h.start for h in song.measureHeaders)  # first measure start

    tracks_out = []
    for track in song.tracks:
        fam = classify_track(track)
        if fam is None:
            continue
        notes = track_notes_seconds(track, t0, sec_per_tick)
        if not notes:
            continue
        notes.sort(key=lambda n: n["t"])
        tracks_out.append({
            "instrument": fam,
            "name": track.name,
            "midi_program": track.channel.instrument,
            "notes": notes,
        })
    end_ticks = max(h.end for h in song.measureHeaders)
    ref = {
        "schema": "autorb-reference-track/1",
        "title": song.title or gp_path.stem,
        "artist": song.artist or "",
        "tempo_bpm": bpm,
        "length_s": round((end_ticks - t0) * sec_per_tick, 2),
        "source_file": gp_path.name,
        "tracks": tracks_out,
        "note": ("Converted from a user-supplied Guitar Pro tab; not committed "
                 "to the repo. Verify voicings/versions against the audio."),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(ref, indent=1))
    n = {t["instrument"]: len(t["notes"]) for t in tracks_out}
    print(f"wrote {out_path} — tracks: {n}, length {ref['length_s']}s @ {bpm}bpm")
    return ref


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("gp_file", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    convert(a.gp_file, a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
