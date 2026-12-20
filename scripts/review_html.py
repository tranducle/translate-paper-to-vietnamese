#!/usr/bin/env python3
"""Side-by-side segment review page (single self-contained HTML file).

Original take on the "original left, translation right, flagged segments
highlighted" review-UI idea, as a static page: no server, no external
assets, plain JS filter buttons (all / flagged / missing).

Flags per segment (heuristics where noted):
  missing, placeholder_mismatch, number_mismatch,
  length_ratio_outlier (translation/source chars outside 0.5-2.0 for
  segments over 80 chars; Vietnamese usually runs 1.1-1.3x English),
  leftover_english_heuristic (several English stopwords, no Vietnamese
  diacritics — references/proper names false-positive; judge by eye).

Exit codes: 0 = written, 2 = usage/IO error.
"""
import argparse
import html
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _segments import load_source, load_translations, placeholders, numbers, exit_clean

EN_STOP = set("the of and in to is are was were for with on by as at from an be "
              "this that these those it its we our their they which can also "
              "using used between within each other more than then when where "
              "however thus therefore proposed based results show paper method".split())
VI_DIACRITICS = re.compile(
    "[àáâãèéêìíòóôõùúýăđơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ"
    "ÀÁÂÃÈÉÊÌÍÒÓÔÕÙÚÝĂĐƠƯẠẢẤẦẨẪẬẮẰẲẴẶẸẺẼẾỀỂỄỆỈỊỌỎỐỒỔỖỘỚỜỞỠỢỤỦỨỪỬỮỰỲỴỶỸ]")


def flags_for(src, tgt):
    if tgt is None:
        return ["missing"]
    flags = []
    if placeholders(src) != placeholders(tgt):
        flags.append("placeholder_mismatch")
    if numbers(src) != numbers(tgt):
        flags.append("number_mismatch")
    if len(src) > 80:
        ratio = len(tgt) / max(1, len(src))
        if ratio < 0.5 or ratio > 2.0:
            flags.append(f"length_ratio_outlier({ratio:.2f})")
    words = re.findall(r"[A-Za-z]+", tgt.lower())
    if len(words) >= 8 and sum(w in EN_STOP for w in words) >= 4 \
            and not VI_DIACRITICS.search(tgt):
        flags.append("leftover_english_heuristic")
    return flags


CSS = """
body{font-family:system-ui,sans-serif;margin:1.2rem;color:#1c1c1c;background:#fafafa}
h1{font-size:1.15rem} .meta{color:#555;margin-bottom:.8rem}
button{margin-right:.4rem;padding:.35rem .8rem;border:1px solid #999;
border-radius:.4rem;background:#fff;cursor:pointer}
button.on{background:#1c4ed8;color:#fff;border-color:#1c4ed8}
table{border-collapse:collapse;width:100%;background:#fff}
th,td{border:1px solid #ddd;padding:.45rem .6rem;vertical-align:top;
text-align:left;font-size:.92rem;line-height:1.45}
th{background:#eee} td.id{white-space:nowrap;font-family:monospace;color:#555}
tr.flagged td{background:#fff4e5} tr.missing td{background:#fde8e8}
.flag{display:inline-block;background:#b45309;color:#fff;border-radius:.3rem;
padding:.05rem .4rem;margin:.1rem .2rem 0 0;font-size:.78rem}
"""

JS = """
function filt(kind,btn){document.querySelectorAll('button').forEach(b=>b.classList.remove('on'));
btn.classList.add('on');
document.querySelectorAll('tbody tr').forEach(tr=>{
  const show = kind==='all' || tr.classList.contains(kind);
  tr.style.display = show ? '' : 'none';});}
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("work", help="rosettex work dir")
    ap.add_argument("-o", "--out", help="output HTML (default: <work>/review.html)")
    args = ap.parse_args()
    if not Path(args.work).is_dir():
        print(f"error: no such work dir: {args.work}", file=sys.stderr)
        return 2
    source = load_source(args.work)
    if not source:
        print("error: no source segments found", file=sys.stderr)
        return 2
    final, _ = load_translations(args.work)
    rows, n_flag, n_missing = [], 0, 0
    for sid, src in source.items():
        tgt = final.get(sid)
        flags = flags_for(src, tgt)
        cls = "missing" if "missing" in flags else ("flagged" if flags else "ok")
        n_flag += bool(flags)
        n_missing += "missing" in flags
        flag_html = "".join(f'<span class="flag">{html.escape(f)}</span>' for f in flags)
        rows.append(
            f'<tr class="{cls}"><td class="id">{html.escape(sid)}</td>'
            f"<td>{html.escape(src)}</td>"
            f"<td>{html.escape(tgt or '—')}{('<br>' + flag_html) if flag_html else ''}</td></tr>")
    out_path = Path(args.out) if args.out else Path(args.work) / "review.html"
    doc = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Segment review — {html.escape(str(args.work))}</title>
<style>{CSS}</style></head><body>
<h1>Segment review</h1>
<div class="meta">{len(source)} segments · {n_flag} flagged · {n_missing} missing ·
flags are heuristics where noted — judge by eye. Work dir: {html.escape(str(args.work))}</div>
<div><button class="on" onclick="filt('all',this)">All</button>
<button onclick="filt('flagged',this)">Flagged</button>
<button onclick="filt('missing',this)">Missing</button></div>
<table><thead><tr><th>id</th><th>Original</th><th>Translation</th></tr></thead>
<tbody>
{chr(10).join(rows)}
</tbody></table>
<script>{JS}</script></body></html>
"""
    out_path.write_text(doc, encoding="utf-8")
    print(f"review_html: {len(source)} segments, {n_flag} flagged, {n_missing} missing "
          f"-> {out_path}", file=sys.stderr)
    exit_clean(0)


if __name__ == "__main__":
    sys.exit(main())
