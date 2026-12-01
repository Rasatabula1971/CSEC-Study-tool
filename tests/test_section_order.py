"""
tests/test_section_order.py
===========================
Regression: section_num / objective_num are TEXT, so a plain ORDER BY listed
Principles_of_Accounts sections as 1, 10, 11, 2, 3 ... on the Study page and the
quiz Practice dropdown. Both GET /api/objectives/{subject}/map and GET
/api/sections must return sections and objectives in numeric order.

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

SCHEMA_PATH = ROOT / "backend" / "db" / "schema.sql"
SUBJECT = "Principles_of_Accounts"

# Inserted deliberately out of order so neither insertion order nor text sort
# can produce the expected result by accident.
SECTION_NUMS = ["10", "2", "11", "1"]
OBJECTIVE_NUMS = ["10", "2", "9", "1"]
EXPECTED_SECTIONS = ["1", "2", "10", "11"]
EXPECTED_OBJECTIVES = ["1", "2", "9", "10"]


def make_db() -> sqlite3.Connection:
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

    db.execute("INSERT INTO subjects (subject_id, display_name, syllabus_locked) "
               "VALUES (?, 'Principles of Accounts', 1)", (SUBJECT,))
    for sn in SECTION_NUMS:
        db.execute("INSERT INTO syllabus_sections (section_id, subject_id, title, section_num) "
                   "VALUES (?, ?, ?, ?)", (f"POA-SEC-{sn}", SUBJECT, f"Section {sn}", sn))
        for on in OBJECTIVE_NUMS:
            db.execute("INSERT INTO objectives (objective_id, section_id, subject_id, "
                       "objective_num, content_stmt) VALUES (?, ?, ?, ?, ?)",
                       (f"POA-{sn}.{on}", f"POA-SEC-{sn}", SUBJECT, on, f"Objective {sn}.{on}"))
    db.commit()
    return db


def _client(db):
    app_module.app.state.db = db
    return TestClient(app_module.app)


def test_dotted_sort_key_is_numeric():
    key = app_module._dotted_sort_key
    assert sorted(["1", "10", "11", "2"], key=key) == ["1", "2", "10", "11"]
    assert sorted(["2.10", "2.9", "10.1", "2.1"], key=key) == ["2.1", "2.9", "2.10", "10.1"]
    # A non-numeric part sorts after numeric ones instead of raising.
    assert sorted(["2a", "2"], key=key) == ["2", "2a"]


def test_objective_map_orders_sections_and_objectives_numerically():
    body = _client(make_db()).get(f"/api/objectives/{SUBJECT}/map").json()
    assert [s["section_num"] for s in body["sections"]] == EXPECTED_SECTIONS
    for sec in body["sections"]:
        assert [o["objective_num"] for o in sec["objectives"]] == EXPECTED_OBJECTIVES


def test_sections_endpoint_orders_sections_and_objectives_numerically():
    res = _client(make_db()).get("/api/sections", params={"subject_id": SUBJECT})
    assert res.status_code == 200
    body = res.json()
    assert [s["section_num"] for s in body] == EXPECTED_SECTIONS
    for sec in body:
        assert [o["objective_num"] for o in sec["objectives"]] == EXPECTED_OBJECTIVES
