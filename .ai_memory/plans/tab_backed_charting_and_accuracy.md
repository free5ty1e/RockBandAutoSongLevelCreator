# Plan — Tab-Backed Charting & Drastic Instrument-Accuracy Improvement

**Created:** 2026-10-24 (v0.1.36 cycle)
**User goal (verbatim):** "figuring out how to drastically improve instrument
charting accuracy. The charts we produce currently are sloppy and do not really
follow the pitch changes and in many cases missing notes that the audio
clearly plays... I'm thinking we need to add a deterministic stage to the
pipeline once we have separated stems where we take each instrument part
(vocals, guitar, bass, drums, keys) and attempt to find guitar tabs and
similar resources based on the song metadata that we can use to improve our
charting accuracy somehow. We need to be able to sync up the tabs to the
audio and timestamps so that they can be leveraged during transcription. Or
perhaps we add a new option to try using the tabs as the chart (translate to
the available rock band notes once synchronized to the audio) instead of
transcribing anything at all (experimental new mode in the web UI to
select, maybe)."
**Target quality bar:** "official rock band DLC levels of quality"

Related plans: `instrument_transcription_accuracy.md`,
`guitar_bass_articulation_fixes.md`, `drum_difficulty_derivation.md`.
KB: `rb_charting_guidelines.md` (engine mechanics), `difficulty_charting.md`
(RBN rules), `instrument_charting.md` (current internals),
`tools/guitar_tab_alignment/` (existing tab/validation harness).

---

## 1. Grounding: what we already have (verified this cycle)

### 1.1 The validation harness EXISTS and works
`tools/guitar_tab_alignment/` (v0.1.17–v0.1.18): `audio_ground_truth.py`
(strum backbone from stems), `tab_parser.py` (ASCII 6-string tabs → chord
guides), `align_tab_to_audio.py` (DTW: tab pitch contour ↔ audio strum
times), `validate_guitar_vs_tab.py` (error rating: grid 40 / tab-figure 20 /
pitch-direction 20 / coverage 20). Measured: ORS error 39.14 → **13.4**,
Brian Wilson **3.68**. It runs as pipeline stage [7/5]. Tab guides for ORS +
Brian Wilson live in `tabs/` (fetched via web consensus; ORS recording sits
a **whole step below** its tab's voicings → direction-of-movement is the
validated contract, not absolute frets — CRITICAL for any tab-as-chart mode:
**always re-verify the tab's absolute pitch against the audio before
trusting frets**).

### 1.2 Engine mechanics now pinned in the KB (`llm-wiki-kb/rb_charting_guidelines.md`)
- Natural-HOPO window ≈ ⅓ beat (LibForge 170 ticks @480; CH 161; Moonscraper
  ~163), different lane required, chords/same-lane never natural-HOPO;
  forced markers base+5/base+6 (101/102 Expert); Easy/Medium never HOPO.
- **AutoRB gap #1 (found this cycle):** `guitar.py` computes `is_hopo`
  (velocity 127) but NO export serializes it — CON/CH HOPOs are purely
  engine-derived from quantized tick gaps. The transcriber's HOPO intent is
  dead code.
- Sustain floors: <120 ticks = no tail; HOPO/≤Hard need >160.
- Forced-strum, trill/tremolo, tap markers all unused by AutoRB today.

### 1.3 What "DLC quality" means (honest framing)
Official RB DLC was charted by hand by professionals listening to stems, with
the RBN authoring standards as the rulebook ([[difficulty_charting]]). The
three persistent failure classes in our audio-only charts, per playtests +
the error rating:
1. **Lane/pitch fidelity** — lanes don't follow the musical contour
   (Basic Pitch pitch on distorted guitars is unreliable; power chords
   confuse it; we now use monotonic rank-spread lanes as a workaround).
2. **Note completeness** — missing audible attacks (v0.1.17 strum backbone
   fixed the worst class: F1 0.56 → 0.993; but lead/solo lines, syncopated
   runs, and non-strummed styles still miss).
