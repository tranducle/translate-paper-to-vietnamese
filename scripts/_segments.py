"""Shared segment loading for paper-translation scripts (original code).

A rosettex work dir holds source segments in segments.json (preferred) or
read/NN.md sheets, and translations as append-only `sNNNN <text>` lines in
out/NN.txt (later lines for the same id are corrections and win).
"""
import json
import os
import re
from pathlib import Path

SEG_LINE = re.compile(r"^(s\d{4,})\s+(.*\S)\s*$")
PLACEHOLDER = re.compile(r"⟦[^⟧]+⟧")
NUMBER = re.compile(r"\d+(?:[.,]\d+)?%?")


def load_source(work):
    """Return ordered dict id -> source text from a rosettex work dir."""
    work = Path(work)
    seg_json = work / "segments.json"
    if seg_json.is_file():
        data = json.loads(seg_json.read_text(encoding="utf-8"))
        items = data if isinstance(data, list) else data.get("segments", [])
        out = {}
        for it in items:
            if isinstance(it, dict) and it.get("id"):
                out[it["id"]] = (it.get("text") or "").strip()
        if out:
            return out
    out = {}
    for md in sorted((work / "read").glob("*.md")) if (work / "read").is_dir() else []:
        for line in md.read_text(encoding="utf-8", errors="replace").splitlines():
            m = SEG_LINE.match(line)
            if m:
                out[m.group(1)] = m.group(2).strip()
    return out


def load_translations(work):
    """Return (dict id -> final translation, dict id -> entry count)."""
    work = Path(work)
    final, counts = {}, {}
    outdir = work / "out"
    if outdir.is_dir():
        # 00-carried.txt sorts first, so sheet corrections override it.
        for txt in sorted(outdir.glob("*.txt")):
            for line in txt.read_text(encoding="utf-8", errors="replace").splitlines():
                m = SEG_LINE.match(line)
                if m:
                    final[m.group(1)] = m.group(2).strip()
                    counts[m.group(1)] = counts.get(m.group(1), 0) + 1
    return final, counts


def placeholders(text):
    return sorted(PLACEHOLDER.findall(text or ""))


def numbers(text):
    """Numbers with placeholders removed; decimal comma normalised to dot."""
    cleaned = PLACEHOLDER.sub(" ", text or "")
    return sorted(n.replace(",", ".") for n in NUMBER.findall(cleaned))


def workdir_text(work):
    return "\n".join(load_source(work).values())


def exit_clean(code):
    """Flush and hard-exit: PyMuPDF teardown can segfault on some PDFs."""
    import sys
    sys.stdout.flush(); sys.stderr.flush()
    os._exit(code)
