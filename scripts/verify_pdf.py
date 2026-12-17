#!/usr/bin/env python3
"""Verify-after-build for a translated paper PDF (paper-translation skill).

A passing `rosettex check`/`build` is NOT proof of a complete translation:
check only sees extracted segments. This script is the mechanical half of
the mandatory verify step; the other half is a human/agent reading every
rendered page (use --render-dir contact sheet + page PNGs).

Reports:
  * page count of built PDF vs original (if given)
  * HEURISTIC leftover source-language (English) body sentences: sentences
    with several English stopwords and no Vietnamese diacritics. This is a
    heuristic, clearly labeled: references, affiliations, figure text and
    proper names will false-positive. Judge each hit by eye.
  * HEURISTIC truncated/garbled source segments from <work>/read/*.md
    (segments ending mid-sentence, very short fragments).
  * <work>/report.json pdf_report.kept summary (blocks rosettex kept in
    the source language) grouped by reason.
  * optional page renders + contact sheet PNG for visual reading.

Exit codes: 0 = no flags, 1 = flags found (review needed), 2 = usage/IO error.
JSON report goes to stdout (or --json-out); human summary to stderr.
"""
import argparse
import collections
import json
import os
import re
import sys
from pathlib import Path

import fitz  # PyMuPDF

EN_STOP = set(
    "the of and in to is are was were for with on by as at from an be this "
    "that these those it its we our their they which can also using used "
    "between within each other more than then when where however thus "
    "therefore proposed based results show shows paper method system".split()
)
VI_DIACRITICS = re.compile(
    r"[àáâãèéêìíòóôõùúýăđơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]",
    re.IGNORECASE,
)
WORD_RE = re.compile(r"[A-Za-z][A-Za-z\-']+")
SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"“\(])")


def leftover_sentences(page_text: str, page_no: int):
    """Heuristic English-leftover detector for one page of extracted text."""
    text = re.sub(r"\s+", " ", page_text)
    hits = []
    for sent in SENT_SPLIT.split(text):
        sent = sent.strip()
        words = WORD_RE.findall(sent)
        if len(words) < 8:
            continue
        if VI_DIACRITICS.search(sent):
            continue  # has Vietnamese diacritics: translated (or mixed)
        stop = sum(1 for w in words if w.lower() in EN_STOP)
        if stop >= 3 and stop / len(words) >= 0.18:
            hits.append(
                {
                    "page": page_no,
                    "heuristic": "english_stopword_density_no_vi_diacritics",
                    "words": len(words),
                    "stopwords": stop,
                    "text": sent[:300],
                }
            )
    return hits


def segment_flags(work: Path):
    """Heuristic truncated-segment detector over read/*.md source sheets."""
    flags = []
    read_dir = work / "read"
    if not read_dir.is_dir():
        return flags
    seg_re = re.compile(r"^(s\d{4})\s+(.*)$")
    for sheet in sorted(read_dir.glob("*.md")):
        for line in sheet.read_text(encoding="utf-8", errors="replace").splitlines():
            m = seg_re.match(line.strip())
            if not m:
                continue
            sid, text = m.group(1), m.group(2).strip()
            if " = s" in text[:12]:
                continue  # auto-filled alias line
            reasons = []
            if text and text[-1] not in '.!?:;"”’)]%0123456789':
                reasons.append("ends_without_terminal_punctuation")
            if 0 < len(text.split()) <= 3:
                reasons.append("very_short_fragment")
            if text.endswith("-"):
                reasons.append("ends_with_hyphen")
            if reasons:
                flags.append(
                    {
                        "segment": sid,
                        "sheet": sheet.name,
                        "heuristic": reasons,
                        "text_tail": text[-160:],
                    }
                )
    return flags


