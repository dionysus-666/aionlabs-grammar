#!/usr/bin/env python3
"""Convert Goethe Wortliste extracted-text into structured markdown.

Goethe wordlist PDFs use up to 3 columns when extracted:
    [running-header (e.g. 'Wortliste' or 'Alphabetische')]   HEADWORD   EXAMPLE
We treat the FINAL >=3-space gap as the headword/example boundary,
and treat any preceding tokens as running-header noise.
"""
from __future__ import annotations
import re, sys, pathlib

NOISE = re.compile(
    r"^\s*("
    r"Inventare|INVENTARE|Vs\d+|VS_[\dA-Za-z_]+|Seite\s+\d+|"
    r"WORTLISTE|ZERTIFIKAT|GOETHE|©|Felix Brandl|"
    r"INHALT|Inhalt|Vorwort|Literatur|Stand:"
    r")"
)

# Section-letter lines like "Alphabetische   A" or just "A" alone — keep but flag.
LETTER_LINE = re.compile(r"^\s+(?:Alphabetische\s+)?([A-ZÄÖÜ])\s*$")

def is_noise(line: str) -> bool:
    return bool(NOISE.match(line)) or not line.strip()

def split_word_example(line: str) -> tuple[int, str, str] | None:
    """Use the LAST gap of >=3 spaces as the headword/example boundary.

    Returns (effective_word_indent, word, example) where effective_word_indent
    is the column position where the headword starts (skipping running headers).
    """
    s = line.rstrip()
    if not s.strip():
        return None
    # find all gaps of >=3 spaces in the WHOLE line
    gaps = list(re.finditer(r"\s{3,}", s))
    if not gaps:
        return None
    # We want: word_start, word_end, example_start
    # Try last gap as word/example boundary
    chosen = None
    for g in reversed(gaps):
        word_part = s[:g.start()].rstrip()
        example_part = s[g.end():].strip()
        if not example_part:
            continue
        # Find where the headword actually starts: it's the first non-running-header chunk
        # If word_part has its own internal gaps, the running header is the first segment
        word_segments = re.split(r"\s{3,}", word_part)
        # Take the LAST segment as the actual headword
        word = word_segments[-1].strip()
        # Skip if this looks like running header noise
        if re.match(r"^(Alphabetische|Wortliste|Inventare|Inhalt)\s*$", word, re.IGNORECASE):
            continue
        if not word:
            continue
        # effective indent: position where this last segment starts in the line
        word_indent = s.rfind(word, 0, g.start())
        if word_indent < 0:
            word_indent = len(s) - len(s.lstrip())
        if 1 <= len(word) <= 50:
            chosen = (word_indent, word, example_part)
            break
    return chosen

UMLAUT_MAP = {"Ä": "A", "Ö": "O", "Ü": "U", "ä": "A", "ö": "O", "ü": "U", "ß": "S"}

def find_letter(word: str) -> str:
    """Strip articles, (sich), and 'sich ' to find the actual letter.

    Umlauts are mapped to their base vowel for alphabet ordering
    (DIN 5007-1: ä→a, ö→o, ü→u, ß→s).
    """
    w = word.strip()
    for _ in range(3):
        w_new = re.sub(
            r"^(?:die\s|der\s|das\s|der/die\s|die/der\s|"
            r"\(sich\)\s|sich\s|der/das\s|das/der\s|ein\s|eine\s)",
            "", w, flags=re.IGNORECASE
        )
        if w_new == w:
            break
        w = w_new.strip()
    w = re.sub(r"^[^\w]+", "", w)
    if not w:
        return ""
    first = w[0]
    if first in UMLAUT_MAP:
        return UMLAUT_MAP[first]
    return first.upper()

def detect_two_column(lines: list[str]) -> bool:
    """A2/B1 wordlists use a 2-column layout (each line has L+R halves).
    Detect by checking if many lines have >= 2 word/example splits with a big mid-line gap.
    """
    hits = 0
    for l in lines:
        if not l.strip():
            continue
        # if a line is long enough and has a >=8-space gap somewhere in the middle, count it
        if len(l) > 100:
            mid = re.search(r"\s{8,}", l[40:120])
            if mid:
                hits += 1
        if hits > 30:
            return True
    return False

