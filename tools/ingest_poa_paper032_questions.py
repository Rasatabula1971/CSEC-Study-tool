"""
tools/ingest_poa_paper032_questions.py
=========================================
PHASE: build

Stage 4 "Wire" stem extraction for Principles_of_Accounts Paper 032,
mirroring tools/ingest_poa_specimen_questions.py's role for Paper 02.

Source: the SAME "Specimen Papers" bundle Paper 02's stems came from
(`Official CXC Principles of Accounts Specimen Papers from Syllabus
Bundle.pdf`) -- Paper 032's real question paper sits later in that same
PDF, pages 42-49 (page 42 = cover/instructions, pages 43-49 = the case
study + ten numbered items, page 49 ends with "Total 40 marks"/"END OF
TEST"). Confirmed by direct read, not assumed.

Unlike Paper 02's lettered-part structure, Paper 032 is ONE continuous
case study (Thomas Timberland's restaurant) with ten flat numbered items.
Each item after the first builds on data introduced earlier in the case
study (the opening asset list, the transactions list, the end-of-month
expenses), so -- same principle as every other subject's stem work in this
pipeline -- each item's stem must be SELF-CONTAINED: it repeats the shared
case-study text plus whatever data block that specific item needs, rather
than assuming the student has independently read the whole paper in order.
All text is copied verbatim from the source PDF; nothing is paraphrased or
invented.

Only items with a real locked mark_points row need a stem (items 1-6 and 8
-- 7, 9, and 10 were excluded at Stage 3 for having no matching objective,
see KNOWN_CONTENT_GAPS.md, so there is nothing for their question_id to
grade against even if a stem existed).

Writes a REVIEWABLE CSV only -- no chunks, no documents. Locking is a
separate, later step (tools/lock_poa_paper032_stems.py).

Usage:
    python tools/ingest_poa_paper032_questions.py
    python tools/ingest_poa_paper032_questions.py --dry-run
"""

import argparse
import csv
import os
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO_ROOT))

from dotenv import load_dotenv
load_dotenv(_REPO_ROOT / ".env")

PDF_PATH = (
    r"D:\GPT Folder CSEC\Organized_CSEC_2027\POA\Specimen Papers"
    r"\Official CXC Principles of Accounts Specimen Papers from Syllabus Bundle.pdf"
)

CSV_COLUMNS = ["question_id", "question_num", "question_part", "page", "stem_text", "verified"]

# ── Shared case-study blocks, transcribed verbatim from the source pages
#    (42-49), reused as prefixes so each item's stem is self-contained. ──────
CASE_STUDY_INTRO = (
    "Case Study\n"
    "Thomas Timberland inherited a small restaurant – ‘The Junction’ – along with a sum "
    "of money from his Aunt Joan Smart. On January 1, 2016, he invested some of his savings "
    "to expand the operations of the restaurant.\n"
    "The assets of the business as at January 1, 2016 were:\n"
    "Stoves $1,500\n"
    "Tables $850\n"
    "Chairs $720\n"
    "Pots and pans $475\n"
    "Refrigerator $2,500\n"
    "Freezer $1,200\n"
    "Cutlery $600\n"
    "Cash at Bank $5,500\n"
    "Cash in Hand $1,400"
)

TRANSACTIONS_JAN_1_14 = (
    "The following transactions took place during the first two weeks of January:\n"
    "January 6 Bought chicken and lamb $3,750; Bought rice $1,900\n"
    "January 7 Withdrew $2,000 from the bank for business use\n"
    "January 8 Bought pasta products $780\n"
    "January 9 Sold 20 lunches to Harry Smith at $18 each for cash\n"
    "January 11 Purchased peas $150; Purchased seasonings $175; Purchased drinks $1,200; "
    "Purchased vegetables $600\n"
    "January 12 Returned unsuitable vegetables $60\n"
    "January 14 Obtained a loan from Overland Credit Union and received a cheque for $5,000\n"
    "All payments which were less than $200 were paid in cash."
)

