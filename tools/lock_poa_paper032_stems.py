"""
tools/lock_poa_paper032_stems.py
==================================
PHASE: build

Stage 4 "Wire" lock step for Principles_of_Accounts Paper 032, mirroring
tools/lock_poa_specimen_stems.py (Paper 02's stem lock).

tools/ingest_poa_paper032_questions.py extracted the REAL, page-tagged
Paper 032 question text (pages 42-49 of the Specimen Papers bundle -- the
SAME PDF Paper 02's stems came from, just a later page range for a
different paper) into a reviewable CSV
(04_REPORTS/Principles_of_Accounts_paper_032_stems_review.csv).

A SEPARATE documents row is created for Paper 032 (distinct doc_id from
Paper 02's, even though both share the same source_file) -- same pattern
Economics used for its two distinct embedded specimens (2016 vs. 2005):
different paper/content, same underlying PDF, own documents row so
`documents.paper` accurately labels each paper's stems rather than one
paper's chunks inheriting the other's metadata.

Only 7 of Paper 032's 10 items have a locked mark_points row (items 7, 9,
10 were excluded at Stage 3 for having no matching objective) -- exactly 7
rows are expected in the CSV, matching exactly 7 locked question_ids; the
Rule 1 objective-existence check and this row-count both come from
mark_points, so nothing here can invent gradeable content the lock step
didn't already establish.

Guards (same discipline as every other subject's stem lock script):
  - Refuses to run if any row has verified != 1.
  - Refuses to run if any row has a blank or non-integer page value
    (Rule 2 -- every row served to the student must cite a real source page).

Usage:
    python tools/lock_poa_paper032_stems.py
    python tools/lock_poa_paper032_stems.py --dry-run
    python tools/lock_poa_paper032_stems.py --csv-path <override path>
"""

import argparse
import csv
import hashlib
import os
import sqlite3
import sys
from pathlib import Path

from dotenv import load_dotenv

_REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO_ROOT))
load_dotenv(_REPO_ROOT / ".env")

from backend.app import open_db, apply_runtime_migrations
from backend.db.backup import backup_first

SUBJECT_ID = "Principles_of_Accounts"
CSV_NAME = "Principles_of_Accounts_paper_032_stems_review.csv"

CONTENT_TYPE = "specimen"
PAPER = "Specimen Paper 032"
YEAR = 2017
SOURCE_FILE = (
    r"D:\GPT Folder CSEC\Organized_CSEC_2027\POA\Specimen Papers"
    r"\Official CXC Principles of Accounts Specimen Papers from Syllabus Bundle.pdf"
)


# ── helpers ────────────────────────────────────────────────────────────────────

def _fld(r: dict, k: str) -> str:
    return (r.get(k) or "").strip()


def _describe(r: dict) -> str:
    return (
        f"{_fld(r, 'question_id')!r}  page={_fld(r, 'page')!r}  "
        f"verified={_fld(r, 'verified')!r}  | {_fld(r, 'stem_text')[:60]!r}"
    )


# ── guards ─────────────────────────────────────────────────────────────────────

def check_unverified_rows(rows: list) -> list:
    return [r for r in rows if _fld(r, "verified") != "1"]


def check_bad_page_rows(rows: list) -> list:
    return [r for r in rows if not _fld(r, "page").isdigit()]


# ── documents row (own row, distinct from Paper 02's specimen doc) ──────────

def _doc_id_for_specimen() -> str:
    key = f"{SUBJECT_ID}:{CONTENT_TYPE}:{SOURCE_FILE}:poa-specimen-paper-032"
    return f"specimen-{hashlib.sha1(key.encode()).hexdigest()[:12]}"


def _content_hash_for_specimen() -> str:
    key = f"poa-specimen-paper-032-stems-{SOURCE_FILE}"
    return hashlib.sha256(key.encode()).hexdigest()


