#!/usr/bin/env python3
"""Seed a draft glossary from a paper PDF or rosettex work dir.

Original take on the "build the glossary before translating" idea.
Candidates (all heuristics, ranked by frequency):
  * acronym definitions: "Model Context Protocol (MCP)" and "MCP (Model ...)"
  * quoted terms: “...” / "..." short phrases
  * hyphenated technical compounds (dual-layer, state-feedback, ...)
  * repeated capitalised phrases (2-4 words, not sentence-initial only)

Output is a DRAFT terms-seed.md for the agent to curate. It is deliberately
NOT written into terms.md: rosettex check enforces every glossary row
everywhere, so an uncurated seed would create false failures (lesson of
2026-12-09). Curate first, then copy chosen rows into terms.md.

Exit codes: 0 = done, 2 = usage/IO error.
"""
import argparse
import collections
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _segments import workdir_text, exit_clean

STOP = set("the of and in to is are was were for with on by as at from an be this "
           "that these those it its we our their they which can also using used "
           "between within each other more than then when where however thus "
           "figure table section equation algorithm scenario page".split())


def candidates(text):
    found = {}  # term -> [count, kind]

    def add(term, kind, n=1):
        term = " ".join(term.split()).strip(" ,.;:")
        if len(term) < 3 or len(term) > 60:
            return
        key = term.lower()
        if key in found:
            found[key][0] += n
        else:
            found[key] = [n, kind, term]

    # Acronym definitions, both directions.
    for full, acr in re.findall(r"([A-Z][A-Za-z\-]+(?: [A-Za-z\-]+){1,6}) \(([A-Z][A-Z0-9]{1,9})\)", text):
        add(full, "acronym-definition"); add(acr, "acronym")
    for acr, full in re.findall(r"\b([A-Z][A-Z0-9]{1,9}) \(([A-Z][A-Za-z\-]+(?: [A-Za-z\-]+){1,6})\)", text):
        add(acr, "acronym"); add(full, "acronym-definition")
    # Quoted short phrases.
    for q in re.findall(r"[“\"]([A-Za-z][A-Za-z\- ]{2,40})[”\"]", text):
        if len(q.split()) <= 5:
            add(q, "quoted")
    # Hyphenated technical compounds.
    for term, n in collections.Counter(
            t.lower() for t in re.findall(r"\b[A-Za-z]+(?:-[A-Za-z]+){1,3}\b", text)).items():
        if n >= 2 and not any(w in STOP for w in term.split("-")):
            add(term, "hyphenated", n)
    # Repeated capitalised phrases (skip pure sentence-initial noise by
    # requiring the phrase also occurs mid-sentence at least once).
    phrases = collections.Counter()
    mid = collections.Counter()
    for m in re.finditer(r"\b([A-Z][a-z]+(?: [A-Z][a-z]+){1,3})\b", text):
        phrases[m.group(1)] += 1
        if m.start() > 0 and text[m.start() - 2:m.start()] not in (". ", "\n"):
            mid[m.group(1)] += 1
    for phrase, n in phrases.items():
        if n >= 3 and mid[phrase] >= 1 and not any(w.lower() in STOP for w in phrase.split()):
            add(phrase, "capitalised-phrase", n)
    rows = sorted(found.values(), key=lambda r: (-r[0], r[2].lower()))
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("source", help="paper PDF or rosettex work dir")
    ap.add_argument("-o", "--out", help="output file (default: stdout)")
    ap.add_argument("--max", type=int, default=80)
    args = ap.parse_args()
    p = Path(args.source)
    if p.is_dir():
        text = workdir_text(p)
    elif p.is_file() and p.suffix.lower() == ".pdf":
        import fitz
        doc = fitz.open(p)
        text = "\n".join(page.get_text() for page in doc)
    elif p.is_file():
        text = p.read_text(encoding="utf-8", errors="replace")
    else:
        print(f"error: no such source: {args.source}", file=sys.stderr)
        return 2
    if len(text.strip()) < 200:
        print("error: too little text extracted to seed a glossary", file=sys.stderr)
        return 2
    rows = candidates(text)[:args.max]
    lines = [
        "# Glossary seed (DRAFT — curate before use)",
        "",
        "Heuristic candidates ranked by frequency. Do NOT copy wholesale into",
        "terms.md: rosettex check enforces every row everywhere. Pick the real",
        "terms, fill the translation column ('=' keeps the term as is), delete",
        "the rest, then move chosen rows into terms.md.",
        "",
        "| term | translation | count | found as |",
        "|---|---|---|---|",
    ]
    for count, kind, term in rows:
        lines.append(f"| {term} |  | {count} | {kind} |")
    out = "\n".join(lines) + "\n"
    if args.out:
        Path(args.out).write_text(out, encoding="utf-8")
        print(f"glossary_seed: {len(rows)} candidate(s) -> {args.out}", file=sys.stderr)
    else:
        print(out)
        print(f"glossary_seed: {len(rows)} candidate(s)", file=sys.stderr)
    exit_clean(0)


if __name__ == "__main__":
    sys.exit(main())