END_OF_MONTH_EXPENSES = (
    "At the end of the month it was observed that the business had incurred the following "
    "expenses:\n"
    "Electricity $1,240\n"
    "Cooking gas $1,180\n"
    "Wages $2,720\n"
    "Transportation $175\n"
    "Telephone $45\n"
    "The business also bought a new food processor on credit from Courts Ltd. for $1,200. "
    "Revenue earned from sales for the period was $20,000. The value of closing stock was $650."
)


def _join(*parts: str) -> str:
    return "\n\n".join(p.strip() for p in parts if p and p.strip())


# ── Per-item stem definitions. page = the item's own instruction line's
#    page (matching the convention every other subject's multi-source-page
#    stems use: the page where the combined answer space begins / the
#    item's own prompt sits). ──────────────────────────────────────────────
ITEMS = {
    1: {
        "page": 43,
        "prompt": "1. What type of business entity is Thomas Timberland about to operate? "
                  "(1 mark)",
        "context": [CASE_STUDY_INTRO],
    },
    2: {
        "page": 43,
        "prompt": "2. List TWO features of this type of business entity. (2 marks)",
        "context": [CASE_STUDY_INTRO],
    },
    3: {
        "page": 44,
        "prompt": "3. Determine the opening capital of this business. (1 mark)",
        "context": [CASE_STUDY_INTRO],
    },
    4: {
        "page": 44,
        "prompt": "4. Prepare Thomas Timberland's opening journal entry. (6 marks)",
        "context": [CASE_STUDY_INTRO],
    },
    5: {
        "page": 45,
        "prompt": "5. What is the value of his current assets? (1 mark)",
        "context": [CASE_STUDY_INTRO],
    },
    6: {
        "page": 45,
        "prompt": "6. Using the table below, prepare and balance the two-column cash book "
                  "for the first two weeks of January. (10 marks)",
        "context": [CASE_STUDY_INTRO, TRANSACTIONS_JAN_1_14],
    },
    8: {
        "page": 48,
        "prompt": "8. Prepare the Trading and Profit and Loss Account for the period ended "
                  "January 31, 2016. (13 marks)",
        "context": [CASE_STUDY_INTRO, TRANSACTIONS_JAN_1_14, END_OF_MONTH_EXPENSES],
    },
}
# Note on item 6's prompt: the source literally reads "Using the table on page 7,
# prepare..." -- "page 7" refers to a blank cash-book column-header template on
# the ORIGINAL exam booklet's own page 7, which has no equivalent in this
# system (no page numbering, no printed answer template). Reworded to "the
# table below" (referring to the transactions list this stem already includes)
# rather than leaving a dangling reference to a page that doesn't exist here --
# the underlying instruction and gradeable content are unchanged, only the
# pointer to a booklet page number was adjusted for this platform.


def build_rows() -> list[dict]:
    rows = []
    for item_num in sorted(ITEMS):
        item = ITEMS[item_num]
        stem_text = _join(*item["context"], item["prompt"])
        rows.append({
            "question_id":   f"POA-qb{item_num}v1-stem",
            "question_num":  str(item_num),
            "question_part": "",
            "page":          str(item["page"]),
            "stem_text":     stem_text,
            "verified":      "0",
        })
    return rows


def write_review_csv(rows: list[dict], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Build Principles_of_Accounts Paper 032's reviewable stem CSV "
                     "(pages 42-49 of the Specimen Papers bundle). Writes nothing "
                     "to the database."
    )
    ap.add_argument("--dry-run", action="store_true",
                     help="Print a summary but do not write the CSV")
    args = ap.parse_args()

    if not Path(PDF_PATH).exists():
        sys.exit(f"ERROR: PDF not found: {PDF_PATH!r}")

    rows = build_rows()
    print(f"Built {len(rows)} stem rows for items: {sorted(ITEMS)}")
    for r in rows:
        print(f"  {r['question_id']}  page {r['page']}  ({len(r['stem_text'])} chars)")

    if args.dry_run:
        print("\n[dry-run] CSV not written.")
        return

    reports_root = os.getenv("REPORTS_ROOT")
    if not reports_root:
        sys.exit("ERROR: REPORTS_ROOT not set in .env")

    output_path = Path(reports_root) / "Principles_of_Accounts_paper_032_stems_review.csv"
    write_review_csv(rows, output_path)
    print(f"\nCSV written: {output_path}")


if __name__ == "__main__":
    main()
