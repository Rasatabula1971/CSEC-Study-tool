"""
tools/ingest_it_specimen_questions.py
======================================
PHASE: build

Stage 4 "Wire" gap closer for Information_Technology, mirroring
tools/ingest_econ_specimen_questions.py's real-question-paper extraction
pattern. IT has no prior fabricated-stems history (unlike Economics'
ingest_econ_specimen_stems.py) -- its 28 locked mark_points question_ids
currently have NO matching chunk at all, so the quiz picker's hard INNER
JOIN (chunks.chunk_id = mark_points.question_id) shows nothing for IT.

Source: "Official CXC Information Technology Specimen Papers from Syllabus
Bundle.pdf" (48 pages). Paper 02 (the paper whose mark scheme is locked)
lives on pages 20-33 (page 19 is the paper's own instructions page --
excluded because it reuses the SAME bare "N." numbering the parser looks
for, but for instruction items 1-5, not questions; page 34 is "EXTRA SPACE").

This script extracts real, page-tagged question text for each of IT's 28
mark_points question_ids and writes a REVIEWABLE CSV. It writes NOTHING to
the database -- no chunks, no documents. Locking real chunks from this CSV
is a separate, later step (tools/lock_it_specimen_stems.py).

Usage:
    python tools/ingest_it_specimen_questions.py
    python tools/ingest_it_specimen_questions.py --dry-run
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

# Reuse the letter-part / optional-inline-roman pattern already proven in the
# mark-scheme extractor rather than re-implementing part-boundary logic (same
# reuse Economics' extractor makes). This document's sub-parts sit on their
# own line, so _RE_PART's inline-roman group simply never fires -- sub-parts
# are found separately by _RE_ROMAN_LINE below.
from extract_mark_scheme import _RE_PART

import backend.ingest as v1  # open_db reuse, matching lock_*.py's pattern

# ── Source document ──────────────────────────────────────────────────────────
PDF_PATH = (
    r"D:\GPT Folder CSEC\Organized_CSEC_2027\Information Technology"
    r"\Specimen Papers\Official CXC Information Technology Specimen Papers"
    r" from Syllabus Bundle.pdf"
)
START_PAGE = 20
END_PAGE   = 33  # inclusive. Page 19 = Paper 02 instructions (excluded --
                 # reuses bare "N." numbering for instruction items, not
                 # questions). Page 34 = "EXTRA SPACE" (excluded).

CSV_COLUMNS = ["question_id", "question_num", "question_part", "page", "stem_text", "verified"]

# Q1 runs parts (a)-(g); Q2-Q4 use a subset of the same range. "i"/"v" are
# deliberately NOT in this set -- they are roman sub-part labels ("(i)",
# "(v)"), never top-level letter parts in this document.
_TOP_LEVEL_LETTERS = {"a", "b", "c", "d", "e", "f", "g"}

# ── Boilerplate stripping (repeated per-page exam-booklet header/footer) ─────
_BOILERPLATE_LINE_PATTERNS = [
    re.compile(r"^-\s*\d+\s*-$"),                      # page number, e.g. "- 4 -"
    re.compile(r"^GO ON TO THE NEXT PAGE$", re.IGNORECASE),
    re.compile(r"^01229020 SPEC/2017$"),
    re.compile(r"Barcode Area", re.IGNORECASE),
    re.compile(r"^Sequential Bar Code$", re.IGNORECASE),
    re.compile(r"DO NOT WRITE IN THIS AREA", re.IGNORECASE),
    re.compile(r"^END OF TEST$", re.IGNORECASE),
    re.compile(r"^IF YOU FINISH BEFORE TIME IS CALLED", re.IGNORECASE),
]
# Dotted answer-ruling lines are exam-booklet writing space, not question
# content -- stripped for stem_text quality (same treatment as Economics).
_RE_DOT_LEADER = re.compile(r"^\.{5,}$")


def strip_boilerplate(page_text: str) -> str:
    """Remove the repeated exam-booklet header/footer from one page's raw
    PyMuPDF text, plus blank lines and dotted answer-ruling lines."""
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


# ── Question / part boundary patterns ────────────────────────────────────────
# "N." alone on its own line starts a new question (1-4 in this paper).
_RE_QUESTION_NUM_LINE = re.compile(r"^\s*([1-4])\.\s*$", re.MULTILINE)

# A roman numeral alone on its own line marks a sub-part.
_RE_ROMAN_LINE = re.compile(r"^\s*\(([ivxlIVXL]+)\)\s*$", re.MULTILINE)

_RE_TOTAL_MARKS = re.compile(r"Total\s+\d+\s+marks", re.IGNORECASE)

# Marks a flat (no-roman-sub-part) part's own answer space ends. Any real
# content AFTER this within the same letter segment is shared context meant
# for the NEXT lettered part, not this one -- confirmed on IT-qb2(d): a
# spreadsheet table sits physically after (d)'s "(6 marks)" but is the setup
# needed to answer (e)(ii)-(iv)'s D3/D13/B15 cell-formula questions, so it
# must carry forward to (e) rather than stay attached to (d).
_RE_MARKS_ANNOTATION = re.compile(r"\(\s*\d+\s+marks?\s*\)", re.IGNORECASE)


# ── PDF extraction ────────────────────────────────────────────────────────────
def extract_raw_pages(pdf_path: str, start_page: int, end_page: int) -> list[tuple[int, str]]:
    """Return [(page_num, cleaned_text), ...] for start_page..end_page inclusive.

    page_num is always the real, 1-based PDF page number -- never None.
    """
    if not _FITZ_AVAILABLE:
        sys.exit("ERROR: PyMuPDF not installed. Run: pip install pymupdf")
    doc = fitz.open(pdf_path)
    pages = []
    for i in range(start_page - 1, min(end_page, len(doc))):
        raw = doc[i].get_text()
        pages.append((i + 1, strip_boilerplate(raw)))
    return pages


def _build_char_to_page(pages: list[tuple[int, str]]):
    """Mirror extract_mark_scheme.py's page-lookup pattern: build the
    concatenated text plus a function mapping an absolute character offset
    back to the real page number it came from."""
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
def _parse_question_block(q_num: str, block_text: str, block_abs_start: int,
                          char_to_page, units: dict) -> None:
    """Parse one question's (already Total-marks-truncated) block text into
    per-part units, keyed "N(letter)", AND (whenever roman sub-parts exist)
    ALSO per-sub-part units keyed "N(letter)(roman)" -- both are always
    stored, since IT's real target ids mix both conventions across
    questions (e.g. Q4(d) is graded as ONE unit despite containing internal
    "(i)"/"(ii)" enumeration bullets, while Q2(e)/Q3(a)/Q3(b) are graded as
    separate per-roman sub-units). Which key is actually used is decided
    later, against the real mark_points question_id list -- never guessed
    here."""
    letter_matches = [
        m for m in _RE_PART.finditer(block_text) if m.group(1) in _TOP_LEVEL_LETTERS
    ]
    if not letter_matches:
        return

    question_intro = block_text[: letter_matches[0].start()].strip()
    carry_forward = ""  # trailing shared context handed forward from a flat part

    for i, lm in enumerate(letter_matches):
        letter = lm.group(1)
        seg_start = lm.start()
        seg_end = letter_matches[i + 1].start() if i + 1 < len(letter_matches) else len(block_text)
        seg_text = block_text[seg_start:seg_end]
        seg_abs_start = block_abs_start + seg_start
        label_body_start = lm.end() - seg_start  # offset within seg_text, past the "(letter)" label

        intro_parts = [f"Question {q_num}.", question_intro]
        if carry_forward:
            intro_parts.append(carry_forward)

        roman_matches = list(_RE_ROMAN_LINE.finditer(seg_text))

        if not roman_matches:
            # Flat part -- may have trailing shared context meant for the
            # NEXT lettered part (see _RE_MARKS_ANNOTATION above).
            marks_m = _RE_MARKS_ANNOTATION.search(seg_text, label_body_start)
            own_end = marks_m.end() if marks_m else len(seg_text)
            parent_body = seg_text[label_body_start:own_end].strip()
            parent_key = f"{q_num}({letter})"
            parent_stem = _join_nonempty(intro_parts + [f"({letter}) {parent_body}"])
            units[parent_key] = {"page": char_to_page(seg_abs_start), "text": parent_stem}
            carry_forward = seg_text[own_end:].strip()
            continue

        parent_body = seg_text[label_body_start:].strip()
        parent_key = f"{q_num}({letter})"
        parent_stem = _join_nonempty(intro_parts + [f"({letter}) {parent_body}"])
        units[parent_key] = {"page": char_to_page(seg_abs_start), "text": parent_stem}

        part_intro = seg_text[label_body_start: roman_matches[0].start()].strip()

        for j, rm in enumerate(roman_matches):
            roman = rm.group(1)
            sub_start = rm.start()
            sub_end = roman_matches[j + 1].start() if j + 1 < len(roman_matches) else len(seg_text)
            sub_body = seg_text[rm.end():sub_end].strip()
            sub_abs_start = seg_abs_start + sub_start

            key = f"{q_num}({letter})({roman})"
            stem_text = _join_nonempty(intro_parts + [f"({letter}) {part_intro}", f"({roman}) {sub_body}"])
            units[key] = {"page": char_to_page(sub_abs_start), "text": stem_text}

        carry_forward = ""


def parse_specimen_questions(pdf_path: str, start_page: int, end_page: int) -> dict:
    """Parse pages start_page..end_page into {question_num_key: {"page", "text"}}.

    question_num_key format: "N(letter)" or "N(letter)(roman)". Every unit's
    "page" is a real integer -- never None.
    """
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


# ── Real, live target list (no fabricated-stems history to reconcile) ───────
_RE_QUESTION_ID = re.compile(r"^IT-qb(\d+)((?:\([a-z]+\))+)v(\d+)-stem$")


def get_target_question_ids(db) -> list[dict]:
    """Every distinct IT question_id in mark_points, parsed into
    {question_id, question_num, question_part}. Read-only -- no DB writes."""
    rows = db.execute(
        "SELECT DISTINCT question_id FROM mark_points "
        "WHERE question_id LIKE 'IT-qb%' ORDER BY question_id"
    ).fetchall()

    targets = []
    for r in rows:
        qid = r["question_id"]
        m = _RE_QUESTION_ID.match(qid)
        if not m:
            print(f"  WARNING: {qid!r} does not match the expected IT question_id "
                  "shape -- skipped.")
            continue
        targets.append({
            "question_id": qid,
            "question_num": m.group(1),
            "question_part": m.group(2),
        })
    return targets


def build_review_rows(units: dict, targets: list[dict]) -> list[dict]:
    """Build one CSV row per existing mark_points question_id -- never more,
    never fewer, and never a new question_id."""
    rows = []
    for target in targets:
        question_id = target["question_id"]
        key = f"{target['question_num']}{target['question_part']}"
        unit = units.get(key)

        if unit is None:
            print(f"  WARNING: {question_id!r} ({key!r}) has no matching "
                  "real unit -- left out of the review CSV.")
            continue

        rows.append({
            "question_id":   question_id,
            "question_num":  target["question_num"],
            "question_part": target["question_part"],
            "page":          unit["page"],
            "stem_text":     unit["text"],
            "verified":      0,
        })
    return rows


# ── CSV writer ───────────────────────────────────────────────────────────────
def write_review_csv(rows: list[dict], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        w.writeheader()
        w.writerows(rows)


# ── CLI ────────────────────────────────────────────────────────────────────────
def main() -> None:
    ap = argparse.ArgumentParser(
        description="Extract the REAL IT specimen Paper 02 question paper "
                     "(pages 20-33) into a reviewable stem CSV. Writes nothing "
                     "to the database."
    )
    ap.add_argument("--dry-run", action="store_true",
                    help="Parse and print a summary but do not write the CSV")
    ap.add_argument("--pdf-path", default=PDF_PATH, help="Override the specimen PDF path")
    args = ap.parse_args()

    if not Path(args.pdf_path).exists():
        sys.exit(f"ERROR: PDF not found: {args.pdf_path!r}")

    db_path = os.getenv("DB_PATH")
    if not db_path:
        sys.exit("ERROR: DB_PATH not set in .env")
    db = v1.open_db(db_path)

    print(f"Parsing: {args.pdf_path}")
    print(f"Pages  : {START_PAGE}-{END_PAGE}")

    units = parse_specimen_questions(args.pdf_path, START_PAGE, END_PAGE)
    print(f"\nParsed {len(units)} real question units: {sorted(units.keys())}")

    targets = get_target_question_ids(db)
    db.close()
    print(f"\n{len(targets)} target question_ids in mark_points.")

    rows = build_review_rows(units, targets)
    print(f"\nBuilt {len(rows)} of {len(targets)} review rows "
          f"(one per existing question_id).")

    if args.dry_run:
        print("\n[dry-run] CSV not written.")
        return

    reports_root = os.getenv("REPORTS_ROOT")
    if not reports_root:
        sys.exit("ERROR: REPORTS_ROOT not set in .env")

    output_path = Path(reports_root) / "Information_Technology_specimen_stems_review.csv"
    write_review_csv(rows, output_path)
    print(f"\nCSV written: {output_path}")


if __name__ == "__main__":
    main()
