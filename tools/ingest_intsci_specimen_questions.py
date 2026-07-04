"""
tools/ingest_intsci_specimen_questions.py
===========================================
PHASE: build

Stage 4 "Wire" gap closer for Integrated_Science, mirroring tools/
ingest_it_specimen_questions.py's real-question-paper extraction pattern.
Integrated_Science's 108 locked mark_points question_ids currently have NO
matching chunk at all, so the quiz picker's hard INNER JOIN
(chunks.chunk_id = mark_points.question_id) shows nothing for this subject.

Source: the same syllabus PDF the mark scheme was extracted from
(csec-integrated-science-syllabus_effectiveforexamsfrom2027.pdf), whose
Paper 02 2025 Specimen question paper (matching the mark scheme at pages
163-174) lives on pages 141-162. Page 141 is the paper's own cover/
instructions page -- EXCLUDED because its numbered instructions ("1.",
"2.", ... "7.") reuse the exact same bare "N." pattern this script's
question-opener regex looks for; page 162 ends cleanly with "END OF TEST".
Unlike the mark scheme's tabular pages, this is native digital text (no OCR
needed) with a normal linear booklet layout -- no "Question N" repeating as
page furniture the way the mark scheme table did.

This script extracts real, page-tagged question text for each of
Integrated_Science's 42 distinct mark_points question_ids and writes a
REVIEWABLE CSV. It writes NOTHING to the database -- no chunks, no
documents. Locking real chunks from this CSV is a separate, later step
(tools/lock_intsci_specimen_stems.py).

Usage:
    python tools/ingest_intsci_specimen_questions.py
    python tools/ingest_intsci_specimen_questions.py --dry-run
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
# mark-scheme extractor and IT's stem extractor, rather than reimplementing
# part-boundary logic.
from extract_mark_scheme import _RE_PART

import backend.ingest as v1  # open_db reuse, matching lock_*.py's pattern

# ── Source document ──────────────────────────────────────────────────────────
PDF_PATH = (
    r"E:\CSEC_AI_STUDY_PARTNER\03_KNOWLEDGE_BASE\Integrated_Science"
    r"\00_SYLLABUS\csec-integrated-science-syllabus_effectiveforexamsfrom2027.pdf"
)
START_PAGE = 142  # page 141 = cover/instructions (excluded -- see module note)
END_PAGE   = 162  # inclusive. Page 162 ends "END OF TEST".

CSV_COLUMNS = ["question_id", "question_num", "question_part", "page", "stem_text", "verified"]

# Only (a)-(c) are used across all six questions in this specimen (confirmed
# directly against pages 142-162 and against the mark scheme's own block
# structure before writing this).
_TOP_LEVEL_LETTERS = {"a", "b", "c"}

# ── Boilerplate stripping (repeated per-page exam-booklet header/footer) ─────
_BOILERPLATE_LINE_PATTERNS = [
    re.compile(r"^-\s*\d+\s*-$"),                       # page number, e.g. "- 4 -"
    re.compile(r"^GO ON TO THE NEXT PAGE$", re.IGNORECASE),
    re.compile(r"^0\d{6,}/CSEC/SPEC\b"),                # "01230020/CSEC/SPEC 2025"
    re.compile(r"Barcode Area", re.IGNORECASE),
    re.compile(r"^Sequential Bar Code$", re.IGNORECASE),
    re.compile(r"DO NOT WRITE IN THIS AREA", re.IGNORECASE),
    re.compile(r"^END OF TEST$", re.IGNORECASE),
    re.compile(r"^SECTION\s+[A-Z]$", re.IGNORECASE),           # "SECTION A"/"B"/"C"
    re.compile(r"^MODULE\s+\d+\s*:", re.IGNORECASE),           # "MODULE 1: ..."
    re.compile(r"^Answer\s+BOTH\s+questions\.?$", re.IGNORECASE),
]
# Dotted answer-ruling lines are exam-booklet writing space, not question
# content -- stripped for stem_text quality (same treatment as IT/Economics).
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
# "N." alone on its own line starts a new question (1-6 in this paper).
_RE_QUESTION_NUM_LINE = re.compile(r"^\s*([1-6])\.\s*$", re.MULTILINE)

# A roman numeral alone on its own line marks a sub-part.
_RE_ROMAN_LINE = re.compile(r"^\s*\(([ivxlIVXL]+)\)\s*$", re.MULTILINE)

_RE_TOTAL_MARKS = re.compile(r"Total\s+\d+\s+marks", re.IGNORECASE)

# Marks a flat (no-roman-sub-part) part's own answer space ends. Any real
# content AFTER this within the same letter segment is shared context meant
# for the NEXT lettered part, not this one (same reasoning IT's extractor
# documents for its own carry-forward case).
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
    ALSO per-sub-part units keyed "N(letter)(roman)". Which key is actually
    used is decided later, against the real mark_points question_id list --
    never guessed here.
    """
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
            # NEXT lettered part.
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


