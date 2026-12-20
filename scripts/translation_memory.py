#!/usr/bin/env python3
"""Translation memory + reuse cache for paper translation (JSONL store).

Original take on the "translation memory / cache so re-runs cost nothing"
idea, sized for one agent: a plain JSONL file, exact + fuzzy lookup with
difflib, no database, no embeddings, no service.

Commands:
  add    --work <dir>          store source->translation pairs from a
                               finished work dir (deduped)
  lookup --work <dir>          report exact/fuzzy reuse candidates for the
                               work dir's source segments
  lookup --text "..."          look up one segment
  stats                        store size / sources

Placeholders are stored as-is. A reuse candidate whose placeholder set
differs from the new segment is flagged: adapt placeholders before reuse,
never paste blindly. Default store: ~/workspace/paper-translation-tm/tm.jsonl
(override with --tm or $PAPER_TRANSLATION_TM).

Exit codes: 0 = done, 2 = usage/IO error.
"""
import argparse
import collections
import difflib
import json
import os
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _segments import load_source, load_translations, placeholders, exit_clean

DEFAULT_TM = os.environ.get(
    "PAPER_TRANSLATION_TM",
    str(Path.home() / "workspace" / "paper-translation-tm" / "tm.jsonl"))


def norm(text):
    return " ".join((text or "").lower().split())


def load_tm(path):
    entries = []
    if Path(path).is_file():
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return entries


def cmd_add(args):
    source = load_source(args.work)
    final, _ = load_translations(args.work)
    if not source:
        print("error: no source segments in work dir", file=sys.stderr)
        return 2
    entries = load_tm(args.tm)
    seen = {(norm(e["source"]), norm(e["target"])) for e in entries}
    Path(args.tm).parent.mkdir(parents=True, exist_ok=True)
    added = skipped = 0
    with open(args.tm, "a", encoding="utf-8") as f:
        for sid, src in source.items():
            tgt = final.get(sid)
            if not tgt or len(src.strip()) < 3:
                skipped += 1
                continue
            key = (norm(src), norm(tgt))
            if key in seen:
                skipped += 1
                continue
            seen.add(key)
            f.write(json.dumps({
                "source": src, "target": tgt, "segment": sid,
                "work": str(Path(args.work).resolve()),
                "added": date.today().isoformat(),
                "direction": args.direction,
            }, ensure_ascii=False) + "\n")
            added += 1
    print(json.dumps({"tm": args.tm, "added": added, "skipped": skipped,
                      "total": len(entries) + added}, ensure_ascii=False))
    print(f"tm add: +{added} pair(s), {skipped} skipped, store={args.tm}", file=sys.stderr)
    return 0


def lookup_one(entries, text, threshold, limit=3):
    q = norm(text)
    scored = []
    for e in entries:
        s = norm(e["source"])
        ratio = 1.0 if s == q else difflib.SequenceMatcher(None, q, s).ratio()
        if ratio >= threshold:
            scored.append((ratio, e))
    scored.sort(key=lambda r: -r[0])
    hits = []
    for ratio, e in scored[:limit]:
        warn = placeholders(text) != placeholders(e["source"])
        hits.append({
            "score": round(ratio, 3), "exact": ratio == 1.0,
            "source": e["source"], "target": e["target"],
            "placeholder_mismatch": warn,
            "warning": ("placeholder sets differ — adapt ⟦..⟧ markers before reuse"
                        if warn else None),
        })
    return hits


def cmd_lookup(args):
    entries = load_tm(args.tm)
    if args.text:
        print(json.dumps({"query": args.text,
                          "hits": lookup_one(entries, args.text, args.threshold)},
                         ensure_ascii=False, indent=1))
        return 0
    source = load_source(args.work)
    if not source:
        print("error: no source segments in work dir", file=sys.stderr)
        return 2
    results, exact, fuzzy = {}, 0, 0
    for sid, src in source.items():
        hits = lookup_one(entries, src, args.threshold, limit=1)
        if hits:
            results[sid] = hits[0]
            exact += hits[0]["exact"]
            fuzzy += not hits[0]["exact"]
    print(json.dumps({"work": args.work, "segments": len(source),
                      "exact_hits": exact, "fuzzy_hits": fuzzy,
                      "threshold": args.threshold, "hits": results},
                     ensure_ascii=False, indent=1))
    print(f"tm lookup: {exact} exact + {fuzzy} fuzzy of {len(source)} segment(s)",
          file=sys.stderr)
    return 0


def cmd_stats(args):
    entries = load_tm(args.tm)
    works = collections.Counter(e.get("work", "?") for e in entries)
    print(json.dumps({"tm": args.tm, "entries": len(entries),
                      "works": dict(works)}, ensure_ascii=False, indent=1))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tm", default=DEFAULT_TM, help="JSONL store path")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add"); a.add_argument("--work", required=True)
    a.add_argument("--direction", default="en->vi")
    l = sub.add_parser("lookup")
    l.add_argument("--work"); l.add_argument("--text")
    l.add_argument("--threshold", type=float, default=0.85)
    sub.add_parser("stats")
    args = ap.parse_args()
    if args.cmd == "lookup" and not (args.work or args.text):
        print("error: lookup needs --work or --text", file=sys.stderr)
        return 2
    code = {"add": cmd_add, "lookup": cmd_lookup, "stats": cmd_stats}[args.cmd](args)
    exit_clean(code)


if __name__ == "__main__":
    sys.exit(main())
