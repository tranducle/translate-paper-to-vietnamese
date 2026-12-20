#!/usr/bin/env python3
"""Layout-first pre-flight inspection of a paper PDF (paper-translation).

Lightweight, original take on the "understand the document structure before
translating" idea: PyMuPDF heuristics only — no layout model, no OCR, no GPU.
Every classification here is a HEURISTIC to route work, not a verdict.

Per page: text-layer quality (chars, scanned-page guess), column estimate,
text blocks, images, ruled-line/table-like regions, font-size range and
small-type fraction, header/footer candidates, equation density.
Document level: routing advice (TeX vs PDF route, pages needing patch
attention, tables likely untranslatable at small size).

Exit codes: 0 = inspected, 2 = usage/IO error.
JSON to stdout (or --json-out); human summary to stderr.
"""
import argparse
import collections
import json
import os
import re
import sys

import fitz  # PyMuPDF

MATH_CHARS = set("∑∫√≤≥≠≈∞∂∇∈∉⊂⊃∪∩αβγδεζηθλμνξπρστυφχψωΓΔΘΛΞΠΣΦΨΩ±×÷→←↔⇒∀∃")
EQ_HINT = re.compile(r"\(\d+[a-z]?\)\s*$")


def page_info(page, pageno):
    text = page.get_text()
    blocks = [b for b in page.get_text("blocks") if b[6] == 0 and b[4].strip()]
    images = page.get_images(full=True)
    drawings = page.get_drawings()
    h_lines = v_lines = 0
    for d in drawings:
        r = d["rect"]
        if r.width > 40 and r.height < 2:
            h_lines += 1
        elif r.height > 40 and r.width < 2:
            v_lines += 1
    sizes = []
    small_chars = total_chars = 0
    d = page.get_text("dict")
    for block in d["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                n = len(span["text"].strip())
                if not n:
                    continue
                sizes.append(round(span["size"], 1))
                total_chars += n
                if span["size"] < 7.0:
                    small_chars += n
    # Column estimate (heuristic): body blocks whose centre sits left/right
    # of the page midline, ignoring near-full-width blocks.
    width = page.rect.width
    left = right = full = 0
    for b in blocks:
        bw = b[2] - b[0]
        if bw > 0.72 * width:
            full += 1
        elif (b[0] + b[2]) / 2 < width / 2:
            left += 1
        else:
            right += 1
    columns = 2 if left >= 3 and right >= 3 else 1
    chars = len(text.strip())
    math_n = sum(1 for c in text if c in MATH_CHARS)
    eq_lines = sum(1 for ln in text.splitlines() if EQ_HINT.search(ln.strip()))
    return {
        "page": pageno,
        "chars": chars,
        "words": len(text.split()),
        "blocks": len(blocks),
        "images": len(images),
        "drawings": len(drawings),
        "ruled_h_lines": h_lines,
        "ruled_v_lines": v_lines,
        "table_like": h_lines >= 3,
        "columns_estimate": columns,
        "font_size_min": min(sizes) if sizes else None,
        "font_size_max": max(sizes) if sizes else None,
        "font_size_mode": collections.Counter(sizes).most_common(1)[0][0] if sizes else None,
        "small_type_fraction": round(small_chars / total_chars, 3) if total_chars else 0.0,
        "math_symbol_count": math_n,
        "equation_number_lines": eq_lines,
        "equation_dense": math_n >= 25 or eq_lines >= 3,
        "scanned_guess": chars < 50 and len(images) > 0,
        "empty_guess": chars < 50 and len(images) == 0,
    }


def header_footer_candidates(doc):
    """Repeated short lines in the top/bottom margin bands (heuristic)."""
    seen = collections.Counter()
    for page in doc:
        h = page.rect.height
        for b in page.get_text("blocks"):
            if b[6] != 0:
                continue
            txt = " ".join(b[4].split())
            if not txt or len(txt) > 120:
                continue
            if b[3] < 0.09 * h or b[1] > 0.91 * h:
                seen[re.sub(r"\d+", "#", txt)] += 1
    return [t for t, c in seen.most_common() if c >= max(2, len(doc) // 3)][:10]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("pdf")
    ap.add_argument("--pages", help="1-based range like 2-15 or 3 (default: all)")
    ap.add_argument("--json-out")
    args = ap.parse_args()
    if not os.path.isfile(args.pdf):
        print(f"error: no such file: {args.pdf}", file=sys.stderr)
        return 2
    doc = fitz.open(args.pdf)
    lo, hi = 1, len(doc)
    if args.pages:
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", args.pages)
        if not m:
            print("error: --pages must look like 2-15", file=sys.stderr)
            return 2
        lo = int(m.group(1)); hi = int(m.group(2) or lo)
        lo, hi = max(1, lo), min(len(doc), hi)
    pages = [page_info(doc[i], i + 1) for i in range(lo - 1, hi)]

    scanned = [p["page"] for p in pages if p["scanned_guess"]]
    two_col = [p["page"] for p in pages if p["columns_estimate"] == 2]
    eq_dense = [p["page"] for p in pages if p["equation_dense"]]
    table_pages = [p["page"] for p in pages if p["table_like"]]
    small = [p["page"] for p in pages if p["small_type_fraction"] > 0.15]
    advice = []
    if scanned:
        advice.append(f"Pages {scanned} look scanned (heuristic): rosettex PDF route "
                      "needs a text layer — get TeX source or OCR first; do not start blind.")
    else:
        advice.append("Text layer present on inspected pages: PDF route is viable; "
                      "still prefer TeX source if available (arXiv/DOI).")
    if two_col:
        advice.append(f"Two-column layout estimated on pages {two_col}: expect scrambled "
                      "segments around formulas; budget patch time.")
    if eq_dense:
        advice.append(f"Equation-dense pages {eq_dense}: expect dropped paragraphs after "
                      "display equations; verify those pages first after build.")
    if table_pages:
        advice.append(f"Table-like ruled regions on pages {table_pages}: table-internal "
                      "text is often not segmented; plan direct patches.")
    if small:
        advice.append(f"Much sub-7pt type on pages {small}: Vietnamese at readable size may "
                      "not fit those regions (tables/footnotes) without a rebuild.")
    report = {
        "pdf": args.pdf, "pages_total": len(doc), "pages_inspected": [lo, hi],
        "heuristics": True,
        "summary": {
            "scanned_guess_pages": scanned, "two_column_pages": two_col,
            "equation_dense_pages": eq_dense, "table_like_pages": table_pages,
            "small_type_pages": small,
            "header_footer_candidates": header_footer_candidates(doc),
        },
        "routing_advice": advice,
        "pages": pages,
    }
    out = json.dumps(report, ensure_ascii=False, indent=1)
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            f.write(out + "\n")
    else:
        print(out)
    print(f"inspect: {len(pages)} page(s) of {len(doc)}; scanned-guess={scanned} "
          f"two-col={two_col} eq-dense={eq_dense} table-like={table_pages} small-type={small}",
          file=sys.stderr)
    for a in advice:
        print("  advice:", a, file=sys.stderr)
    sys.stdout.flush(); sys.stderr.flush()
    os._exit(0)  # PyMuPDF teardown can segfault on some PDFs; keep exit code true


if __name__ == "__main__":
    sys.exit(main())