# ── Real, live target list (read from the just-locked mark_points) ─────────
_RE_QUESTION_ID = re.compile(r"^INTSCI-qb(\d+)((?:\([a-z]+\))+)v(\d+)-stem$")


def get_target_question_ids(db) -> list[dict]:
    """Every distinct Integrated_Science question_id in mark_points, parsed
    into {question_id, question_num, question_part}. Read-only -- no DB writes."""
    rows = db.execute(
        "SELECT DISTINCT question_id FROM mark_points "
        "WHERE question_id LIKE 'INTSCI-qb%' ORDER BY question_id"
    ).fetchall()

    targets = []
    for r in rows:
        qid = r["question_id"]
        m = _RE_QUESTION_ID.match(qid)
        if not m:
            print(f"  WARNING: {qid!r} does not match the expected Integrated_Science "
                  "question_id shape -- skipped.")
            continue
        targets.append({
            "question_id": qid,
            "question_num": m.group(1),
            "question_part": m.group(2),
        })
    return targets


# The mark scheme (pages 163-174) labels one Q4(c) sub-part "(iii)" with no
# "(ii)" preceding it, but the real question paper only ever has "(c)(i)" and
# "(c)(ii)" -- confirmed a genuine typo in the source PDF, not a parsing gap:
# the paper's "(c)(ii)" text ("List THREE other artificial light sources
# other than LED light bulbs, 3 marks") is an exact content match for the
# locked mark_points' "(c)(iii)" answer (Filament lamp/CFL/Fluorescent
# tubes, 3 x 1 mark). Same class of issue as the Economics qb6(d) mislabel
# (MARK_SCHEME_BUILD_PLAN.md) -- corrected here by mapping the lookup key,
# not by renaming the already-locked mark_points row.
_KEY_OVERRIDES = {"4(c)(iii)": "4(c)(ii)"}


def build_review_rows(units: dict, targets: list[dict]) -> list[dict]:
    """Build one CSV row per existing mark_points question_id -- never more,
    never fewer, and never a new question_id."""
    rows = []
    for target in targets:
        question_id = target["question_id"]
        key = f"{target['question_num']}{target['question_part']}"
        unit = units.get(key) or units.get(_KEY_OVERRIDES.get(key, ""))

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
    with open(output_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        w.writeheader()
        w.writerows(rows)


# ── CLI ────────────────────────────────────────────────────────────────────────
def main() -> None:
    ap = argparse.ArgumentParser(
        description="Extract the REAL Integrated_Science specimen Paper 02 question "
                     "paper (pages 142-162) into a reviewable stem CSV. Writes nothing "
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

    output_path = Path(reports_root) / "Integrated_Science_specimen_stems_review.csv"
    write_review_csv(rows, output_path)
    print(f"\nCSV written: {output_path}")


if __name__ == "__main__":
    main()
