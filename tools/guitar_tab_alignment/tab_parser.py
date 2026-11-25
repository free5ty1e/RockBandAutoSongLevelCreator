"""Parse standard ASCII guitar tablature into a structured, time-less guide.

Converts classic 6-line ASCII tabs:

    e|-0-0-0-0-3-3-3-3-5-5-5-5-3-3-3-3-|
    B|-1-1-1-1-1-1-1-1-3-3-3-3-1-1-1-1-|
    G|-0-0-0-0-0-0-0-0-0-0-0-0-0-0-0-0-|
    D|-2-2-2-2-2-2-2-2-2-2-2-2-2-2-2-2-|
    A|-3-3-3-3-3-3-3-3-3-3-3-3-3-3-3-3-|
    E|----------------------------------|

into a per-column chord guide: each column is one strum (the set of frets held
across the played strings), with the implied pitch (MIDI) computed from each
string's open tuning + fret. The tab does not encode rhythm/timing; the
alignment step assigns beat positions to each column.

Output columns:
    {"index": int,
     "strings": {string_name: fret_or_None},   # e.g. {"e":0,"B":1,...}
     "midi_pitches": [midi...],                # pitches of played strings
     "root_midi": float,                       # lowest/root pitch
    }
"""

from pathlib import Path
import re

#: Low->high string name order in a standard 6-string tab.
STRINGS_LOW_TO_HIGH = ["E", "A", "D", "G", "B", "e"]
#: Open-string MIDI pitches (low E2=40 ... high e4=76) for standard tuning.
OPEN_MIDI = {"E": 40, "A": 45, "D": 50, "G": 55, "B": 59, "e": 64}
#: XX or x = muted string (play but no pitch). '-' = not played.
_FRET_PATTERN = re.compile(r"(\d+|[xX])")


def _line_to_string(line: str) -> str:
    """Return the string name a tab line starts with (e.g. 'e', 'B', 'D')."""
    m = re.match(r"\s*([eEaAdDgGbB])[-|% ]", line)
    return m.group(1) if m else None


def parse_tab(text: str) -> list:
    """Parse ASCII tab text into a list of strum columns.

    Section-based, column-position-exact (v0.1.53): the text is split into
    sections (blank-line-separated blocks of 6 string lines); within each
    section, frets from the 6 strings at the same character offset form one
    strum column. Handles both bar-start and bar-end pipe conventions.

    Returns a list of {"index", "strings", "midi_pitches", "root_midi"}.
    """
    STRING_ORDER = ["e", "B", "G", "D", "A", "E"]  # top-to-bottom in ASCII
    OPEN_MIDI = {"E": 40, "A": 45, "D": 50, "G": 55, "B": 59, "e": 64}
    STRING_RE = {s: re.compile(r"^" + s + r"[-|]") for s in STRING_ORDER}

    lines = text.splitlines()
    # find sections: consecutive runs of string lines
    sections = []  # each = {sname: (line_text, label_width)}
    current = {}
    for line in lines:
        matched = None
        for s in STRING_ORDER:
            if STRING_RE[s].match(line):
                matched = s
                break
        if matched:
            current[matched] = line
        else:
            if len(current) >= 3:  # a real section has ≥3 string lines
                sections.append(current)
            current = {}
    if len(current) >= 3:
        sections.append(current)

    result = []
    idx = 0
    for section in sections:
        # strip each line's string label → the fret body (same width across strings)
        bodies = {}
        for s, line in section.items():
            # find where the notation starts (after the label and any dashes/pipes)
            body_start = len(s)
            bodies[s] = line[body_start:]

        # the notation width = the longest body
        width = max(len(b) for b in bodies.values())

        # extract frets at each character column
        # a "column" = a position where at least one string has a fret digit
        col_frets = {}  # col_idx -> {sname: (fret, midi)}
        for s in STRING_ORDER:
            if s not in bodies:
                continue
            body = bodies[s]
            i = 0
            while i < len(body):
                if body[i].isdigit():
                    # read the full number (may be 2 digits: 11, 22...)
                    j = i
                    while j < len(body) and body[j].isdigit():
                        j += 1
                    fret = int(body[i:j])
                    midi = OPEN_MIDI[s] + fret
                    # the column = the START position of the fret number
                    col = i
                    if col not in col_frets:
                        col_frets[col] = {}
                    col_frets[col][s] = (fret, midi)
                    i = j
                else:
                    i += 1

        # merge columns that are within 2 chars (multi-digit frets offset
        # the columns for higher strings)
        sorted_cols = sorted(col_frets.items())
        merged = []
        for col, frets in sorted_cols:
            if merged and col - merged[-1][0] <= 2:
                merged[-1][1].update(frets)
            else:
                merged.append((col, dict(frets)))

        for col, frets in merged:
            strings = {s: f for s, (f, _) in frets.items()}
            midis = sorted(m for _, m in frets.values())
            root = midis[0] if midis else 0
            result.append({
                "index": idx,
                "strings": strings,
                "midi_pitches": midis,
                "root_midi": root,
            })
            idx += 1
    return result