3. **Articulation realism** — HOPOs/strums/sustains emerge from grid
   geometry instead of musical intent (gap #1 above).

## 2. The proposal — tiered source-of-truth architecture

Add a deterministic **"reference track" stage** after separation, driven by
user-supplied or fetched reference material, with a per-instrument confidence
gate. New pipeline concept: **chart source = auto | tab | audio** (CLI flag
`--chart-source`, web UI dropdown, default `auto`).

### Tier 0 — user-supplied reference files (BUILD FIRST; zero legal ambiguity)
- Accept **Guitar Pro (.gp3/.gp4/.gp5/.gpx), .mid, and plain ASCII tabs** in
  the upload (web UI: a "Reference tab (optional)" drop zone; CLI:
  `--guitar-tab <file>`, `--bass-tab`, `--drum-midi`, ...).
- GuitarPro/MIDI gives *exact* string+fret, duration, and technique metadata
  (HOPO/hammer-on/pull-off markers, bends, slides, palm mutes) — a superset of
  what ASCII tabs carry. Parse via a pure-python reader (e.g. a vendored
  minimal GP reader; pyguitarpro is a candidate — vet the fresh-install rule
  first: no `pkg_resources`-building deps, or vendor it).
- The web UI batch store already persists per-song metadata; extend the
  batch format (`autorb-batch/2`) with reference-file fields.

### Tier 1 — tab fetching (EXPERIMENTAL, opt-in, off by default)
- Search UG/Songsterr/Chordify-style sources by song metadata (title+artist
  from the upload form). **Legality caution:** tabs are user-submitted
  copyrighted arrangements. Our existing rule is "never commit copyrighted
  material to the repo" — runtime *use* of a fetched tab for the user's
  private chart is a different question but still gray; default OFF, surface
  the choice explicitly in the UI, never cache fetched tabs in git-visible
  paths (only under the git-ignored jobs root), never commit them.
- Ranking + selection: prefer GuitarPro files > ver-4+ tabs > chord pages;
  auto-score candidates against the audio (see §3 sync) and require a minimum
  alignment confidence before use.

### Tier 2 — audio-only (current path, keeps improving)
- The strum-backbone + tab-validation loop keeps running; the transcriber
  gains from Tier-0/1 output when available (see §4 modes).

## 3. Tab ↔ audio sync (the deterministic core)

Already proven in `align_tab_to_audio.py` at small scale; generalize:
1. **Coarse alignment** — DTW on the tab's note-onset/pitch-contour sequence
   vs the stem's onset envelope + CQT pitch salience (the existing aligner
   uses strum times; extend with chroma for held-note shapes). Output: a
   per-tab-section time offset + local drift model (tempo maps rarely match
   exactly; the ORS whole-step-down case must also be caught by an automatic
   **transposition check** — compare tab-implied pitch histogram vs
   stem-detected histogram).
2. **Fine alignment** — snap each tab note to the nearest detected onset
   within a tolerance (like the v0.1.17 backbone snap, 0.15 s), then re-fit
   the tempo grid in 4–8 bar windows.
3. **Confidence scoring** — coverage (fraction of tab notes with a nearby
   detected attack), pitch agreement (after transposition resolution), and
   onset error percentiles. Below threshold → fall back to audio-only mode
   and WARN (never silently trust a wrong tab; tabs are frequently wrong or
   for a different mix/live version).
4. Output artifact: `reference_track.json` — per-instrument note list
   (time, duration, pitch/fret, technique flags, source=tab|audio,
   confidence), saved in the job dir and CONSUMED by the charting stage.

## 4. Using the synced reference — three modes