def _ensure_specimen_doc_id(db: sqlite3.Connection, dry_run: bool = False) -> str:
    """Return the Paper 032 specimen documents.doc_id, creating the row if
    absent. Idempotent -- checks by content_hash, not just by minted doc_id.
    Matched by PAPER (not just subject+content_type) so this never picks up
    Paper 02's specimen document row -- both share subject_id='Principles_
    of_Accounts' and content_type='specimen'."""
    existing = db.execute(
        "SELECT doc_id FROM documents WHERE subject_id = ? AND content_type = ? AND paper = ? "
        "ORDER BY doc_id LIMIT 1",
        (SUBJECT_ID, CONTENT_TYPE, PAPER),
    ).fetchone()
    if existing:
        return existing["doc_id"]

    doc_id = _doc_id_for_specimen()
    content_hash = _content_hash_for_specimen()
    if dry_run:
        print(f"  [dry-run] Would create specimen document row: {doc_id!r}")
        return doc_id

    db.execute(
        """
        INSERT INTO documents
            (doc_id, subject_id, content_type, paper, year, source_file, content_hash)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (doc_id, SUBJECT_ID, CONTENT_TYPE, PAPER, YEAR, SOURCE_FILE, content_hash),
    )
    print(f"  Created specimen document: {doc_id!r}")
    return doc_id


# ── core logic (importable for tests) ─────────────────────────────────────────

def classify_rows(db: sqlite3.Connection, rows: list) -> dict:
    """Partition rows into 'update' / 'insert' groups. No 'rename' group --
    Paper 032 has no legacy fabricated-stem chunk_ids to reconcile."""
    update, insert = [], []
    for r in rows:
        chunk_id = _fld(r, "question_id")
        existing = db.execute(
            "SELECT 1 FROM chunks WHERE chunk_id = ?", (chunk_id,)
        ).fetchone()
        if existing:
            update.append((r, chunk_id))
        else:
            insert.append((r, None))
    return {"update": update, "insert": insert}


def _primary_objective_for_question(db: sqlite3.Connection, question_id: str) -> str | None:
    row = db.execute(
        "SELECT MIN(objective_id) AS obj FROM mark_points WHERE question_id = ?",
        (question_id,),
    ).fetchone()
    return row["obj"] if row and row["obj"] else None


def apply_changes(db: sqlite3.Connection, groups: dict) -> dict:
    counts = {"updated": 0, "inserted": 0, "skipped_no_objective": 0}

    for r, chunk_id in groups["update"]:
        page = int(_fld(r, "page"))
        text = _fld(r, "stem_text")
        db.execute(
            "UPDATE chunks SET page = ?, chunk_text = ? WHERE chunk_id = ?",
            (page, text, chunk_id),
        )
        counts["updated"] += 1

    if groups["insert"]:
        doc_id = _ensure_specimen_doc_id(db, dry_run=False)
        for r, _ in groups["insert"]:
            chunk_id = _fld(r, "question_id")
            num = _fld(r, "question_num")
            part = _fld(r, "question_part")
            question_num_full = f"{num}{part}" if part else num
            page = int(_fld(r, "page"))
            text = _fld(r, "stem_text")

            objective_id = _primary_objective_for_question(db, chunk_id)
            if not objective_id:
                print(f"  WARNING: no mark_points found for {chunk_id!r} -- skipping insert")
                counts["skipped_no_objective"] += 1
                continue

            db.execute(
                """
                INSERT INTO chunks
                    (doc_id, objective_id, subject_id, chunk_text, page,
                     question_num, chunk_id)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (doc_id, objective_id, SUBJECT_ID, text, page, question_num_full, chunk_id),
            )
            counts["inserted"] += 1

    db.commit()
    return counts


def run_live_verification(db: sqlite3.Connection, subject_id: str) -> dict:
    null_page_count = db.execute(
        """
        SELECT COUNT(*) FROM chunks
        WHERE  subject_id = ? AND chunk_id LIKE '%-stem' AND page IS NULL
        """,
        (subject_id,),
    ).fetchone()[0]

    picker_rows = db.execute(
        """
        SELECT mp.question_id            AS question_id,
               mp.objective_id           AS objective_id,
               c.chunk_text              AS question_text,
               c.question_num            AS question_num,
               d.paper                   AS paper,
               d.year                    AS year,
               COUNT(mp.mark_point_id)   AS marks
        FROM   mark_points mp
        JOIN   chunks c ON c.chunk_id = mp.question_id
        JOIN   documents d ON d.doc_id = c.doc_id
        WHERE  c.subject_id = ?
          AND  c.page IS NOT NULL
        GROUP  BY mp.question_id
        ORDER  BY d.year DESC, d.paper, mp.question_id
        """,
        (subject_id,),
    ).fetchall()

    return {
        "null_page_count": null_page_count,
        "picker_question_count": len(picker_rows),
    }


