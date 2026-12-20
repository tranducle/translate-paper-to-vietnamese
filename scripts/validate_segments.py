#!/usr/bin/env python3
"""Pre-check translation completeness before `rosettex check`.

Original take on the "validate the reply before accepting it" idea.
Overlap with rosettex check: rosettex also enforces placeholders, glossary
terms, and numbers, and its verdict is authoritative. This pre-check adds a
clearer per-segment report (missing / empty / placeholder mismatch / number
mismatch / citation-marker loss / unknown ids) so problems are fixed in one
pass instead of one check round at a time. It does NOT check glossary terms.

Numbers: decimal comma in the translation (77,6%) matches a decimal dot in
the source (77.6%). Citation/footnote markers live inside placeholders
(⟦mN⟧ etc.), so placeholder equality covers them; bracket citations like
[12] are covered by the number comparison.

Exit codes: 0 = clean, 1 = problems found, 2 = usage/IO error.
"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _segments import load_source, load_translations, placeholders, numbers, exit_clean


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("work", help="rosettex work dir (segments.json/read + out/)")
    ap.add_argument("--json-out")
    args = ap.parse_args()
    if not Path(args.work).is_dir():
        print(f"error: no such work dir: {args.work}", file=sys.stderr)
        return 2
    source = load_source(args.work)
    if not source:
        print("error: no source segments found (segments.json or read/*.md)", file=sys.stderr)
        return 2
    final, counts = load_translations(args.work)

    problems = []
    for sid, src in source.items():
        tgt = final.get(sid)
        if tgt is None:
            problems.append({"id": sid, "kind": "missing", "detail": "no translation line"})
            continue
        if not tgt.strip():
            problems.append({"id": sid, "kind": "empty", "detail": "translation is empty"})
            continue
        sp, tp = placeholders(src), placeholders(tgt)
        if sp != tp:
            problems.append({"id": sid, "kind": "placeholder_mismatch",
                             "detail": f"source {sp} vs translation {tp}"})
        sn, tn = numbers(src), numbers(tgt)
        if sn != tn:
            problems.append({"id": sid, "kind": "number_mismatch",
                             "detail": f"source {sn} vs translation {tn}"})
    for sid in sorted(set(final) - set(source)):
        problems.append({"id": sid, "kind": "unknown_id",
                         "detail": "translation for a segment not in the source"})

    report = {
        "work": args.work, "segments": len(source),
        "translated": sum(1 for s in source if s in final),
        "duplicate_entries_corrected": sum(c - 1 for c in counts.values() if c > 1),
        "problems": problems,
        "note": "Pre-check only; `rosettex check` remains authoritative (it also "
                "enforces glossary terms).",
    }
    out = json.dumps(report, ensure_ascii=False, indent=1)
    if args.json_out:
        Path(args.json_out).write_text(out + "\n", encoding="utf-8")
    else:
        print(out)
    kinds = {}
    for p in problems:
        kinds[p["kind"]] = kinds.get(p["kind"], 0) + 1
    print(f"validate: {report['translated']}/{len(source)} translated, "
          f"{len(problems)} problem(s) {kinds or ''}", file=sys.stderr)
    exit_clean(1 if problems else 0)


if __name__ == "__main__":
    sys.exit(main())