def split_two_columns(line: str, split_col: int = 80) -> list[str]:
    """Split a line at the page-midpoint into left+right halves."""
    if len(line) <= split_col:
        return [line]
    # find the nearest >=4-space gap around split_col
    body = line
    best = split_col
    # search +/- 30 around split_col for a wide gap
    for c in range(max(40, split_col - 30), min(len(body), split_col + 30)):
        if c < len(body) - 4 and body[c:c+4].isspace():
            # found a gap; use the start of this gap
            best = c
            # find end of gap
            while best + 1 < len(body) and body[best + 1].isspace():
                best += 1
            break
    return [body[:best].rstrip(), body[best:].lstrip()]

def main(inp: str, outp: str, title: str, level: str):
    text = pathlib.Path(inp).read_text()
    lines = text.splitlines()
    # If 2-column layout, separate each line into LEFT and RIGHT halves and process
    # them as two sequential streams (left first, then right) so alphabetical order is preserved.
    is_two_column = detect_two_column(lines)
    if is_two_column:
        left_lines: list[str] = []
        right_lines: list[str] = []
        for l in lines:
            halves = split_two_columns(l, split_col=80)
            if len(halves) == 2:
                left_lines.append(halves[0])
                right_lines.append(halves[1])
            else:
                left_lines.append(halves[0])
                right_lines.append("")
        lines = left_lines + [""] + right_lines

    # Find start of alphabetical list — first headword "ab" with example "Ab morgen…"
    start = None
    for i, l in enumerate(lines):
        col = split_word_example(l)
        if col:
            indent, word, example = col
            wl = word.lower().strip(",.")
            if wl == "ab" and example.lower().startswith("ab morgen"):
                start = i
                break
            if wl in ("abfahren", "abfliegen") and i < len(lines):
                start = i
                break
    if start is None:
        # fallback: find first lowercase short word
        for i, l in enumerate(lines):
            col = split_word_example(l)
            if col and 2 <= len(col[1]) <= 8 and col[1].isalpha() and col[1][0].islower():
                start = i
                break
    if start is None:
        print("could not find start", file=sys.stderr)
        sys.exit(2)

    # First pass: collect entries with their word-column indent.
    # In 2-column layout, merge verb principal-parts: when the previous line's "word"
    # ended with a comma AND the current word is short and verb-formy, append it to the
    # previous entry. We only merge ONCE per previous entry (so we don't chain across).
    raw_entries: list[tuple[str, list[str], int, bool]] = []  # (word, examples, indent, has_been_merged_into)
    PRINCIPAL_FORM = re.compile(r"^(?:hat|ist|hatte|war|hatten|waren)\s+\w+$|^\w{3,}t,?$|^\w{3,}te,?$|^\w{3,}t \w+,?$")

    def looks_like_principal_part(word: str) -> bool:
        if PRINCIPAL_FORM.match(word):
            return True
        # multi-word like "fängt an,", "schließt ab,"
        if re.match(r"^\w{3,}t (an|ab|auf|ein|aus|mit|nach|vor|zu|her|hin|um|durch|über|unter),?$", word):
            return True
        return False

    for raw in lines[start:]:
        if is_noise(raw):
            continue
        if LETTER_LINE.match(raw):
            continue
        col = split_word_example(raw)
        if col:
            indent, word, example = col
            # Merge into previous if previous ended with comma AND current looks like a principal part
            if (raw_entries and is_two_column
                    and raw_entries[-1][0].rstrip().endswith(",")
                    and looks_like_principal_part(word)):
                prev_word, prev_ex, prev_ind, _ = raw_entries[-1]
                # combine words and continuation example
                if example:
                    prev_ex.append(example)
                raw_entries[-1] = (prev_word + " " + word, prev_ex, prev_ind, True)
                continue
            raw_entries.append((word, [example], indent, False))
        else:
            stripped = raw.strip()
            indent = len(raw) - len(raw.lstrip())
            if raw_entries and stripped and indent >= 30:
                raw_entries[-1][1].append(stripped)
    # Strip the merge-flag column for downstream use
    raw_entries = [(w, e, i) for (w, e, i, _) in raw_entries]

    # Determine base_indent as the *mode* of indents (most common = main-entry column)
    from collections import Counter
    if raw_entries:
        indent_counts = Counter(e[2] for e in raw_entries)
        base_indent = indent_counts.most_common(1)[0][0]
    else:
        base_indent = 0

    # In 2-column layouts the column split sets one stream's indent to 0; the other
    # to a positive value. Both are main entries — accept the top 2 most common
    # indents as "main" thresholds.
    main_indents: set[int] = {base_indent}
    if is_two_column and len(indent_counts) >= 2:
        # take the two most common indents
        for ind, _ in indent_counts.most_common(2):
            main_indents.add(ind)

    entries: list[tuple[str, list[str], int, bool]] = []
    for word, examples, indent in raw_entries:
        if is_two_column:
            # only flag as sub if indent is 3+ greater than ANY main indent
            is_sub = all(indent > mi + 2 for mi in main_indents)
        else:
            is_sub = indent > base_indent + 1
        # Skip pure-number "words" (page numbers) and "WORTLISTE" header lines
        if re.fullmatch(r"\d+", word.strip()):
            continue
        if word.strip() in ("WORTLISTE", "Wortliste", "Inhalt", "INHALT", "Vorwort"):
            continue
        entries.append((word, examples, indent, is_sub))

    # Build output grouped by initial letter, only emitting a header when we advance.
    out: list[str] = [
        f"# {title}",
        "",
        f"> Source: official Goethe-Institut Wortliste, level **{level}**.",
        "",
        f"Total entries (incl. sub-entries): **{len(entries)}**.",
        ""
    ]
    LETTER_ORDER = "ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÜß"
    # In 2-column layouts, the parsed order interleaves left+right column entries
    # so alphabetical order is broken. SORT entries alphabetically at the end
    # to recover clean A→Z order. Sub-entries stay attached to their parent.
    if is_two_column:
        def sort_key(e):
            word, _, _, is_sub = e
            # strip articles, parens, leading punctuation
            w = re.sub(r"^(?:die\s|der\s|das\s|der/die\s|die/der\s|\(sich\)\s|sich\s|ein\s|eine\s)", "",
                       word.strip(), flags=re.IGNORECASE).lower()
            # strip leading non-letter characters (so "(ab)fahren" sorts as "abfahren")
            w = re.sub(r"^[^\wäöüß]+", "", w)
            w = re.sub(r"[^\wäöüß ].*$", "", w)  # also strip trailing punctuation
            for u, b in {"ä":"a","ö":"o","ü":"u","ß":"ss"}.items():
                w = w.replace(u, b)
            return w
        entries = sorted(entries, key=sort_key)

    cur_letter_idx = -1
    open_section = False
    # Pending tracks: if we see N>=3 CONSECUTIVE entries with the same not-yet-emitted letter,
    # we accept that letter as the next section. Stray single entries are absorbed.
    pending_letter: str | None = None
    pending_streak: int = 0
    for word, examples, indent, is_sub in entries:
        letter = find_letter(word)
        ex = " // ".join(e.strip() for e in examples if e.strip())
        ex_md = ex.replace("|", "\\|")
        word_md = word.replace("|", "\\|")
        emit_header = False
        if not is_sub and letter and letter in LETTER_ORDER:
            new_idx = LETTER_ORDER.index(letter)
            if new_idx > cur_letter_idx:
                if cur_letter_idx < 0 or new_idx - cur_letter_idx <= 3:
                    # smooth advance
                    emit_header = True
                    cur_letter_idx = new_idx
                    pending_letter = None
                    pending_streak = 0
                else:
                    # big jump — count consecutive entries with same letter
                    if pending_letter == letter:
                        pending_streak += 1
                    else:
                        pending_letter = letter
                        pending_streak = 1
                    if pending_streak >= 3:
                        emit_header = True
                        cur_letter_idx = new_idx
                        pending_letter = None
                        pending_streak = 0
            else:
                # letter went back to current or previous — reset streak
                pending_letter = None
                pending_streak = 0
        if emit_header:
            if open_section:
                out.append("")
            out.append(f"## {letter}")
            out.append("")
            out.append("| Wort | Beispiele |")
            out.append("|---|---|")
            open_section = True
        if is_sub:
            out.append(f"| &nbsp;&nbsp;↳ *{word_md}* | {ex_md} |")
        else:
            out.append(f"| **{word_md}** | {ex_md} |")
    pathlib.Path(outp).write_text("\n".join(out) + "\n")
    print(f"Wrote {outp}: {len(entries)} entries", file=sys.stderr)

if __name__ == "__main__":
    if len(sys.argv) < 5:
        print("usage: wordlist_to_md.py <input.txt> <output.md> <title> <level>", file=sys.stderr)
        sys.exit(1)
    main(*sys.argv[1:5])
