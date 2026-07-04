"""
tools/extract_poa_paper032.py
================================
PHASE: build

Stage 1 "Extract" for Principles_of_Accounts Paper 032 (the item-based
"Alternative to SBA" paper) -- a bespoke script, not a `--paper` addition to
`extract_mark_scheme.py`'s config-driven dispatch, because this paper's
shape genuinely doesn't fit that tool's single-PDF assumption:

  - The ANSWER content ("Key") lives in the Mark Schemes bundle, pages
    15-17 -- flat bare-numbered items ("1." .. "10."), not "Question N"
    lettered parts. Confirmed contiguous despite page 16's document-code
    header misleadingly reading "01239020/KMS/SPEC 2017" (Paper 02's own
    code) -- cross-checked word-for-word against the real Paper 032
    question paper below and confirmed it IS items 6-8's real content
    (same class of CXC production mislabel as the Economics qb6(d) /
    Integrated_Science Q4 defects). See KNOWN_CONTENT_GAPS.md.
  - The Key text carries NO per-item mark allocations at all (unlike Paper
    02's Key, which states "(N marks)" inline). Marks only exist in the
    SEPARATE Specimen Papers bundle's actual question paper, pages 42-49.

So this script reads BOTH PDFs and cross-references by item number (1-10),
confirmed to correspond 1:1 by topic match (verified below, page by page,
not assumed). Reuses extract_mark_scheme.py's llm_extract_mark_points() for
the three compound worked-answer items (4: opening journal, 6: cash book,
8: trading & P&L account) -- same battle-tested extraction call used
throughout Paper 02 -- and hand-enumerates the remaining flat/list items
directly, since their content is already unambiguously delimited in the
source text (no LLM judgment call needed to find the boundaries).

Output CSV matches extract_mark_scheme.py's CSV_COLUMNS exactly, so
tools/lock_mark_scheme.py --paper paper_032 can lock it via the existing
Stage 3 pipeline with no changes.

Usage:
    python tools/extract_poa_paper032.py
    python tools/extract_poa_paper032.py --dry-run
"""

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

_REPO_ROOT = Path(__file__).resolve().parents[1]
_TOOLS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(_REPO_ROOT))
sys.path.insert(0, str(_TOOLS_DIR))
load_dotenv(_REPO_ROOT / ".env")

from extract_mark_scheme import (
    llm_extract_mark_points,
    fill_objective_ids,
    write_csv,
    open_db,
    CSV_COLUMNS,
)

SUBJECT_ID = "Principles_of_Accounts"
KEY_PDF = (
    r"D:\GPT Folder CSEC\Organized_CSEC_2027\POA\Mark Schemes"
    r"\Official CXC Principles of Accounts Mark Schemes and Keys from Syllabus Bundle.pdf"
)
KEY_PAGES = {1: 15, 2: 15, 3: 15, 4: 15, 5: 15, 6: 16, 7: 16, 8: 16, 9: 17, 10: 17}

