"""
tools/export_mark_scheme_review.py
====================================
PHASE: build

Converts the {subject}_mark_scheme_review.csv produced by extract_mark_scheme.py
into a formatted Excel workbook for manual verification.

Usage:
    python tools/export_mark_scheme_review.py --subject Economics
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
    from openpyxl.styles import (
        Font, PatternFill, Alignment, Border, Side,
    )
    from openpyxl.utils import get_column_letter
except ImportError:
    sys.exit("ERROR: openpyxl not installed. Run: pip install openpyxl")


# Conditional-format fill colours — priority order documented alongside each:
FILL_RED    = PatternFill("solid", fgColor="FF9999")   # parser_artifact=1  (excluded by design, not a gap)
FILL_ORANGE = PatternFill("solid", fgColor="FFB366")   # needs_manual_entry=1 or [REVIEW NEEDED:]
FILL_MAROON = PatternFill("solid", fgColor="C00000")   # genuine unmapped gap (empty mapped_objective_id, not artifact, not manual)
FILL_YELLOW = PatternFill("solid", fgColor="FFFF99")   # verified=0 (routine unverified row)
FILL_HEADER = PatternFill("solid", fgColor="2E75B6")   # header row

HEADER_FONT  = Font(bold=True, color="FFFFFF")
MAROON_FONT  = Font(color="FFFFFF")                    # white text on dark-red background
WRAP_ALIGN   = Alignment(wrap_text=True, vertical="top")
WRAP_ALIGN_CENTERED = Alignment(wrap_text=True, vertical="center")

# A thick bottom border after each question's LAST row -- the visual
# separator between one question (which may span several rows, one per
# accepted candidate answer under an "any N of M" mark_group_id cap) and the
# next. Without this, e.g. 4 candidate-answer rows for one "list TWO of the
# following" question look identical to 4 separate duplicate questions when
# skimming the sheet -- confirmed a real point of confusion during the POA
# Paper 032 review.
_GROUP_BORDER = Border(bottom=Side(style="medium"))

# Columns that describe the QUESTION itself (identical across every
# candidate-answer row in an "any N of M" group) rather than one specific
# point -- these get merged into a single cell spanning the group so the
# sheet reads as "one question, several accepted answers" instead of
# repeating the same question metadata on every row.
_GROUP_IDENTITY_COLS = {
    "question_num", "question_group", "question_block_id",
    "question_part", "part_occurrence", "so_codes", "profile",
    "source_page", "raw_excerpt",
}


def export(subject: str, reports_root: str, paper: str | None = None) -> Path:
    csv_name  = f"{subject}_{paper}_mark_scheme_review.csv" if paper else f"{subject}_mark_scheme_review.csv"
    xlsx_name = f"{subject}_{paper}_mark_scheme_review.xlsx" if paper else f"{subject}_mark_scheme_review.xlsx"
    csv_path  = Path(reports_root) / csv_name
    xlsx_path = Path(reports_root) / xlsx_name

    if not csv_path.exists():
        sys.exit(f"ERROR: CSV not found: {csv_path}\nRun extract_mark_scheme.py first.")

    # utf-8-sig strips a leading BOM if present (Excel-round-tripped CSVs
    # carry one so Excel auto-detects UTF-8 instead of misreading non-ASCII
    # bytes as the system codepage) and is identical to utf-8 when absent.
    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        rows   = list(reader)
        cols   = reader.fieldnames or []

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = subject[:31]  # Excel sheet name limit

    # ── Header row ───────────────────────────────────────────────────────────
    ws.append(cols)
    for cell in ws[1]:
        cell.font      = HEADER_FONT
        cell.fill      = FILL_HEADER
        cell.alignment = WRAP_ALIGN

    ws.freeze_panes = "A2"

    # ── Data rows ────────────────────────────────────────────────────────────
    for row_dict in rows:
        row_values = [row_dict.get(c, "") for c in cols]
        ws.append(row_values)

        excel_row = ws.max_row
        point_text      = row_dict.get("point_text", "")
        verified        = str(row_dict.get("verified", "0")).strip()
        mapped_obj      = str(row_dict.get("mapped_objective_id", "")).strip()
        parser_artifact = str(row_dict.get("parser_artifact", "0")).strip()
        needs_manual    = str(row_dict.get("needs_manual_entry", "0")).strip()

        # Priority: artifact > manual/incomplete > genuine gap > unverified
        if parser_artifact == "1":
            fill     = FILL_RED     # intentional exclusion, not a content gap
            row_font = None
        elif needs_manual == "1" or "[REVIEW NEEDED:" in point_text:
            fill     = FILL_ORANGE  # requires manual entry against source PDF
            row_font = None
        elif not mapped_obj:
            fill     = FILL_MAROON  # genuine unmapped gap — needs investigation
            row_font = MAROON_FONT
        elif verified == "0":
            fill     = FILL_YELLOW  # unverified but mapped
            row_font = None
        else:
            fill     = None
            row_font = None

        if fill:
            for cell in ws[excel_row]:
                cell.fill = fill
                if row_font:
                    cell.font = row_font

        # Wrap text on all cells
        for cell in ws[excel_row]:
            cell.alignment = WRAP_ALIGN

    # ── Group consecutive rows belonging to the same question ───────────────
    # A question with several candidate-answer rows (an "any N of M" capped
    # group) repeats identical question_num/question_part/source_page/
    # raw_excerpt on every row -- merging those columns across the group and
    # drawing a separator line after the group's last row makes the sheet
    # read as "one question, several accepted answers" rather than looking
    # like the same question duplicated N times.
    col_index = {name: i + 1 for i, name in enumerate(cols)}
    identity_cols = [c for c in _GROUP_IDENTITY_COLS if c in col_index]

    def _group_key(row_dict: dict) -> tuple:
        return tuple(row_dict.get(c, "") for c in
                     ("question_num", "question_block_id", "question_part", "part_occurrence"))

    group_start = 2  # first data row (row 1 is the header)
    for i in range(1, len(rows) + 1):
        is_last_row = i == len(rows)
        same_group = (not is_last_row) and _group_key(rows[i]) == _group_key(rows[i - 1])
        if same_group:
            continue

        group_end = i + 1  # +1 for the header offset -- this is the last excel row of the group

        # Merge identity columns only when the group spans more than one row
        # -- a single-row "question" has nothing to merge, but still gets
        # the separator border below like every other group.
        if group_end > group_start:
            for col_name in identity_cols:
                c = col_index[col_name]
                ws.merge_cells(start_row=group_start, start_column=c,
                                end_row=group_end, end_column=c)
                ws.cell(row=group_start, column=c).alignment = WRAP_ALIGN_CENTERED

        # Every question group -- single-row or multi-row -- gets a bottom
        # border on its last row, so the visual separation is consistent
        # throughout the sheet rather than only appearing for capped groups.
        for c in range(1, len(cols) + 1):
            ws.cell(row=group_end, column=c).border = _GROUP_BORDER

        group_start = group_end + 1

    # ── Column widths ────────────────────────────────────────────────────────
    col_widths = {
        "question_num":       10,
        "question_part":      14,
        "so_codes":           14,
        "point_text":         60,
        "marks_value":        12,
        "point_order":        12,
        "profile":            10,
        "source_page":        12,
        "raw_excerpt":        50,
        "mapped_objective_id": 24,
        "verified":           10,
    }
    for col_idx, col_name in enumerate(cols, 1):
        width = col_widths.get(col_name, 18)
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    wb.save(xlsx_path)
    return xlsx_path


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Export mark-scheme review CSV to formatted Excel."
    )
    ap.add_argument("--subject", required=True, help="Subject ID (e.g. Economics)")
    ap.add_argument("--paper", default=None,
                    help="Paper key suffix for multi-paper subjects (e.g. paper_02), "
                         "matching extract_mark_scheme.py's --paper convention. "
                         "Omit for single-paper subjects.")
    args = ap.parse_args()

    reports_root = os.getenv("REPORTS_ROOT")
    if not reports_root:
        sys.exit("ERROR: REPORTS_ROOT not set in .env")

    out = export(args.subject, reports_root, paper=args.paper)
    print(f"Excel written: {out}")


if __name__ == "__main__":
    main()
