"""
tools/ingest_poa_specimen_questions.py
========================================
PHASE: build

Stage 4 "Wire" gap closer for Principles_of_Accounts, mirroring
tools/ingest_pob_specimen_questions.py (same source shape: no S.O. codes,
lettered parts with occasional roman-numeral sub-items, no Paper-032-style
merge complications).

Source: NOT the same document the mark scheme was locked from. The mark
scheme lives in the "Mark Schemes" bundle; the real question paper (with
visible prompt text, not just blank answer-booklet lines) lives in the
SEPARATE "Specimen Papers" bundle:
    "Official CXC Principles of Accounts Specimen Papers from Syllabus
    Bundle.pdf", pages 19-35 (page 18 = Paper 02 cover + instructions,
    excluded; pages 36-38 = extra-space/blank boilerplate, excluded).
Confirmed page-by-page before writing this script -- unlike the mark-scheme
bundle's page 16 ambiguity, this range is clean and unambiguous.

The real question paper's own lettering does not always match the mark
scheme's block/part labels one-for-one (same phenomenon as POB): the mark
scheme groups Q1's Net-Profit and Gross-Profit-% sub-answers under one label
"(a)(i)" when the real paper has them as separate (a)(i)/(a)(ii); it groups
the Balance-Sheet and Current-Ratio sub-answers under bare "(b)" when the
real paper has them as (b)(i)/(b)(ii); and it further breaks its own bare
"(c)" into an internal (i)/(ii) split (interpretation vs. recommendation)
that the real paper's "(c)" doesn't have at all. TARGET_UNIT_MAP below
encodes exactly which real unit(s) feed each of the 20 locked question_ids,
verified by reading every one against the real question paper text -- never
guessed.

Writes a REVIEWABLE CSV only -- no chunks, no documents. Locking is a
separate, later step (tools/lock_poa_specimen_stems.py).

Usage:
    python tools/ingest_poa_specimen_questions.py
    python tools/ingest_poa_specimen_questions.py --dry-run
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
    r"D:\GPT Folder CSEC\Organized_CSEC_2027\POA\Specimen Papers"
    r"\Official CXC Principles of Accounts Specimen Papers from Syllabus Bundle.pdf"
)
START_PAGE = 19
END_PAGE   = 35  # inclusive. Page 18 = Paper 02 cover + instructions
                 # (excluded). Pages 36-38 = extra-space/blank boilerplate
                 # (excluded). Confirmed by direct page-by-page read.

CSV_COLUMNS = ["question_id", "question_num", "question_part", "page", "stem_text", "verified"]

_TOP_LEVEL_LETTERS = {"a", "b", "c", "d", "e"}

# ── Boilerplate stripping (repeated per-page exam-booklet header/footer) ─────
_BOILERPLATE_LINE_PATTERNS = [
    re.compile(r"^-\s*\d+\s*-$"),                      # page number, e.g. "- 4 -"
    re.compile(r"^GO ON TO THE NEXT PAGE$", re.IGNORECASE),
    re.compile(r"^01239020/SPEC 2017$"),
    re.compile(r"Barcode", re.IGNORECASE),
    re.compile(r"Sequential", re.IGNORECASE),
    re.compile(r"^Bar Code$", re.IGNORECASE),
    re.compile(r"DO NOT WRITE IN THIS AREA", re.IGNORECASE),
    re.compile(r"^END OF TEST$", re.IGNORECASE),
    re.compile(r"^IF YOU FINISH BEFORE TIME IS CALLED.*$", re.IGNORECASE),
    re.compile(r"^Answer ALL questions\.?$", re.IGNORECASE),
]
# Answer-ruling lines use runs of literal dots (with or without a leading
# space before the closing paren on a "( 3 marks)"-style total line handled
# separately by _RE_MARKS_LINE) -- writing space, not question content.
_RE_DOT_LEADER = re.compile(r"^[.…]{3,}$")
_RE_TOTAL_MARKS = re.compile(r"^\s*Total\s+\d+\s+marks?\s*$", re.IGNORECASE)


def strip_boilerplate(page_text: str) -> str:
    kept = []
    for line in page_text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if _RE_DOT_LEADER.match(stripped):
            continue
        if _RE_TOTAL_MARKS.match(stripped):
            continue
        if any(p.search(stripped) for p in _BOILERPLATE_LINE_PATTERNS):
            continue
        kept.append(stripped)
    return "\n".join(kept)


# ── Question / part boundary patterns ────────────────────────────────────────
# "N." starts a new question (1-5), own line in this PDF's extraction.
_RE_QUESTION_NUM_LINE = re.compile(r"^\s*([1-5])\.\s*$", re.MULTILINE)

# A roman numeral at the START of a line marks a sub-part, regardless of
# whether content follows on the same line or the label sits alone.
_RE_ROMAN_ANY = re.compile(r"^\s*\(([ivxlIVXL]+)\)\s*", re.MULTILINE)


# ── PDF extraction ────────────────────────────────────────────────────────────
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


# ── Structural parser ─────────────────────────────────────────────────────────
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


# Confirmed via direct comparison against the parsed units below: Q4 and Q5
# each introduce a SECOND scenario mid-question (a new company/data table for
# a later lettered part), rather than stating all scenario data up front like
# Q1-3 do. The parser's segment boundary for a lettered part runs up to the
# NEXT letter match, which is correct in general (see Q2(a)'s trailing blank
# cash-book template, which legitimately belongs to (a) itself) but wrong
# here: the new-scenario text sits between the PRECEDING part's own
# "(N marks)" close and the FOLLOWING part's own letter marker, so it gets
# absorbed as trailing bleed onto the wrong part. Each entry moves the real
# scenario text (verified against the source PDF) from where the parser put
# it to where it actually belongs -- one-line marker match, not a general
# heuristic, precisely because "does trailing text after a part's marks line
# belong to this part or the next" isn't reliably decidable by shape alone
# (Q2(a)'s cash-book template proves a generic cutoff would misfire).
_SCENARIO_BLEED_FIXES: list[tuple[str, str, str]] = [
    ("4(b)", "4(c)", "Robert More Company Limited"),
    ("4(c)", "4(d)", "Jamrock Charity Club"),
    # target is "5(c)(i)", not "5(c)" -- TARGET_UNIT_MAP resolves
    # POA-qb5(c)v1-stem via the roman sub-keys ["5(c)(i)", "5(c)(ii)",
    # "5(c)(iii)"], each with its OWN independently-stored prefix (see
    # _parse_question_block's letter_prefix) -- fixing the bare "5(c)" parent
    # unit's prefix would silently have no effect on the output.
    ("5(b)", "5(c)(i)", "Quick Fix Electronics"),
]


def _fix_scenario_bleed(units: dict) -> None:
    for from_key, to_key, marker in _SCENARIO_BLEED_FIXES:
        from_unit = units.get(from_key)
        to_unit = units.get(to_key)
        if from_unit is None or to_unit is None:
            print(f"  WARNING: scenario-bleed fix ({from_key} -> {to_key}) -- "
                  f"missing unit, skipped.")
            continue
        idx = from_unit["own"].find(marker)
        if idx == -1:
            print(f"  WARNING: scenario-bleed fix ({from_key} -> {to_key}) -- "
                  f"marker {marker!r} not found, skipped.")
            continue
        bleed = from_unit["own"][idx:].strip()
        from_unit["own"] = from_unit["own"][:idx].rstrip()
        to_unit["prefix"] = _join_nonempty([to_unit["prefix"], bleed])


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

        _parse_question_block(q_num, block_text, block_start, char_to_page, units)

    _fix_scenario_bleed(units)
    return units


# ── Hand-curated mapping: target question_id -> ordered real unit key(s) ────
# Every entry below was verified by reading the target question_id's actual
# mark_points.point_text rows (from the locked Principles_of_Accounts_
# paper_02_mark_scheme_review.csv) against the real question paper text
# extracted above -- see the module docstring for the specific label
# mismatches this encodes.
TARGET_UNIT_MAP: dict[str, list[str]] = {
    "POA-qb1(a)(i)v1-stem": ["1(a)(i)", "1(a)(ii)"],       # Net profit + GP%
    "POA-qb1(b)v1-stem":    ["1(b)(i)", "1(b)(ii)"],       # Balance sheet + current ratio
    "POA-qb1(c)(i)v1-stem": ["1(c)"],                      # explain financial position (no roman in real paper)
    "POA-qb2(a)v1-stem":    ["2(a)"],                      # three-column cash book
    "POA-qb2(b)v1-stem":    ["2(b)"],                      # petty cash book
    "POA-qb2(c)v1-stem":    ["2(c)"],                      # significance of cash book balances
    "POA-qb3(a)v1-stem":    ["3(a)(i)", "3(a)(ii)", "3(a)(iii)"],  # manufacturing account
    "POA-qb3(b)v1-stem":    ["3(b)"],                      # unit cost of production
    "POA-qb3(c)v1-stem":    ["3(c)"],                      # methods of inventory valuation
    "POA-qb3(d)v1-stem":    ["3(d)"],                      # types of payment
    "POA-qb3(e)v1-stem":    ["3(e)"],                      # accounting career skills
    "POA-qb4(a)v1-stem":    ["4(a)"],                      # advantages of ltd co vs partnership
    "POA-qb4(b)v1-stem":    ["4(b)"],                      # ethical issues in accounting
    "POA-qb4(c)v1-stem":    ["4(c)"],                      # journal entry: shares + debentures
    "POA-qb4(d)v1-stem":    ["4(d)"],                      # receipts and payments account
    "POA-qb5(a)v1-stem":    ["5(a)"],                      # payroll accounting software
    "POA-qb5(b)v1-stem":    ["5(b)"],                      # statutory vs voluntary deductions
    "POA-qb5(c)v1-stem":    ["5(c)(i)", "5(c)(ii)", "5(c)(iii)"],  # sales budget
    "POA-qb5(d)v1-stem":    ["5(d)"],                      # business plan sections
    "POA-qb5(e)v1-stem":    ["5(e)"],                      # co-operative essential features
}

_RE_QUESTION_ID = re.compile(r"^POA-qb(\d+)((?:\([a-z]+\))+)v(\d+)-stem$")


def build_review_rows(units: dict) -> list[dict]:
    """Build one CSV row per TARGET_UNIT_MAP entry -- never more, never
    fewer, and never a new question_id. Multi-key entries concatenate their
    real units' text (merged mark-scheme grouping); the resulting page is
    the FIRST real unit's page (where the combined answer space begins)."""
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
            print(f"  WARNING: {question_id!r} does not match the expected POA question_id "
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


# ── CSV writer ───────────────────────────────────────────────────────────────
def write_review_csv(rows: list[dict], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        w.writeheader()
        w.writerows(rows)


# ── CLI ────────────────────────────────────────────────────────────────────────
def main() -> None:
    ap = argparse.ArgumentParser(
        description="Extract the REAL Principles_of_Accounts specimen Paper 02 "
                     "question paper (pages 19-35) into a reviewable stem CSV. "
                     "Writes nothing to the database."
    )
    ap.add_argument("--dry-run", action="store_true",
                    help="Parse and print a summary but do not write the CSV")
    ap.add_argument("--pdf-path", default=PDF_PATH, help="Override the specimen-paper PDF path")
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

    if args.dry_run:
        print("\n[dry-run] CSV not written.")
        return

    reports_root = os.getenv("REPORTS_ROOT")
    if not reports_root:
        sys.exit("ERROR: REPORTS_ROOT not set in .env")

    output_path = Path(reports_root) / "Principles_of_Accounts_specimen_stems_review.csv"
    write_review_csv(rows, output_path)
    print(f"\nCSV written: {output_path}")


if __name__ == "__main__":
    main()
