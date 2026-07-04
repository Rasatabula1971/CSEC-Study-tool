"""
tools/ingest_econ_2005_specimen_questions.py
==============================================
PHASE: build

Stage 4 "Wire" gap closer for Economics' question_block_id 8-15 range
(the 2005 Specimen Paper 02, Q1-Q8), mirroring
tools/ingest_pob_specimen_questions.py's approach. Distinct from the
existing tools/ingest_econ_specimen_questions.py, which is scoped to
question_block_id 1-6 (Specimen 1 / 2016, pages 73-84) and its own
STEM_TEXTS id list -- this script targets a DIFFERENT embedded document
in the same syllabus PDF (see MARK_SCHEME_BUILD_PLAN.md's "Document
structure within the page range" table): the 2005 specimen's question
paper on pages 107-111 (page 106 is its own instructions page, excluded
for the same reason as every other subject's instructions page -- it
reuses bare "N." numbering for instruction items 1-3, not questions).

CRITICAL, evidence-grounded quirks (verified by reading every target
question_id's live mark_points.point_text against the real question paper,
same discipline as the POB build):

1. `question_block_id` 8-15 corresponds to real Q1-Q8 in fixed +7 offset
   (block N = real question N-7) -- confirmed per-block below, but encoded
   explicitly per id in TARGET_UNIT_MAP, never derived formulaically,
   because two blocks contain additional part-label mislabeling on top of
   the block-id offset (see next point).
2. Two real defects in the ORIGINAL mark-scheme extraction (documented
   precedent: MARK_SCHEME_BUILD_PLAN.md's Q5(d)/Q6(d) rename case) --
   content was bound under the wrong question_part / part_occurrence:
     - ECON-qb9(b)v2-stem's point_text ("Medium of exchange", "Measure of
       value", "Store of value", "Standard of deferred payments") is
       real Q2(c) "Describe TWO functions of money" -- NOT a second
       occurrence of Q2(b) "Explain the concept of money".
     - ECON-qb9(c)v1-stem's point_text (currency issuance, monetary policy
       regulation, supervising financial institutions) is real Q2(d)
       "explain how the Central Bank controls money supply" -- NOT Q2(c).
     - ECON-qb12(c)(i)v1-stem's point_text ("A fall in GDP", "A decline in
       price", "A decline in employment") is real Q5(c)(ii) "How will a
       decline...affect GDP, price levels and employment?" -- NOT Q5(c)(i)
       "Discuss ONE factor that may have contributed to the decline".
   The stems below are written to match what is ACTUALLY gradeable under
   each existing question_id (the real content its locked mark_points
   describe), not what the id's own label literally implies -- renaming
   mark_point_id/question_id is a separate, out-of-scope concern.
3. ECON-qb15(i)v1-stem is EXCLUDED from TARGET_UNIT_MAP entirely: its
   point_text ("Barbados's growth position vs Dominica", "CIF (Cost,
   Insurance and Freight)", nominal/real values) is contaminated content
   from the UNRELATED Paper 03/2 data-response booklet (source_page 128
   in the review CSV, the "duplicate of Paper 03/2 mark scheme" range
   MARK_SCHEME_BUILD_PLAN.md documents as excluded/contamination-prone),
   not real 2005-specimen Q8 content. Do not give it a stem -- doing so
   would activate contaminated grading content in the quiz picker. Flagged
   to the user for a separate mark_points cleanup pass.

Writes a REVIEWABLE CSV only -- no chunks, no documents. Locking is a
separate, later step (tools/lock_econ_2005_specimen_stems.py).

Usage:
    python tools/ingest_econ_2005_specimen_questions.py
    python tools/ingest_econ_2005_specimen_questions.py --dry-run
"""

import argparse
import csv
import os
import re
import sys
from pathlib import Path

from dotenv import load_dotenv

_REPO_ROOT = Path(__file__).resolve().parents[1]
_TOOLS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(_REPO_ROOT))
sys.path.insert(0, str(_TOOLS_DIR))
load_dotenv(_REPO_ROOT / ".env")

try:
    import fitz  # PyMuPDF
    _FITZ_AVAILABLE = True
