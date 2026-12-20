# translate-paper-to-vietnamese

Translate a scientific paper from **English to Vietnamese** (the default
direction; other target languages work on request) while keeping the
original layout — equations, figures, tables, and page structure stay
where they were.

This repository is an agent skill plus nine small Python scripts. It is a
**workflow layer built on top of [rosettex](https://github.com/20235106-huynk/rosettex)**,
not a replacement for it: rosettex is the translation/layout engine, and
this layer adds the steps that real papers turned out to need — a
naturalness pass, mandatory verify-after-build page reading, a
whole-document font audit, and direct PDF patch repair for the regions
the engine drops or garbles.

## Credits

- **[rosettex](https://github.com/20235106-huynk/rosettex)** (MIT) — the
  engine this system is built on and references throughout. It extracts
  translatable segments from TeX source or a born-digital PDF, checks
  placeholders/glossary/numbers, and rebuilds the paper in the target
  language with the original layout. Everything here assumes rosettex is
  installed; none of its code is copied into this repository.
- **[humanizer](https://github.com/blader/humanizer)** (MIT) — the
  naturalness pass that removes signs of AI-generated writing from the
  draft translation, adapted here for Vietnamese academic prose.
- **[dung1311/AI-Book-Translator](https://github.com/dung1311/AI-Book-Translator)**
  — credited inspiration for the v1.1 additions (layout-first document
  inspection, glossary preparation, translation memory/cache, reply
  validation, side-by-side review). That repository has no root LICENSE,
  so only the ideas were adopted; all code here is original, and this
  system deliberately stays light (no Docker/Temporal/Kafka, no GPU, no
  paid API) where that one is a full book-translation platform.

This repository itself is MIT-licensed (see `LICENSE`).

## How it works

1. **Intake + inspect.** For a PDF, `inspect_pdf.py` runs a layout-first
   pre-flight (text-layer quality, scanned-page guess, columns,
   table-like and equation-dense pages, small type) and prints routing
   advice. TeX source is preferred whenever available (arXiv ID/link,
   DOI, URL, folder, archive): layout and completeness are far better.
   The PDF route works on born-digital PDFs with a real text layer (no
   scanned OCR; writing direction cannot change LTR↔RTL).
2. **Fetch + prepare** with rosettex, which splits the paper into
   numbered segments and a glossary file (`terms.md`).
3. **Glossary first**: `glossary_seed.py` drafts candidates, the agent
   curates them into `terms.md`, then translates segment by segment (an
   AI agent does the translating; no paid API is involved).
   `translation_memory.py lookup` reuses exact/fuzzy pairs from earlier
   papers first.
4. **Validate + review + check**: `validate_segments.py` pre-checks
   completeness, `review_html.py` renders a side-by-side review page,
   then rosettex `check` (placeholders, glossary terms, numbers) has the
   authoritative verdict.
5. **Humanizer pass** (Humanizer 5.0.2, embedded finished-only mode)
   after the first check passes, before building: append-only
   corrections, placeholders, glossary terms, quotations, titles, and
   conclusions untouchable, no new facts. Show-edits/review-only output
   only on explicit request.
6. **Final check, then build** the translated PDF with rosettex.
7. **Mandatory verify-after-build.** A passing check/build is *not*
   proof of a complete translation. Run `verify_pdf.py` and
   `font_audit.py`, then read every rendered page.
8. **Patch loop.** Anything missing, garbled, or shrunken is repaired by
   direct PDF patch (`patch_pdf.py`): true redaction of the damaged
   region, re-typeset at the *same* font size. If the text does not
   fit, shorten the translation — never shrink the font.
9. **Delivery** under a new filename each revision, then
   `translation_memory.py add` stores the finished pairs for reuse.

The full workflow, known flaws, and hard rules are in
[`SKILL.md`](SKILL.md), written for an AI agent to follow.

## Requirements

- [rosettex](https://github.com/20235106-huynk/rosettex):
  ```bash
  uv tool install rosettex   # or: pipx install rosettex
  rosettex setup             # installs its private TeX Live
  rosettex doctor            # verify; 14/15 language profiles should pass
  ```
- Python 3 with PyMuPDF and Pillow (Pillow is only for the contact
  sheet):
  ```bash
  pip install pymupdf pillow
  ```
- Fonts for patching: Liberation Serif (metric-compatible with Times)
  and/or Noto Serif, or point the patch spec at any `.ttf`/`.otf` file.
- Optional but recommended: the
  [humanizer](https://github.com/blader/humanizer) skill for step 5.

## Quick start

**With an AI agent (the intended route):** clone this repository into
your agent's skills folder, then hand it a paper:

> Translate this paper into Vietnamese: \<PDF file or arXiv link\>

The agent follows `SKILL.md`: rosettex does the extraction and rebuild,
the agent translates and humanizes, then verifies every page and patches
what the engine missed. Default direction is English → Vietnamese; ask
explicitly for another target language if you want one.

**Scripts directly** (the mechanical half of verify/patch):

```bash
S=./scripts
# Layout-first pre-flight on the source PDF (heuristics + routing advice)
python3 $S/inspect_pdf.py paper.pdf
# Draft glossary candidates (curate before copying into terms.md)
python3 $S/glossary_seed.py <work> -o <work>/terms-seed.md
# Translation memory: reuse candidates, then store finished pairs
python3 $S/translation_memory.py lookup --work <work>
python3 $S/translation_memory.py add --work <work>
# Pre-check segments and render the side-by-side review page
python3 $S/validate_segments.py <work>
python3 $S/review_html.py <work>
# Verify a built translation against the original; renders pages for reading
python3 $S/verify_pdf.py built.vi.pdf --original orig.pdf --work <work> \
    --render-dir <work>/verify-renders --json-out <work>/verify-report.json
# Whole-document font/size audit (catches shrunken overlay text)
python3 $S/font_audit.py built.vi.pdf --original orig.pdf
# Patch damaged regions from a JSON spec (see examples/)
python3 $S/patch_pdf.py built.vi.pdf spec.json --dry-run   # fit check only
python3 $S/patch_pdf.py built.vi.pdf spec.json -o built.vi.v2.pdf
# Merge rosettex stripped + overlay when its fit gate false-positives
python3 $S/merge_overlay.py <work>/pdf/stripped.pdf <work>/pdf/overlay.pdf \
    -o merged.pdf
```

## The nine scripts

| Script | Job |
|---|---|
| `scripts/inspect_pdf.py` | Layout-first pre-flight (PyMuPDF heuristics, no layout model/OCR): text-layer quality, scanned-page guess, column estimate, table-like regions, small-type fraction, equation density, header/footer candidates, routing advice. |
| `scripts/glossary_seed.py` | Draft glossary candidates from a PDF or work dir (acronym definitions, quoted/hyphenated/capitalised terms), ranked by frequency. Curate before use — never auto-enforced. |
| `scripts/translation_memory.py` | JSONL translation memory (`~/workspace/paper-translation-tm/tm.jsonl` by default): `add` from a finished work dir, exact/fuzzy `lookup`, `stats`; placeholder-mismatch warnings on reuse. |
| `scripts/validate_segments.py` | Pre-check before `rosettex check`: missing/empty segments, placeholder and number mismatches, unknown ids. Rosettex check stays authoritative (it also enforces glossary terms). |
| `scripts/review_html.py` | Static side-by-side review page (original \| translation) with flags (missing, mismatches, length outliers, leftover-English heuristic) and all/flagged/missing filters. One self-contained HTML file. |
| `scripts/verify_pdf.py` | Verify-after-build: page count vs original, heuristic leftover-English sentences, heuristic truncated segments, rosettex `report.json` kept-block summary, page PNGs + contact sheet. Exit 1 = review flags. |
| `scripts/font_audit.py` | Whole-document font/size audit: dominant body font/size, shrunken-overlay candidates, family mismatch vs the original. |
| `scripts/patch_pdf.py` | Direct PDF patch from a JSON spec: true redaction + re-typeset at the same size; fails loudly on overflow (exit 3, writes nothing), never shrinks. Markup: `*italic*`, `**bold**`, `***bold-italic***`, `_{sub}`, `^{sup}`, `~{small caps}~`. |
| `scripts/merge_overlay.py` | Merge rosettex `pdf/stripped.pdf` + `pdf/overlay.pdf` page by page (fit-gate false-positive workaround), with page count/size checks. |

Patch spec format: see
[`examples/patch-spec.example.json`](examples/patch-spec.example.json).

## Known limitations

Learned on real papers; assume these are present on the PDF route:

- PDF extraction **drops paragraphs after display equations** (the
  "In this equation… / Where, …" symbol explanations) — they stay in
  English and rosettex `check` still passes. This is why verify-after-
  build and the patch loop exist.
- **Two-column text around formulas scrambles**: segments truncated
  mid-sentence, clauses reordered. Repair from the original PDF's true
  sentences, never from the scrambled segment text.
- **Frontmatter is never segmented** (title, authors, abstract,
  keywords) and **table-internal text often is not** — patch them
  directly. Very small table type (4–6 pt) may not accept Vietnamese at
  a readable size without rebuilding the table.
- **Figure/chart-internal text, references, affiliations, and journal
  headers stay in the source language**, as is conventional.
- Rosettex may **shrink long segments** to fit their boxes, so body type
  can come out uneven (e.g. 10/9.5/9/8.5/8 pt). `font_audit.py` flags
  this; re-typeset shrunken regions at body size.
- The verify/font-audit heuristics are **review prompts, not verdicts**:
  references and proper names false-positive. Read every rendered page
  before delivering.
- `patch_pdf.py` has no stacked super/subscripts, `\frac`, or similar
  math markup; patch rectangles are measured manually, and a rectangle
  overlapping line art or equations can be clipped by redaction — keep
  rectangles tight.
- Merging with `merge_overlay.py` does not carry links/annotations.

## Hard rules

- **Never shrink the patch font.** Same font, same size as the
  surrounding text. Vietnamese runs ~20–30% longer than English, so
  concise wording is what makes it fit; `patch_pdf.py` enforces this by
  failing on overflow.
- **Damaged segments: never guess.** Translate only what is present,
  report the segment as extraction-damaged, repair it in the patch step
  from the original. Never smooth garbled text into a plausible
  sentence, never invent missing text.
- **True redaction only** for patches — the old text must leave the
  content stream, not hide under a white rectangle.
- Placeholders, glossary terms, and numbers exact; append-only
  corrections; no new facts inside translated text.
- Deliver every revision under a **new filename**.
- Free tools only; no paid translation service.

## Repository layout

- `SKILL.md` — the full agent workflow, known flaws, hard rules
- `scripts/` — the nine scripts above
- `examples/patch-spec.example.json` — annotated patch spec example
- `LICENSE` — MIT

## Changelog

- **v1.2 (2026-12-20)** — Humanizer updated to 5.0.2: embedded
  finished-only pass by default, explicit show-edits/review-only modes
  only on request, stronger quotation/title/conclusion protection.
- **v1.1 (2026-12-20)** — layout-first pre-flight inspection, glossary
  seeding, translation memory, segment validation, and side-by-side
  review page (ideas inspired by dung1311/AI-Book-Translator, credited
  above; all code original). Workflow updated to inspect first, seed
  then curate the glossary, look up the TM before translating, validate
  and review before check/build, and store pairs after delivery.
- **v1.0 (2026-12-17)** — initial release: rosettex + humanizer workflow
  with verify-after-build, font audit, PDF patch repair, overlay merge.