# ── CLI ────────────────────────────────────────────────────────────────────────

@backup_first("pre_lock_poa_paper032_stems")
def main() -> None:
    ap = argparse.ArgumentParser(
        description="Lock the reviewed POA Paper 032 stem CSV into chunks."
    )
    ap.add_argument("--dry-run", action="store_true",
                    help="Validate and preview without writing to the DB")
    ap.add_argument("--yes", action="store_true",
                    help="Skip the interactive confirmation prompt")
    ap.add_argument("--csv-path", default=None,
                    help="Override the review CSV path (default: "
                         "{REPORTS_ROOT}/Principles_of_Accounts_paper_032_stems_review.csv)")
    args = ap.parse_args()

    reports_root = os.getenv("REPORTS_ROOT")
    db_path = os.getenv("DB_PATH")
    if not args.csv_path and not reports_root:
        sys.exit("ERROR: REPORTS_ROOT not set in .env")
    if not db_path:
        sys.exit("ERROR: DB_PATH not set in .env")

    csv_path = Path(args.csv_path) if args.csv_path else Path(reports_root) / CSV_NAME
    if not csv_path.exists():
        sys.exit(
            f"ERROR: CSV not found: {csv_path}\n"
            "Run tools/ingest_poa_paper032_questions.py and review it first."
        )

    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))

    print(f"Read {len(rows)} rows from {csv_path.name}")

    unverified = check_unverified_rows(rows)
    if unverified:
        print(f"\nERROR: {len(unverified)} row(s) are not verified (verified != 1):")
        for r in unverified:
            print(f"  {_describe(r)}")
        sys.exit("Every row must be verified=1 before locking.")

    bad_pages = check_bad_page_rows(rows)
    if bad_pages:
        print(f"\nERROR: {len(bad_pages)} row(s) have a blank or non-integer page value:")
        for r in bad_pages:
            print(f"  {_describe(r)}")
        sys.exit("Populate a real integer source page for all rows before locking (Rule 2).")

    db = open_db(db_path)
    apply_runtime_migrations(db)

    try:
        groups = classify_rows(db, rows)

        print("\nPreview:")
        print(f"  UPDATE  ({len(groups['update'])} row(s)):")
        for r, chunk_id in groups["update"]:
            existing = db.execute(
                "SELECT page FROM chunks WHERE chunk_id = ?", (chunk_id,)
            ).fetchone()
            old_page = existing["page"] if existing else None
            print(f"    {chunk_id}  page {old_page!r} -> {_fld(r, 'page')}")

        print(f"  INSERT  ({len(groups['insert'])} row(s)):")
        for r, _ in groups["insert"]:
            print(f"    {_fld(r, 'question_id')}  page None -> {_fld(r, 'page')}")

        if groups["insert"]:
            print("\nSpecimen document:")
            _ensure_specimen_doc_id(db, dry_run=True)

        if args.dry_run:
            print("\n[dry-run] Validation + preview only. No DB changes.")
            return

        if not args.yes:
            answer = input("\nApply these changes? [y/N] ").strip().lower()
            if answer != "y":
                print("Aborted. No changes written.")
                return

        counts = apply_changes(db, groups)
        print(
            f"\nUpdated {counts['updated']}, inserted {counts['inserted']}, "
            f"skipped {counts['skipped_no_objective']} (no matching mark_points)."
        )

        print("\nLive verification:")
        verification = run_live_verification(db, SUBJECT_ID)
        print(f"  POA -stem chunks with page=NULL: {verification['null_page_count']}")
        print(f"  /api/questions/{{subject_id}} picker rows for POA: "
              f"{verification['picker_question_count']}")
        if verification["null_page_count"] != 0:
            print("  WARNING: expected zero -- some -stem chunks still have page=NULL.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
