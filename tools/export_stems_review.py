"""
tools/export_stems_review.py
=============================
PHASE: build

Converts a {subject}_specimen_stems_review.csv (produced by
tools/ingest_<subject>_specimen_questions.py) into a well-formatted Excel
workbook for manual Stage 2 verification -- mirrors export_mark_scheme_
review.py's role for the mark-scheme CSVs, but tuned for this file's
simpler 6-column shape (question_id, question_num, question_part, page,
stem_text, verified).

This is a READING/reviewing convenience only. The CSV remains the single
source of truth that tools/lock_<subject>_specimen_stems.py reads from --
edits made in this workbook must be saved back to the CSV (or communicated)
before locking, same discipline as the mark-scheme Excel export.

Usage:
    python tools/export_stems_review.py --subject Integrated_Science
"""

import argparse
import csv
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(dotenv_path=Path(__file__).resolve().parents[1] / ".env")

try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
except ImportError:
    sys.exit("ERROR: openpyxl not installed. Run: pip install openpyxl")


FILL_HEADER   = PatternFill("solid", fgColor="2E75B6")
FILL_YELLOW   = PatternFill("solid", fgColor="FFFF99")   # verified=0, needs a read
FILL_GREEN    = PatternFill("solid", fgColor="C6E0B4")   # verified=1, done
HEADER_FONT   = Font(bold=True, color="FFFFFF", size=11)
WRAP_ALIGN    = Alignment(wrap_text=True, vertical="top", horizontal="left")
CENTER_ALIGN  = Alignment(vertical="top", horizontal="center")

# Generous widths + real row heights are the whole point of this export --
# a raw CSV opened in Excel has no stored column-width/wrap metadata at all,
# so every column renders at a cramped Excel default and long stem_text
# looks squeezed into one narrow sliver regardless of its real content.
COLUMN_WIDTHS = {
    "question_id":   26,
    "question_num":  12,
    "question_part": 14,
    "page":          8,
    "stem_text":     90,
    "verified":      10,
}
ROW_HEIGHT = 90  # points -- tall enough for a multi-line stem_text to read comfortably


def export(subject: str, reports_root: str, paper: str | None = None) -> Path:
    # Multi-paper subjects (e.g. Principles_of_Accounts' Paper 032, whose
    # stems come from a distinct ingest script/CSV than its Paper 02 stems)
    # use a "{subject}_{paper}_stems_review.csv" filename instead of the
    # single-paper "{subject}_specimen_stems_review.csv" convention --
    # mirrors export_mark_scheme_review.py's --paper handling.
    csv_name  = f"{subject}_{paper}_stems_review.csv" if paper else f"{subject}_specimen_stems_review.csv"
    xlsx_name = f"{subject}_{paper}_stems_review.xlsx" if paper else f"{subject}_specimen_stems_review.xlsx"
    csv_path  = Path(reports_root) / csv_name
    xlsx_path = Path(reports_root) / xlsx_name

    if not csv_path.exists():
        sys.exit(f"ERROR: CSV not found: {csv_path}\nRun ingest_<subject>_specimen_questions.py first.")

    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        cols = reader.fieldnames or []

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Stems Review"

    ws.append(cols)
    for cell in ws[1]:
        cell.font = HEADER_FONT
        cell.fill = FILL_HEADER
        cell.alignment = CENTER_ALIGN
    ws.freeze_panes = "A2"
    ws.row_dimensions[1].height = 22

    for row_dict in rows:
        ws.append([row_dict.get(c, "") for c in cols])
        excel_row = ws.max_row
        ws.row_dimensions[excel_row].height = ROW_HEIGHT

        verified = (row_dict.get("verified") or "").strip()
        fill = FILL_GREEN if verified == "1" else FILL_YELLOW

        for col_idx, col_name in enumerate(cols, 1):
            cell = ws.cell(row=excel_row, column=col_idx)
            cell.alignment = WRAP_ALIGN if col_name == "stem_text" else CENTER_ALIGN
            if col_name == "verified":
                cell.fill = fill

    for col_idx, col_name in enumerate(cols, 1):
        ws.column_dimensions[get_column_letter(col_idx)].width = COLUMN_WIDTHS.get(col_name, 18)

    wb.save(xlsx_path)
    return xlsx_path


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Export a specimen-stems review CSV to a well-formatted Excel workbook."
    )
    ap.add_argument("--subject", required=True, help="Subject ID (e.g. Integrated_Science)")
    ap.add_argument("--paper", default=None,
                    help="Paper key suffix for multi-paper subjects (e.g. paper_032), "
                         "matching ingest_<subject>_<paper>_questions.py's naming. "
                         "Omit for single-paper subjects.")
    args = ap.parse_args()

    reports_root = os.getenv("REPORTS_ROOT")
    if not reports_root:
        sys.exit("ERROR: REPORTS_ROOT not set in .env")

    out = export(args.subject, reports_root, paper=args.paper)
    print(f"Excel written: {out}")


if __name__ == "__main__":
    main()