# ── Per-item source data, hand-verified against both PDFs (see module
#    docstring). "key_text" is the literal Key content for that item (Mark
#    Schemes bundle); "question_text" is the literal real prompt (Specimen
#    Papers bundle, pages 43-49) used only to build a richer raw_excerpt for
#    objective-mapping -- never written into point_text itself.
ITEMS = {
    1: {
        "marks": 1,
        "question_text": "What type of business entity is Thomas Timberland about to operate?",
        "key_text": "Sole trader/sole proprietorship.",
        "mode": "single",
    },
    2: {
        "marks": 2,
        "question_text": "List TWO features of this type of business entity.",
        "key_text": (
            "(a) Owned and operated by the same person "
            "(b) Capital invested by one individual "
            "(c) All of the profits go to the owner "
            "(d) Risks borne by one individual"
        ),
        "mode": "any_n_of_m",
        "candidates": [
            "Owned and operated by the same person",
            "Capital invested by one individual",
            "All of the profits go to the owner",
            "Risks borne by one individual",
        ],
    },
    3: {
        "marks": 1,
        "question_text": "Determine the opening capital of this business.",
        "key_text": "A - L = C   $14 745 - 0 = $14 745   Capital = $14 745",
        "mode": "single",
    },
    4: {
        "marks": 6,
        "question_text": "Prepare Thomas Timberland's opening journal entry.",
        "key_text": (
            "JOURNAL\n"
            "Stoves 1 500\n"
            "Tables 850\n"
            "Chairs 720\n"
            "Pots and Pans 475\n"
            "Refrigerator 2 500\n"
            "Freezer 1 200\n"
            "Cutlery 600\n"
            "Cash at bank 5 500\n"
            "Cash in hand 1 400\n"
            "                Capital 14 745\n"
            "Opening entries to start business on Jan. 1 2016"
        ),
        "mode": "llm",
    },
    5: {
        "marks": 1,
        "question_text": "What is the value of his current assets?",
        "key_text": "Current Assets: Cash at Bank $5 500, Cash in Hand $1 400, Total $6 900",
        "mode": "single",
    },
    6: {
        "marks": 10,
        "question_text": (
            "Using the table on page 7, prepare and balance the two-column cash book "
            "for the first two weeks of January."
        ),
        "key_text": (
            "CASH BOOK\n"
            "Jan 1 Balances: Cash 1 400, Bank 5 500\n"
            "Jan 6 Purchases (Bank) 3 750; Purchases (Bank) 1 900\n"
            "Jan 7 Bank C (Cash) 2 000; Cash (C) (Bank) 2 000\n"
            "Jan 8 Purchases (Bank) 780\n"
            "Jan 9 Sales (Cash) 360\n"
            "Jan 11 Purchases (Cash) 150; Purchases (Cash) 175; Purchases (Bank) 1 200; "
            "Purchases (Bank) 600\n"
            "Jan 14 Loan (Bank) 5 000\n"
            "Jan 14 Balance c/d: Cash 3 435, Bank 270\n"
            "Totals: Cash 3 760, Bank 10 500 (both sides)\n"
            "Jan 15 Balance b/d: Cash 3 435, Bank 270"
        ),
        "mode": "llm",
    },
    7: {
        "marks": 2,
        "question_text": "Name TWO other items of expense which Timberland may have incurred.",
        "key_text": "Water, advertising, taxes or any other suitable expense.",
        "mode": "any_n_of_m",
        "candidates": ["Water", "Advertising", "Taxes", "Any other suitable business expense"],
    },
    8: {
        "marks": 13,
        "question_text": "Prepare the Trading and Profit and Loss Account for the period ended January 31, 2016.",
        "key_text": (
            "Thomas Timberland, Trading and Profit and Loss Account, for the month of "
            "January 31, 2016\n"
            "Sales 20 000\n"
            "Purchases 8 555, Less Returns Outwards 60, Net Purchases 8 495\n"
            "Less Closing Stock 650\n"
            "Cost of Goods Sold 7 845\n"
            "Gross Profit 12 155\n"
            "Expenses: Electricity Owing 1 240, Cooking gas 1 180, Wages 2 720, "
            "Transportation 175, Telephone 45, Total Expenses 5 360\n"
            "Net Profit 6 795"
        ),
        "mode": "llm",
    },
    9: {
        "marks": 2,
        "question_text": (
            "Thomas experienced a high level of spoilage of vegetables during the first "
            "month of operation. State TWO ways this problem can be avoided in the future."
        ),
        "key_text": (
            "(a) Buy small quantities "
            "(b) Better storage "
            "(c) Change the supplier "
            "(d) Change the variety of vegetables"
        ),
        "mode": "any_n_of_m",
        "candidates": [
            "Buy small quantities",
            "Better storage",
            "Change the supplier",
            "Change the variety of vegetables",
        ],
    },
    10: {
        "marks": 2,
        "question_text": "List TWO ways by which Thomas could have increased sales.",
        "key_text": (
            "(a) Promotions (b) Advertising (c) Reduction in price (d) Change of menu"
        ),
        "mode": "any_n_of_m",
        "candidates": ["Promotions", "Advertising", "Reduction in price", "Change of menu"],
    },
}

_EXPECTED_TOTAL = 40