except ImportError:
    _FITZ_AVAILABLE = False

from extract_mark_scheme import _RE_PART

# ── Source document ──────────────────────────────────────────────────────────
PDF_PATH = (
    r"E:\CSEC_AI_STUDY_PARTNER\03_KNOWLEDGE_BASE\Economics"
    r"\00_SYLLABUS\csec-economics-syllabus-revised-2017.pdf"
)
START_PAGE = 107
END_PAGE   = 111  # inclusive. Page 106 = 2005 specimen's own instructions
                  # page (excluded -- reuses bare "N." numbering for
                  # instruction items 1-3, not questions). Page 112 begins
                  # the unrelated Paper 03/2 booklet.

CSV_COLUMNS = ["question_id", "question_num", "question_part", "page", "stem_text", "verified"]

_TOP_LEVEL_LETTERS = {"a", "b", "c", "d"}

_BOILERPLATE_LINE_PATTERNS = [
    re.compile(r"GO ON TO THE NEXT PAGE", re.IGNORECASE),
    re.compile(r"^01216020/CSEC/2005"),
    re.compile(r"^\d{1,3}$"),  # bare page-number line (no trailing period)
]
_RE_DOT_LEADER = re.compile(r"^[.…]{3,}$")


def strip_boilerplate(page_text: str) -> str:
    kept = []
    for line in page_text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if _RE_DOT_LEADER.match(stripped):
            continue
        if any(p.search(stripped) for p in _BOILERPLATE_LINE_PATTERNS):
            continue
        kept.append(stripped)
    return "\n".join(kept)


# "N." starts a new question (1-8), not anchored to end-of-line.
_RE_QUESTION_NUM_LINE = re.compile(r"^\s*([1-8])\.\s*", re.MULTILINE)

# A roman numeral at the start of a line marks a sub-part, regardless of
# whether content follows on the same line or the label sits alone --
# same design as tools/ingest_pob_specimen_questions.py's _RE_ROMAN_ANY.
_RE_ROMAN_ANY = re.compile(r"^\s*\(([ivxlIVXL]+)\)\s*", re.MULTILINE)

_RE_TOTAL_MARKS = re.compile(r"Total\s+\d+\s+marks", re.IGNORECASE)


def extract_raw_pages(pdf_path: str, start_page: int, end_page: int) -> list[tuple[int, str]]:
    if not _FITZ_AVAILABLE:
        sys.exit("ERROR: PyMuPDF not installed. Run: pip install pymupdf")
    doc = fitz.open(pdf_path)
    pages = []
    for i in range(start_page - 1, min(end_page, len(doc))):
        raw = doc[i].get_text()
        pages.append((i + 1, strip_boilerplate(raw)))
    return pages


def _build_char_to_page(pages: list[tuple[int, str]]):
    full_text = "\n".join(text for _, text in pages)
    page_starts: list[tuple[int, int]] = []
    offset = 0
    for page_num, text in pages:
        page_starts.append((offset, page_num))
        offset += len(text) + 1

    def _char_to_page(char_pos: int) -> int:
        page_num = page_starts[0][1]
        for off, pn in page_starts:
            if off > char_pos:
                break
            page_num = pn
        return page_num

    return full_text, _char_to_page


def _join_nonempty(parts: list[str]) -> str:
    return "\n\n".join(p.strip() for p in parts if p and p.strip())


def _find_roman_events(letter_match: re.Match, seg_text: str, label_body_start: int) -> list[tuple[str, int, int]]:
    events = []
    inline_roman = letter_match.group(2)
    if inline_roman:
        events.append((inline_roman, label_body_start, label_body_start))
    for rm in _RE_ROMAN_ANY.finditer(seg_text, label_body_start):
        events.append((rm.group(1), rm.start(), rm.end()))
    return events