def kept_summary(work: Path):
    report = work / "report.json"
    if not report.is_file():
        return None
    try:
        data = json.loads(report.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return {"error": f"report.json unreadable: {exc}"}
    kept = (data.get("pdf_report") or {}).get("kept") or []
    by_reason = collections.Counter(
        re.split(r"\(", str(k.get("reason", "?")))[0] for k in kept
    )
    return {
        "kept_total": len(kept),
        "kept_by_reason": dict(by_reason),
        "kept_blocks": kept,
        "note": "Every kept block stayed in the source language; read each "
        "and decide if it is body text that should have been translated.",
    }


def render_pages(doc, out_dir: Path, dpi: int):
    out_dir.mkdir(parents=True, exist_ok=True)
    zoom = dpi / 72.0
    pngs = []
    for i, page in enumerate(doc):
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom))
        path = out_dir / f"page-{i + 1:03d}.png"
        pix.save(path)
        pngs.append(path)
    contact = None
    try:
        from PIL import Image

        thumbs = []
        for p in pngs:
            im = Image.open(p).convert("RGB")
            im.thumbnail((420, 560))
            thumbs.append(im)
        cols = 4
        rows = (len(thumbs) + cols - 1) // cols
        cw = max(t.width for t in thumbs) + 8
        ch = max(t.height for t in thumbs) + 8
        sheet = Image.new("RGB", (cols * cw + 8, rows * ch + 8), "white")
        for idx, t in enumerate(thumbs):
            sheet.paste(t, (8 + (idx % cols) * cw, 8 + (idx // cols) * ch))
        contact = out_dir / "contact-sheet.png"
        sheet.save(contact)
    except Exception as exc:  # noqa: BLE001
        print(f"contact sheet skipped: {exc}", file=sys.stderr)
    return [str(p) for p in pngs], (str(contact) if contact else None)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("built", help="built (translated) PDF")
    ap.add_argument("--original", help="original PDF for page-count comparison")
    ap.add_argument("--work", help="rosettex work dir (read/*.md, report.json)")
    ap.add_argument("--render-dir", help="render page PNGs + contact sheet here")
    ap.add_argument("--dpi", type=int, default=110)
    ap.add_argument("--json-out", help="write JSON report here instead of stdout")
    args = ap.parse_args(argv)

    try:
        doc = fitz.open(args.built)
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot open {args.built}: {exc}", file=sys.stderr)
        return 2

    report = {
        "built": args.built,
        "pages": len(doc),
        "original_pages": None,
        "page_count_match": None,
        "leftover_heuristic_hits": [],
        "segment_heuristic_flags": [],
        "kept_summary": None,
        "renders": None,
        "contact_sheet": None,
    }
    if args.original:
        try:
            odoc = fitz.open(args.original)
            report["original_pages"] = len(odoc)
            report["page_count_match"] = len(odoc) == len(doc)
        except Exception as exc:  # noqa: BLE001
            print(f"warning: cannot open original: {exc}", file=sys.stderr)

    per_page_chars = []
    for i, page in enumerate(doc):
        text = page.get_text()
        per_page_chars.append(len(text))
        report["leftover_heuristic_hits"].extend(leftover_sentences(text, i + 1))
    report["chars_per_page"] = per_page_chars
    report["empty_pages"] = [i + 1 for i, c in enumerate(per_page_chars) if c < 20]

    if args.work:
        work = Path(args.work)
        report["segment_heuristic_flags"] = segment_flags(work)
        report["kept_summary"] = kept_summary(work)

    if args.render_dir:
        pngs, contact = render_pages(doc, Path(args.render_dir), args.dpi)
        report["renders"] = pngs
        report["contact_sheet"] = contact

    flags = (
        len(report["leftover_heuristic_hits"])
        + len(report["segment_heuristic_flags"])
        + len(report["empty_pages"])
        + (0 if report["page_count_match"] in (True, None) else 1)
    )
    report["flag_count"] = flags
    report["verdict"] = (
        "REVIEW: heuristic flags present; read every rendered page and "
        "judge each hit (references/affiliations/figure text are expected "
        "false positives; body paragraphs are not)"
        if flags
        else "no heuristic flags; still read every rendered page before delivery"
    )

    out = json.dumps(report, ensure_ascii=False, indent=1)
    if args.json_out:
        Path(args.json_out).write_text(out, encoding="utf-8")
    else:
        print(out)
    print(
        f"pages={report['pages']} original={report['original_pages']} "
        f"leftover_hits={len(report['leftover_heuristic_hits'])} "
        f"segment_flags={len(report['segment_heuristic_flags'])} "
        f"empty={report['empty_pages']}",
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
