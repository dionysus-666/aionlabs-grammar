#!/usr/bin/env python3
"""Convert extracted Goethe Wortliste text into clean markdown.

Strips page headers/numbers, keeps headwords + examples, formats as markdown.
"""
from __future__ import annotations
import re, sys, pathlib

def clean(text: str) -> str:
    out_lines: list[str] = []
    for line in text.splitlines():
        # drop page-marker / running header lines
        if re.match(r"^\s*(Inventare|INVENTARE|Vs\d+|VS_\d+|Seite\s+\d+|ZERTIFIKAT B1|WORTLISTE|©|^\s*\d+\s*$|Felix Brandl)", line):
            continue
        if re.match(r"^\s*\d+\s*$", line):
            continue
        # drop blank-ish lines (they're frequent due to PDF spacing)
        if not line.strip():
            out_lines.append("")
            continue
        # strip leading wide indent
        out_lines.append(line.rstrip())
    # collapse 2+ blank lines into 1
    out: list[str] = []
    blank = False
    for l in out_lines:
        if not l.strip():
            if blank: continue
            blank = True
        else:
            blank = False
        out.append(l)
    return "\n".join(out)

def to_markdown_table(text: str, title: str) -> str:
    """Turn the cleaned 2-column wordlist into a clean markdown table."""
    lines = text.splitlines()
    rows: list[tuple[str, str]] = []
    cur_word: str | None = None
    cur_examples: list[str] = []
    # Goethe wordlist column structure: headword starts at col ~10-15, examples at col ~30-40+
    # We split each line: if there's a clear two-column structure, separate.
    # If line continues an example (begins past col 25), append to cur_examples.
    for raw in lines:
        if not raw.strip():
            if cur_word:
                rows.append((cur_word, " // ".join(cur_examples)))
                cur_word = None; cur_examples = []
            continue
        # detect indent of the headword vs example
        # Headwords typically have a German article (der/die/das) or start a verb/adj at the leftmost indent
        m = re.match(r"^(\s*)(\S.*?)(\s{3,})(\S.*)$", raw)
        if m:
            indent_word = len(m.group(1))
            word = m.group(2).strip()
            example = m.group(4).strip()
            # heuristic: if word looks like a continuation example (starts lowercase punct/quote), treat as example
            if cur_word and indent_word > 25:
                cur_examples.append(word + " " + example)
            else:
                if cur_word:
                    rows.append((cur_word, " // ".join(cur_examples)))
                cur_word = word
                cur_examples = [example] if example else []
        else:
            # single-token continuation line
            if cur_word:
                cur_examples.append(raw.strip())
    if cur_word:
        rows.append((cur_word, " // ".join(cur_examples)))

    md: list[str] = [f"## {title}\n", "| Wort | Beispiel |", "|---|---|"]
    for w, ex in rows:
        # escape pipes in content
        w_md = w.replace("|", "\\|")
        ex_md = ex.replace("|", "\\|")
        md.append(f"| **{w_md}** | {ex_md} |")
    return "\n".join(md)

def main():
    if len(sys.argv) < 4:
        print("usage: build_wordlist.py <input.txt> <output.md> <title>", file=sys.stderr)
        sys.exit(1)
    inp, outp, title = sys.argv[1:4]
    text = pathlib.Path(inp).read_text()
    cleaned = clean(text)
    md = to_markdown_table(cleaned, title)
    pathlib.Path(outp).write_text(md)
    print(f"Wrote {outp}: {len(md)} chars, {md.count(chr(10))} lines")

if __name__ == "__main__":
    main()