def _parse_question_block(q_num: str, block_text: str, block_abs_start: int,
                          char_to_page, units: dict) -> None:
    letter_matches = [
        m for m in _RE_PART.finditer(block_text) if m.group(1) in _TOP_LEVEL_LETTERS
    ]
    if not letter_matches:
        return

    question_intro = block_text[: letter_matches[0].start()].strip()

    for i, lm in enumerate(letter_matches):
        letter = lm.group(1)
        seg_start = lm.start()
        seg_end = letter_matches[i + 1].start() if i + 1 < len(letter_matches) else len(block_text)
        seg_text = block_text[seg_start:seg_end]
        seg_abs_start = block_abs_start + seg_start
        label_body_start = lm.end() - seg_start

        parent_body = seg_text[label_body_start:].strip()
        parent_key = f"{q_num}({letter})"
        parent_prefix = _join_nonempty([f"Question {q_num}.", question_intro])
        units[parent_key] = {
            "page": char_to_page(seg_abs_start),
            "prefix": parent_prefix,
            "own": f"({letter}) {parent_body}",
        }

        events = _find_roman_events(lm, seg_text, label_body_start)
        if not events:
            continue

        first_label_start = events[0][1]
        part_intro = seg_text[label_body_start:first_label_start].strip()
        letter_prefix = _join_nonempty([
            f"Question {q_num}.", question_intro,
            f"({letter}) {part_intro}" if part_intro else f"({letter})",
        ])

        for j, (roman, _label_start, body_start) in enumerate(events):
            next_label_start = events[j + 1][1] if j + 1 < len(events) else len(seg_text)
            sub_body = seg_text[body_start:next_label_start].strip()
            sub_abs_start = seg_abs_start + body_start

            key = f"{q_num}({letter})({roman})"
            units[key] = {
                "page": char_to_page(sub_abs_start),
                "prefix": letter_prefix,
                "own": f"({roman}) {sub_body}",
            }


def parse_specimen_questions(pdf_path: str, start_page: int, end_page: int) -> dict:
    pages = extract_raw_pages(pdf_path, start_page, end_page)
    full_text, char_to_page = _build_char_to_page(pages)

    q_matches = list(_RE_QUESTION_NUM_LINE.finditer(full_text))
    units: dict = {}

    for idx, m in enumerate(q_matches):
        q_num = m.group(1)
        block_start = m.end()
        block_end = q_matches[idx + 1].start() if idx + 1 < len(q_matches) else len(full_text)
        block_text = full_text[block_start:block_end]

        total_m = _RE_TOTAL_MARKS.search(block_text)
        if total_m:
            block_text = block_text[: total_m.start()]

        _parse_question_block(q_num, block_text, block_start, char_to_page, units)

    return units


# ── Hand-curated mapping: target question_id -> ordered real unit key(s) ────
# Real question number = question_block_id - 7 for this range (block8=Q1
# ... block15=Q8), confirmed per-id below by reading actual point_text
# against the real paper -- see module docstring for the two mislabeled
# cases (qb9(b)v2, qb9(c), qb12(c)(i)). ECON-qb15(i)v1-stem is deliberately
# ABSENT -- contaminated content, no real unit should ever be mapped to it.
TARGET_UNIT_MAP: dict[str, list[str]] = {
    "ECON-qb8(a)v1-stem":     ["1(a)"],
    "ECON-qb8(b)(i)v1-stem":  ["1(b)"],       # real (b) has no roman -- label is a parser artifact
    "ECON-qb8(c)v1-stem":     ["1(c)"],
    "ECON-qb9(a)v1-stem":     ["2(a)"],
    "ECON-qb9(b)v1-stem":     ["2(b)"],
    "ECON-qb9(b)v2-stem":     ["2(c)"],       # mislabeled -- real content is Q2(c), not a 2nd Q2(b)
    "ECON-qb9(c)v1-stem":     ["2(d)"],       # mislabeled -- real content is Q2(d), not Q2(c)
    "ECON-qb10(a)v1-stem":    ["3(a)"],
    "ECON-qb10(b)v1-stem":    ["3(b)"],
    "ECON-qb10(c)v1-stem":    ["3(c)(i)", "3(c)(ii)"],  # merged: Scarcity + Choice
    "ECON-qb11(a)v1-stem":    ["4(a)"],
    "ECON-qb11(b)v1-stem":    ["4(b)"],
    "ECON-qb11(c)v1-stem":    ["4(c)"],
    "ECON-qb11(d)(i)v1-stem": ["4(d)(i)", "4(d)(ii)"],  # merged: list systems + characteristics
    "ECON-qb12(a)v1-stem":    ["5(a)"],
    "ECON-qb12(b)v1-stem":    ["5(b)"],
    "ECON-qb12(c)(i)v1-stem": ["5(c)(ii)"],   # mislabeled -- real content is Q5(c)(ii), not (c)(i)
    "ECON-qb12(d)v1-stem":    ["5(d)"],
    "ECON-qb13(a)(i)v1-stem": ["6(a)(i)", "6(a)(ii)"],  # merged: Define Demand + Define Supply
    "ECON-qb13(b)v1-stem":    ["6(b)"],
    "ECON-qb13(c)v1-stem":    ["6(c)"],
    "ECON-qb14(a)v1-stem":    ["7(a)"],
    "ECON-qb14(b)(i)v1-stem": ["7(b)(i)"],    # (b)(ii) "outline impacts" was never verified/locked
    "ECON-qb15(a)v1-stem":    ["8(a)"],
    "ECON-qb15(c)v2-stem":    ["8(c)"],
    # ECON-qb15(i)v1-stem intentionally omitted -- see module docstring.
}

