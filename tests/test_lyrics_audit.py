"""Tests for the lyrical order/content audit (v0.1.46).

The Brian Wilson playtest shipped progressively-scrambled lyrics (an index-
shift between the deduped word list and the syllable-pitch cache) that the
note-accuracy metrics could not see. This audit is the gate for that class
of bug: it reconciles split lyric events to words and scores the character
stream against the input LRC.
"""

import json
import struct
import sys
from pathlib import Path

import pytest
from mido import Message, MetaMessage, MidiFile, MidiTrack

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from audit_lyrics import audit, midi_lyric_words  # noqa: E402
from autorb.testing.lyrics_audit import _reconcile_pieces, run_lyrics_audit  # noqa: E402


def _write_vocal_midi(path: Path, lyric_notes: list[tuple[float, str]]):
    """Tiny format-1 file with a PART VOCALS track: (time_s, lyric) events."""
    mid = MidiFile(type=1)
    mid.ticks_per_beat = 480
    cond = MidiTrack()
    cond.append(MetaMessage("set_tempo", tempo=500000, time=0))
    mid.tracks.append(cond)
    tr = MidiTrack()
    tr.append(MetaMessage("track_name", name="PART VOCALS", time=0))
    last = 0.0
    for t, lyric in lyric_notes:
        delta = int((t - last) * 480)
        tr.append(Message("note_on", note=60, velocity=100, time=delta))
        tr.append(MetaMessage("lyrics", text=lyric, time=0))
        tr.append(Message("note_off", note=60, velocity=0, time=48))
        last = t + 48 / 480
    mid.tracks.append(tr)
    mid.save(path)


def _make_lrc(path: Path, lines: list[str]):
    out = []
    t = 1.0
    for line in lines:
        out.append(f"[{int(t):02d}:{t % 60:05.2f}]{line}")
        t += 4.0
    path.write_text("\n".join(out) + "\n")


def test_clean_lyrics_pass(tmp_path):
    lrc = tmp_path / "song.lrc"
    _make_lrc(lrc, ["hello there", "general kenobi"])
    events = []
    t = 1.0
    for piece in ["hel", "lo", "the", "re", "gen", "e", "ral", "ke", "no", "bi"]:
        events.append((t, piece))
        t += 0.3
    mid = tmp_path / "notes.mid"
    _write_vocal_midi(mid, events)
    out_words = midi_lyric_words(mid)
    vocab = {"hello", "there"}
    reconciled = _reconcile_pieces(out_words, vocab)
    # the pieces must reconcile back to the input words in order
    assert "hello" in reconciled and "there" in reconciled


def test_scrambled_lyrics_fail(tmp_path):
    lrc = tmp_path / "song.lrc"
    _make_lrc(lrc, ["somebody help me"])
    # the v0.1.45 bug's signature: garbled pieces in a scrambled order
    events = [(1.0 + 0.3 * i, w) for i, w in enumerate(
        ["So", "meb", "help", "ody", "me"])]
    mid = tmp_path / "notes.mid"
    _write_vocal_midi(mid, events)
    in_words = []
    for line in ["somebody help me"]:
        in_words.extend(line.split())
    result = audit([w for _, w in events], in_words)
    assert result["pass"] is False  # char-stream mismatch (meb debris)


def test_word_order_transposition_detected(tmp_path):
    # the index-shift signature: each word carries the NEXT word's pieces
    in_words = ["brian", "wilson", "sings"]
    out_seq = ["wi", "lson", "bri", "an", "sings"]  # wilson before brian
    reconciled = _reconcile_pieces(out_seq, set(in_words))
    # reconciliation cannot fix a transposition — the char streams differ
    import difflib
    r = difflib.SequenceMatcher(None, "".join(in_words),
                                "".join(reconciled)).ratio()
    assert r < 0.98


def test_run_lyrics_audit_end_to_end(tmp_path):
    lrc = tmp_path / "song.lrc"
    _make_lrc(lrc, ["drove downtown in the rain"])
    events = []
    t = 1.0
    for piece in ["Drove", "down", "town", "in", "the", "rain"]:
        events.append((t, piece))
        t += 0.3
    mid = tmp_path / "notes.mid"
    _write_vocal_midi(mid, events)
    res = run_lyrics_audit(mid, lrc, tmp_path / "audit.json")
    assert res["pass"] is True
    assert res["similarity"] > 0.92
    assert (tmp_path / "audit.json").exists()
