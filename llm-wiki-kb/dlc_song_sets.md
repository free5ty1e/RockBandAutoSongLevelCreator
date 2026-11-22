# Official-DLC Song Sets — verified YouTube + LRC + tab matches (v0.1.43)

Curated song sets for the ground-truth loop: every row has (1) an official
Rock Band chart (fetch the CON from your DLC archive), (2) a YouTube upload
of the same master, and (3) a synced LRC staged in
`input/rockbanddlc/<Artist> - <Title>/` together with the full-band GP tab.
Δ = |YouTube duration − LRC duration| in seconds.

## What makes a YouTube version "match" the RB version (v0.1.43 methodology)

The v0.1.40 picks failed exactly the way the user caught: duration-similarity
alone lands on acoustic/live/session cuts ("Everlong (Acoustic)", "Guitar
Center Sessions", live-album takes) that happen to have similar lengths.
What actually identifies the right upload:

1. **RB1/2/3-era DLC uses the studio album/single master** — the recording
   released on the album (rare deliberate exceptions exist; the CON is the
   final authority — see step 6 below).
2. **Channel identity is the studio signal.** The artist's own channel, the
   auto-generated `<Artist> - Topic` channels (official audio from digital
   distribution — the album masters), and VEVO/label channels carry the real
   master. `tools/rb_song_matcher.py` scores these (+4 Topic, +3 artist
   channel, +3 VEVO; karaoke "Topic" channels −6) and penalizes red-flag
   title tokens (live, acoustic, unplugged, session, cover, karaoke, remix,
   instrumental, tutorial, "guitar center", budokan, …).
3. **Duration agreement** (≤ ~5 s) between the picked upload, the synced
   LRC, and the artist-channel anchor — checked in that order.
4. **The CON is the final gate**: once the file is in hand, the mogg length
   must be ≈ the YouTube length + 1–2 s lead-in. The matcher keeps the top-4
   scored uploads per song so a mismatch is fixable without re-searching.
5. When in doubt, search `<artist> <song> topic` — it surfaces the
   distribution-channel upload rather than covers and noise.

Rows below carry a status: **✓** = upload + LRC agree (artist-channel
verified); **⚠ verify** = candidates disagree by >5 s or several plausible
masters exist — confirm against the CON's mogg length and swap from the
alternates.

## Getting synced LRCs — the correct ways

The lrclib.net website pages are a JS app (blank when opened directly) and
the search endpoint returns a JSON **array** — the supported paths are:

1. **`tools/fetch_lrc.py` (primary)** — writes a real `.lrc`:
   ```
   python3 tools/fetch_lrc.py --artist "Weezer" --title "Say It Ain't So" \
       --duration 259 --out "input/rockbanddlc/Weezer - Say It Ain't So/Weezer - Say It Ain't So.lrc"
   ```
2. **Save the JSON response yourself** — the pipeline accepts it directly:
   open `https://lrclib.net/api/search?track_name=<TITLE>&artist_name=<ARTIST>`,
   save as `<Artist> - <Title>.json`, pass as `--lyrics` (or the web UI's
   LRC slot). The loader picks the right record (exact filename match →
   containment → lrclib relevance order). Classic hand-made `.lrc` files
   work exactly as before.
3. `/api/get` requires ALL of `artist_name`, `track_name`, `album_name`,
   `duration`. Web UI accepts `.lrc`, `.txt`, `.json`.

**RB source labels:** `RB3 on-disc` = full metadata in
`hmxmilohax/rock-band-3-deluxe` `_ark/dx/song_updates/rb3_songs.dta`;
`RB TP Vol 1/2`, `Classic Rock TP` = `(game_origin rbtp_*)` annotations in
that repo's `official_additional_metadata.dta`; `RB legacy catalog` = id in
the 2559-song `songs_yarg.dta` Harmonix list there.

## Tier 1 — tab staged + artist-channel-verified upload (start here)

Folder = `input/rockbanddlc/<Artist> - <Title>/` (holds the .lrc + tab;
missing files are the CON and/or the mp3).

| # | Folder | RB source | YT pick (dur s, channel) | Δ vs LRC | LRC (dur, id) | Status |
|--:|---|---|---|--:|---|---|
| 1 | `Weezer - Say It Ain't So/` | RB legacy catalog | [259 · weezer](https://www.youtube.com/watch?v=OoPHItnUFkw) "Say It Ain't So (2024 Remaster)" | 0 | 259 · id 36953128 | ✓ |
| 2 | `Foo Fighters - Everlong/` | RB legacy catalog | [251 · Foo Fighters](https://www.youtube.com/watch?v=hq0rZ3IiyWw) "Foo Fighters - Everlong" (NOT the acoustic; official video is a 292 s edit) | 0 | 251 · id 37021528 | ✓ |
| 3 | `Rammstein - Du Hast/` | RB legacy catalog | [235 · Rammstein Official](https://www.youtube.com/watch?v=KRRoQkkwuJE) "Du hast" | 1 | 236 · id 37106630 | ✓ |
| 4 | `T. Rex - 20th Century Boy/` | RB3 on-disc | [209 · T. Rex](https://www.youtube.com/watch?v=c7nbXljpnq0) "Official Video"; alternates: 202 s "Full Version", 222 s 7″ Edit | 7 | 216 · id 37507841 | ⚠ verify |
| 5 | `The Offspring - Self Esteem/` | RB legacy catalog | [258 · The Offspring](https://www.youtube.com/watch?v=EtNZnhxWLHo) "Self Esteem" (LRC re-fetched from the wrong 266 s session cut) | 0 | 258 · id 36201905 | ✓ |
| 6 | `Foreigner - Cold as Ice/` | RB3 on-disc | [200 · Foreigner](https://www.youtube.com/watch?v=2zVNE1SiqZE) "Cold as Ice" | 1 | 199 · id 36985042 | ✓ |
| 7 | `Blink-182 - All The Small Things/` | RB TP Vol 1 | [171 · blink-182](https://www.youtube.com/watch?v=9Ht5RZpzPqw) "Official Music Video" (the v0.1.40 pick was a LIVE take; LRC re-fetched 218→171) | 0 | 171 · id 36028833 | ✓ |
| 8 | `Anthrax - Caught in a Mosh/` | RB3 on-disc | [301 · Anthrax](https://www.youtube.com/watch?v=XphUURIAx5g) "Caught In A Mosh" | 2 | 299 · id 37506831 | ✓ |
| 9 | `Avenged Sevenfold - Beast and the Harlot/` | RB legacy catalog | [340 · "Remastered" upload](https://www.youtube.com/watch?v=rwrA5JHPSng); the 250 s "Official Music Video" is an edit | 4 | 344 · id 34583640 | ⚠ verify |
| 10 | `Muse - Time Is Running Out/` | RB TP Vol 2 | [237 · MuseMusicChannel](https://www.youtube.com/watch?v=URYhXY5R0rQ) "Time is Running Out HD" | 1 | 236 · id 37236694 | ✓ |
| 11 | `Sum 41 - Fat Lip/` | RB legacy catalog | [178 · Sum 41](https://www.youtube.com/watch?v=atjJVwok9ws) "Fat Lip" | 3 | 181 · id 36976000 | ✓ |

## Tier 2 — verified picks; a few need the CON length check

| # | Artist – Title | RB source | YT pick (dur s, channel) | Δ vs LRC | LRC (dur, id) | Status |
|--:|---|---|---|--:|---|---|
| 1 | The Doobie Brothers – China Grove | RB3 on-disc | [196 · The Doobie Brothers](https://www.youtube.com/watch?v=6gfPs64sHRM) | 1 | 195 · 37016904 | ✓ |
| 2 | Nazareth – Hair of the Dog | Classic Rock TP | [254 · Nazareth](https://www.youtube.com/watch?v=7KHqU7l4NIk) "Official Audio" | 5 | 249 · 37020917 | ✓ |
| 3 | Kiss – Calling Dr. Love | RB TP Vol 1 | [218 · KISStory](https://www.youtube.com/watch?v=FmrhCnNb6oU) "Remastered"; the 199 s LRC matches the album 3:19 — [alt 217 · KISS](https://www.youtube.com/watch?v=ffOxc5UB1do) | 19 | 199 · 37103592 | ⚠ verify |
| 4 | Ozzy Osbourne – Crazy Train | RB legacy catalog | [290 · Ozzy Osbourne](https://www.youtube.com/watch?v=AUrpiZcZvRM) "(2002 Version)" — same take as the 1980 master | 0 | 290 · 36996649 | ✓ |
| 5 | Slipknot – Before I Forget | RB3 on-disc | [265 · Slipknot](https://www.youtube.com/watch?v=UXcB1X9G1Uo) | 2 | 267 · 36987821 | ✓ |
| 6 | Lynyrd Skynyrd – Free Bird | RB legacy catalog | [551 · Lynyrd Skynyrd](https://www.youtube.com/watch?v=0LwcvjNJTuM) "(Audio)"; album-master candidates 548–559 s | 8 | 559 · 17954434 | ⚠ verify — **CON staged ✓ (v0.1.46+), official chart extracted (guitar Expert 2512, solo-heavy 134 forced HOPOs); needs mp3 + lrc** |
| 7 | Queen – Bohemian Rhapsody | RB legacy catalog | [355 · Queen Official](https://www.youtube.com/watch?v=0TF3hFevWE8) | 4 | 351 · 36902193 | ✓ — **CON staged ✓ (v0.1.46+), official chart extracted (guitar Expert 336, vocals sparse); needs mp3 + lrc** |
| 8 | The Police – Truth Hits Everybody | RB TP Vol 2 | [175 · The Police](https://www.youtube.com/watch?v=ZTBdJei9gB8) "Remastered 2003" (LRC re-fetched 204→175; the old one was a live cut) | 0 | 175 · 35008512 | ✓ |
| 9 | Blink-182 – Dammit | RB legacy catalog | [166 · blink-182](https://www.youtube.com/watch?v=xoLE2yEvuPM) (LRC re-fetched 186→166) | 0 | 166 · 35280622 | ✓ |
| 10 | Sublime – Santeria | RB legacy catalog | [196 · Sublime](https://www.youtube.com/watch?v=AEYN5w4T_aM) "Official Music Video" (+13 s video intro; album audio is the LRC's 183 s) | 13 | 183 · 36952503 | ⚠ verify |

## Caveats / avoid

| Artist – Title | Issue |
|---|---|
| Weezer – Buddy Holly | RB TP Vol 1; tab exists (`tabs/W/Weezer - Buddy Holly.gp3`); LRC 263 s — find the studio upload (~4:24) via `rb_song_matcher.py` before use. |
| RHCP – Snow (Hey Oh) | Album cut is 5:35; the earlier pick was a version mismatch. Re-run the matcher. |
| Boston – More Than a Feeling | LRC matched a live compilation — no usable synced LRC yet. |
| The J. Geils Band – Centerfold | LRC exists (id 36909727); matcher's YT search throttled — re-run. |
| 30 Seconds To Mars – The Kill | Same — re-run the matcher. |
| Lit – My Own Worst Enemy | Full-band tab + RB catalog, but no synced LRC on lrclib — needs a hand-made LRC. |

## How to turn a row into a ground-truth song set

1. **Folder** — `input/rockbanddlc/<Artist> - <Title>/` (that exact stem for
   every file; Tier 1 folders already hold the .lrc + tab).
2. **CON** — fetch from your RB DLC archive into the folder.
3. **Audio** — download the linked upload as `<Artist> - <Title>.mp3`.
4. **LRC** — already staged for Tier 1 (else `tools/fetch_lrc.py`, a saved
   search `.json`, or a hand-made `.lrc` — all accepted).
5. **Verify the master** — the CON's mogg length must be ≈ the YouTube
   length + 1–2 s lead-in. If it's off by >~5 s, swap to an alternate
   (matcher report keeps the top-4 scored uploads per song) — for the
   ⚠-verify rows this check is mandatory.
6. **Run the loop** — `python -m autorb.cli "<folder>/<Artist> - <Title>.mp3"
   --artist ... --title ... --lyrics "<folder>/<Artist> - <Title>.lrc"
   --guitar-tab "<folder>/<tab>" --output-dir .tmp/<song>_run
   --build-clone-hero`, then
   `tools/dlc_ground_truth.py align <official.mid> <out>/validation/notes.mid`.

Provenance: found via `tools/rb_song_matcher.py` (YouTube + lrclib +
MusicBrainz + the local `tabs/` collection; mechanics in
`[[research_tooling]]`); RB catalog from the RB3DX repo's dta files. All
songs are official Rock Band releases (RB1/2/3 on-disc, DLC, or official
track packs).

Copyright: same rules as everywhere — CONs/mp3s/LRCs/tabs stay in git-ignored
folders (`input/rockbanddlc/`, `tabs/`); only measurements and code are
committed. This page stores LINKS and metadata only, never song content.


## Songsterr tab DATA is not openly reachable (v0.1.50 finding)

The Songsterr *player* renders the full tab, so it looks scrapable — it is
not, by design: the tab model is fetched through internal revision APIs
(`/api/meta/{songId}/{revisionId}` + per-track parts served from their CDN
keyed by track hash, loaded by their minified app chunk `loadPartsData`).
The open APIs are the search endpoint and the gated GPX download. A scraper
would have to reverse-engineer their private player protocol (fragile,
against their ToS). **The practical route stays: view the tab free in the
player and provide the tab via Route A/B below.**

## Tab ingest guide — how to feed a tab to the pipeline (v0.1.49)

The pipeline does NOT auto-download tabs (the tab sites gate bot downloads).
You provide; the pipeline ingests and auto-consumes from then on.

### Step by step (pick ONE route per song)

**Route A — Guitar Pro file (best: exact frets, durations, all tracks):**
1. Get a `.gp3/.gp4/.gp5/.gpx` file for the song (Songsterr paid download,
   an Ultimate-Guitar "Guitar Pro" tab, or any mirror).
2. Name it after the song and drop it beside the audio:
   `input/rockbanddlc/<Artist> - <Title>/<Artist> - <Title>.gp4`
3. Convert it (one command):
   `python tools/gp_to_reference.py "<file>.gp4" --out "<same folder>/reference_track.json"`
   (The web-UI batch run picks it up automatically next run; the CLI
   auto-consumes `reference_track.json` when it sits beside the audio.)
4. Re-run the song — the log line `Hybrid guitar: N lanes corrected,
   M notes recovered` confirms it engaged.

**Route B — text/ASCII tab (free, from Ultimate Guitar's "tab" versions):**
1. Open the song's tab page on ultimate-guitar.com (search:
   `https://www.ultimate-guitar.com/search.php?search_type=title&value=<artist+title>`
   — pick the "Tab" version, not "Chords").
2. Select-all the tab TEXT (the 6-line `e|---` blocks) and copy.
3. Save as plain text: `input/rockbanddlc/<folder>/<title>_tab.txt`
4. Tell the agent (or run):
   `python tools/guitar_tab_alignment/fetch_tabs.py --text <file> --artist "X" --title "Y"`
   — parses the ASCII tab into the guide YAML the guitar validation loop
   consumes (this is the exact loop that fixed the ORS strum backbone in
   v0.1.17-18).

### The current song spread — where to get each tab

| Song | Songsterr (free view, all tracks) | Ultimate Guitar search | Local collection |
|---|---|---|---|
| Eve 6 – Open Road Song | [s68042 — 2 guitars + bass](https://www.songsterr.com/a/wsa/eve-6-open-road-song-tab-s68042) | [search (13 tabs)](https://www.ultimate-guitar.com/search.php?search_type=title&value=eve+6+open+road+song) | — |
| Barenaked Ladies – Brian Wilson | [s414960 — 2 guitars + bass + drums](https://www.songsterr.com/a/wsa/barenaked-ladies-brian-wilson-tab-s414960) | [search](https://www.ultimate-guitar.com/search.php?search_type=title&value=barenaked+ladies+brian+wilson) | — |
| Florence + The Machine – Cosmic Love | no exact match | [search](https://www.ultimate-guitar.com/search.php?search_type=title&value=florence+the+machine+cosmic+love) | — |
| Eve 6 – Inside Out | [s20561 — 3 guitars + bass](https://www.songsterr.com/a/wsa/eve-6-inside-out-tab-s20561) | [search](https://www.ultimate-guitar.com/search.php?search_type=title&value=eve+6+inside+out) | `tabs/E/Eve 6 - Inside Out.gp3` ✓ |
| The Offspring – Self Esteem | [s31621](https://www.songsterr.com/a/wsa/the-offspring-self-esteem-tab-s31621) | [search](https://www.ultimate-guitar.com/search.php?search_type=title&value=offspring+self+esteem) | `tabs/N/Offspring - Self Esteem.gp3` ✓ |
| Weezer – Say It Ain't So | [s10122 — 3 guitars](https://www.songsterr.com/a/wsa/weezer-say-it-aint-so-tab-s10122) | [search](https://www.ultimate-guitar.com/search.php?search_type=title&value=weezer+say+it+aint+so) | `tabs/W/Weezer - Say It Aint So.gp3` ✓ |
| Foo Fighters – Everlong | [s86505 — 3 guitars + bass](https://www.songsterr.com/a/wsa/foo-fighters-everlong-tab-s86505) | [search](https://www.ultimate-guitar.com/search.php?search_type=title&value=foo+fighters+everlong) | `tabs/E/Foo Fighters - Everlong.gp3` ✓ (in use) |
| Blink-182 – All The Small Things | no exact match | [search](https://www.ultimate-guitar.com/search.php?search_type=title&value=blink+182+all+the+small+things) | `tabs/B/Blink 182 - All The Small Things.gp3` ✓ (in use) |
| Sum 41 – Fat Lip | [s85573 — 3 guitars + bass](https://www.songsterr.com/a/wsa/sum-41-fat-lip-tab-s85573) | [search](https://www.ultimate-guitar.com/search.php?search_type=title&value=sum+41+fat+lip) | `tabs/Punk_Grunge/Sum_41/Sum 41 - Fat Lip.gp4` ✓ (in use) |
| Foreigner – Cold as Ice | [s7933](https://www.songsterr.com/a/wsa/foreigner-cold-as-ice-tab-s7933) | [search](https://www.ultimate-guitar.com/search.php?search_type=title&value=foreigner+cold+as+ice) | `tabs/Pop_Rock/Foreigner/Foreigner - Cold As Ice.gp4` ✓ (in use) |
| Rammstein – Du Hast | [s13984 — 2 guitars](https://www.songsterr.com/a/wsa/rammstein-du-hast-tab-s13984) | [search](https://www.ultimate-guitar.com/search.php?search_type=title&value=rammstein+du+hast) | `tabs/Q/Rammstein - Du Hast.gp3` ✓ (in use, guitar-only) |
| Anthrax – Caught in a Mosh | [s25501 — 3 guitars](https://www.songsterr.com/a/wsa/anthrax-caught-in-a-mosh-tab-s25501) | [search](https://www.ultimate-guitar.com/search.php?search_type=title&value=anthrax+caught+in+a+mosh) | `tabs/A/Anthrax/Anthrax - Caught in A Mosh.gp3` ✓ (in use) |
| Lit – My Own Worst Enemy | [s11516 — 2 guitars](https://www.songsterr.com/a/wsa/lit-my-own-worst-enemy-tab-s11516) | [search](https://www.ultimate-guitar.com/search.php?search_type=title&value=lit+my+own+worst+enemy) | `tabs/L/Lit - My Own Worst Enemy.gp3` ✓ |

**Priority for Open Road Song**: the Songsterr tab (s68042) is the known-good
full transcription (2 distortion-guitar tracks: rhythm + the lead overdubs);
the UG text tab is the free fallback (Route B). Either feeds the loop.

Copyright: same as everywhere — tabs stay in git-ignored folders; only what
we LEARN is committed.
