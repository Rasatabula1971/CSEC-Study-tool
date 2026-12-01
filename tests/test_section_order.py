"""
tests/test_section_order.py
===========================
Regression: section_num / objective_num are TEXT, so a plain SQL ORDER BY listed
Principles_of_Accounts sections as 1, 10, 11, 2, 3 ... on the Study page and the
quiz Practice dropdown, and put objective 10 before 2 inside a section.
`CAST(section_num AS INTEGER)` is no fix either: it reads only the part before the
first dot, so Mathematics / Integrated_Science / English sections '1.1', '1.2', ...
all tie and their objectives interleave.

Every surface that lists syllabus objectives must return numeric order:
  GET /api/objectives/{subject}/map, /api/sections, /api/objectives/{subject},
  /api/syllabus/{subject}, /api/progress/{subject}, study_plan.get_next_batch,
  export_progress.fetch_progress, db/export_for_review.fetch_objectives.

Run: pytest tests/test_section_order.py -v
"""

import sqlite3
import sys
from pathlib import Path

import pytest
from starlette.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

import app as app_module  # noqa: E402
from study_plan import get_next_batch, init_plan_for_subject  # noqa: E402
from syllabus_order import dotted_sort_key  # noqa: E402
import backend.export_progress as export_progress  # noqa: E402
import backend.db.export_for_review as export_for_review  # noqa: E402
import classify_uploads  # noqa: E402

SCHEMA_PATH = ROOT / "backend" / "db" / "schema.sql"

# Rows are inserted deliberately out of order, so neither insertion order nor a
# text sort can produce the expected result by accident.
SHAPES = {
    # POA-style: plain integer sections, two-digit sections/objectives.
    "poa": dict(
        subject="Principles_of_Accounts", prefix="POA",
        sections=["10", "2", "11", "1"], objectives=["10", "2", "9", "1"],
        expected_sections=["1", "2", "10", "11"],
        expected_objectives=["1", "2", "9", "10"],
    ),
    # Maths/INTSCI/English-style: dotted sections. CAST(... AS INTEGER) maps every
    # '1.x' to 1, so objectives of 1.1/1.2/1.10 would interleave under it.
    "dotted": dict(
        subject="Mathematics", prefix="MATH",
        sections=["1.10", "2.1", "1.2", "1.1"], objectives=["2", "1"],
        expected_sections=["1.1", "1.2", "1.10", "2.1"],
        expected_objectives=["1", "2"],
    ),
}


def make_db(shape: dict) -> sqlite3.Connection:
    try:
        import sqlite_vec
    except ImportError:
        pytest.skip("sqlite-vec not installed -- skipping section-order tests")
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.enable_load_extension(True)
    sqlite_vec.load(db)
    db.enable_load_extension(False)
    db.execute("PRAGMA foreign_keys = ON")
    db.row_factory = sqlite3.Row
    for stmt in SCHEMA_PATH.read_text(encoding="utf-8").split(";"):
        if stmt.strip():
            db.execute(stmt)
    db.commit()
    app_module.apply_runtime_migrations(db)

    subject, prefix = shape["subject"], shape["prefix"]
    db.execute("INSERT INTO subjects (subject_id, display_name, syllabus_locked) "
               "VALUES (?, ?, 1)", (subject, subject.replace("_", " ")))
    for sn in shape["sections"]:
        db.execute("INSERT INTO syllabus_sections (section_id, subject_id, title, section_num) "
                   "VALUES (?, ?, ?, ?)", (f"{prefix}-SEC-{sn}", subject, f"Section {sn}", sn))
        for on in shape["objectives"]:
            db.execute("INSERT INTO objectives (objective_id, section_id, subject_id, "
                       "objective_num, content_stmt) VALUES (?, ?, ?, ?, ?)",
                       (f"{prefix}-{sn}.{on}", f"{prefix}-SEC-{sn}", subject, on,
                        f"Objective {sn}.{on}"))
    db.commit()
    return db


def expected_ids(shape: dict) -> list[str]:
    return [f"{shape['prefix']}-{sn}.{on}"
            for sn in shape["expected_sections"] for on in shape["expected_objectives"]]


def _client(db):
    app_module.app.state.db = db
    return TestClient(app_module.app)


@pytest.fixture(params=sorted(SHAPES))
def shape(request):
    return SHAPES[request.param]