_RE_QUESTION_ID = re.compile(r"^ECON-qb(\d+)((?:\([a-z]+\))+)v(\d+)-stem$")


def build_review_rows(units: dict) -> list[dict]:
    rows = []
    for question_id, keys in sorted(TARGET_UNIT_MAP.items()):
        resolved = [units.get(k) for k in keys]
        if any(u is None for u in resolved):
            missing = [k for k, u in zip(keys, resolved) if u is None]
            print(f"  WARNING: {question_id!r} -- no matching real unit(s) for {missing} "
                  "-- left out of the review CSV.")
            continue

        m = _RE_QUESTION_ID.match(question_id)
        if not m:
            print(f"  WARNING: {question_id!r} does not match the expected ECON question_id "
                  "shape -- skipped.")
            continue

        combined_text = _join_nonempty([resolved[0]["prefix"]] + [u["own"] for u in resolved])
        rows.append({
            "question_id":   question_id,
            "question_num":  m.group(1),
            "question_part": m.group(2),
            "page":          resolved[0]["page"],
            "stem_text":     combined_text,
            "verified":      0,
        })
    return rows


def write_review_csv(rows: list[dict], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Extract the REAL 2005 Economics specimen Paper 02 "
                     "question paper (pages 107-111) into a reviewable stem "
                     "CSV. Writes nothing to the database."
    )
    ap.add_argument("--dry-run", action="store_true",
                    help="Parse and print a summary but do not write the CSV")
    ap.add_argument("--pdf-path", default=PDF_PATH, help="Override the syllabus PDF path")
    args = ap.parse_args()

    if not Path(args.pdf_path).exists():
        sys.exit(f"ERROR: PDF not found: {args.pdf_path!r}")

    print(f"Parsing: {args.pdf_path}")
    print(f"Pages  : {START_PAGE}-{END_PAGE}")

    units = parse_specimen_questions(args.pdf_path, START_PAGE, END_PAGE)
    print(f"\nParsed {len(units)} real question units: {sorted(units.keys())}")

    rows = build_review_rows(units)
    print(f"\nBuilt {len(rows)} of {len(TARGET_UNIT_MAP)} review rows "
          f"(one per existing question_id).")
    print("\nNote: ECON-qb15(i)v1-stem is deliberately excluded (contaminated "
          "content from the unrelated Paper 03/2 booklet) -- see module docstring.")

    if args.dry_run:
        print("\n[dry-run] CSV not written.")
        return

    reports_root = os.getenv("REPORTS_ROOT")
    if not reports_root:
        sys.exit("ERROR: REPORTS_ROOT not set in .env")

    output_path = Path(reports_root) / "Economics_2005_specimen_stems_review.csv"
    write_review_csv(rows, output_path)
    print(f"\nCSV written: {output_path}")


if __name__ == "__main__":
    main()
