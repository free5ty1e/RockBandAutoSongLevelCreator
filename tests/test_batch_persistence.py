"""Tests for batch persistence (v0.1.48).

The DevTestPack batch "disappeared" once when the jobs-area contents were
lost — the saved batches now live in a dedicated self-contained workspace
folder (`saved_batches/`, each batch owning its audio/lrc copies) and
legacy batches migrate automatically. These tests pin the properties the
user depends on: batches survive a fresh BatchStore (simulated restart),
their files are self-contained (no references into the ephemeral jobs
area), and legacy batches migrate with their files.
"""

import json
from pathlib import Path

import pytest

from webui.batch import BatchStore


@pytest.fixture()
def env(tmp_path):
    """A jobs root + saved root pair, with one staged song."""
    jobs = tmp_path / "webui_jobs"
    saved = tmp_path / "saved_batches"
    bs = BatchStore(jobs, saved)
    audio = jobs / "batch_store" / "abc12345" / "uploads" / "audio.mp3"
    audio.parent.mkdir(parents=True, exist_ok=True)
    audio.write_bytes(b"fake audio")
    lrc = jobs / "batch_store" / "abc12345" / "uploads" / "lrc.lrc"
    lrc.write_text("[00:01.00]test lyric", encoding="utf-8")
    song = bs.song_record(
        "abc12345",
        {"artist": "Eve 6", "title": "Open Road Song", "genre": "Rock"},
        {"audio": str(audio), "lrc": str(lrc)},
    )
    return bs, saved, song, jobs


def test_save_is_self_contained_and_survives_restart(env, tmp_path):
    bs, saved, song, jobs = env
    bs.save("DevTestPack", [song], "DEVTESTPACK00001")

    # the batch folder owns copies of the files (not references into jobs)
    files_dir = saved / "DevTestPack_files"
    assert (files_dir / "abc12345_audio.mp3").read_bytes() == b"fake audio"
    doc = json.loads((saved / "DevTestPack.json").read_text())
    assert doc["format"] == "autorb-batch/2"
    assert doc["songs"][0]["files"]["audio"] == "abc12345_audio.mp3"

    # a FRESH BatchStore (simulated engine restart) lists and loads it
    bs2 = BatchStore(jobs, saved)
    assert [b["name"] for b in bs2.list_saved()] == ["DevTestPack"]
    doc2 = bs2.load(saved / "DevTestPack.json")
    assert doc2["songs"][0]["options"]["title"] == "Open Road Song"


def test_survives_jobs_area_deletion(env):
    """The loss scenario: the ephemeral jobs area is wiped — the saved batch
    must still load from its own files."""
    bs, saved, song, jobs = env
    bs.save("DevTestPack", [song], None)
    # wipe the jobs area (what a rebuild/cleanup would do)
    import shutil
    shutil.rmtree(jobs)
    bs2 = BatchStore(jobs, saved)
    doc = bs2.load(saved / "DevTestPack.json")
    files = doc["songs"][0]["files"]
    assert (saved / "DevTestPack_files" / files["audio"]).exists()


def test_legacy_batch_migrates_with_files(env):
    bs, saved, song, jobs = env
    # a legacy format-1 batch in the old location
    legacy_dir = jobs / "batch_store" / "batches"
    legacy_dir.mkdir(parents=True, exist_ok=True)
    legacy = {
        "format": "autorb-batch/1", "name": "OldPack", "created": "x",
        "songs": [{"song_id": "abc12345",
                   "options": {"artist": "A", "title": "B"},
                   "files": song["files"]}],
    }
    (legacy_dir / "OldPack.json").write_text(json.dumps(legacy))
    # a legacy store (no saved_root yet) migrates on init
    bs2 = BatchStore(jobs, saved)
    names = [b["name"] for b in bs2.list_saved()]
    assert "OldPack" in names
    doc = bs2.load(saved / "OldPack.json")
    assert doc["format"] == "autorb-batch/2"
    # the migrated batch's files are self-contained copies
    f = doc["songs"][0]["files"]["audio"]
    assert (saved / "OldPack_files" / f).exists()
    # the legacy files stay in place (nothing is deleted)
    assert (jobs / "batch_store" / "abc12345" / "uploads" / "audio.mp3").exists()


def test_missing_file_is_a_clear_error(env):
    bs, saved, song, jobs = env
    bs.save("DevTestPack", [song], None)
    doc = json.loads((saved / "DevTestPack.json").read_text())
    doc["songs"][0]["files"]["audio"] = "ghost_audio.mp3"
    bad = saved / "Broken.json"
    bad.write_text(json.dumps(doc))
    bs2 = BatchStore(jobs, saved)
    with pytest.raises(Exception, match="missing its audio file"):
        bs2.load(bad)
