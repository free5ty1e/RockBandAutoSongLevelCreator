#!/usr/bin/env python

import click
from pathlib import Path
import torch
import re
import sys
import json


def _generate_ps4_pkg_id(artist: str, title: str, custom_id: str | None = None) -> str:
    """Generate a 16-char PS4 Content ID from title + artist.
    
    Format: UP8802-CUSA02084_00-XXXXXXXXXXXXXXXX (16 chars after the prefix).
    Auto-generated from title + artist (UPPERCASE alphanumeric only, truncated/padded).
    Title first for better uniqueness (fewer songs share a title than share an artist).
    PS4 requires uppercase A-Z and 0-9 for the last 16 chars.
    """
    if custom_id:
        # Use provided ID, pad or truncate to 16 chars, UPPERCASE
        clean = re.sub(r'[^a-zA-Z0-9]', '', custom_id).upper()
        return clean[:16].ljust(16, '0')
    
    # Auto-generate from title + artist (title first for uniqueness)
    combined = f"{title}{artist}"
    clean = re.sub(r'[^a-zA-Z0-9]', '', combined).upper()
    return clean[:16].ljust(16, '0')


@click.command()
@click.argument('audio_file', type=click.Path(exists=True), required=False)
@click.option('--artist', default=None, help='Artist name')
@click.option('--title', default=None, help='Song title')
@click.option('--year', type=int, default=None, help='Release year')
@click.option('--genre', default=None, help='Song genre')
@click.option('--lyrics', type=click.Path(exists=True), default=None, help='Path to LRC file')
@click.option('--auto-lrc', 'auto_lrc', is_flag=True, default=False, help='When no --lyrics is supplied, auto-download synced lyrics from lrclib.net using artist+title (writes <output>/auto.lrc). Requires artist and title.')
@click.option('--output-dir', default='./output', type=click.Path(), help='Output directory')
@click.option('--skip-separation', is_flag=True, help='Skip Demucs separation and use existing stems')
@click.option('--separator', type=click.Choice(['htdemucs_ft', 'htdemucs', 'htdemucs_6s', 'spleeter:5stems'], case_sensitive=False), default='htdemucs_6s', show_default=True, help='Stem separator model. htdemucs_6s (DEFAULT): single model, 6 stems (drums/bass/other/vocals/guitar/piano) — splits guitar out of "other" and adds a piano stem; this is the configuration the pipeline has been validated against (dedicated guitar stem drives the guitar chart; piano quality reportedly poor, see llm-wiki-kb/piano_keyboard_separation.md). htdemucs_ft: full Demucs ensemble, 4 stems (drums/bass/other/vocals), best separation quality, ~16 min on 8 GB CPU. htdemucs: stock single model, 4 stems, fast (~1 min), lower quality. spleeter:5stems: Spleeter model, 5 stems (vocals/piano/drums/bass/other), separate piano stem. Note: only htdemucs_ft supports --ft-shifts/--ft-strip-seconds/--ft-segment/--ft-overlap.')
@click.option('--use-ft-stems/--no-use-ft-stems', 'use_ft_stems', default=True, help='DEPRECATED: use --separator instead. --no-use-ft-stems forces htdemucs (equivalent to --separator htdemucs). --use-ft-stems forces htdemucs_ft (equivalent to --separator htdemucs_ft, the default). If both --separator and --use-ft-stems are given, --separator takes priority.')
@click.option('--ft-shifts', type=int, default=1, show_default=True, help='Demucs translation-averaging passes for --use-ft-stems (shifts>1 averages shifted copies for cleaner stems at N x time; verified no bleed/gain improvement vs shifts=1, so 1 is the default)')
@click.option('--ft-strip-seconds', type=float, default=45.0, show_default=True, help='Strip length (seconds) for --use-ft-stems. Lower = less peak RAM (fallback if 45 s OOMs to 20 s) at the cost of more strip-seams (inaudible with the 10 s crossfade). Tune down on memory-constrained CPUs')
@click.option('--ft-segment', type=float, default=None, help='Demucs internal segment length (seconds) for --use-ft-stems; None (default) = full-context (highest quality). Small values lower memory further but degrade quality')
@click.option('--ft-overlap', type=float, default=0.25, show_default=True, help='Demucs STFT overlap ratio for --use-ft-stems (0.25 = default; 0.5 = cleaner transients / slightly more bleed reduction at 2x time and memory).')
@click.option('--skip-tempo-detection', is_flag=True, help='Skip beat tracking and use cached tempo map')
@click.option('--skip-vocals', is_flag=True, help='Skip vocal alignment and pitch extraction (uses cached data)')
@click.option('--skip-mogg', is_flag=True, help='Skip MOGG encoding and reuse the existing .mogg in the output dir (which is expected to already contain the count-in lead-in); the chart is still shifted to match it')
@click.option('--album-art', type=click.Path(exists=True), default=None, help='Path to a custom album art image (PNG/JPG); defaults to the generated "Chris Prime Custom" art')
@click.option('--build-pkg', is_flag=True, help='Build PS4 PKG installer from the generated CON')
@click.option('--build-clone-hero', is_flag=True, help='Also export a Clone Hero-format song folder (song.ini + notes.mid + song.ogg + album.png) under <output-dir>/clone_hero/ for computer-based playtest/preview without a PS4')
@click.option('--generate-freestyle-vocals', is_flag=True, help='Enable Rock Band 4 freestyle-vocals guide lines (Hard/Expert) by setting HasFreestyleVocals in the PS4 songdta')
@click.option('--freestyle-drums', is_flag=True, help='Create drum freestyle mode: drum track gets only one placeholder note at the start, allowing free drum play throughout the song')
@click.option('--guitar-solo-charting', 'guitar_solo_charting', is_flag=True, default=False, help='EXPERIMENTAL: in detected lead-guitar solo regions, chart the solo line (single notes following the lead pitch) instead of the rhythm guitar. Without this flag the rhythm guitar is charted throughout, and detected solo regions are reported in the log for review.')
@click.option('--fetch-tabs', 'fetch_tabs', is_flag=True, default=False, help='EXPERIMENTAL/OPT-IN: search the web (Songsterr) for guitar/bass tabs matching artist+title and write a structured report (with download attempts) under <output>/reference_tabs/. Tabs are user-made arrangements fetched for your private use at runtime — none are ever committed to the repo; downloads are gated by the sites and may come back empty. The pipeline never fails on this stage. Passing this flag IS your acknowledgement.')
@click.option('--guitar-tab', 'guitar_tabs', type=click.Path(exists=True), multiple=True, help='Path to a user-supplied reference tab (GuitarPro .gp3/.gp4/.gp5/.gpx, MIDI .mid, or plain ASCII tab) — may be repeated; staged under <output>/reference_tabs/ for the charting-accuracy work (Tier 0).')
@click.option('--package-con-dir', type=click.Path(exists=True, file_okay=False, dir_okay=True), default=None, help='Package all .con files in this directory into a single PS4 PKG installer (batch packaging mode)')
@click.option('--ps4-pkg-id', type=str, default=None, help='Optional 16-char PS4 Content ID for the PKG (auto-generated from artist+title if omitted)')
def main(audio_file, artist, title, year, genre, lyrics, auto_lrc, output_dir, skip_separation, separator, use_ft_stems, ft_shifts, ft_strip_seconds, ft_segment, ft_overlap, skip_tempo_detection, skip_vocals, skip_mogg, album_art, build_pkg, build_clone_hero, generate_freestyle_vocals, freestyle_drums, guitar_solo_charting, fetch_tabs, guitar_tabs, package_con_dir, ps4_pkg_id):
    # Batch packaging mode: package all .con files in a directory into a single PS4 PKG
    if package_con_dir:
        click.echo(f"Batch packaging mode: packaging all .con files in {package_con_dir}")
        from autorb.export.con_packer import build_ps4_pkg_from_con_dir
        pkg_path = build_ps4_pkg_from_con_dir(package_con_dir, ps4_pkg_id)
        click.echo(f"PS4 PKG installer successfully built: {pkg_path}")
        return

    # Pipeline mode requires the core inputs. --lyrics/--year/--genre are
    # optional now: without an LRC the vocals path transcribes the vocal stem
    # with WhisperX (process_vocals), songs.dta defaults year to 1998, and an
    # empty genre is written as-is. The AUDIO_FILE is also optional when
    # --skip-separation is given (pre-separated stems): the mixed audio is
    # only used as the drum-transcription fallback source, and transcribe_drums
    # handles a missing one.
    # NOTE the sentinel: when --skip-separation is set the audio is NOT
    # required, so the tuple carries a non-None placeholder to keep it out of
    # the missing list (val is None == "this is a problem").
    missing = [name for name, val in (
        ("AUDIO_FILE", audio_file if not skip_separation else "(stems mode)"),
        ("--artist", artist), ("--title", title),
    ) if val is None]
    if missing:
        click.echo(f"Error: missing required argument(s) for pipeline mode: {', '.join(missing)}", err=True)
        click.echo("Either supply the audio/metadata arguments, or use --package-con-dir for batch PS4 packaging.", err=True)
        # Bare `return` exits 0 (click swallows callback returns) — the web
        # engine would read this user error as a successful build.
        sys.exit(1)

    # --auto-lrc: when no LRC was supplied, fetch synced lyrics from
    # lrclib.net (the web UI's "Auto-download lyrics" checkbox). The fetched
    # file becomes the lyrics input for this run and is kept in the output
    # folder for reuse/review.
    if lyrics is None and auto_lrc and artist and title:
        from autorb.reference import lrc_fetch
        out_path = Path(output_dir)
        auto_path = out_path / "auto.lrc"
        click.echo("Auto-downloading synced lyrics from lrclib.net...")
        got = lrc_fetch.fetch_and_write(artist, title, auto_path)
        if got:
            lyrics = str(got)
            click.echo(f"  Lyrics fetched: {got} (pass it as --lyrics to reuse)")
        else:
            click.echo("  Warning: no synced lyrics found on lrclib — "
                       "continuing with WhisperX transcription.", err=True)

    click.echo(f"Starting AutoRB Pipeline for: {artist} - {title}")
    
    device = "cuda" if torch.cuda.is_available() else "cpu"
    click.echo(f"Using compute device: {device}")
    
    # Generate PS4 PKG ID
    pkg_id_16 = _generate_ps4_pkg_id(artist, title, ps4_pkg_id)
    if ps4_pkg_id:
        click.echo(f"Using custom PS4 PKG ID: {pkg_id_16}")
    else:
        click.echo(f"Auto-generated PS4 PKG ID: {pkg_id_16}")
    
    out_path = Path(output_dir)
    stems_dir = out_path / "stems"

    # --auto-lrc: when no LRC was supplied, fetch synced lyrics from
    # lrclib.net (the web UI's "Auto-download lyrics" checkbox). The fetched
    # file becomes the lyrics input for this run and is kept in the output
    # folder for reuse/review.
    if lyrics is None and auto_lrc and artist and title:
        from autorb.reference import lrc_fetch
        auto_path = out_path / "auto.lrc"
        click.echo("Auto-downloading synced lyrics from lrclib.net...")
        got = lrc_fetch.fetch_and_write(artist, title, auto_path)
        if got:
            lyrics = str(got)
            click.echo(f"  Lyrics fetched: {got} (pass it as --lyrics to reuse)")
        else:
            click.echo("  Warning: no synced lyrics found on lrclib — "
                       "continuing with WhisperX transcription.", err=True)

    if skip_separation:
        click.echo("\n[1/5] Skipping Demucs separation. Loading existing stems...")
        stems = {
            "drums": stems_dir / "drums.wav",
            "bass": stems_dir / "bass.wav",
            "other": stems_dir / "other.wav",
            "vocals": stems_dir / "vocals.wav"
        }
        for name, path in stems.items():
            if not path.exists():
                click.echo(f"Error: missing required stem: {path}", err=True)
                sys.exit(1)  # bare `return` would exit 0 (click swallows it)
        # Optional dedicated stems (master-stems workflow, or a previous
        # --separator htdemucs_6s run): when present they are preferred for
        # charting — guitar.wav feeds the guitar chart and piano.wav the keys
        # chart — and are mixed into the MOGG backing channels.
        for opt_name, opt_desc in (("guitar", "guitar chart"),
                                   ("piano", "keys chart")):
            opt_path = stems_dir / f"{opt_name}.wav"
            if opt_path.exists():
                stems[opt_name] = opt_path
                click.echo(f"Optional {opt_name}.wav found: will drive the {opt_desc}.")
        click.echo("All pre-existing stems found successfully.")
    else:
        click.echo("\n[1/5] Separating stems via Demucs...")
        from autorb.audio.stems import separate_stems
        model_name = "htdemucs_ft" if use_ft_stems else "htdemucs"
        quality_note = (" (full ensemble, 45 s strips — cleaner stems, ~30 min)" if use_ft_stems
                        else " (stock htdemucs — fast, lower quality)")
        # Resolve model: --separator takes priority; --use-ft-stems is legacy fallback
        if separator:
            model_name = separator
        else:
            model_name = "htdemucs_ft" if use_ft_stems else "htdemucs"

        quality_notes = {
            "htdemucs_ft": " (full ensemble, 45 s strips, cleaner stems, ~16 min)",
            "htdemucs": " (stock, fast, lower quality)",
            "htdemucs_6s": " (6 stems incl. guitar + piano, single model, faster)",
            "spleeter:5stems": " (5 stems incl. piano, Spleeter model)",
        }
        qnote = quality_notes.get(model_name, f" ({model_name})")
        click.echo(f"Using stem separator: {model_name}{qnote}")

        if model_name.startswith("spleeter:"):
            # Spleeter path (separate code from Demucs)
            from autorb.audio.stems import separate_stems_spleeter
            stems = separate_stems_spleeter(audio_file, out_path, model_name=model_name)
        else:
            # Demucs path (htdemucs, htdemucs_ft, htdemucs_6s)
            from autorb.audio.stems import separate_stems
            stems = separate_stems(audio_file, out_path, device=device,
                                   model_name=model_name, shifts=ft_shifts,
                                   overlap=ft_overlap,
                                   strip_seconds=ft_strip_seconds, segment=ft_segment)

    click.echo(f"Stems ready: {stems}")

    # Reference-material stage (Tier 0/1 of the charting-accuracy plan):
    # user-supplied tabs are staged whenever given; the web fetch only runs
    # when the user opted in (--fetch-tabs / the acknowledged web UI checkbox).
    if guitar_tabs:
        click.echo("\n[1b/5] Staging user-supplied reference tab(s)...")
        from autorb.reference import run_tab_fetch_stage
        run_tab_fetch_stage(artist or "", title or "", Path(out_path),
                            user_tabs=list(guitar_tabs))
        click.echo(f"Reference tabs staged under {Path(out_path) / 'reference_tabs'}")
    if fetch_tabs:
        click.echo("\n[1b/5] Searching the web for reference tabs (opt-in)...")
        from autorb.reference import run_tab_fetch_stage
        report = run_tab_fetch_stage(artist or "", title or "", Path(out_path),
                                     user_tabs=list(guitar_tabs))
        click.echo(f"Tab search status: {report['status']} "
                   f"({len(report['candidates'])} candidate(s), "
                   f"{len(report['downloads'])} download(s)) — "
                   f"see reference_tabs/report.json")

    if skip_tempo_detection:
        click.echo("\n[2/5] Skipping tempo detection. Loading cached tempo map...")
        from autorb.audio.tempo import load_tempo_map
        try:
            beat_times, dynamic_bpms = load_tempo_map(out_path)
            click.echo("Successfully loaded tempo map from cache.")
        except FileNotFoundError as e:
            click.echo(f"Error: {e}", err=True)
            # bare `return` exits 0 — the web engine would call this a success
            sys.exit(1)
    else:
        click.echo("\n[2/5] Extracting tempo and quantizing instruments...")
        from autorb.audio.tempo import extract_tempo_map
        # Notice we are passing out_path here now so it knows where to save the JSON
        # Pass vocal stem for drumless section fallback
        beat_times, dynamic_bpms = extract_tempo_map(stems["drums"], out_path, stems["vocals"])
        
    click.echo(f"First 5 beat timestamps (seconds): {beat_times[:5]}")
    click.echo(f"First 5 dynamic tempos (BPM): {[f'{bpm:.2f}' for bpm in dynamic_bpms[:5]]}")

    if skip_vocals:
        click.echo("\n[3/5] Skipping vocal extraction. Loading cached data...")
        from autorb.audio.vocals import load_vocals_cache
        try:
            result = load_vocals_cache(out_path)
            # Handle both v1 (3 values) and v2 (4 values) cache formats
            if len(result) == 4:
                lyrics_data, word_segments, vocal_notes, _ = result
            else:
                lyrics_data, word_segments, vocal_notes = result
            click.echo("Successfully loaded vocals data from cache.")
        except FileNotFoundError as e:
            click.echo(f"Error: {e}", err=True)
            # bare `return` exits 0 — the web engine would call this a success
            sys.exit(1)
    else:
        click.echo("\n[3/5] Aligning vocals and parsing LRC...")
        from autorb.audio.vocals import process_vocals
        # Pass out_path so it knows where to save the JSON cache
        result = process_vocals(stems["vocals"], lyrics, out_path)
        if len(result) == 4:
            lyrics_data, word_segments, vocal_notes, _ = result
        else:
            lyrics_data, word_segments, vocal_notes = result
    
    if word_segments:
        first_word = word_segments[0]
        w_text = first_word.get('word', '')
        w_start = first_word.get('start', 0.0)
        w_end = first_word.get('end', 0.0)
        click.echo(f"First aligned word: '{w_text}' (Starts: {w_start:.2f}s, Ends: {w_end:.2f}s)")
    
    if vocal_notes:
        # Basic-Pitch returns note events reverse-chronologically; report the
        # chronologically first note so the log line isn't misleading.
        first_note = min(vocal_notes, key=lambda n: n[0])
        click.echo(f"First vocal note: starts at {first_note[0]:.2f}s, MIDI pitch {first_note[2]}")

    click.echo("\n[4/5] Synchronizing beats and lyrics data...")
    from autorb.audio.step4_sync import run_step_4
    
    beats_json = out_path / "tempo_map.json"
    lyrics_json = out_path / "vocals_cache.json"
    synced_output_json = out_path / "synced_track.json"
    
    try:
        run_step_4(str(beats_json), str(lyrics_json), str(synced_output_json),
                   vocals_stem=stems["vocals"], lrc_path=lyrics)
        click.echo(f"Successfully generated synchronized track data at: {synced_output_json}")
    except Exception as e:
        click.echo(f"Error during step 4 synchronization: {e}", err=True)
        sys.exit(1)  # bare `return` would exit 0 (click swallows it)

    # Transcribe instruments (guitar, bass, drums) for full-band charts
    click.echo("\n[4b/5] Transcribing instrument tracks (guitar, bass, drums)...")
    from autorb.transcribe.instruments import (
        transcribe_guitar,
        transcribe_bass,
        transcribe_drums,
        transcribe_keys,
    )
    from autorb.transcribe.instruments.difficulty import create_all_difficulties

    # tempo.py returns numpy arrays; coerce to plain lists so the transcription
    # helpers (and the song_end check above) don't hit ambiguous numpy truthiness.
    beat_times = list(beat_times) if beat_times is not None else []
    dynamic_bpms = list(dynamic_bpms) if dynamic_bpms is not None else []

    # Song end time for BRE/solo detection. beat_times is a numpy array
    # (tempo.py returns np.array), so test length, not truthiness.
    if 'song_length_ms' in locals() and song_length_ms:
        song_end = song_length_ms / 1000.0
    elif beat_times is not None and len(beat_times) > 0:
        song_end = float(beat_times[-1])
    else:
        song_end = 300.0
    
    # Prefer dedicated stems when available (master stems, or --separator
    # htdemucs_6s): the guitar chart reads guitar.wav and the keys chart reads
    # piano.wav; both fall back to the 'other' stem, which with the default
    # separators contains guitar + keys + everything else.
    guitar_stem = stems.get("guitar") or stems["other"]
    keys_stem = stems.get("piano") or stems["other"]
    # Reference-track hybrid (charting-accuracy Mode B): when a
    # reference_track.json accompanies the audio (staged by the Tier-0
    # reference workflow), the synced tab corrects guitar/bass lanes and
    # recovers missed notes. Audio stays the backbone.
    ref_json = Path(out_path) / "reference_tabs" / "reference_track.json"
    if not ref_json.exists():
        candidate = Path(audio_file).parent / "reference_track.json" if audio_file else None
        if candidate and candidate.exists():
            ref_json = candidate
    sync_res = None
    ref = None
    if ref_json.exists():
        try:
            import json as _json
            from autorb.reference import sync as ref_sync
            ref = _json.loads(ref_json.read_text())
            click.echo(f"  Reference track found: {ref_json.name} — syncing "
                       f"tab to audio (hybrid Mode B)...")
            stem_paths = {k: str(v) for k, v in stems.items()}
            sync_res = ref_sync.sync_reference(
                ref, stem_paths,
                audio_bpm=(sum(dynamic_bpms) / len(dynamic_bpms)
                           if dynamic_bpms else None),
                audio_len=song_end)
            (Path(out_path) / "reference_tabs").mkdir(exist_ok=True)
            (Path(out_path) / "reference_tabs" / "sync.json").write_text(
                _json.dumps(sync_res, indent=1))
        except Exception as e:
            click.echo(f"  Warning: reference-track sync failed ({e}) — "
                       f"continuing audio-only.", err=True)
            ref = None

    if "guitar" in stems:
        click.echo("  Transcribing guitar (from 'guitar' stem)...")
    else:
        click.echo("  Transcribing guitar (from 'other' stem)...")
    try:
        guitar_expert = transcribe_guitar(guitar_stem, list(zip(beat_times, dynamic_bpms)), song_end,
                                          solo_charting=guitar_solo_charting)
        if ref is not None:
            gt = next((t for t in ref.get("tracks", [])
                       if t["instrument"] == "guitar"), None)
            gs = (sync_res or {}).get("guitar")
            if gt and gs and gs.get("status") in ("ok", "weak"):
                from autorb.reference import hybrid as ref_hybrid
                new_notes, hstats = ref_hybrid.apply_hybrid_guitar(
                    guitar_expert.notes, gt, gs, guitar_stem, "guitar")
                guitar_expert.notes = new_notes
                click.echo(f"    Hybrid guitar: {hstats['lane_corrected']} lanes "
                           f"corrected, {hstats['recovered']} notes recovered "
                           f"from the tab (sync conf {gs.get('confidence', 0):.0%}).")
        guitar_charts = create_all_difficulties(guitar_expert, "guitar")
        solo_regions = guitar_expert.metadata.get("solo_regions") or []
        guitar_solo_sections = list(guitar_expert.solo_sections)  # [(start_s, end_s), ...]
        if guitar_solo_charting:
            click.echo(f"  Guitar transcription complete "
                       f"(solo charting ON; detected solo regions: "
                       f"{[(round(a,1), round(b,1)) for a, b in solo_regions]}).")
        else:
            click.echo("  Guitar transcription complete"
                       + (f" (detected solo regions: "
                          f"{[(round(a,1), round(b,1)) for a, b in solo_regions]}; "
                          f"use --guitar-solo-charting to chart them as lead)"
                          if solo_regions else "") + ".")
    except Exception as e:
        import traceback
        click.echo("  ERROR: guitar transcription failed — aborting (a placeholder "
                   "guitar chart is never shippable):", err=True)
        traceback.print_exc()
        guitar_charts = None
        # A bare `return 1` inside a click callback does NOT set the process
        # exit code (click exits 0) — the web runner would read a failed build
        # as a success. Use SystemExit so both `autorb` (click catches it and
        # exits with the code) and subprocess callers see the failure.
        sys.exit(1)

    click.echo("  Transcribing bass...")
    try:
        bass_expert = transcribe_bass(stems["bass"], list(zip(beat_times, dynamic_bpms)), song_end)
        if ref is not None:
            bt = next((t for t in ref.get("tracks", [])
                       if t["instrument"] == "bass"), None)
            bs = (sync_res or {}).get("bass")
            if bt and bs and bs.get("status") in ("ok", "weak"):
                from autorb.reference import hybrid as ref_hybrid
                new_bnotes, bstats = ref_hybrid.apply_hybrid_guitar(
                    bass_expert.notes, bt, bs, stems["bass"], "bass")
                bass_expert.notes = new_bnotes
                click.echo(f"    Hybrid bass: {bstats['lane_corrected']} lanes "
                           f"corrected, {bstats['recovered']} notes recovered "
                           f"from the tab (sync conf {bs.get('confidence', 0):.0%}).")
        bass_charts = create_all_difficulties(bass_expert, "bass")
        click.echo("  Bass transcription complete.")
    except Exception as e:
        click.echo(f"  Warning: bass transcription failed: {e}", err=True)
        bass_charts = None
    
    click.echo("  Transcribing drums...")
    try:
        # Use original mixed audio for drum detection (Demucs drum stem fails in quiet intros)
        drum_expert = transcribe_drums(
            stems["drums"], 
            list(zip(beat_times, dynamic_bpms)), 
            song_end, 
            other_stem_path=stems.get("other"),
            mixed_audio_path=Path(audio_file) if audio_file else None
        )
        drum_charts = create_all_difficulties(drum_expert, "drums")
        click.echo("  Drum transcription complete.")
    except Exception as e:
        click.echo(f"  Warning: drum transcription failed: {e}", err=True)
        drum_charts = None

    if "piano" in stems:
        click.echo("  Transcribing keys (from 'piano' stem)...")
    else:
        click.echo("  Transcribing keys (from 'other' stem)...")
    try:
        keys_expert = transcribe_keys(keys_stem, list(zip(beat_times, dynamic_bpms)), song_end)
        keys_charts = create_all_difficulties(keys_expert, "keys")
        click.echo("  Keys transcription complete.")
    except Exception as e:
        click.echo(f"  Warning: keys transcription failed: {e}", err=True)
        keys_charts = None

    click.echo("\n[5/5] Building assets and packaging Xbox 360 CON file...")
    from autorb.export.midi_generator import generate_vocal_midi
    from autorb.export.dta_writer import generate_songs_dta
    from autorb.export.con_packer import package_con
    from autorb.export.key_detect import detect_vocal_key
    
    # Generate a filesystem-safe song ID from the title
    song_id = title.lower().replace(" ", "_").replace("'", "")

    try:
        # 1. Build the .mogg audio container from your separated stem WAVs
        click.echo("Building MOGG audio container from stems...")
        from autorb.export.mogg_builder import build_mogg_from_stems, read_mogg_duration_ms
        from autorb.export.midi_generator import count_in_params
        # Mandatory count-in: prepend silence to the MOGG and shift the whole
        # chart past it (mirrors stock RB3 DLC, e.g. 311 - Down's ~5s lead-in).
        # The count-in is derived purely from the cached beat grid, so it is
        # computed unconditionally. When --skip-mogg reuses an existing MOGG,
        # that cached file was already built WITH this lead-in baked in, so the
        # chart must still be shifted past it (count-in == 0 only when there is
        # no usable beat grid).
        count_in_ticks, count_in_ms = count_in_params(list(beat_times))
        if count_in_ticks:
            click.echo(f"Prepending {count_in_ms} ms count-in (opening-tempo, {count_in_ticks} ticks)...")
        mogg_file = build_mogg_from_stems(stems_dir, out_path, song_id, skip_mogg=skip_mogg,
                                          count_in_ms=count_in_ms)

        # 2. Generate the PART VOCALS .mid chart from synced_track.json
        click.echo("Generating vocal MIDI chart (dynamic tempo map from beat grid)...")
        avg_bpm = sum(dynamic_bpms) / len(dynamic_bpms) if dynamic_bpms else 120.0
        song_length_ms = read_mogg_duration_ms(mogg_file)
        midi_file = generate_vocal_midi(
            synced_output_json, out_path, song_id,
            song_length_ms=song_length_ms,
            bpm=avg_bpm,
            beat_times=list(beat_times),
            dynamic_bpms=list(dynamic_bpms),
            count_in_ticks=count_in_ticks,
            count_in_ms=count_in_ms,
            guitar_charts=guitar_charts,
            bass_charts=bass_charts,
            drum_charts=drum_charts,
            keys_charts=keys_charts,
            freestyle_drums=freestyle_drums,
            guitar_solo_sections=guitar_solo_sections,
        )

        # 3. Generate songs.dta configuration metadata
        click.echo("Generating songs.dta metadata...")
        metadata = {
            "title": title,
            "artist": artist,
            # Optional fields: the web UI (and now the CLI) may omit year/genre.
            # The dta writer's `.get(key, default)` only defaults when the key
            # is ABSENT — an explicit None would write "year_released None" and
            # crash the genre `.lower()`. Pass real values through, or leave
            # the keys out entirely so the writer's own defaults apply.
            "year": year if year is not None else 1998,
            "genre": genre if genre not in (None, "") else "Rock",
            "song_id_num": abs(hash(song_id)) % 100000000,
            "album": title
        }
        vocal_tonic_note, song_tonality = detect_vocal_key(vocal_notes)
        if generate_freestyle_vocals:
            click.echo("Freestyle vocals enabled: setting HasFreestyleVocals so the PS4 song advertises freestyle-vocals guide lines.")
        dta_path = generate_songs_dta(song_id, metadata, out_path,
                                      vocal_tonic_note=vocal_tonic_note,
                                      song_tonality=song_tonality,
                                      freestyle_vocals=generate_freestyle_vocals)

        # 4. Package everything into the Xbox 360 CON/STFS container
        click.echo("Packaging into CON container...")
        from autorb.export.texture import keep_texture_from_image, default_album_art_bytes
        from autorb.export.album_art import build_default_album_art
        if album_art is not None:
            click.echo(f"Encoding custom album art from {album_art}...")
            album_art_bytes = keep_texture_from_image(album_art)
        else:
            click.echo("Generating default 'Chris Prime Custom' album art...")
            # Generate at high-res for preview, standard-res for CON
            preview_img = build_default_album_art(1024)
            preview_path = out_path / "album_art_preview.png"
            preview_img.save(preview_path)
            click.echo(f"Album art preview saved: {preview_path}")
            album_art_bytes = default_album_art_bytes()
        con_output_path = package_con(
            output_dir=out_path,
            song_id=song_id,
            mogg_path=mogg_file,
            midi_path=midi_file,
            dta_path=dta_path,
            album_art_bytes=album_art_bytes
        )
        click.echo(f"CON file successfully packaged: {con_output_path}")

        # Sync-validation artifacts (no PS4 needed): a count-in-free chart +
        # alignment report + karaoke .srt so lyric/audio sync can be reviewed
        # (and quantitatively validated) on a computer, e.g. paired with
        # preview_mix.wav in VLC/MPV or loaded into Clone Hero.
        source_length_ms = max(0, song_length_ms - count_in_ms)
        val_dir = out_path / "validation"
        val_dir.mkdir(exist_ok=True)
        val_midi = generate_vocal_midi(
            synced_output_json, val_dir, "notes",
            song_length_ms=source_length_ms,
            bpm=avg_bpm,
            beat_times=list(beat_times),
            dynamic_bpms=list(dynamic_bpms),
            count_in_ticks=0,
            count_in_ms=0,
            guitar_charts=guitar_charts,
            bass_charts=bass_charts,
            drum_charts=drum_charts,
            keys_charts=keys_charts,
            freestyle_drums=freestyle_drums,
            guitar_solo_sections=guitar_solo_sections,
        )
        from autorb.export.alignment_report import build_lyrics_srt, build_alignment_report
        build_lyrics_srt(synced_output_json, out_path / "lyrics_preview.srt")
        try:
            build_alignment_report(
                synced_output_json, val_midi, stems["vocals"],
                out_path / "alignment_report.json",
                spec_dir=out_path / "alignment_specs",
            )
        except Exception as e:
            click.echo(f"Warning: alignment report failed (pipeline continues): {e}", err=True)

        # Lyrical order/content audit (v0.1.46): the chart's lyric events vs
        # the input LRC. The Brian Wilson playtest shipped scrambled lyrics
        # (an index-shift bug the note-accuracy metrics could not see) —
        # this gate exists so that class of bug can never ship silently.
        if lyrics:
            try:
                from autorb.testing.lyrics_audit import run_lyrics_audit
                la = run_lyrics_audit(val_midi, Path(lyrics),
                                      out_path / "lyrics_audit.json")
                click.echo(f"  Lyrics audit: char-similarity "
                           f"{la['similarity']:.3f} vs the input LRC "
                           f"({la['fragments']} fragment(s)) — "
                           f"{'PASS' if la['pass'] else 'FAIL'}")
                if not la["pass"] and la["similarity"] < 0.75:
                    click.echo("  ERROR: lyrical content catastrophically "
                               "scrambled (see lyrics_audit.json) — refusing "
                               "to hand off this build.", err=True)
                    sys.exit(1)
                if not la["pass"]:
                    click.echo("  Warning: lyrics audit below threshold — "
                               "review lyrics_audit.json before shipping.",
                               err=True)
            except SystemExit:
                raise
            except Exception as e:
                click.echo(f"Warning: lyrics audit failed to run ({e})",
                           err=True)

        if build_clone_hero:
            click.echo("\n[6/5] Exporting Clone Hero song folder...")
            from autorb.export.clone_hero import build_clone_hero_song
            ch_folder = build_clone_hero_song(
                output_dir=out_path,
                song_id=song_id,
                title=title,
                artist=artist,
                year=year,
                genre=genre,
                stems_dir=stems_dir,
                synced_json=synced_output_json,
                beat_times=list(beat_times),
                dynamic_bpms=list(dynamic_bpms),
                source_length_ms=source_length_ms,
                avg_bpm=avg_bpm,
                preview_start_ms=50000,
                album_art=out_path / "album_art_preview.png" if album_art is None else album_art,
                guitar_charts=guitar_charts,
                bass_charts=bass_charts,
                drum_charts=drum_charts,
                keys_charts=keys_charts,
                freestyle_drums=freestyle_drums,
                guitar_solo_sections=guitar_solo_sections,
            )
            click.echo(f"Clone Hero song exported: {ch_folder}")
            click.echo("Load it in Clone Hero (Songs folder -> Scan Songs) to playtest "
                       "lyric/vocal sync on your computer without a PS4.")

            # Guitar chart validation vs the official tabs (formal validation
            # stage): scores the chart's rhythm + pitch fidelity against the
            # tab guide and writes guitar_validation.json with an error rating
            # (0 = perfect). Non-fatal — reports and continues.
            tab_guide = None
            _tga = Path(__file__).resolve().parents[1] / "tools" / "guitar_tab_alignment"
            _tabs_dir = _tga / "tabs"
            if _tabs_dir.is_dir():
                def _tok(s):
                    return re.sub(r"[^a-z0-9]+", "", s.lower())
                _a, _t = _tok(artist), _tok(title)
                for cand in sorted(_tabs_dir.glob("*.yaml")):
                    stem = _tok(cand.stem)
                    # match if the guide's filename contains both the artist
                    # and title token streams (e.g. eve6_open_road_song).
                    if _a[:6] in stem and _t[:8] in stem:
                        tab_guide = cand
                        break
                if tab_guide is None and (_tabs_dir / f"{song_id}.yaml").exists():
                    tab_guide = _tabs_dir / f"{song_id}.yaml"
            if tab_guide is not None:
                click.echo(f"\n[7/5] Validating guitar chart against tab guide: {tab_guide.name}")
                import subprocess as _sp
                val_cmd = [sys.executable, str(_tga / "validate_guitar_vs_tab.py"),
                           "--chart-dir", str(out_path), "--tab-guide", str(tab_guide)]
                if guitar_solo_charting and solo_regions:
                    # The tab guide documents the RHYTHM guitar; solo charting
                    # intentionally replaces it with the lead inside the solo
                    # regions, so the validator must not score those windows.
                    val_cmd.append("--solo-regions=" + ",".join(
                        f"{a:.1f}:{b:.1f}" for a, b in solo_regions))
                    click.echo(f"  Solo charting ON — excluding solo regions "
                               f"from tab scoring: {[(round(a,1), round(b,1)) for a, b in solo_regions]}")
                res = _sp.run(val_cmd, capture_output=True, text=True)
                report_file = out_path / "guitar_validation.json"
                if report_file.exists():
                    rep = json.loads(report_file.read_text())
                    click.echo(f"  Guitar error rating: {rep['error_rating']} "
                               f"(threshold {rep['threshold']}) — "
                               f"{'PASS' if rep['pass'] else 'FAIL'}")
                    click.echo(f"  grid_err={rep['grid_error']} "
                               f"cell_err={rep['rhythm_cell_error']} "
                               f"pitch_dir_err={rep['pitch_direction_error']} "
                               f"coverage R/P={rep['coverage_recall']}/{rep['coverage_precision']}")
                    if not rep["pass"]:
                        # A failed validation means the exported guitar chart
                        # does not match the official tabs (or transcription
                        # collapsed to the placeholder — coverage 0). Shipping
                        # such a chart silently wastes a playtest, so refuse.
                        click.echo(
                            "  ERROR: guitar validation FAILED — the exported chart "
                            "does not match the tab guide. Refusing to hand off this "
                            "build; see guitar_validation.json for the breakdown.",
                            err=True)
                        sys.exit(1)
                else:
                    click.echo(f"  Validation did not produce a report "
                               f"(exit {res.returncode}); see guitar_validation.json", err=True)
            else:
                click.echo("  No tab guide found for this song; skipping tab validation "
                           "(add tools/guitar_tab_alignment/tabs/<song>.yaml to enable).")

        if build_pkg:
            click.echo("\n[7/5] Building PS4 PKG installer...")
            from autorb.export.con_packer import build_ps4_pkg
            pkg_path = build_ps4_pkg(con_output_path, out_path, pkg_id_16)
            click.echo(f"PS4 PKG installer successfully built: {pkg_path}")

    except Exception as e:

        click.echo(f"Error during asset building or CON packaging: {e}", err=True)
        sys.exit(1)

    click.echo(f"\nPipeline complete! All assets ready in: {out_path}")

if __name__ == '__main__':
    main()
