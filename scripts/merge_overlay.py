#!/usr/bin/env python3
"""Merge rosettex pdf/stripped.pdf + pdf/overlay.pdf page by page.

Fit-gate false-positive workaround (learned 2026-12-09): when rosettex
build returns needs_repair but shortening a segment does not change the
reported overflow (or the target is degenerate, e.g. 1 char), the gate is
measuring box height/leading, not text length. Verify against overlay.pdf
(render it; does the segment fit its box?). If it fits, merge stripped +
overlay manually with this script, save under a NEW filename, then run
verify_pdf.py + font_audit.py on the merged PDF. `--force` does NOT
bypass the fit gate.

Checks before merging: page counts equal, page sizes equal per page, and
warns if the overlay page appears to carry a full-page white background
rect (which would hide the stripped layer) -- detected heuristically as a
filled drawing covering >=95% of the page.

Usage: merge_overlay.py <work>/pdf/stripped.pdf <work>/pdf/overlay.pdf -o out.pdf
Exit codes: 0 ok, 2 usage/IO/mismatch.
"""
import argparse
import json
import os
import sys
from pathlib import Path

import fitz


def white_background(page) -> bool:
    area = page.rect.width * page.rect.height
    for d in page.get_drawings():
        r = d["rect"]
        fill = d.get("fill")
        if fill and all(c > 0.95 for c in fill) \
                and r.width * r.height >= 0.95 * area:
            return True
    return False


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("stripped")
    ap.add_argument("overlay")
    ap.add_argument("-o", "--output", required=True)
    args = ap.parse_args(argv)

    try:
        stripped = fitz.open(args.stripped)
        overlay = fitz.open(args.overlay)
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if len(stripped) != len(overlay):
        print(f"error: page count mismatch stripped={len(stripped)} "
              f"overlay={len(overlay)}; refusing to merge", file=sys.stderr)
        return 2
    for i, (sp, op) in enumerate(zip(stripped, overlay)):
        if abs(sp.rect.width - op.rect.width) > 1 or \
                abs(sp.rect.height - op.rect.height) > 1:
            print(f"error: page {i + 1} size mismatch "
                  f"stripped={sp.rect} overlay={op.rect}", file=sys.stderr)
            return 2
    if Path(args.output).resolve() in (
            Path(args.stripped).resolve(), Path(args.overlay).resolve()):
        print("error: output must differ from inputs", file=sys.stderr)
        return 2

    warnings = []
    out = fitz.open()
    for i, (sp, op) in enumerate(zip(stripped, overlay)):
        if white_background(op):
            warnings.append(
                f"page {i + 1}: overlay has a full-page white rect; "
                "merged page may hide the stripped layer -- inspect visually")
        page = out.new_page(width=sp.rect.width, height=sp.rect.height)
        page.show_pdf_page(page.rect, stripped, i)
        page.show_pdf_page(page.rect, overlay, i)
    out.save(args.output, garbage=3, deflate=True)
    print(json.dumps({
        "output": args.output, "pages": len(out), "warnings": warnings,
        "note": "links/annotations are NOT carried by show_pdf_page; "
                "run verify_pdf.py and read every page before delivery",
    }, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    # os._exit: PyMuPDF 1.23.7 segfaults in interpreter teardown on some
    # rosettex-built PDFs (observed 2026-12-17, exit 139 after correct
    # output). All output is flushed/written before this point.
    _code = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_code)
