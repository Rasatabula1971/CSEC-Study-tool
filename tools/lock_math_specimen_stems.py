"""
tools/lock_math_specimen_stems.py
====================================
PHASE: build

Stage 4 "Wire" lock step for Mathematics, mirroring
tools/lock_poa_specimen_stems.py.

tools/ingest_math_specimen_questions.py hand-transcribed the REAL,
page-tagged specimen Paper 02 question text (pages 33-60 of the SEPARATE
Specimen Papers bundle PDF -- NOT the Mark Schemes bundle the mark scheme
itself was locked from) for the 10 question_ids confirmed fully
self-contained in text, into a reviewable CSV
(04_REPORTS/Mathematics_specimen_stems_review.csv). The other 11 locked
question_ids depend on a diagram or a physical drawing/construction task
this codebase has no way to serve during a quiz -- deferred, see
KNOWN_CONTENT_GAPS.md's "Mathematics" section.

Mathematics has NO existing content_type='specimen' documents row --
creates one itself, same deterministic-hash minting pattern as
lock_poa_specimen_stems.py's _doc_id_for_specimen() /
_content_hash_for_specimen().

Every one of Mathematics' 10 wired question_ids currently has zero
matching chunk, so every CSV row is a fresh INSERT (no update/rename cases).

Guards (same discipline as the IT/Econ/POB/POA lock scripts):
  - Refuses to run if any row has verified != 1.
  - Refuses to run if any row has a blank or non-integer page value
    (Rule 2 -- every row served to the student must cite a real source page).

Usage:
    python tools/lock_math_specimen_stems.py
    python tools/lock_math_specimen_stems.py --dry-run
    python tools/lock_math_specimen_stems.py --csv-path <override path>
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

SUBJECT_ID = "Mathematics"
CSV_NAME = "Mathematics_specimen_stems_review.csv"

CONTENT_TYPE = "specimen"
PAPER = "Specimen Paper 02"
YEAR = 2025
SOURCE_FILE = (
    r"D:\GPT Folder CSEC\Organized_CSEC_2027\Mathematics\Specimen Papers"
    r"\Official CXC Mathematics Specimen Papers from Syllabus Bundle.pdf"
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


def check_missing_image_files(rows: list) -> list:
    """Rows with a non-empty image_path whose file doesn't exist on the SSD.

    Rule 2 applies to images the same way it applies to page numbers: a row
    citing an image that isn't actually there must be refused before any
    write, not silently served as a 404 at request time."""
    return [r for r in rows if _fld(r, "image_path") and not Path(_fld(r, "image_path")).exists()]


# ── documents row (Mathematics has no existing specimen document) ───────────

def _doc_id_for_specimen() -> str:
    key = f"{SUBJECT_ID}:{CONTENT_TYPE}:{SOURCE_FILE}:math-specimen-paper-02"
    return f"specimen-{hashlib.sha1(key.encode()).hexdigest()[:12]}"


def _content_hash_for_specimen() -> str:
    key = f"math-specimen-paper-02-stems-{SOURCE_FILE}"
    return hashlib.sha256(key.encode()).hexdigest()


def _ensure_specimen_doc_id(db: sqlite3.Connection, dry_run: bool = False) -> str:
    """Return the specimen documents.doc_id, creating the row if absent.
    Idempotent -- checks by content_hash, not just by minted doc_id.

    Backfills paper/year on an EXISTING row if they're NULL -- confirmed
    necessary, not hypothetical: Mathematics' specimen document already
    existed from an earlier, unrelated generic ingestion pass with
    paper=NULL/year=NULL, and GET /api/filters explicitly requires
    d.paper IS NOT NULL, so the quiz page's Paper dropdown silently never
    populated for Mathematics until this ran, even though 18 questions
    were correctly locked and gradeable via a direct query. Same root
    cause the Principles_of_Accounts build hit (a cosmetic gap there,
    since nothing depended on it) -- here it's an actual blocker."""
    existing = db.execute(
        "SELECT doc_id, paper, year FROM documents WHERE subject_id = ? AND content_type = ? "
        "ORDER BY doc_id LIMIT 1",
        (SUBJECT_ID, CONTENT_TYPE),
    ).fetchone()
    if existing:
        if existing["paper"] is None or existing["year"] is None:
            if not dry_run:
                db.execute(
                    "UPDATE documents SET paper = ?, year = ? WHERE doc_id = ?",
                    (PAPER, YEAR, existing["doc_id"]),
                )
                print(f"  Backfilled paper/year on existing specimen document: {existing['doc_id']!r}")
            else:
                print(f"  [dry-run] Would backfill paper/year on {existing['doc_id']!r}")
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
    Mathematics has no legacy fabricated-stem chunk_ids to reconcile."""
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


def _upsert_question_image(db: sqlite3.Connection, chunk_id: str, image_path: str, page: int) -> None:
    """INSERT OR REPLACE a question_images row (see m024) -- idempotent on
    chunk_id, the table's primary key, so re-running this script after an
    image is re-cropped/replaced updates in place rather than erroring."""
    db.execute(
        """
        INSERT OR REPLACE INTO question_images
            (chunk_id, subject_id, image_path, source_page)
        VALUES (?, ?, ?, ?)
        """,
        (chunk_id, SUBJECT_ID, image_path, page),
    )


def apply_changes(db: sqlite3.Connection, groups: dict) -> dict:
    counts = {"updated": 0, "inserted": 0, "skipped_no_objective": 0, "images": 0}

    for r, chunk_id in groups["update"]:
        page = int(_fld(r, "page"))
        text = _fld(r, "stem_text")
        db.execute(
            "UPDATE chunks SET page = ?, chunk_text = ? WHERE chunk_id = ?",
            (page, text, chunk_id),
        )
        counts["updated"] += 1
        image_path = _fld(r, "image_path")
        if image_path:
            _upsert_question_image(db, chunk_id, image_path, page)
            counts["images"] += 1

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
            image_path = _fld(r, "image_path")
            if image_path:
                _upsert_question_image(db, chunk_id, image_path, page)
                counts["images"] += 1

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

@backup_first("pre_lock_math_specimen_stems")
def main() -> None:
    ap = argparse.ArgumentParser(
        description="Lock the reviewed Mathematics specimen stem CSV into chunks."
    )
    ap.add_argument("--dry-run", action="store_true",
                    help="Validate and preview without writing to the DB")
    ap.add_argument("--yes", action="store_true",
                    help="Skip the interactive confirmation prompt")
    ap.add_argument("--csv-path", default=None,
                    help="Override the review CSV path (default: "
                         "{REPORTS_ROOT}/Mathematics_specimen_stems_review.csv)")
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
            "Run tools/ingest_math_specimen_questions.py and review it first."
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

    missing_images = check_missing_image_files(rows)
    if missing_images:
        print(f"\nERROR: {len(missing_images)} row(s) cite an image_path that doesn't exist on disk:")
        for r in missing_images:
            print(f"  {_fld(r, 'question_id')}  image_path={_fld(r, 'image_path')!r}")
        sys.exit("Every cited image must actually exist on the SSD before locking (Rule 2).")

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
            f"skipped {counts['skipped_no_objective']} (no matching mark_points), "
            f"{counts['images']} question_images row(s) written."
        )

        print("\nLive verification:")
        verification = run_live_verification(db, SUBJECT_ID)
        print(f"  Mathematics -stem chunks with page=NULL: {verification['null_page_count']}")
        print(f"  /api/questions/{{subject_id}} picker rows for Mathematics: "
              f"{verification['picker_question_count']}")
        if verification["null_page_count"] != 0:
            print("  WARNING: expected zero -- some -stem chunks still have page=NULL.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