**Mode A — `tab` (tab-as-chart, the user's "instead of transcribing"
suggestion; experimental, per-song opt-in):**
- Translate `reference_track.json` directly to gems: fret → lane via the
  **position-aware bands** (KB §2: G 1–4 / R 5–8 / Y 9–12 / B 13–16 / O 17+,
  per-hand-position window, TO-VERIFY against the RBN doc text), power
  chords → root+2, simultaneous strings → chords (RB 3-note max, no G+O
  3-note), sustains from tab durations (respecting the 120/160-tick tail
  floors), HOPOs from the tab's hammer-on/pull-off technique marks → emit
  **forced markers base+5/base+6** so the engine renders intent (fixes gap
  #1), grid-quantize to the tempo map (reuse `_grid_phase`), then run the
  normal difficulty cascade ([[difficulty_charting]]) for Hard/Medium/Easy.
- Audio still VALIDATES each note (drop tab notes with no detected attack
  near their time — tabs contain ghost harmonies, wrong versions, noise).
- Expected quality: this is how the customs community hand-authors from GP
  files (EOF's GP import does exactly this) — when a good tab exists, this
  path can genuinely reach near-DLC quality.

**Mode B — `hybrid` (tab-guided correction of audio transcription):**
- Tab as a PRIOR: (a) fill missing notes (insert tab notes the audio
  detection missed, after attack verification), (b) correct lanes/pitches
  where the tab and detected contour disagree (prefer the tab when its
  confidence is high), (c) refine onsets (tab quantized position vs detected
  onset — trust the audio onset, keep the tab's lane), (d) articulation:
  tab technique markers decide HOPO/sustain where audio is ambiguous.
- Lower risk than Mode A (the audio transcription remains the backbone);
  best when tab confidence is medium.

**Mode C — `audio` (current path):** unchanged, plus the gap fixes that help
regardless of tabs: serialize `is_hopo` as forced markers where intended,
use forced-strum to protect deliberate fast same-lane strums, cap sustains to
the tail floors.

**`auto` (default):** pick per instrument: Mode A when Tier-0/1 confidence ≥
high; Mode B when medium; Mode C otherwise. Report the decision + confidence
per instrument in the pipeline log and the web UI job summary.

## 5. Drums + keys + vocals
- Drums: tab equivalent = drum MIDI covers (rare) or user-supplied MIDI; ADTOF
  remains the primary transcriber. The roadmap's drum-roll/quantization work
  stays audio-driven. Accept `--drum-midi` for Tier 0 only (low priority).
- Keys: `htdemucs_6s`/spleeter piano stems exist; no practical tab source;
  keep audio-only. (A user-supplied MIDI is accepted in principle.)
- Vocals: not tab-driven (LRC + WhisperX already the source of truth; the
  LRC-phrase work is the separate highest-priority roadmap item).

## 6. Phased implementation
- **Phase 1 (next cycle, small):** fix gap #1 — emit forced HOPO/strum markers
  from transcriber intent (CON path, pitch base+5/+6; add the CH writer
  equivalents); unit tests pinning LibForge's natural rule (170-tick window,
  lane-disjoint, Easy/Medium-never) against our emitted MIDI. Also the
  sustain-tail floors. Measurable: tab-rating error on ORS/BW.
- **Phase 2:** Tier-0 ingest (GP/ASCII/MIDI parser → internal reference
  representation) + generalized sync (§3) + confidence scoring, exposed via
  CLI flags; `reference_track.json` artifact; no chart changes yet.
- **Phase 3:** Mode B (hybrid) for guitar/bass — smallest user-visible win,
  uses the existing transcriber + reference track; validate with the
  tab-rating loop on ORS + BW + benchmark song.
- **Phase 4:** Mode A (tab-as-chart) behind `--chart-source tab` +
  experimental web UI selector; position-aware lane mapping; difficulty
  cascade on tab charts; full validation.
- **Phase 5:** Tier-1 fetcher (opt-in, default off), candidate scoring, UI
  flow. Only after Phases 2–4 prove the pipeline end-to-end.

## 7. User decisions & feedback (received 2026-10-25 — supersedes the questions below)
1. **Medium HOPOs: YES (some).** "Medium should definitely allow SOME hopos" —
   natural HOPOs where the part genuinely moves at 16th-speed, kept sparse;
   Easy stays strum-only. Captured in `[[difficulty_charting]]` +
   `[[rb_charting_guidelines]]` §1.1; needs the vendored-LibForge `diff > 1`
   patch for the CON path (CH already renders them natively).
2. **No Guitar Pro files yet.** The user is obtaining official tabs for the
   test songs — until then Tier-0 fixtures are hand-made simple GP/ASCII
   files (safe to commit).
3. **Tier-1 auto-download: GREENLIT, gated.** "I'd like to test the
   automatically downloadable tabs feature, as long as we gate that with a
   disclaimer checkbox in the web UI." Implemented in v0.1.37: the web UI
   requires an explicit per-session copyright-disclaimer acknowledgement
   (`tabs_disclaimer_ack`, server-enforced) before `fetch_tabs` is honored;
   the CLI equivalent is the `--fetch-tabs` flag (passing it IS the ack).
   Environment reality check: Songsterr's SEARCH API works from datacenter
   IPs, but its GPX DOWNLOADS are gated behind the JS player (all known URL
   patterns 404) and Ultimate Guitar is fully Cloudflare-gated — so v0.1.37
   ships the discovery/report/download-attempt stage
   (`autorb/reference/tab_fetch.py` → `reference_tabs/report.json`), with
   the honest "found but gated" outcome until a download path exists.

Original open questions (kept for the record):
1. Phase order OK? (I recommend 1→4 exactly as above; Phase 1 is small and
   de-risks Phase 3/4's marker machinery.)
2. Mode A default-off experimental in the web UI — confirmed by your message;
   keep `auto` default conservative until playtests?
3. For Tier 1 (auto-fetching tabs): comfortable with opt-in + never-commit
   + gray-area framing, or should we stay user-supplied-only for now?
4. Do you have Guitar Pro files for ORS/Brian Wilson handy? They'd make the
   best Phase-2 fixtures (the committed benchmark song's CC BY-NC-ND license
   covers its own audio, and a hand-made simple GP file for tests can be
   committed freely).

## 8. This cycle's supporting work (already done, v0.1.36)

## 9. GP tab collection audit (v0.1.38 cycle — user supplied the Ultimate Guitar dump)

The user dropped a ~96k-file Ultimate Guitar archive into the git-ignored
`tabs/` workspace folder (98,809 files: 59,511 .gp3 / 36,264 .gp4 / 12 .gp5 /
2,929 zips / a few .gtp+.txt). Audit tool: `tools/guitar_tab_alignment/audit_gp_collection.py`
(parses with pyguitarpro — devcontainer-only research dep, GPL, deliberately
NOT in requirements.txt; the pipeline's own GP reading will be a vendored
minimal reader). Findings (600-file uniform sample, 0.7% parse failures):

- **NOT guitar-only**: 96.1% guitar, 63.3% bass, 61.7% drums (percussion
  tracks), 14.9% keys, 29% strings/horns — **53.4% of sampled songs are
  FULL BAND** (guitar+bass+drums), 10.4% full band + keys.
- 2.7% carry lyric text (a `Lyrics()` default-factory bug initially read
  100% — the audit now counts non-empty lyric text).
- Track counts: 1-16 tracks/song, mode at 4; 5+ track files common.
- **Eve 6 - Inside Out** (`tabs/E/Eve 6 - Inside Out.gp3`): FULL BAND —
  Gtr.1 (clean, 264 notes), Gtr.2 (overdriven, 1169), Bass (299),
  Percussion (478), 52 measures, tab tempo 90. The `eve6172.zip` in the
  genre folder is the same file.
- **Full-band test-song candidates** (RB-era, mp3+lrc findable), verified
  full-band by parse: Eve 6 - Inside Out; Blink-182 - All The Small Things
  (148bpm, +strings), Blink-182 - Dammit (220bpm); Offspring - Self Esteem
  (106bpm); Weezer - Buddy Holly (120bpm); Foo Fighters - Everlong (156bpm,
  3 guitars), Foo Fighters - My Hero (165bpm); Sum 41 - Fat Lip (100bpm);
  Lit - My Own Worst Enemy (105bpm). (Guitar-only in this collection: Say
  It Ain't So, Learn To Fly, The Kids Aren't Alright, Flagpole Sitta.)
- **The official-DLC-CON question: YES, maximally valuable.** With tab +
  official RB chart + audio we get a THREE-WAY ground truth per song: the
  tab gives musical intent (frets/techniques), the official chart gives the
  authoritative intent→RB-chart translation (lane choices, HOPO placement
  incl. on MEDIUM, sustains, difficulty cascades, vocal phrasing, OD/fills),
  and the audio anchors both. The plan: run AutoRB on the same audio →
  diff our chart vs the official chart per instrument/difficulty → tune
  until the gap closes (the closed loop this plan needs, better than
  tab-figure-only validation). We already read CONs (STFS reader + MIDI
  extraction machinery). Copyright handling identical to tabs: CON files
  live in git-ignored folders, NEVER committed; only what we learn is.
- Recommended first test song: **Eve 6 - Inside Out** (user's pick, full-band
  tab, known official DLC, same band as ORS); alternates: Self Esteem /
  Buddy Holly / My Own Worst Enemy (simpler mid-tempo), Everlong (hardest).

## 10. FIRST CLOSED-LOOP DATA POINT: Inside Out three-way ground truth (v0.1.39)

The user supplied the OFFICIAL RB2-era DLC CON + mp3 (3:42 cut) + LRC for
Eve 6 - Inside Out (all in git-ignored `input/rockbanddlc/`). New tooling:

- **`devscripts/con_extract/`** — a 60-line mono/C# extractor using
  GameArchives (`STFSPackage.OpenFile`, the exact library ForgeTool uses;
  compiled against the prebuilt `GameArchives.dll`). ForgeTool's own
  `con2gp4` chokes on RB2-era dta ("Element at index 1 is not a string"),
  so raw extraction is the reliable path. Extracted: `insideout.mid` (the
  official chart), songs.dta (11-channel master: K/SN/CYMBALS/BASS/GUITAR×2/
  VOCALS×2/tracks), mogg (24 MB), voc/pan/usr/vnn.
- **`tools/dlc_ground_truth.py`** — analyze/diff/align modes for chart MIDIs.
  KEY LESSON (regression-tested in `tests/test_dlc_ground_truth.py`):
  format-1 MIDI tempo events live in the CONDUCTOR track — a per-track scan
  computes every gem's seconds at a stale 120 BPM (this produced the
  "our chart is truncated at 147s" FALSE ALARM; the chart actually covers
  the full 205 s beat grid).

**Official chart ground truth (Inside Out, RB2-era DLC):** Expert — guitar
1019 notes (34% chords, only 2 forced-HOPO markers → natural HOPOs carry the
rest), bass 543 (ZERO chords — single-note confirmed), drums 1251 (26%
two-limb); cascade Expert→Easy: guitar 25%, bass 41%, drums 38%; Easy guitar
= G/R/Y only, 0 chords; sustains median 120 ticks, max 10080 (21 beats);
vocals 492 notes / 485 syllables / 36 phrases, pitch 54–66 (male).

**Our auto chart vs official (same song, `--separator htdemucs_6s`):**

| Expert | official | ours | count ratio | recall | precision | F1 | lane agree |
|---|---|---|---|---|---|---|---|
| Guitar | 1019 | 792 | 0.78 | 0.538 | 0.692 | 0.605 | 0.193 |
| Bass | 543 | 469 | 0.86 | 0.619 | 0.716 | 0.664 | 0.271 |
| Drums | 1251 | 1201 | 0.96 | 0.823 | 0.857 | 0.839 | 0.311 |

(±150 ms note alignment; caveats: the DLC master is ~5:07 vs our 3:42 mp3
cut — part of the recall gap is missing material, not charting error; the
official chart covers 0–307 s.)

**What the numbers say (priority order for the accuracy work):**
1. **Drums are already near-parity** (F1 0.84) — ADTOF works; remaining gap
   is lane/cymbal assignment.
2. **Guitar recall 0.54** — we miss ~46% of official notes: the strum
   backbone + pitch pipeline under-charts against a hand-authored chart
   (and part is the shorter mp3). The tab-backed lane work targets exactly
   this.
3. **Lane agreement ~0.2–0.3 ≈ random** — our rank-spread lane mapping does
   not reproduce harmonic/fret lanes; the GP tab's real frets are the fix
   (Phase 2/4), validating the whole tab-backed plan.
4. **The difficulty cascade barely runs**: our bass is 469 at
   Expert/Hard/Medium (2.12× official Easy), guitar Hard==Expert 792,
   Easy 1.63× official. The reducer's density caps don't reproduce the
   official 25–40% cascades — cascade rework is higher-value than assumed.
5. Official Medium guitar = 46% chords (RB2-era convention) — consistent
   with the user's Medium-HOPO/chord-lean decisions.
6. Our KEYS track (917 notes from the htdemucs_6s piano stem) has no
   official counterpart (RB2-era shipped no keys) — known duplication of
   guitar content; harmless for RB (PART KEYS ignored by RB4DX unless
   authored).


- **Web research capability for agents (the "you should be able to web
  search" fix):** `devscripts/pi_extensions/web-tools.ts` — a Pi extension
  registering `web_search` (Bing RSS; DDG blocks datacenter IPs) and
  `web_fetch` (URL → stripped text, truncation-aware). Canonical copy in the
  repo; installed to `~/.pi/agent/extensions/web-tools.ts` (loads in new
  Pi sessions; after a devcontainer rebuild, copy it back per its header).
  Smoke-tested live (Bing RSS parse, HTML strip, entity decode, raw fetch).
  This session ran the same logic via curl/node directly.
- **Research findings captured in the KB:** new page
  `llm-wiki-kb/rb_charting_guidelines.md` (+ index + log) — engine-verified
  HOPO/sustain/marker/drum mechanics with citations; sources list with
  live/offline status (C3's RBN docs mirror is OFFLINE — the fret-band lane
  text is the one TO-VERIFY item).
- **Rules files:** `git checkout <ref>` moved from forbidden to allowed in
  AGENTS.md + CLAUDE.md (user decision, 2026-10-24).
- Key upstream references found for future phases: `mtolly/onyx`
  (reference implementation: auto difficulty reduction, HOPO/tom-cymbal
  algorithms), `GenericMadScientist/SightRead` (CH chart semantics),
  `FireFox2000000/Moonscraper-Chart-Editor` (CH editor semantics).

## 11. The 9-song ground-truth corpus + first iteration results (v0.1.44)

The user supplied CONs + same-master mp3s for 9 Tier-1 songs (in git-ignored
`input/rockbanddlc/<Artist> - <Title>/`, one folder per song with .lrc + tab
staged). Pipeline runs: `.tmp/loops/<slug>/`; official charts extracted to
`.tmp/official_charts/`; alignment results `.tmp/align_results/`.

**Tooling:** `tools/dlc_align_loop.py` (drum-anchored offset scan → the
official mogg lead-in is found automatically, and a low peak-match flags
wrong-version mp3s; then per-difficulty note-level recall/precision/F1/lanes
at that offset) and `tools/rereduce_compare.py` (rebuild Hard/Med/Easy from
each run's Expert charts with the CURRENT reducer — fast iteration without
pipeline re-runs).

**Version gate findings:** Du Hast (chart 249.6 vs mp3 234.8) and T. Rex
(233.1 vs 208.4) mp3s are short edits — need re-sourcing. ATS's mp3 is the
music-video edit (degrades its numbers). Muse - Time Is Running Out is NOT
an official RB release (user/Gemini) — removed from the pool. Dammit,
Truth Hits Everybody, Say It Ain't So still lack CON+mp3.

**Vocal sync finding:** at the correct per-instrument offset, our vocal
notes match the official charts with median Δ −25…+20 ms across 8 songs —
our vocal timing is excellent; the perceived out-of-sync vocals came from
wrong-master mp3s (a single global offset does not exist when the mp3 is an
edit). The offset-scan tool detects this (drum-anchored vs vocal-anchored
offsets disagree on edited mp3s).

**Engine fixes landed (v0.1.44):**
1. `_on_grid` was logically inverted — `_snap` returns the input UNCHANGED
   when no grid line is within tolerance, so `abs(time - snap(time)) == 0`
   made every note "on grid"; the drum kick thinning NEVER fired (Hard ==
   Expert on every song; the user's playtest complaint). Now finds the
   nearest grid line unconditionally with a tight 15 %-of-step tolerance.
2. Easy drums: official charts KEEP hats/cymbals on Easy (Inside Out official
   Easy: 14 % kicks, all lanes) and thin kicks to ~1/measure (~20 % of
   Expert kicks). Implemented (post-pass per-measure kick thinning +
   hand-lane preservation). Measured on Inside Out: Easy kicks 177 → 47
   (official 65).
3. Hard drums: kicks thin to the 1/8 grid (16th offbeats are the
   Expert-level accents) — official Hard keeps ~74 % of Expert kicks;
   ours now 232 vs official 235.
4. Easy hand hits on the 1/8 grid (punk 8ths survive; official Easy Fat Lip
   = 560 gems vs our old 314).
5. Fretted Easy (guitar/bass) now actually reduces (bass Easy Inside Out
   469 → 246, official 221) — same root cause.

**Measured (post-fix, per song, drums):** Expert F1 0.77–0.97; Easy F1
0.47–0.86 (punk songs weaker). Guitar Expert recall 0.13–0.73 with HIGH
precision (0.65–0.99) — the transcription MISSES notes; this is the
core remaining gap and the GP-tab work attacks it directly.

**Next:** Tier-0 GP ingest (parse the staged .gp3/.gp4 tabs → fret/duration
data → tab-guided lanes + missing-note recovery); Medium/Hard ratio
refinement; over-charting caps on Easy hand lanes.
