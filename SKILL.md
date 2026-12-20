---
name: paper-translation
description: Translate a scientific paper (TeX source, arXiv ID/link, DOI, URL, or born-digital PDF) keeping the original layout, using rosettex + humanizer + mandatory verify-after-build + direct PDF patch repair. Default direction is English -> Vietnamese; other target languages on request. Use when the user asks to translate a paper/article, e.g. "dịch paper này sang tiếng Việt", "dịch bài báo này", "translate this paper". This is a workflow layer built on rosettex (https://github.com/20235106-huynk/rosettex, MIT), not a replacement for it; prefer it over the bare rosettex skill.
license: MIT
metadata:
  rosettex-version: "1.0.10"
  humanizer-version: "5.0.2"
  built: "2026-12-17"
  version: "1.2"
  updated: "2026-12-20"
---

# paper-translation — translate a paper, keep the layout (rosettex + improvement layer)

**Default direction: English -> Vietnamese.** Other target languages
only when the user asks explicitly.

This skill is built on, and references throughout,
[rosettex](https://github.com/20235106-huynk/rosettex) (MIT) as the
translation/layout engine, plus
[humanizer](https://github.com/blader/humanizer) (MIT) for the
naturalness pass. It is a workflow layer over them, not a replacement.

Version 1.2 (2026-12-20) updates the humanizer pass to Humanizer 5.0.2:
embedded finished-only output by default, explicit show-edits/review-only
modes only on request, and stronger protection for quotations, titles,
conclusions, placeholders, and glossary terms. Version 1.1 adds layout-first pre-flight inspection,
glossary seeding, translation memory, segment validation, and a static
side-by-side review page. Those five ideas were inspired by
[dung1311/AI-Book-Translator](https://github.com/dung1311/AI-Book-Translator)
(layout-first extraction, glossary preparation, translation memory/cache,
reply validation, side-by-side review). That repository has no root
LICENSE, so only the ideas were adopted: every script here is original
code, and the system stays light and free (Python + PyMuPDF, no Docker,
no GPU, no paid API).

This skill wraps two installed skills; read them, do not duplicate them
(paths below are this machine's layout; adjust on a fresh clone):

- `~/workspace/custom-skills/rosettex/SKILL.md` — the engine: fetch /
  prepare / terms.md / translate sheets / check / build, placeholder and
  glossary rules, `next_argv` discipline, PDF-route verify rules.
- `~/workspace/custom-skills/humanizer/SKILL.md` +
  `~/workspace/custom-skills/humanizer/ROSETTEX-ADAPTATION.md` — the
  naturalness pass and its hard limits in translation use.

Engine: rosettex 1.0.10 at `~/.local/bin/rosettex` (private TeX Live 2026
in `~/.rosettex`). Do not reinstall it; `rosettex doctor` if in doubt
(14/15 profiles pass; kana/ja installs its font on first Japanese build).
Translation is done by the agent; never a paid API/service without Le's
explicit approval. Everything free.

Scripts in this skill (`scripts/`, Python + PyMuPDF, already installed):

| Script | Job |
|---|---|
| `inspect_pdf.py` | layout-first pre-flight (heuristics): text-layer quality, scanned-page guess, column estimate, table-like regions, small-type fraction, equation density, header/footer candidates, routing advice |
| `glossary_seed.py` | draft glossary candidates (acronym definitions, quoted/hyphenated/capitalised terms) ranked by frequency — curate before copying into `terms.md` |
| `translation_memory.py` | JSONL translation memory: `add` from a finished work dir, exact/fuzzy `lookup` for new segments, `stats`; placeholder-mismatch warnings on reuse |
| `validate_segments.py` | pre-check before `rosettex check`: missing/empty, placeholder and number mismatch, unknown ids, per-segment report |
| `review_html.py` | static side-by-side review page (original \| translation) with flags and all/flagged/missing filters, no external assets |
| `verify_pdf.py` | verify-after-build: page count vs original, heuristic leftover-English sentences, heuristic truncated segments from `read/*.md`, `report.json` kept-block summary, page PNGs + contact sheet |
| `font_audit.py` | whole-document font/size audit; dominant body font/size; shrunken-overlay candidates; family mismatch vs original |
| `patch_pdf.py` | direct PDF patch from a JSON spec: true redaction + re-typeset at the SAME size; fails loudly on overflow, never shrinks |
| `merge_overlay.py` | merge `pdf/stripped.pdf` + `pdf/overlay.pdf` (fit-gate false-positive workaround) |

## Workflow

1. **Intake + inspect first.** For a PDF source, run the layout-first
   pre-flight before anything else and heed its routing advice (scanned
   pages, two-column scramble risk, equation-dense and table pages,
   sub-7pt regions):
   ```
   python3 scripts/inspect_pdf.py <paper.pdf> --json-out <work>/inspect.json
   ```
   Get the source; target language defaults to Vietnamese
   (English -> Vietnamese) unless the user names another. Prefer the **TeX route**
   whenever source is available (arXiv ID/link, DOI, URL, folder, archive):
   layout and completeness are far better. **PDF route** only for a
   born-digital PDF with a real text layer (no scanned OCR; cannot change
   writing direction LTR↔RTL). Say which route and why before starting.
2. **Fetch + prepare** per rosettex skill (`fetch`, `prepare --lang <code>`,
   `--pages` if Le wants only some pages). Follow `next_argv`.
3. **Glossary first, seeded then curated.** Generate candidates, curate
   them yourself, and only then fill `terms.md` (`field:` from title +
   abstract, key Terms, Expressions; clear/replace seed rows that do not
   fit the field). Never copy the seed wholesale: `rosettex check`
   enforces every row everywhere.
   ```
   python3 scripts/glossary_seed.py <work> -o <work>/terms-seed.md
   ```
4. **Translation-memory lookup, then translate sheets.** Reuse exact
   hits; adapt fuzzy hits (watch placeholder-mismatch warnings, never
   paste blindly). Then append `sNNNN <translation>` lines to `out/NN.txt`
   (parallel subagents per sheet when ≥2 sheets; main agent owns terms.md).
   Placeholder, number, and damaged-segment rules from the rosettex skill
   and humanizer adaptation apply in full.
   ```
   python3 scripts/translation_memory.py lookup --work <work>
   ```
5. **Validate, review, first check.** Pre-check completeness, generate
   the side-by-side review page and read the flagged rows, then
   `rosettex check <work>` until ok (its verdict is authoritative; the
   pre-check just gives a clearer per-segment report first).
   ```
   python3 scripts/validate_segments.py <work>
   python3 scripts/review_html.py <work>   # -> <work>/review.html
   ```
6. **Humanizer pass** (after first check passes, before build): per
   ROSETTEX-ADAPTATION.md, using Humanizer 5.0.2 in embedded
   finished-only mode. Append-only corrections; placeholders, glossary
   terms, quotations, titles, and conclusions untouchable; no new facts;
   one line per segment. Show-edits or review-only output only when Le
   explicitly asks for it, and never inside translation segment files.
   Note carried translations: after a build the draft lives in
   `out/00-carried.txt`, corrections still append to `out/NN.txt`.
7. **Final check.** `rosettex check <work>` again; fix by appending lines.
8. **Build.** `rosettex build <work> --out <file.pdf>`. On `needs_repair`,
   shorten overflowing segments per diagnosis — BUT apply the fit-gate
   false-positive test first (below).
9. **Mandatory verify-after-build** (both routes; critical on PDF route).
   A passing check/build is not proof of completeness. Run:
   ```
   python3 scripts/verify_pdf.py <built.pdf> --original <orig.pdf> \
       --work <work> --render-dir <work>/verify-renders \
       --json-out <work>/verify-report.json
   python3 scripts/font_audit.py <built.pdf> --original <orig.pdf> \
       --json-out <work>/font-audit.json
   ```
   Then **read every rendered page by eye** (contact sheet first, then
   page PNGs). Judge each heuristic hit: references, affiliations,
   conference header, citations, figure/chart text staying in the source
   language is expected; body paragraphs, abstract, and table text are not.
   Inspect `report.json` `pdf_report.kept` blocks individually.
10. **Patch loop** for anything missing/garbled/shrunken (PDF route):
    translate from the original PDF's true sentences, measure rect + body
    font/size from neighbouring spans (font_audit output / PyMuPDF
    `get_text("dict")`), write a patch spec (see
    `examples/patch-spec.example.json`), dry-run, then patch to a NEW
    filename:
    ```
    python3 scripts/patch_pdf.py <built.pdf> spec.json --dry-run
    python3 scripts/patch_pdf.py <built.pdf> spec.json -o <built>.v2.pdf
    ```
    Re-run verify + font audit on the patched file; repeat until clean.
11. **Delivery + translation memory.** Deliver under a new filename each
    revision (cached copies bite). Regenerate `review.html` if segments
    changed after step 5. Add the finished pairs to the translation
    memory so revisions and related papers reuse them:
    ```
    python3 scripts/translation_memory.py add --work <work>
    ```
    Tell Le: where the PDF is, route used, what was patched, any region
    left unfixable, and that `<work>` keeps `out/*.txt` + `terms.md` for
    later fixes/rebuilds. Never delete `<work>` unasked.

## Known flaws (learned 2026-12-09 on real papers; assume present)

- PDF extraction **drops paragraphs after display equations** (the
  "In this equation… / Here, … / Where, …" symbol explanations) — they
  stay in the source language and `check` still passes.
- **Two-column text around formulas scrambles**: segments truncated
  mid-sentence, clauses reordered, a sentence tail leaked into the next
  segment. Compare against the original PDF's true sentences, never
  against the scrambled segment text.
- **Frontmatter is never segmented** (title, authors, abstract, keywords)
  and **table-internal text often is not** — patch directly if Le wants
  them translated (he asked for both on 2026-12-09).
- **Shrunken overlay**: rosettex shrinks long segments to fit (10pt body
  came out 10/9.5/9/8.5/8pt) and its overlay font (Noto Serif) may differ
  from the original's (Times). Audit fonts across the WHOLE document;
  re-typeset shrunken regions at body size, or the whole overlay in a
  metric-compatible font at original sizes (Liberation Serif for Times).
- **Fit-gate false positive**: if shortening a segment does not change
  the reported overflow, or the target is degenerate (1 char), the gate
  measures box height/leading, not text length. Do not cut content.
  Render `pdf/overlay.pdf`; if the segment fits its box, merge manually:
  ```
  python3 scripts/merge_overlay.py <work>/pdf/stripped.pdf \
      <work>/pdf/overlay.pdf -o <merged>.pdf
  ```
  then verify the merged PDF. `--force` does not bypass the gate.

## Hard rules

- **Never shrink the patch font.** Same font, same size as surrounding
  body/overlay text. If it does not fit, shorten the translation (cut
  filler, keep every fact/number/symbol/formula; Vietnamese runs
  ~20–30% longer than English). `patch_pdf.py` enforces this by failing
  on overflow. If still unfixable after concise rewriting, report it;
  do not shrink or overlap neighbours.
- **Damaged segments: never guess.** Truncated/scrambled source segment:
  translate only what is present, report the segment id as
  extraction-damaged, repair in the patch step from the original PDF.
  Never smooth salad into a plausible sentence; never invent missing text.
- **True redaction only** for patches (old text leaves the content
  stream). A white rectangle leaves it copyable/searchable.
- Placeholders `⟦mN⟧ ⟦rN⟧ ⟦cN⟧ ⟦sN⟧ ⟦lN⟧` exactly once per segment;
  glossary terms exactly as written; numbers exact, target-locale format;
  append-only corrections; never rewrite whole `out/*.txt` files.
- No new facts, notes, or remarks inside translated text.
- Deliver re-renders/revisions under **new filenames**.
- Free tools only; no paid translation service without Le's approval.

## Patch spec quick reference

`{"patches": [{"page": 2, "rect": [x0, y0, x1, y1], "text": "…",
"font": "liberation-serif" | "noto-serif" | "/path/to/Font-Regular.ttf",
"size": 10, "leading": 12, "align": "left|center|justify",
"first_line_indent": 0, "baseline_offset": null}]}` — rect in PDF points,
origin top-left, page 1-based. Markup: `*italic*`, `**bold**`,
`***bold-italic***`, `_{sub}`, `^{sup}`, `~{small caps}~`; `\n` breaks a
line. Missing glyphs fail the patch (fallback would break the font audit)
unless `--allow-missing-glyphs`. Full example:
`examples/patch-spec.example.json`.

## Trigger phrasing

"Translate this paper into Vietnamese" / "Dịch paper này sang tiếng
Việt" + PDF/arXiv link — or name this skill explicitly:
"paper-translation" / "hệ thống dịch paper".