# ---------------------------------------------------------------------------
# The helper itself
# ---------------------------------------------------------------------------
def test_dotted_sort_key_is_numeric():
    assert sorted(["1", "10", "11", "2"], key=dotted_sort_key) == ["1", "2", "10", "11"]
    assert sorted(["2.10", "2.9", "10.1", "2.1"], key=dotted_sort_key) == ["2.1", "2.9", "2.10", "10.1"]
    assert sorted(["1.10", "1.2", "1.1"], key=dotted_sort_key) == ["1.1", "1.2", "1.10"]


def test_dotted_sort_key_tolerates_odd_values():
    # A non-numeric part sorts after numeric ones instead of raising; an unnumbered
    # (None / '') row sorts last rather than ahead of section 1.
    assert sorted(["2a", "2"], key=dotted_sort_key) == ["2", "2a"]
    assert sorted([None, "10", "", "2"], key=dotted_sort_key)[:2] == ["2", "10"]


# ---------------------------------------------------------------------------
# HTTP endpoints
# ---------------------------------------------------------------------------
def test_objective_map_order(shape):
    body = _client(make_db(shape)).get(f"/api/objectives/{shape['subject']}/map").json()
    assert [s["section_num"] for s in body["sections"]] == shape["expected_sections"]
    ids = [o["objective_id"] for s in body["sections"] for o in s["objectives"]]
    assert ids == expected_ids(shape)


def test_sections_endpoint_order(shape):
    res = _client(make_db(shape)).get("/api/sections", params={"subject_id": shape["subject"]})
    assert res.status_code == 200
    body = res.json()
    assert [s["section_num"] for s in body] == shape["expected_sections"]
    assert [o["objective_id"] for s in body for o in s["objectives"]] == expected_ids(shape)


def test_objectives_endpoint_order(shape):
    body = _client(make_db(shape)).get(f"/api/objectives/{shape['subject']}").json()
    assert [o["objective_id"] for o in body] == expected_ids(shape)


def test_syllabus_endpoint_order(shape):
    body = _client(make_db(shape)).get(f"/api/syllabus/{shape['subject']}").json()
    assert [s["section_num"] for s in body["sections"]] == shape["expected_sections"]
    ids = [o["objective_id"] for s in body["sections"] for o in s["objectives"]]
    assert ids == expected_ids(shape)


def test_progress_endpoint_order(shape):
    body = _client(make_db(shape)).get(f"/api/progress/{shape['subject']}").json()
    assert [o["objective_id"] for o in body["objectives"]] == expected_ids(shape)
    # The section_num helper column must not leak into the response.
    assert all("section_num" not in o for o in body["objectives"])


# ---------------------------------------------------------------------------
# study_plan.get_next_batch -- which NEW objective she is served next
# ---------------------------------------------------------------------------
def test_next_batch_serves_unmet_objectives_in_numeric_order(shape):
    db = make_db(shape)
    init_plan_for_subject(db, shape["subject"])
    batch = get_next_batch(db, shape["subject"], batch_size=1000)
    assert [r["objective_id"] for r in batch] == expected_ids(shape)


def test_next_batch_cutoff_applies_after_numeric_sort(shape):
    """The batch_size cutoff must take the first N in NUMERIC order -- sorting after
    the cutoff would still serve e.g. section 10 straight after section 1."""
    db = make_db(shape)
    init_plan_for_subject(db, shape["subject"])
    batch = get_next_batch(db, shape["subject"], batch_size=5)
    assert [r["objective_id"] for r in batch] == expected_ids(shape)[:5]


# ---------------------------------------------------------------------------
# Gemini classification prompt (build-time) -- order of the syllabus listing
# ---------------------------------------------------------------------------
def test_classify_syllabus_context_order(shape):
    db = make_db(shape)
    objectives, text, valid_ids = classify_uploads.load_syllabus_context(db, shape["subject"])
    want = expected_ids(shape)
    assert [o["objective_id"] for o in objectives] == want
    # The prompt text lists the objectives in the same (numeric) order.
    assert [line.split(":", 1)[0] for line in text.split("\n")] == want
    assert valid_ids == set(want)
    # Returned dict shape is unchanged: the sort-only section_num does not leak.
    assert set(objectives[0]) == {"objective_id", "objective_num", "content_stmt", "section_id"}


# ---------------------------------------------------------------------------
# Excel exports
# ---------------------------------------------------------------------------
def test_export_progress_row_order(shape):
    rows = export_progress.fetch_progress(make_db(shape), shape["subject"])
    assert [r["objective_id"] for r in rows] == expected_ids(shape)


def test_export_for_review_row_order(shape):
    rows = export_for_review.fetch_objectives(make_db(shape), shape["subject"])
    assert [r["objective_id"] for r in rows] == expected_ids(shape)
