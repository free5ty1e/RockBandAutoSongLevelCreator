#!/usr/bin/env python3
"""Batch re-reduction + alignment: rebuild Hard/Medium/Easy from each loop
run's Expert charts with the CURRENT reducer, then align against the official
charts. This is the fast iteration loop — no pipeline re-runs needed (Expert
charts in the validation MIDIs are reducer-independent inputs).
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dlc_ground_truth import load_track_events  # noqa: E402
from autorb.transcribe.instruments.difficulty import (  # noqa: E402
    ChartNote, InstrumentChart, create_all_difficulties,
)

PAIRS = [  # (official_charts folder, midi stem, loop slug or None=insideout)
    ("Blink-182 - All the Small Things", "allthesmallthings", "All_The_Small_Things"),
    ("Foo Fighters - Everlong", "everlong", "Everlong"),
    ("The Offspring - Self Esteem", "selfesteem", "Self_Esteem"),
    ("Sum 41 - Fat Lip", "fatlip", "Fat_Lip"),
    ("Foreigner - Cold as Ice", "coldasice", "Cold_as_Ice"),
    ("Rammstein - Du Hast", "duhast", "Du_Hast"),
    ("Anthrax - Caught in a Mosh", "caughtinamosh", "Caught_in_a_Mosh"),
    ("Avenged Sevenfold - Beast and the Harlot", "beastandtheharlot", "Beast_and_the_Harlot"),
    ("Eve 6 - Inside Out", "insideout", None),
]
INST_MAP = {"PART GUITAR": "guitar", "PART BASS": "bass", "PART DRUMS": "drums"}


def expert_chart_from_validation(vmid: Path, inst_midi: str, tempo_map):
    d = load_track_events(vmid)
    gems = d["tracks"].get(inst_midi, {}).get("difficulties", {}).get("expert", {}).get("_gem_times")
    if gems is None:
        return None
    by_time = defaultdict(list)
    for t, lane in gems:
        by_time[t].append(lane)
    notes = []
    for t in sorted(by_time):
        lanes = sorted(by_time[t])
        for lane in lanes:
            notes.append(ChartNote(time=t, lane=lane, length=0.0))
        if len(lanes) > 1:
            for n in notes[-len(lanes):]:
                n.is_chord = True
    return InstrumentChart(notes=notes, tempo_map=tempo_map)


def main():
    out = {}
    for folder, stem, slug in PAIRS:
        official_mid = next(Path(f".tmp/official_charts/{folder}").rglob(f"{stem}.mid"))
        vmid = (Path(".tmp/insideout_run/validation/notes.mid") if slug is None
                else Path(f".tmp/loops/{slug}/validation/notes.mid"))
        if not vmid.exists():
            print(f"skip {folder}: no run output")
            continue
        off = load_track_events(official_mid)
        ours = load_track_events(vmid)
        # offset from the drums (re-scan is cheap enough via the saved result)
        res_file = Path(f".tmp/align_results/{slug or folder}.json")
        offset = json.loads(res_file.read_text())["offset_s"] if res_file.exists() else 0.0
        tm_json = (Path(".tmp/insideout_run/tempo_map.json") if slug is None
                   else Path(f".tmp/loops/{slug}/tempo_map.json"))
        tm = json.loads(tm_json.read_text())
        tmap = list(zip(tm["beat_times"], tm["bpms"]))

        song = {"folder": folder, "offset_s": offset, "instruments": {}}
        for inst_midi, inst in INST_MAP.items():
            chart = expert_chart_from_validation(vmid, inst_midi, tmap)
            if chart is None:
                continue
            reduced = create_all_difficulties(chart, inst)
            od = off["tracks"].get(inst_midi, {}).get("difficulties", {})
            row = {}
            for diff in ("expert", "hard", "medium", "easy"):
                m = next(v for k, v in reduced.items() if k.value == diff)
                og = sorted(od.get(diff, {}).get("_gem_times", []))
                mg = sorted((t, lane) for t, lane in
                            ((n.time, n.lane) for n in m.notes))
                # recall/precision at the song offset (our + offset = official)
                j = 0
                matched = lane_ok = 0
                for t, lane in og:
                    while j < len(mg) and mg[j][0] + offset < t - 0.15:
                        j += 1
                    if j < len(mg) and abs(mg[j][0] + offset - t) <= 0.15:
                        matched += 1
                        if mg[j][1] == lane:
                            lane_ok += 1
                        j += 1
                rec = matched / len(og) if og else 0.0
                prec = matched / len(mg) if mg else 0.0
                row[diff] = {
                    "official": len(og), "ours": len(mg), "matched": matched,
                    "recall": round(rec, 3), "precision": round(prec, 3),
                    "f1": round(2 * prec * rec / (prec + rec), 3) if prec + rec else 0.0,
                    "lane_agreement": round(lane_ok / matched, 3) if matched else 0.0,
                    "kicks": sum(1 for n in m.notes if n.lane == 0) if inst == "PART DRUMS" else None,
                }
            song["instruments"][inst] = row
        out[slug or folder] = song

    Path(".tmp/reduced_align.json").write_text(json.dumps(out, indent=1))

    # printed summary: Easy focus (the user's complaint) + overall F1
    print(f"{'song':<32}{'inst':<13}{'diff':<7}{'off':>6}{'ours':>6}"
          f"{'recall':>8}{'prec':>7}{'F1':>7}")
    for slug, song in out.items():
        for inst, row in song["instruments"].items():
            for diff in ("expert", "easy"):
                d = row[diff]
                print(f"{slug[:31]:<32}{inst:<13}{diff:<7}{d['official']:>6}"
                      f"{d['ours']:>6}{d['recall']:>8.3f}{d['precision']:>7.3f}"
                      f"{d['f1']:>7.3f}")
    print("\nfull report: .tmp/reduced_align.json")


if __name__ == "__main__":
    main()
