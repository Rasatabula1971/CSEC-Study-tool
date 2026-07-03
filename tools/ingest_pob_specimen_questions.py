"""
tools/ingest_pob_specimen_questions.py
========================================
PHASE: build

Stage 4 "Wire" gap closer for Principles_of_Business, mirroring
tools/ingest_it_specimen_questions.py / ingest_econ_specimen_questions.py.

Source: same syllabus PDF the POB mark scheme was locked from
(mark_scheme_locks.source_pdf = ".../00_SYLLABUS/CSEC-Principles-of-
Business-Syllabus-.pdf", page_range "108-120"). The SPECIMEN QUESTION PAPER
for that same Paper 02 lives just before the mark scheme, on pages 90-102
(page 89 is the paper's own instructions -- excluded because it reuses the
same bare "N." numbering for instruction items 1-7, not questions; pages
103-107 are extra-space/candidate-receipt boilerplate).

Unlike IT and Economics, this source document mixes THREE different roman
sub-part conventions in the same paper (confirmed by direct inspection, not
assumed):
  1. Letter + roman + content all on one line: "(a)     (i)     Define..."
  2. Bare letter, then bare roman alone, then content on the next line
  3. Bare roman at the start of its own line, with content following on
     that SAME line: "(i)  Offer and acceptance"
_RE_ROMAN_ANY (below) is deliberately looser than IT/Econ's bare-line-only
pattern so it catches all three without a separate per-convention branch.

CRITICAL, evidence-grounded quirk: the ORIGINAL POB mark-scheme extraction
(this same session, MARK_SCHEME_BUILD_PLAN.md) sometimes merged two roman
sub-parts' mark points under the FIRST sub-part's question_id (e.g.
POB-qb1(a)(i)v1-stem's 9 mark_points are actually "(i) Define entrepreneur-
ship" (3 candidate definitions) PLUS "(ii) State FOUR reasons..." (6 reason
points) combined), while other question_ids kept a clean 1:1 split (e.g.
POB-qb5(a)(i)v1-stem / POB-qb5(a)(ii)v1-stem), and one (POB-qb3(a)(i)v1-stem)
actually only contains "(ii) Methods of retailing" content -- "(i) Market
structures" was never mapped (see KNOWN_CONTENT_GAPS.md's documented POB
Question 3(a)(i) gap). TARGET_UNIT_MAP below encodes exactly which real
unit(s) feed each of the 19 locked question_ids, verified by reading every
one of their mark_points.point_text rows against the real question paper --
never guessed or auto-merged.

Writes a REVIEWABLE CSV only -- no chunks, no documents. Locking is a
separate, later step (tools/lock_pob_specimen_stems.py).

Usage:
    python tools/ingest_pob_specimen_questions.py
    python tools/ingest_pob_specimen_questions.py --dry-run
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
    r"E:\CSEC_AI_STUDY_PARTNER\03_KNOWLEDGE_BASE\Principles_of_Business"
    r"\00_SYLLABUS\CSEC-Principles-of-Business-Syllabus-.pdf"
)
START_PAGE = 90
END_PAGE   = 102  # inclusive. Page 89 = Paper 02 instructions (excluded --
                  # reuses bare "N." numbering for instruction items 1-7, not
                  # questions). Pages 103+ = extra-space/candidate-receipt.

CSV_COLUMNS = ["question_id", "question_num", "question_part", "page", "stem_text", "verified"]

_TOP_LEVEL_LETTERS = {"a", "b", "c", "d"}

# ── Boilerplate stripping (repeated per-page exam-booklet header/footer) ─────
_BOILERPLATE_LINE_PATTERNS = [
    re.compile(r"^-\s*\d+\s*-$"),                      # page number, e.g. "- 4 -"
    re.compile(r"^GO ON TO THE NEXT PAGE$", re.IGNORECASE),
    re.compile(r"^01240020/SPEC 2019$"),
    # Page 102 splits the barcode marker across three separate lines
    # ("''*''Barcode" / "Area"*" Sequential" / "Bar Code") instead of the
    # single-line form every other page uses -- broadened past "Barcode
    # Area"/"Sequential Bar Code" to catch each fragment on its own line.
    re.compile(r"Barcode", re.IGNORECASE),
    re.compile(r"Sequential", re.IGNORECASE),
    re.compile(r"^Bar Code$", re.IGNORECASE),
    re.compile(r"^END OF TEST$", re.IGNORECASE),
    re.compile(r"^Answer ALL questions\.?$", re.IGNORECASE),
]
# Answer-ruling lines use EITHER literal dots or a run of Unicode ellipsis
# characters in this document -- both are exam-booklet writing space, not
# question content.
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


# ── Question / part boundary patterns ────────────────────────────────────────
# "N." starts a new question (1-5). NOT anchored to end-of-line -- Q3's "3."
# shares a line with "(a)" in this PDF's extraction ("3.  (a)  List THREE...").
_RE_QUESTION_NUM_LINE = re.compile(r"^\s*([1-5])\.\s*", re.MULTILINE)

# A roman numeral at the START of a line marks a sub-part, regardless of
# whether content follows on the same line (convention 3) or the label sits
# alone (convention 2) -- deliberately NOT anchored at end-of-line like
# IT/Econ's _RE_ROMAN_LINE, since this document mixes both. Convention 1
# (roman inline with the letter itself) is caught separately via _RE_PART's
# own inline-roman group before this pattern is ever consulted.
_RE_ROMAN_ANY = re.compile(r"^\s*\(([ivxlIVXL]+)\)\s*", re.MULTILINE)

_RE_TOTAL_MARKS = re.compile(r"Total\s+\d+\s+marks", re.IGNORECASE)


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
    """Return ordered [(roman, label_start, body_start), ...].

    An inline roman consumed by the letter match itself (convention 1) is
    listed first, with label_start == body_start == label_body_start (the
    match already consumed the label). Any further romans -- bare-alone
    (convention 2) or bare-with-inline-content (convention 3) -- are found
    via _RE_ROMAN_ANY scanning forward from label_body_start.
    """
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
        # Shared by every roman sub-part under this letter -- stored ONCE per
        # sub-unit's "prefix" so a multi-key merge (see TARGET_UNIT_MAP) can
        # use the first unit's prefix and just concatenate each "own" body,
        # instead of repeating "Question N." + the letter intro per sub-part.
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
# Every entry below was verified by reading the target question_id's actual
# mark_points.point_text rows against the real question paper -- see the
# module docstring. Concatenating >1 key means the mark scheme merged two
# roman sub-parts' content under one question_id; a single dropped-sibling
# key (3(a)(ii) alone, not 3(a)(i)) means the sibling's content was never
# mapped (documented content gap, not an extraction defect).
TARGET_UNIT_MAP: dict[str, list[str]] = {
    "POB-qb1(a)(i)v1-stem":  ["1(a)(i)", "1(a)(ii)"],
    "POB-qb1(b)v1-stem":     ["1(b)"],
    "POB-qb1(c)v1-stem":     ["1(c)"],
    "POB-qb1(d)v1-stem":     ["1(d)"],
    "POB-qb2(a)(i)v1-stem":  ["2(a)(i)", "2(a)(ii)"],
    "POB-qb2(b)(i)v1-stem":  ["2(b)(i)", "2(b)(ii)"],
    "POB-qb2(c)v1-stem":     ["2(c)"],
    "POB-qb3(a)(i)v1-stem":  ["3(a)(ii)"],  # (i) Market structures never mapped -- KNOWN_CONTENT_GAPS.md
    "POB-qb3(b)v1-stem":     ["3(b)"],
    "POB-qb3(c)v1-stem":     ["3(c)"],
    "POB-qb3(d)v1-stem":     ["3(d)"],
    "POB-qb4(a)v1-stem":     ["4(a)"],
    "POB-qb4(b)(i)v1-stem":  ["4(b)(i)", "4(b)(ii)"],
    "POB-qb4(c)(i)v1-stem":  ["4(c)(i)", "4(c)(ii)"],
    "POB-qb4(d)v1-stem":     ["4(d)"],
    "POB-qb5(a)(i)v1-stem":  ["5(a)(i)"],
    "POB-qb5(a)(ii)v1-stem": ["5(a)(ii)"],
    "POB-qb5(b)v1-stem":     ["5(b)"],
    "POB-qb5(c)v1-stem":     ["5(c)"],
}

_RE_QUESTION_ID = re.compile(r"^POB-qb(\d+)((?:\([a-z]+\))+)v(\d+)-stem$")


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
            print(f"  WARNING: {question_id!r} does not match the expected POB question_id "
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
    with open(output_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        w.writeheader()
        w.writerows(rows)


# ── CLI ────────────────────────────────────────────────────────────────────────
def main() -> None:
    ap = argparse.ArgumentParser(
        description="Extract the REAL POB specimen Paper 02 question paper "
                     "(pages 90-102) into a reviewable stem CSV. Writes nothing "
                     "to the database."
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

    if args.dry_run:
        print("\n[dry-run] CSV not written.")
        return

    reports_root = os.getenv("REPORTS_ROOT")
    if not reports_root:
        sys.exit("ERROR: REPORTS_ROOT not set in .env")

    output_path = Path(reports_root) / "Principles_of_Business_specimen_stems_review.csv"
    write_review_csv(rows, output_path)
    print(f"\nCSV written: {output_path}")


if __name__ == "__main__":
    main()
