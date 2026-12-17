#!/usr/bin/env python3
"""Direct PDF patch: true redaction + re-typeset at the SAME size.

Repair route for rosettex PDF-route damage (dropped paragraphs after
display equations, scrambled two-column segments, unsegmented abstract /
tables, shrunken overlay regions). Do NOT re-run rosettex prepare/build
for these; extraction repeats the same error.

Hard rule (learned 2026-12-09, rejected twice by the user): NEVER shrink
the patch font to fit. If the replacement text does not fit the rect at
the specified size, this script FAILS LOUDLY with the overflow amount and
writes nothing; shorten the translation (cut filler, keep every fact,
number, symbol) and retry. Vietnamese runs ~20-30% longer than English,
so concise wording is what makes it fit.

Spec JSON: {"patches": [ {page (1-based), rect [x0,y0,x1,y1] in PDF
points, text, font, size, leading?, align? left|center|justify,
first_line_indent?, baseline_offset?}, ... ]}
Font: a .ttf/.otf path, or "liberation-serif" (metric-compatible with
Times) / "noto-serif" (rosettex overlay font). Bold/italic variants are
resolved next to a *-Regular file when present.
Markup in text: *italic*  **bold**  ***bold-italic***  _{sub}  ^{sup}
~{small caps at 0.8 size}~ . Plain text otherwise; \n forces a line break.

True redaction removes the old text from the content stream (a white
rectangle would leave it copyable/searchable). Images are preserved;
keep rects tight so neighbouring line art/equations are not clipped.

Usage:
  patch_pdf.py in.pdf spec.json -o out.pdf [--dry-run]
Exit codes: 0 ok/fits, 2 usage/IO, 3 does-not-fit or missing glyphs.
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

import fitz

FONT_ALIASES = {
    "liberation-serif": "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
    "noto-serif": "/usr/share/fonts/truetype/noto/NotoSerif-Regular.ttf",
}
TOKEN_RE = re.compile(r"(\*\*\*|\*\*|\*|_\{[^}]*\}|\^\{[^}]*\}|~\{[^}]*\}~|[^\*_~]+)")


def resolve_fonts(font_spec: str):
    """Return dict style->fitz.Font for reg/bold/it/bi."""
    path = FONT_ALIASES.get(font_spec, font_spec)
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"font not found: {font_spec} -> {path}")
    variants = {"reg": p}
    if "-Regular" in p.name:
        for style, suffix in (("bold", "-Bold"), ("it", "-Italic"),
                              ("bi", "-BoldItalic")):
            cand = p.with_name(p.name.replace("-Regular", suffix))
            if cand.is_file():
                variants[style] = cand
    fonts = {}
    for style in ("reg", "bold", "it", "bi"):
        fonts[style] = fitz.Font(fontfile=str(variants.get(style, p)))
    return fonts, {k: str(v) for k, v in variants.items()}


def parse_markup(text: str):
    """-> paragraphs; each = list of words; word = [(text, style, sf, dy)]."""
    paragraphs = []
    for para in text.split("\n"):
        italic = bold = False
        runs = []
        for tok in TOKEN_RE.findall(para):
            if tok == "***":
                italic, bold = not italic, not bold
            elif tok == "**":
                bold = not bold
            elif tok == "*":
                italic = not italic
            elif tok.startswith("_{"):
                runs.append((tok[2:-1], italic, bold, 0.7, 0.22))
            elif tok.startswith("^{"):
                runs.append((tok[2:-1], italic, bold, 0.7, -0.35))
            elif tok.startswith("~{"):
                runs.append((tok[2:-2], italic, bold, 0.8, 0.0))
            else:
                runs.append((tok, italic, bold, 1.0, 0.0))
        words, cur = [], []
        for t, it, bo, sf, dy in runs:
            style = ("bi" if it and bo else "it" if it else
                     "bold" if bo else "reg")
            parts = t.split(" ")
            for i, part in enumerate(parts):
                if i > 0:
                    if cur:
                        words.append(cur)
                    cur = []
                if part:
                    cur.append((part, style, sf, dy))
        if cur:
            words.append(cur)
        paragraphs.append(words)
    return paragraphs


def word_width(word, fonts, size):
    return sum(fonts[style].text_length(t, fontsize=size * sf)
               for t, style, sf, _ in word)


def wrap(paragraphs, fonts, size, width, first_width):
    """Greedy wrap. Returns (lines, widest_word_overflow_pt)."""
    lines = []
    sp = fonts["reg"].text_length(" ", fontsize=size)
    word_overflow = 0.0
    for pi, words in enumerate(paragraphs):
        cur, cur_w = [], 0.0
        for w in words:
            ww = word_width(w, fonts, size)
            lim = first_width if (pi == 0 and not lines) else width
            word_overflow = max(word_overflow, ww - lim)
            add = ww if not cur else cur_w + sp + ww
            if cur and add > lim:
                lines.append(cur)
                cur, cur_w = [w], ww
            else:
                cur.append(w)
                cur_w = add
        if cur or not words:
            lines.append(cur)
    return lines, max(0.0, word_overflow)


def missing_glyphs(paragraphs, fonts):
    missing = set()
    for words in paragraphs:
        for word in words:
            for t, style, _sf, _dy in word:
                for ch in t:
                    if ch != " " and not fonts[style].has_glyph(ord(ch)):
                        missing.add(ch)
    return sorted(missing)


def plan_patch(patch, idx):
    page_no = int(patch["page"])
    rect = fitz.Rect(*[float(v) for v in patch["rect"]])
    size = float(patch["size"])
    leading = float(patch.get("leading") or size * 1.2)
    indent = float(patch.get("first_line_indent") or 0.0)
    fonts, variant_paths = resolve_fonts(patch.get("font", "liberation-serif"))
    paragraphs = parse_markup(patch["text"])
    lines, word_overflow = wrap(
        paragraphs, fonts, size, rect.width, rect.width - indent)
    needed_h = len(lines) * leading
    overflow_pt = max(0.0, needed_h - rect.height)
    return {
        "index": idx, "page": page_no, "rect": rect, "size": size,
        "leading": leading, "indent": indent,
        "align": patch.get("align", "left"),
        "baseline_offset": patch.get("baseline_offset"),
        "fonts": fonts, "variant_paths": variant_paths,
        "lines": lines, "needed_height_pt": round(needed_h, 2),
        "rect_height_pt": round(rect.height, 2),
        "overflow_pt": round(overflow_pt, 2),
        "overflow_lines": (len(lines) - int(rect.height // leading)
                           if overflow_pt else 0),
        "word_overflow_pt": round(word_overflow, 2),
        "missing_glyphs": missing_glyphs(paragraphs, fonts),
        "text_preview": patch["text"][:100],
    }


def insert_patch(page, plan):
    rect, size, leading = plan["rect"], plan["size"], plan["leading"]
    fonts = plan["fonts"]
    sp = fonts["reg"].text_length(" ", fontsize=size)
    offset = plan["baseline_offset"]
    first_baseline = rect.y0 + (float(offset) if offset is not None
                                else size * fonts["reg"].ascender)
    tw = fitz.TextWriter(page.rect)
    for li, line in enumerate(plan["lines"]):
        baseline = first_baseline + li * leading
        widths = [word_width(w, fonts, size) for w in line]
        natural = sum(widths) + sp * max(0, len(line) - 1)
        indent = plan["indent"] if li == 0 else 0.0
        avail = rect.width - indent
        if plan["align"] == "center":
            x = rect.x0 + indent + max(0.0, (avail - natural) / 2)
            gap = sp
        elif plan["align"] == "justify" and len(line) > 1 \
                and li < len(plan["lines"]) - 1:
            x = rect.x0 + indent
            gap = sp + max(0.0, (avail - natural) / (len(line) - 1))
        else:
            x = rect.x0 + indent
            gap = sp
        for wi, word in enumerate(line):
            if wi > 0:
                x += gap
            for t, style, sf, dy in word:
                tw.append(fitz.Point(x, baseline + dy * size), t,
                          font=fonts[style], fontsize=size * sf)
                x += fonts[style].text_length(t, fontsize=size * sf)
    tw.write_text(page)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("input")
    ap.add_argument("spec")
    ap.add_argument("-o", "--output")
    ap.add_argument("--dry-run", action="store_true",
                    help="fit check only; write nothing")
    ap.add_argument("--allow-missing-glyphs", action="store_true",
                    help="proceed despite missing glyphs (font fallback "
                    "will break the font audit; not recommended)")
    args = ap.parse_args(argv)

    try:
        spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
        patches = spec["patches"] if isinstance(spec, dict) else spec
        doc = fitz.open(args.input)
        plans = [plan_patch(p, i) for i, p in enumerate(patches)]
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 2

    report = []
    bad = False
    for plan in plans:
        page = doc[plan["page"] - 1] if 1 <= plan["page"] <= len(doc) else None
        entry = {k: plan[k] for k in (
            "index", "page", "size", "leading", "needed_height_pt",
            "rect_height_pt", "overflow_pt", "overflow_lines",
            "word_overflow_pt", "missing_glyphs", "text_preview")}
        entry["rect"] = [round(v, 2) for v in plan["rect"]]
        entry["lines"] = len(plan["lines"])
        entry["redacted_text_preview"] = (
            page.get_text("text", clip=plan["rect"])[:200].replace("\n", " ")
            if page is not None else None)
        entry["fits"] = not (plan["overflow_pt"] or plan["word_overflow_pt"]
                             or page is None)
        if not entry["fits"] or (plan["missing_glyphs"]
                                 and not args.allow_missing_glyphs):
            bad = True
        report.append(entry)

    print(json.dumps({"dry_run": args.dry_run, "patches": report},
                     ensure_ascii=False, indent=1))
    if bad:
        print("FAIL: patch does not fit at the specified size (or glyphs "
              "missing). Shorten the translation; do NOT shrink the font. "
              "Nothing was written.", file=sys.stderr)
        return 3
    if args.dry_run:
        print("dry-run: all patches fit; nothing written.", file=sys.stderr)
        return 0
    if not args.output:
        print("error: -o/--output required unless --dry-run", file=sys.stderr)
        return 2
    if Path(args.output).resolve() == Path(args.input).resolve():
        print("error: output must differ from input (keep the original; "
              "deliver under a new filename)", file=sys.stderr)
        return 2

    # Redact everything first, then typeset (inserted text must not be
    # caught by a later redaction on the same page).
    pages_touched = sorted({p["page"] for p in plans})
    for pno in pages_touched:
        page = doc[pno - 1]
        for plan in plans:
            if plan["page"] == pno:
                page.add_redact_annot(plan["rect"])
        page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE)
    for plan in plans:
        insert_patch(doc[plan["page"] - 1], plan)
    doc.save(args.output, garbage=3, deflate=True)
    print(f"wrote {args.output} ({len(plans)} patch(es), "
          f"pages {pages_touched})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    # os._exit: PyMuPDF 1.23.7 segfaults in interpreter teardown on some
    # rosettex-built PDFs (observed 2026-12-17, exit 139 after correct
    # output). All output is flushed/written before this point.
    _code = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_code)