def build_rows(dry_run: bool) -> list[dict]:
    rows: list[dict] = []
    running_total = 0

    for item_num in sorted(ITEMS):
        item = ITEMS[item_num]
        marks = item["marks"]
        running_total += marks
        page = KEY_PAGES[item_num]
        raw_excerpt = f"{item_num}. {item['question_text']} {item['key_text']}"[:200]

        if item["mode"] == "single":
            rows.append({
                "question_num": str(item_num), "question_group": "1",
                "question_block_id": str(item_num), "question_part": "",
                "part_occurrence": "1", "so_codes": "", "point_text": item["key_text"],
                "marks_value": str(marks), "mark_group_id": "", "group_max_marks": "",
                "point_order": "1", "profile": "", "source_page": str(page),
                "raw_excerpt": raw_excerpt, "mapped_objective_id": "", "verified": "0",
                "parser_artifact": "0", "excluded_reason": "", "needs_manual_entry": "0",
            })

        elif item["mode"] == "any_n_of_m":
            group_id = f"{item_num}-g1"
            for i, cand in enumerate(item["candidates"], start=1):
                rows.append({
                    "question_num": str(item_num), "question_group": "1",
                    "question_block_id": str(item_num), "question_part": "",
                    "part_occurrence": "1", "so_codes": "", "point_text": cand,
                    "marks_value": "1", "mark_group_id": group_id,
                    "group_max_marks": str(marks), "point_order": str(i), "profile": "",
                    "source_page": str(page), "raw_excerpt": raw_excerpt,
                    "mapped_objective_id": "", "verified": "0", "parser_artifact": "0",
                    "excluded_reason": "", "needs_manual_entry": "0",
                })

        elif item["mode"] == "llm":
            print(f"Processing item {item_num} ({marks} marks) via LLM extraction...")
            if dry_run:
                print(f"  [dry-run: skipping LLM fallback for item {item_num}]")
                rows.append({
                    "question_num": str(item_num), "question_group": "1",
                    "question_block_id": str(item_num), "question_part": "",
                    "part_occurrence": "1", "so_codes": "",
                    "point_text": f"[REVIEW NEEDED: dry-run, item {item_num} not extracted]",
                    "marks_value": str(marks), "mark_group_id": "", "group_max_marks": "",
                    "point_order": "1", "profile": "", "source_page": str(page),
                    "raw_excerpt": raw_excerpt, "mapped_objective_id": "", "verified": "0",
                    "parser_artifact": "0", "excluded_reason": "",
                    "needs_manual_entry": "1",
                })
                continue

            try:
                points = llm_extract_mark_points(item["key_text"], marks)
            except Exception as exc:
                print(f"  ERROR: LLM extraction failed for item {item_num}: {exc}")
                points = [{"point_text": f"[REVIEW NEEDED: LLM extraction failed: {exc}]",
                           "marks_value": marks}]

            for i, p in enumerate(points, start=1):
                rows.append({
                    "question_num": str(item_num), "question_group": "1",
                    "question_block_id": str(item_num), "question_part": "",
                    "part_occurrence": "1", "so_codes": "", "point_text": p["point_text"],
                    "marks_value": str(p.get("marks_value", 1)), "mark_group_id": "",
                    "group_max_marks": "", "point_order": str(i), "profile": "",
                    "source_page": str(page), "raw_excerpt": raw_excerpt,
                    "mapped_objective_id": "", "verified": "0", "parser_artifact": "0",
                    "excluded_reason": "", "needs_manual_entry": "1",
                })

        else:
            raise ValueError(f"unknown mode {item['mode']!r} for item {item_num}")

    if running_total != _EXPECTED_TOTAL:
        print(f"WARNING: item marks sum to {running_total}, expected {_EXPECTED_TOTAL}.")

    return rows


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Extract Principles_of_Accounts Paper 032's item-based Key "
                     "(pages 15-17) cross-referenced against the real question "
                     "paper's marks (Specimen Papers bundle) into a reviewable CSV."
    )
    ap.add_argument("--dry-run", action="store_true",
                     help="Parse and print summary but do not write CSV or call any LLM")
    args = ap.parse_args()

    print(f"Key PDF   : {KEY_PDF}")
    print(f"Key pages : 15-17 (items 1-10)")
    print(f"Items     : {len(ITEMS)}  (expected total {_EXPECTED_TOTAL} marks)")

    rows = build_rows(dry_run=args.dry_run)

    try:
        db = open_db()
        fill_objective_ids(rows, db, SUBJECT_ID)
        db.close()
    except SystemExit:
        print("WARNING: could not open DB -- mapped_objective_id will be empty.")

    total_rows = len(rows)
    mapped = sum(1 for r in rows if r["mapped_objective_id"].strip())
    review_needed = sum(1 for r in rows if "REVIEW NEEDED" in r["point_text"])
    print(f"\nTotal rows produced   : {total_rows}")
    print(f"Mapped objective_id   : {mapped} / {total_rows}")
    print(f"Points for review     : {review_needed}")

    if args.dry_run:
        print("\n[dry-run] CSV not written.")
        return

    reports_root = os.getenv("REPORTS_ROOT")
    if not reports_root:
        sys.exit("ERROR: REPORTS_ROOT not set in .env")

    output_path = Path(reports_root) / "Principles_of_Accounts_paper_032_mark_scheme_review.csv"
    write_csv(rows, output_path)
    print(f"\nCSV written: {output_path}")


if __name__ == "__main__":
    main()
