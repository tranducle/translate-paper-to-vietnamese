#!/usr/bin/env python3
"""Whole-document font audit for a translated paper PDF.

Learned 2026-12-09: rosettex shrinks long PDF-route segments to fit, so a
10pt body can come out as 10/9.5/9/8.5/8pt, and its overlay font (Noto
Serif) can differ from the original's (Times). Uneven body type is visibly
wrong. Audit the WHOLE document, not just patched regions.

Reports per (font, size): char count; dominant body font/size (most chars);
spans noticeably smaller than body size (candidate shrunken overlay,
excluding tiny footnote/header sizes only if you pass --ignore-below);
and, with --original, font families present in built but not original and
vice versa.

Exit codes: 0 = no shrunken-body flags, 1 = flags, 2 = usage/IO error.
JSON to stdout (or --json-out); human summary to stderr.
"""
import argparse
import collections
import json
import os
import re
import sys
from pathlib import Path

import fitz


def family(font_name: str) -> str:
    """Strip subset prefix and style suffixes to a family-ish key."""
    name = font_name.split("+")[-1]
    name = re.sub(r"[-,](Bold|Italic|Oblique|Regular|PSMT|MT|Roman|Book).*$", "", name)
    name = re.sub(r"(Bold|Italic|Oblique)$", "", name)
    return name


def audit(path: str):
    doc = fitz.open(path)
    counter = collections.Counter()  # (font, size) -> chars
    per_page = []
    examples = {}
    for pno, page in enumerate(doc):
        page_counter = collections.Counter()
        for block in page.get_text("dict")["blocks"]:
            if block.get("type") != 0:
                continue
            for line in block["lines"]:
                for span in line["spans"]:
                    key = (span["font"], round(span["size"], 2))
                    n = len(span["text"])
                    counter[key] += n
                    page_counter[key] += n
                    if key not in examples and span["text"].strip():
                        examples[key] = {"page": pno + 1, "text": span["text"][:80]}
        per_page.append(
            [
                {"font": f, "size": s, "chars": c}
                for (f, s), c in page_counter.most_common()
            ]
        )
    return doc, counter, per_page, examples


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("built", help="built (translated) PDF")
    ap.add_argument("--original", help="original PDF for family comparison")
    ap.add_argument(
        "--shrink-ratio",
        type=float,
        default=0.92,
        help="flag same-family sizes below body_size * ratio (default 0.92)",
    )
    ap.add_argument(
        "--min-chars",
        type=int,
        default=40,
        help="ignore (font,size) buckets with fewer chars (default 40)",
    )
    ap.add_argument("--json-out")
    args = ap.parse_args(argv)

    try:
        doc, counter, per_page, examples = audit(args.built)
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot open {args.built}: {exc}", file=sys.stderr)
        return 2

    if not counter:
        print("error: no text spans found (scanned PDF?)", file=sys.stderr)
        return 2

    (body_font, body_size), body_chars = counter.most_common(1)[0]
    body_family = family(body_font)

    buckets = [
        {"font": f, "family": family(f), "size": s, "chars": c,
         "example": examples.get((f, s))}
        for (f, s), c in counter.most_common()
    ]
    # Shrunken-overlay candidates: same family as body, size noticeably
    # below body but still in body range (>60% of body: footnotes/headers
    # far below that are normally legitimate), with enough chars to matter.
    shrunken = [
        b for b in buckets
        if b["font"] == body_font  # exact regular face; bold headings excluded
        and body_size * 0.6 < b["size"] < body_size * args.shrink_ratio
        and b["chars"] >= args.min_chars
    ]
    # Also flag: many distinct sizes within the body family near body size.
    near_sizes = sorted(
        {b["size"] for b in buckets
         if b["family"] == body_family and b["size"] > body_size * 0.6
         and b["chars"] >= args.min_chars},
        reverse=True,
    )

    report = {
        "built": args.built,
        "pages": len(doc),
        "dominant_body": {"font": body_font, "family": body_family,
                          "size": body_size, "chars": body_chars},
        "buckets": buckets,
        "body_family_near_sizes": near_sizes,
        "shrunken_candidates": shrunken,
        "per_page_top": per_page,
    }

    if args.original:
        try:
            _, ocounter, _, _ = audit(args.original)
            built_fams = {family(f) for f, _ in counter}
            orig_fams = {family(f) for f, _ in ocounter}
            (ofont, osize), _ = ocounter.most_common(1)[0]
            report["original_dominant_body"] = {
                "font": ofont, "family": family(ofont), "size": osize}
            report["families_only_in_built"] = sorted(built_fams - orig_fams)
            report["families_only_in_original"] = sorted(orig_fams - built_fams)
            report["body_family_mismatch"] = family(ofont) != body_family
        except Exception as exc:  # noqa: BLE001
            print(f"warning: cannot audit original: {exc}", file=sys.stderr)

    flags = len(shrunken) + (1 if report.get("body_family_mismatch") else 0)
    report["flag_count"] = flags
    report["verdict"] = (
        "REVIEW: shrunken body sizes and/or body family mismatch; "
        "re-typeset shrunken regions at body size with concise wording, "
        "never shrink further"
        if flags else
        "no shrunken-body flags at current thresholds"
    )

    out = json.dumps(report, ensure_ascii=False, indent=1)
    if args.json_out:
        Path(args.json_out).write_text(out, encoding="utf-8")
    else:
        print(out)
    print(
        f"body={body_font} {body_size}pt ({body_chars} chars) "
        f"near_sizes={near_sizes} shrunken={len(shrunken)}",
        file=sys.stderr,
    )
    return 1 if flags else 0


if __name__ == "__main__":
    # os._exit: PyMuPDF 1.23.7 segfaults in interpreter teardown on some
    # rosettex-built PDFs (observed 2026-12-17, exit 139 after correct
    # output). All output is flushed/written before this point.
    _code = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_code)
