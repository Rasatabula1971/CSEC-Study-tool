"""
tests/test_extract_mark_scheme.py
===================================
Unit tests for the Stage-1 mark-scheme extraction pipeline.

All PyMuPDF calls are mocked — no real PDF is opened.
All LLM calls are mocked — no real model is called.
"""

import csv
import json
import os
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

# ── Path setup ───────────────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "backend" / "db"))

# ── Canned mark-scheme page text (mirrors the real Economics 2016 specimen) ──
Q1_TEXT = """\
Question 1

S.O: 1.6, 1.8

KC IA APP
(a) (i)  Production possibility curve                      1 mark

(b) (i)  Decreasing
    Stating correct type of cost                 1 mark

(b) (ii) 0 tons of sugar
    Stating correct amount                       1 mark

(b) (iii)  Emigration, depletion of renewable resources,
    natural disasters, fall in productivity.
    For each factor listed                       1 mark
    2 marks

(c) (i)  The country is operating efficiently since at a production
    level of 2,000 tonnes 15,000 tonnes of bananas can be
    produced, implying that the country is on the production
    possibility curve.
    For identification of position               1 mark
    For explanation  (2x2)                       3 marks

(d) • Costs associated with providing the service.
    • The number of providers of internet cafes.
    • The profit that can be generated.
    • The market demand for the product.
    For each factor listed                       1 mark
    For each factor developed into explanation   2 marks each

5 6 4
"""

Q2_TEXT = """\
Question 2

S.O: 2.3, 2.7

KC IA APP
(a) (i)  The network of organizations designed by countries.
    For a complete definition                    2 marks
    For a partial definition                     1 mark

(b)  The responses will include:
    • Risk-bearing economies.
    • Purchasing economies.
    • Managerial economies.
    For identifying each economy of scale        1 mark

5 6 4
"""

CANNED_PAGES = [
    (90, Q1_TEXT),
    (91, Q2_TEXT),
]


def _make_mock_doc(pages_text: list[tuple[int, str]]):
    """Build a minimal PyMuPDF-like mock that supports iteration and indexing."""
    mock_doc = MagicMock()
    mock_doc.__len__.return_value = pages_text[-1][0] if pages_text else 0

    page_objects = []
    for _, text in pages_text:
        mp = MagicMock()
        mp.get_text.return_value = text
        page_objects.append(mp)

    mock_doc.__getitem__ = lambda self, i: page_objects[i]
    return mock_doc


# ── Helper: run parse_mark_scheme with mocked fitz ──────────────────────────
def _parse_canned(pages=CANNED_PAGES):
    """Import extract_mark_scheme with fitz mocked, parse canned pages."""
    # Patch fitz before importing the module
    mock_fitz = types.ModuleType("fitz")
    mock_doc  = _make_mock_doc(pages)
    mock_fitz.open = MagicMock(return_value=mock_doc)

    with patch.dict("sys.modules", {"fitz": mock_fitz}):
        # Force fresh import each test
        if "extract_mark_scheme" in sys.modules:
            del sys.modules["extract_mark_scheme"]
        import extract_mark_scheme as ems
        ems._FITZ_AVAILABLE = True
        # Patch llm fallback so it never calls real model
        ems.llm_extract_mark_points = MagicMock(return_value=[])
        rows = ems.parse_mark_scheme("fake.pdf", start_page=1, end_page=2)
    return rows


# ═══════════════════════════════════════════════════════════════════════════════
class TestSOParsing(unittest.TestCase):
    """parse_so_codes correctly tokenises S.O. header strings."""

    def _import_ems(self):
        mock_fitz = types.ModuleType("fitz")
        mock_fitz.open = MagicMock()
        with patch.dict("sys.modules", {"fitz": mock_fitz}):
            if "extract_mark_scheme" in sys.modules:
                del sys.modules["extract_mark_scheme"]
            import extract_mark_scheme as ems
        return ems

    def test_standard_two_codes(self):
        ems = self._import_ems()
        codes = ems.parse_so_codes("1.6, 1.8")
        self.assertEqual(codes, ["1.6", "1.8"])

    def test_four_codes(self):
        ems = self._import_ems()
        codes = ems.parse_so_codes("6.9, 6.11, 6.12, 6.14")
        self.assertEqual(codes, ["6.9", "6.11", "6.12", "6.14"])

    def test_single_code(self):
        ems = self._import_ems()
        codes = ems.parse_so_codes("3.5")
        self.assertEqual(codes, ["3.5"])

    def test_strips_trailing_dot(self):
        ems = self._import_ems()
        codes = ems.parse_so_codes("1.6,")
        self.assertEqual(codes, ["1.6"])

    def test_colon_code_normalised_to_dot(self):
        """Information_Technology's mark scheme uses '3:5' style codes."""
        ems = self._import_ems()
        codes = ems.parse_so_codes("3:5")
        self.assertEqual(codes, ["3.5"])

    def test_mixed_colon_and_dot_codes(self):
        """A single S.O. line can mix both separators (confirmed on the IT PDF)."""
        ems = self._import_ems()
        codes = ems.parse_so_codes("3:5, 1.9, 7.6")
        self.assertEqual(codes, ["3.5", "1.9", "7.6"])

    def test_re_so_captures_colon_code(self):
        """_RE_SO's capture class must include ':' so a colon code is not
        truncated at the first digit run by the preamble's own separator run."""
        ems = self._import_ems()
        m = ems._RE_SO.search("S.O: 3:5")
        self.assertIsNotNone(m)
        self.assertEqual(ems.parse_so_codes(m.group(1)), ["3.5"])


# ═══════════════════════════════════════════════════════════════════════════════
class TestStructuralParser(unittest.TestCase):
    """parse_mark_scheme correctly splits questions and parts."""

    def test_extracts_two_questions(self):
        rows = _parse_canned()
        question_nums = {r["question_num"] for r in rows}
        self.assertIn("1", question_nums)
        self.assertIn("2", question_nums)

    def test_q1_has_multiple_parts(self):
        rows = _parse_canned()
        q1_parts = {r["question_part"] for r in rows if r["question_num"] == "1"}
        # Should have at least (a), (b), (c), (d) — possibly sub-parts too
        self.assertGreater(len(q1_parts), 1)

    def test_so_codes_attached_to_rows(self):
        rows = _parse_canned()
        q1_rows = [r for r in rows if r["question_num"] == "1"]
        self.assertTrue(all(r["so_codes"] == "1.6,1.8" for r in q1_rows))

    def test_q2_so_codes(self):
        rows = _parse_canned()
        q2_rows = [r for r in rows if r["question_num"] == "2"]
        self.assertTrue(q2_rows)
        self.assertTrue(all(r["so_codes"] == "2.3,2.7" for r in q2_rows))

    def test_bullet_points_extracted(self):
        rows = _parse_canned()
        # Q2 (b) has three explicit bullets
        q2b_rows = [r for r in rows if r["question_num"] == "2" and r["question_part"] == "(b)"]
        point_texts = [r["point_text"] for r in q2b_rows]
        self.assertTrue(
            any("Risk-bearing" in pt for pt in point_texts),
            f"Expected 'Risk-bearing' bullet; got: {point_texts}",
        )

    def test_question_group_is_set(self):
        rows = _parse_canned()
        # Two questions, each appearing once → both should be group 1
        for r in rows:
            self.assertIn("question_group", r)
            self.assertEqual(r["question_group"], 1)

    def test_verified_defaults_to_zero(self):
        rows = _parse_canned()
        self.assertTrue(all(r["verified"] == 0 for r in rows))

    def test_source_page_is_set(self):
        rows = _parse_canned()
        self.assertTrue(all(r["source_page"] in (1, 2, 90, 91) for r in rows))

    def test_repeated_question_num_gets_group_2(self):
        # Two pages both containing "Question 1" → first occurrence group 1, second group 2
        page_a = Q1_TEXT   # question_num "1", first encounter
        page_b = Q1_TEXT   # question_num "1" again (simulates a second specimen paper)
        rows = _parse_canned([(90, page_a), (91, page_b)])
        q1_groups = sorted({r["question_group"] for r in rows if r["question_num"] == "1"})
        self.assertEqual(q1_groups, [1, 2])


# ═══════════════════════════════════════════════════════════════════════════════
class TestReviewNeededFlag(unittest.TestCase):
    """Sections that can't be fully parsed emit [REVIEW NEEDED:] rows."""

    def test_review_needed_when_no_bullets_and_llm_returns_empty(self):
        """A part with a mark allocation but no extractable bullets and a
        failing LLM fallback should produce a [REVIEW NEEDED:] row."""

        sparse_page = """\
Question 3

S.O: 3.1

KC IA APP
(a) Some complex prose explanation that has no bullet formatting.
    For a clear and adequate explanation    6 marks

5 6 4
"""
        mock_fitz = types.ModuleType("fitz")
        mock_doc  = _make_mock_doc([(90, sparse_page)])
        mock_fitz.open = MagicMock(return_value=mock_doc)

        with patch.dict("sys.modules", {"fitz": mock_fitz}):
            if "extract_mark_scheme" in sys.modules:
                del sys.modules["extract_mark_scheme"]
            import extract_mark_scheme as ems
            ems._FITZ_AVAILABLE = True
            ems.llm_extract_mark_points = MagicMock(return_value=[])
            rows = ems.parse_mark_scheme("fake.pdf", 1, 1)

        review_rows = [r for r in rows if "[REVIEW NEEDED:" in r["point_text"]]
        self.assertTrue(
            len(review_rows) > 0,
            f"Expected at least one [REVIEW NEEDED:] row; got rows: {rows}",
        )


# ═══════════════════════════════════════════════════════════════════════════════
class TestBulletUndercountLLMFallback(unittest.TestCase):
    """Bullets ARE found but their naive 1-mark-each count undercounts the
    stated allocation -- confirmed on Principles_of_Business Paper 02 Q1(d),
    where 3 prose bullets each carry inline "(1)(1)(1)" tags worth 3 marks
    each (stated total 6 marks). The naive parser must not emit both the
    undercounted bullet rows AND a shortfall row -- it must discard the
    naive rows and use the LLM fallback instead, exactly as it already does
    for the zero-bullets case."""

    # 3 bullets, naive count = 3, stated allocation = 6 -> undercounts.
    UNDERCOUNT_PAGE = """\
Question 1

S.O: 1.1

KC IA APP
(d) Ways in which businesses can benefit the community.
    • Provision of employment, thereby raising standard of living. (1)
    • Provision of goods and services required by the community. (1)
    • Sponsorship of community programmes and events. (1)
    6 marks

5 6 4
"""

    # 3 bullets, stated allocation = 2 -> naive count already meets/exceeds it.
    SUFFICIENT_PAGE = """\
Question 2

S.O: 2.1

KC IA APP
(a) Reasons why firms merge.
    • Increased market share.
    • Reduced competition.
    • Economies of scale.
    2 marks

5 6 4
"""

    def _parse_with_mocked_llm(self, page_text, *, llm_return=None, llm_side_effect=None,
                               dry_run=False):
        mock_fitz = types.ModuleType("fitz")
        mock_doc = _make_mock_doc([(108, page_text)])
        mock_fitz.open = MagicMock(return_value=mock_doc)

        with patch.dict("sys.modules", {"fitz": mock_fitz}):
            if "extract_mark_scheme" in sys.modules:
                del sys.modules["extract_mark_scheme"]
            import extract_mark_scheme as ems
            ems._FITZ_AVAILABLE = True
            if llm_side_effect is not None:
                ems.llm_extract_mark_points = MagicMock(side_effect=llm_side_effect)
            else:
                ems.llm_extract_mark_points = MagicMock(return_value=llm_return or [])
            rows = ems.parse_mark_scheme("fake.pdf", 1, 1, dry_run=dry_run)
        return ems, rows

    def test_bullets_undercount_alloc_triggers_llm_fallback(self):
        """count(3) < alloc(6) -> LLM fallback invoked; naive bullet rows
        discarded; LLM's rows used instead."""
        llm_result = [
            {"point_text": "Provision of employment (up to 3 points)", "marks_value": 2},
            {"point_text": "Provision of goods and services (up to 3 points)", "marks_value": 2},
            {"point_text": "Sponsorship of community programmes (up to 3 points)", "marks_value": 2},
        ]
        ems, rows = self._parse_with_mocked_llm(self.UNDERCOUNT_PAGE, llm_return=llm_result)

        ems.llm_extract_mark_points.assert_called_once()

        point_texts = [r["point_text"] for r in rows]
        for lp in llm_result:
            self.assertIn(lp["point_text"], point_texts)

        naive_bullet_texts = [
            "Provision of employment, thereby raising standard of living. (1)",
            "Provision of goods and services required by the community. (1)",
            "Sponsorship of community programmes and events. (1)",
        ]
        for naive_text in naive_bullet_texts:
            self.assertNotIn(naive_text, point_texts)

        # LLM's 3 points sum to exactly alloc(6) -> no additional shortfall row.
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(r["marks_value"] == 2 for r in rows))

    def test_bullets_undercount_alloc_llm_fallback_fails_produces_single_review_row(self):
        """LLM fallback fails both attempts -> a single REVIEW NEEDED row for
        the FULL allocation, and the naive (undercounting) bullet rows are
        NOT present -- never both, to avoid double-counting."""
        ems, rows = self._parse_with_mocked_llm(
            self.UNDERCOUNT_PAGE, llm_side_effect=RuntimeError("boom"),
        )

        self.assertEqual(ems.llm_extract_mark_points.call_count, 2)  # 1 attempt + 1 retry
        self.assertEqual(len(rows), 1)
        self.assertIn("[REVIEW NEEDED: parsed only 0 of 6 marks]", rows[0]["point_text"])
        self.assertEqual(rows[0]["marks_value"], 6)

    def test_bullets_meeting_or_exceeding_alloc_uses_naive_rows_no_llm_call(self):
        """Regression guard for the unchanged common case: count(3) >= alloc(2)
        -> naive bullet rows used as-is, LLM fallback NOT invoked."""
        ems, rows = self._parse_with_mocked_llm(self.SUFFICIENT_PAGE, llm_return=[])

        ems.llm_extract_mark_points.assert_not_called()

        point_texts = [r["point_text"] for r in rows]
        self.assertIn("Increased market share.", point_texts)
        self.assertIn("Reduced competition.", point_texts)
        self.assertIn("Economies of scale.", point_texts)
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(r["marks_value"] == 1 for r in rows))

    def test_bullets_undercount_alloc_dry_run_skips_llm_and_naive_rows(self):
        """dry_run=True in the undercount case behaves like the existing
        zero-bullets dry-run case: skip the LLM fallback, emit a single
        REVIEW NEEDED row, and do NOT emit the naive bullet rows."""
        llm_result = [{"point_text": "Would have succeeded if called", "marks_value": 6}]
        ems, rows = self._parse_with_mocked_llm(
            self.UNDERCOUNT_PAGE, llm_return=llm_result, dry_run=True,
        )

        ems.llm_extract_mark_points.assert_not_called()
        self.assertEqual(len(rows), 1)
        self.assertIn("[REVIEW NEEDED: parsed only 0 of 6 marks]", rows[0]["point_text"])
        self.assertEqual(rows[0]["marks_value"], 6)

        point_texts = [r["point_text"] for r in rows]
        self.assertNotIn(
            "Provision of employment, thereby raising standard of living. (1)",
            point_texts,
        )


# ═══════════════════════════════════════════════════════════════════════════════
class TestTotalMarksLineExclusion(unittest.TestCase):
    """A question-level "Total N marks" summary line, appearing after the
    last lettered part and before the next "Question N" header, must not be
    absorbed into the last part's own alloc computation -- confirmed on
    Principles_of_Business Paper 02 (Q1(d), Q2(c), Q4(d), Q5(c) all showed
    alloc=20, the question's grand total, instead of their real 6-mark
    per-part allocations)."""

    def _parse(self, page_text):
        mock_fitz = types.ModuleType("fitz")
        mock_doc = _make_mock_doc([(108, page_text)])
        mock_fitz.open = MagicMock(return_value=mock_doc)

        with patch.dict("sys.modules", {"fitz": mock_fitz}):
            if "extract_mark_scheme" in sys.modules:
                del sys.modules["extract_mark_scheme"]
            import extract_mark_scheme as ems
            ems._FITZ_AVAILABLE = True
            ems.llm_extract_mark_points = MagicMock(return_value=[])
            rows = ems.parse_mark_scheme("fake.pdf", 1, 1, dry_run=True)
        return ems, rows

    def test_total_marks_line_excluded_from_last_part_alloc(self):
        """Last lettered part (b) states its own real "4 marks" allocation;
        a later "Total 20 marks" line must not override it. Only 1 bullet
        is present against the stated 4 marks, so this deliberately
        undercounts and surfaces the computed alloc directly in the
        REVIEW NEEDED message -- the clearest place to observe the bug."""
        page_text = """\
Question 7

S.O: 7.1

KC IA APP
(a) An earlier part with its own allocation.
    • First point.
    • Second point.
    2 marks

(b) The final lettered part, with its own real allocation.
    • Only one bullet is present here, even though four marks are stated.
    4 marks

Total 20 marks

Question 8

(a) Unrelated next question.
    • Filler.
    1 mark
"""
        ems, rows = self._parse(page_text)

        q7b_rows = [r for r in rows if r["question_num"] == "7" and r["question_part"] == "(b)"]
        review_rows = [r for r in q7b_rows if "[REVIEW NEEDED:" in r["point_text"]]
        self.assertEqual(
            len(review_rows), 1,
            f"Expected exactly one REVIEW NEEDED row for Q7(b); got {q7b_rows}",
        )
        self.assertIn("of 4 marks", review_rows[0]["point_text"])
        self.assertNotIn("of 20 marks", review_rows[0]["point_text"])

    def test_non_last_part_containing_marks_substring_unaffected(self):
        """A non-last part whose own prose happens to contain the word
        "marks" (outside of a "Total N marks" line) must still parse its
        real allocation correctly -- only the LAST part's segment is ever
        truncated."""
        page_text = """\
Question 9

S.O: 9.1

KC IA APP
(a) An earlier part. Marks earned here depend on clarity of the answer.
    • Point A.
    • Point B.
    • Point C.
    3 marks

(b) The final part.
    • Final point one.
    1 mark

Total 10 marks

Question 10

(a) Unrelated next question.
    • Filler.
    1 mark
"""
        ems, rows = self._parse(page_text)

        q9a_rows = [r for r in rows if r["question_num"] == "9" and r["question_part"] == "(a)"]
        review_rows = [r for r in q9a_rows if "[REVIEW NEEDED:" in r["point_text"]]
        self.assertEqual(review_rows, [], f"Q9(a) should not need review; got {q9a_rows}")

        point_texts = [r["point_text"] for r in q9a_rows]
        self.assertIn("Point A.", point_texts)
        self.assertIn("Point B.", point_texts)
        self.assertIn("Point C.", point_texts)
        self.assertEqual(len(q9a_rows), 3)
        ems.llm_extract_mark_points.assert_not_called()


# ═══════════════════════════════════════════════════════════════════════════════
class TestObjectiveMapping(unittest.TestCase):
    """map_so_to_objective correctly resolves S.O. codes against the DB."""

    def _setup_db(self) -> sqlite3.Connection:
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        db.execute("""
            CREATE TABLE subjects (
                subject_id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                syllabus_locked INTEGER NOT NULL DEFAULT 0
            )
        """)
        db.execute("""
            CREATE TABLE syllabus_sections (
                section_id TEXT PRIMARY KEY,
                subject_id TEXT NOT NULL,
                title TEXT NOT NULL,
                section_num TEXT
            )
        """)
        db.execute("""
            CREATE TABLE objectives (
                objective_id  TEXT PRIMARY KEY,
                section_id    TEXT NOT NULL,
                subject_id    TEXT NOT NULL,
                objective_num TEXT NOT NULL,
                content_stmt  TEXT NOT NULL
            )
        """)
        db.execute("INSERT INTO subjects VALUES ('Economics','Economics',1)")
        db.execute("INSERT INTO syllabus_sections VALUES ('ECON-S1','Economics','Production',1)")
        db.execute("INSERT INTO objectives VALUES "
                   "('ECON-1.6','ECON-S1','Economics','1.6','Describe PPC')")
        db.execute("INSERT INTO objectives VALUES "
                   "('ECON-1.8','ECON-S1','Economics','1.8','Define opportunity cost')")
        db.commit()
        return db

    def test_single_code_resolves(self):
        mock_fitz = types.ModuleType("fitz")
        mock_fitz.open = MagicMock()
        with patch.dict("sys.modules", {"fitz": mock_fitz}):
            if "extract_mark_scheme" in sys.modules:
                del sys.modules["extract_mark_scheme"]
            import extract_mark_scheme as ems

        db = self._setup_db()
        result = ems.map_so_to_objective(db, "Economics", ["1.6"])
        self.assertEqual(result, "ECON-1.6")

    def test_two_codes_resolve(self):
        mock_fitz = types.ModuleType("fitz")
        mock_fitz.open = MagicMock()
        with patch.dict("sys.modules", {"fitz": mock_fitz}):
            if "extract_mark_scheme" in sys.modules:
                del sys.modules["extract_mark_scheme"]
            import extract_mark_scheme as ems

        db = self._setup_db()
        result = ems.map_so_to_objective(db, "Economics", ["1.6", "1.8"])
        self.assertIn("ECON-1.6", result)
        self.assertIn("ECON-1.8", result)

    def test_unknown_code_returns_empty(self):
        mock_fitz = types.ModuleType("fitz")
        mock_fitz.open = MagicMock()
        with patch.dict("sys.modules", {"fitz": mock_fitz}):
            if "extract_mark_scheme" in sys.modules:
                del sys.modules["extract_mark_scheme"]
            import extract_mark_scheme as ems

        db = self._setup_db()
        result = ems.map_so_to_objective(db, "Economics", ["9.99"])
        self.assertEqual(result, "")

    def test_fill_objective_ids_mutates_rows(self):
        mock_fitz = types.ModuleType("fitz")
        mock_fitz.open = MagicMock()
        with patch.dict("sys.modules", {"fitz": mock_fitz}):
            if "extract_mark_scheme" in sys.modules:
                del sys.modules["extract_mark_scheme"]
            import extract_mark_scheme as ems

        db = self._setup_db()
        rows = [{"so_codes": "1.6,1.8", "mapped_objective_id": ""}]
        ems.fill_objective_ids(rows, db, "Economics")
        self.assertIn("ECON-1.6", rows[0]["mapped_objective_id"])
        self.assertIn("ECON-1.8", rows[0]["mapped_objective_id"])


# ═══════════════════════════════════════════════════════════════════════════════
class TestContentBasedObjectiveMapping(unittest.TestCase):
    """fill_objective_ids' content-based fallback for subjects with no S.O.
    codes at all (Principles_of_Business's embedded mark scheme has none --
    the primary reason this fallback exists). Reuses backend/ingest.py's
    best_objective()/load_objectives() directly rather than reimplementing
    keyword matching."""

    def _import_ems(self):
        mock_fitz = types.ModuleType("fitz")
        mock_fitz.open = MagicMock()
        with patch.dict("sys.modules", {"fitz": mock_fitz}):
            if "extract_mark_scheme" in sys.modules:
                del sys.modules["extract_mark_scheme"]
            import extract_mark_scheme as ems
        return ems

    def _setup_pob_db(self) -> sqlite3.Connection:
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        db.execute("""
            CREATE TABLE subjects (
                subject_id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                syllabus_locked INTEGER NOT NULL DEFAULT 0
            )
        """)
        db.execute("""
            CREATE TABLE syllabus_sections (
                section_id TEXT PRIMARY KEY,
                subject_id TEXT NOT NULL,
                title TEXT NOT NULL,
                section_num TEXT
            )
        """)
        db.execute("""
            CREATE TABLE objectives (
                objective_id  TEXT PRIMARY KEY,
                section_id    TEXT NOT NULL,
                subject_id    TEXT NOT NULL,
                objective_num TEXT NOT NULL,
                content_stmt  TEXT NOT NULL
            )
        """)
        db.execute("INSERT INTO subjects VALUES "
                   "('Principles_of_Business','Principles of Business',1)")
        db.execute("INSERT INTO syllabus_sections VALUES "
                   "('POB-S1','Principles_of_Business','Stakeholders in Business','1')")
        db.execute("INSERT INTO objectives VALUES "
                   "('POB-1.1','POB-S1','Principles_of_Business','1.1',"
                   "'Identify the various stakeholders of a business such as managers, "
                   "employees, owners and customers')")
        db.execute("INSERT INTO syllabus_sections VALUES "
                   "('POB-S2','Principles_of_Business','Management Functions','2')")
        db.execute("INSERT INTO objectives VALUES "
                   "('POB-2.1','POB-S2','Principles_of_Business','2.1',"
                   "'Explain the functions of management including planning, organizing, "
                   "directing and controlling')")
        db.commit()
        return db

    def _setup_econ_db(self) -> sqlite3.Connection:
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        db.execute("""
            CREATE TABLE subjects (
                subject_id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                syllabus_locked INTEGER NOT NULL DEFAULT 0
            )
        """)
        db.execute("""
            CREATE TABLE syllabus_sections (
                section_id TEXT PRIMARY KEY,
                subject_id TEXT NOT NULL,
                title TEXT NOT NULL,
                section_num TEXT
            )
        """)
        db.execute("""
            CREATE TABLE objectives (
                objective_id  TEXT PRIMARY KEY,
                section_id    TEXT NOT NULL,
                subject_id    TEXT NOT NULL,
                objective_num TEXT NOT NULL,
                content_stmt  TEXT NOT NULL
            )
        """)
        db.execute("INSERT INTO subjects VALUES ('Economics','Economics',1)")
        db.execute("INSERT INTO syllabus_sections VALUES ('ECON-S1','Economics','Production','1')")
        db.execute("INSERT INTO objectives VALUES "
                   "('ECON-1.6','ECON-S1','Economics','1.6','Describe PPC')")
        db.commit()
        return db

    def test_fallback_triggers_on_empty_so_codes_and_matches(self):
        """Empty so_codes_str + an obvious keyword overlap -> a real objective_id."""
        ems = self._import_ems()
        db = self._setup_pob_db()
        rows = [{
            "so_codes": "", "mapped_objective_id": "",
            "point_text": "Managers",
            "raw_excerpt": "(b) Potential stakeholders: Managers Employees "
                           "Bankers Government Owners of the business",
            "parser_artifact": "0", "excluded_reason": "",
            "needs_manual_entry": "0",
        }]
        ems.fill_objective_ids(rows, db, "Principles_of_Business")
        self.assertEqual(rows[0]["mapped_objective_id"], "POB-1.1")

    def test_fallback_does_not_trigger_when_so_codes_present(self):
        """Economics regression guard: a row WITH so_codes must resolve purely
        via map_so_to_objective and must never reach the content matcher at
        all -- proven by asserting best_objective is never called, not just
        by checking the final mapped value."""
        ems = self._import_ems()
        db = self._setup_econ_db()
        rows = [{
            "so_codes": "1.6", "mapped_objective_id": "",
            "point_text": "Managers",
            "raw_excerpt": "(b) Potential stakeholders: Managers Employees",
            "parser_artifact": "0", "excluded_reason": "",
        }]
        with patch.object(ems, "best_objective") as mock_best:
            ems.fill_objective_ids(rows, db, "Economics")
        mock_best.assert_not_called()
        self.assertEqual(rows[0]["mapped_objective_id"], "ECON-1.6")

    def test_no_candidate_match_leaves_mapping_empty(self):
        """Fabricated text with zero keyword overlap to any fixture objective
        must be left unmapped, not forced to a low-confidence guess."""
        ems = self._import_ems()
        db = self._setup_pob_db()
        rows = [{
            "so_codes": "", "mapped_objective_id": "",
            "point_text": "Xyzzyplugh",
            "raw_excerpt": "Xyzzyplugh wobbleflorp quonktastic zibberwock nonsense",
            "parser_artifact": "0", "excluded_reason": "",
        }]
        ems.fill_objective_ids(rows, db, "Principles_of_Business")
        self.assertEqual(rows[0]["mapped_objective_id"], "")

    def test_fallback_skips_artifact_and_excluded_rows(self):
        """parser_artifact=1 / excluded_reason rows are left unmapped by the
        fallback -- they can never reach mark_points regardless of mapping."""
        ems = self._import_ems()
        db = self._setup_pob_db()
        rows = [
            {"so_codes": "", "mapped_objective_id": "", "point_text": "Managers",
             "raw_excerpt": "(b) Potential stakeholders: Managers Employees",
             "parser_artifact": "1", "excluded_reason": ""},
            {"so_codes": "", "mapped_objective_id": "", "point_text": "Managers",
             "raw_excerpt": "(b) Potential stakeholders: Managers Employees",
             "parser_artifact": "0", "excluded_reason": "duplicate_of_block_2"},
        ]
        ems.fill_objective_ids(rows, db, "Principles_of_Business")
        self.assertEqual(rows[0]["mapped_objective_id"], "")
        self.assertEqual(rows[1]["mapped_objective_id"], "")

    def test_fallback_matches_needs_manual_entry_rows(self):
        """needs_manual_entry=1 rows ARE eligible for the content fallback --
        manual-entry means the extracted text needed a human look, not that
        the row is excluded from mark_points."""
        ems = self._import_ems()
        db = self._setup_pob_db()
        rows = [{
            "so_codes": "", "mapped_objective_id": "", "point_text": "Directing",
            "raw_excerpt": "(a)(i) functions of management: planning organizing "
                           "directing controlling",
            "parser_artifact": "0", "excluded_reason": "", "needs_manual_entry": "1",
        }]
        ems.fill_objective_ids(rows, db, "Principles_of_Business")
        self.assertEqual(rows[0]["mapped_objective_id"], "POB-2.1")

    def test_remap_only_preserves_all_columns_except_mapped_objective_id(self):
        """--remap-only must ONLY ever change mapped_objective_id -- every
        other column (verified, needs_manual_entry, marks_value,
        parser_artifact, excluded_reason, ...) must be byte-identical before
        and after a --remap-only run. Top-priority regression guard for this
        task, given tonight's earlier near-miss with an unintended full-CSV
        verified reset via re-extraction. Exercises the real main()
        --remap-only CLI path end-to-end (real CSV round-trip, real
        fill_objective_ids), not a hand-simulated version of it."""
        ems = self._import_ems()
        db = self._setup_pob_db()

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            reports_root = tmp_path / "reports"
            reports_root.mkdir()
            dummy_pdf = tmp_path / "dummy.pdf"
            dummy_pdf.write_text("x", encoding="utf-8")

            fake_config = {
                "Principles_of_Business": {
                    "pdf": str(dummy_pdf),
                    "paper_02": {"pages": [1, 2], "format": "question_lettered_parts"},
                }
            }
            config_path = tmp_path / "mark_scheme_page_ranges.json"
            config_path.write_text(json.dumps(fake_config), encoding="utf-8")

            csv_path = reports_root / "Principles_of_Business_paper_02_mark_scheme_review.csv"
            fieldnames = ems.CSV_COLUMNS
            row = {col: "" for col in fieldnames}
            row.update({
                "question_num": "1", "question_group": "1", "question_block_id": "1",
                "question_part": "(b)", "part_occurrence": "1", "so_codes": "",
                "point_text": "Managers", "marks_value": "1", "mark_group_id": "",
                "group_max_marks": "", "point_order": "1", "profile": "KC",
                "source_page": "108",
                "raw_excerpt": "(b) Potential stakeholders: Managers Employees "
                               "Bankers Government Owners of the business",
                "mapped_objective_id": "", "verified": "1",
                "parser_artifact": "0", "excluded_reason": "",
                "needs_manual_entry": "1",
            })
            with open(csv_path, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=fieldnames)
                w.writeheader()
                w.writerow(row)

            with open(csv_path, newline="", encoding="utf-8-sig") as f:
                before_rows = list(csv.DictReader(f))

            argv = ["extract_mark_scheme.py", "--subject", "Principles_of_Business",
                    "--paper", "paper_02", "--remap-only"]
            with patch.object(ems, "PAGE_RANGES_FILE", config_path), \
                 patch.object(sys, "argv", argv), \
                 patch.dict(os.environ, {"REPORTS_ROOT": str(reports_root)}), \
                 patch.object(ems, "open_db", return_value=db):
                ems.main()

            # extract_mark_scheme's --remap-only path now writes utf-8-sig
            # (a BOM) so Excel/Notepad auto-detect UTF-8 instead of mis-
            # rendering non-ASCII bytes as the system codepage -- reading it
            # back with plain utf-8 would leave the BOM glued to the first
            # header ("question_num" -> "﻿question_num"), breaking every
            # column lookup below. utf-8-sig strips it transparently.
            with open(csv_path, newline="", encoding="utf-8-sig") as f:
                after_rows = list(csv.DictReader(f))

        self.assertEqual(len(before_rows), 1)
        self.assertEqual(len(after_rows), 1)
        before, after = before_rows[0], after_rows[0]

        # mapped_objective_id is EXPECTED to change (empty -> a real match)
        self.assertEqual(before["mapped_objective_id"], "")
        self.assertEqual(after["mapped_objective_id"], "POB-1.1")

        # Every other column must be byte-identical
        for col in fieldnames:
            if col == "mapped_objective_id":
                continue
            self.assertEqual(
                before[col], after[col],
                f"column {col!r} changed across --remap-only: "
                f"{before[col]!r} -> {after[col]!r}"
            )


# ═══════════════════════════════════════════════════════════════════════════════
class TestClassificationPrecedence(unittest.TestCase):
    """parser_artifact and excluded_reason must be mutually exclusive.

    When a row's text matches a parser-artifact pattern (e.g. a bare "Total"
    summation line) AND its surrounding segment matches known exam-booklet
    boilerplate (contamination from a document-structure overrun),
    excluded_reason must win and parser_artifact must be forced to "0".
    This is the real Economics scenario: a "Total" line absorbed into a
    contaminated block previously produced a row with BOTH flags set.
    """

    def _import_ems(self):
        mock_fitz = types.ModuleType("fitz")
        mock_fitz.open = MagicMock()
        with patch.dict("sys.modules", {"fitz": mock_fitz}):
            if "extract_mark_scheme" in sys.modules:
                del sys.modules["extract_mark_scheme"]
            import extract_mark_scheme as ems
        return ems

    def test_bare_total_with_no_contamination_is_plain_artifact(self):
        ems = self._import_ems()
        parser_artifact, excluded_reason = ems.classify_artifact_and_exclusion(
            "Total", raw_excerpt="(d) Some ordinary part text. Total"
        )
        self.assertEqual(parser_artifact, "1")
        self.assertEqual(excluded_reason, "")

    def test_bare_total_inside_contaminated_block_prefers_excluded(self):
        ems = self._import_ems()
        parser_artifact, excluded_reason = ems.classify_artifact_and_exclusion(
            "Total",
            raw_excerpt="Answer ALL the questions in this section. Total",
        )
        self.assertEqual(parser_artifact, "0")
        self.assertEqual(excluded_reason, "contaminated_exam_instructions")

    def test_non_artifact_text_unaffected(self):
        ems = self._import_ems()
        parser_artifact, excluded_reason = ems.classify_artifact_and_exclusion(
            "Production possibility curve", raw_excerpt="(a) Production possibility curve"
        )
        self.assertEqual(parser_artifact, "0")
        self.assertEqual(excluded_reason, "")

    def test_parse_mark_scheme_total_summation_line_classified_correctly(self):
        """End-to-end: an LLM-fallback row with point_text 'Total', extracted
        from a segment whose text contains exam-cover boilerplate, must come
        out of parse_mark_scheme with excluded_reason set and parser_artifact
        forced to '0' — never both flags set."""
        contaminated_page = """\
Question 7

S.O: 6.9

KC IA APP
(a) Answer ALL the questions in this section. Silent electronic calculators may be used.
    Some complex prose with no bullets at all describing the total.
    For a clear explanation    6 marks

5 6 4
"""
        mock_fitz = types.ModuleType("fitz")
        mock_doc  = _make_mock_doc([(97, contaminated_page)])
        mock_fitz.open = MagicMock(return_value=mock_doc)

        with patch.dict("sys.modules", {"fitz": mock_fitz}):
            if "extract_mark_scheme" in sys.modules:
                del sys.modules["extract_mark_scheme"]
            import extract_mark_scheme as ems
            ems._FITZ_AVAILABLE = True
            ems.llm_extract_mark_points = MagicMock(
                return_value=[{"point_text": "Total", "marks_value": 1}]
            )
            rows = ems.parse_mark_scheme("fake.pdf", 1, 1, dry_run=False)

        total_rows = [r for r in rows if r["point_text"].strip() == "Total"]
        self.assertTrue(total_rows, f"Expected a 'Total' row; got: {rows}")
        for r in total_rows:
            self.assertEqual(r["excluded_reason"], "contaminated_exam_instructions")
            self.assertEqual(r["parser_artifact"], "0")
            self.assertFalse(
                r["parser_artifact"] == "1" and r["excluded_reason"],
                "Row must never have both parser_artifact=1 and excluded_reason set",
            )


# ═══════════════════════════════════════════════════════════════════════════════
class TestFragmentationArtifactDetection(unittest.TestCase):
    """classify_artifact_and_exclusion catches PDF line-break fragmentation:
    bare arithmetic echoes, dangling empty parentheticals, and lowercase-led
    sentence fragments -- all real rows found in a manual audit of the
    Economics review CSV."""

    def _import_ems(self):
        mock_fitz = types.ModuleType("fitz")
        mock_fitz.open = MagicMock()
        with patch.dict("sys.modules", {"fitz": mock_fitz}):
            if "extract_mark_scheme" in sys.modules:
                del sys.modules["extract_mark_scheme"]
            import extract_mark_scheme as ems
        return ems

    def test_bare_arithmetic_echo_equals_sign_leading(self):
        ems = self._import_ems()
        parser_artifact, excluded_reason = ems.classify_artifact_and_exclusion("= 2 x 2 =")
        self.assertEqual(parser_artifact, "1")
        self.assertEqual(excluded_reason, "")

    def test_bare_arithmetic_echo_no_leading_equals(self):
        ems = self._import_ems()
        parser_artifact, excluded_reason = ems.classify_artifact_and_exclusion("2 x 3 =")
        self.assertEqual(parser_artifact, "1")
        self.assertEqual(excluded_reason, "")

    def test_empty_parenthetical_after_sentence(self):
        ems = self._import_ems()
        parser_artifact, excluded_reason = ems.classify_artifact_and_exclusion("be poor. ()")
        self.assertEqual(parser_artifact, "1")
        self.assertEqual(excluded_reason, "")

    def test_empty_parenthetical_long_sentence(self):
        ems = self._import_ems()
        parser_artifact, excluded_reason = ems.classify_artifact_and_exclusion(
            "It ignores income distribution ()"
        )
        self.assertEqual(parser_artifact, "1")
        self.assertEqual(excluded_reason, "")

    def test_lowercase_start_and_empty_parenthetical_both_match_not_double_counted(self):
        ems = self._import_ems()
        parser_artifact, excluded_reason = ems.classify_artifact_and_exclusion(
            "a small food stall holder to a restaurant.()"
        )
        self.assertEqual(parser_artifact, "1")
        self.assertEqual(excluded_reason, "")

    def test_lowercase_start_fragment(self):
        ems = self._import_ems()
        parser_artifact, excluded_reason = ems.classify_artifact_and_exclusion("of living each")
        self.assertEqual(parser_artifact, "1")
        self.assertEqual(excluded_reason, "")

    def test_legitimate_short_capitalized_row_unaffected_reduce_inflation(self):
        ems = self._import_ems()
        parser_artifact, excluded_reason = ems.classify_artifact_and_exclusion("Reduce inflation")
        self.assertEqual(parser_artifact, "0")
        self.assertEqual(excluded_reason, "")

    def test_legitimate_short_capitalized_row_unaffected_land_earns_rent(self):
        ems = self._import_ems()
        parser_artifact, excluded_reason = ems.classify_artifact_and_exclusion("Land earns rent")
        self.assertEqual(parser_artifact, "0")
        self.assertEqual(excluded_reason, "")

    def test_exact_match_and_lowercase_rule_overlap_not_double_counted(self):
        """'each' is both an exact-match rubric label AND lowercase-leading --
        must still resolve to a single parser_artifact=1, not fail or duplicate."""
        ems = self._import_ems()
        parser_artifact, excluded_reason = ems.classify_artifact_and_exclusion("each")
        self.assertEqual(parser_artifact, "1")
        self.assertEqual(excluded_reason, "")

    def test_is_list_continuation_flag_suppresses_lowercase_rule_only(self):
        """A caller that already knows a lowercase-leading row is a deliberate
        list continuation can suppress just that check -- other artifact
        checks (e.g. empty parenthetical) still apply."""
        ems = self._import_ems()
        # Lowercase-leading but otherwise ordinary text: continuation flag saves it.
        parser_artifact, excluded_reason = ems.classify_artifact_and_exclusion(
            "of the three main factors", is_list_continuation=True
        )
        self.assertEqual(parser_artifact, "0")
        self.assertEqual(excluded_reason, "")

        # Lowercase-leading AND an empty parenthetical: the parenthetical rule
        # still fires even with the continuation flag set.
        parser_artifact2, excluded_reason2 = ems.classify_artifact_and_exclusion(
            "a small food stall holder to a restaurant.()", is_list_continuation=True
        )
        self.assertEqual(parser_artifact2, "1")
        self.assertEqual(excluded_reason2, "")

    def test_excluded_reason_still_takes_precedence_over_fragmentation_rules(self):
        """Contamination detection must still win even when the fragment text
        itself independently matches a new fragmentation pattern."""
        ems = self._import_ems()
        parser_artifact, excluded_reason = ems.classify_artifact_and_exclusion(
            "= 2 x 2 =",
            raw_excerpt="Answer ALL the questions in this section. = 2 x 2 =",
        )
        self.assertEqual(parser_artifact, "0")
        self.assertEqual(excluded_reason, "contaminated_exam_instructions")


# ═══════════════════════════════════════════════════════════════════════════════
class TestPageRangeConfig(unittest.TestCase):
    """mark_scheme_page_ranges.json is present and has the Economics entry."""

    def test_config_file_exists(self):
        cfg_path = ROOT / "tools" / "mark_scheme_page_ranges.json"
        self.assertTrue(cfg_path.exists(), f"Not found: {cfg_path}")

    def test_economics_pages_set(self):
        cfg_path = ROOT / "tools" / "mark_scheme_page_ranges.json"
        with open(cfg_path) as f:
            cfg = json.load(f)
        self.assertIn("Economics", cfg)
        pages = cfg["Economics"]["pages"]
        self.assertEqual(pages, [90, 128])

    def test_not_yet_located_subjects_have_null_pages(self):
        """Subjects not yet located (no top-level 'pages', no 'paper_*' keys)
        still carry the [null, null] placeholder. Principles_of_Business,
        Information_Technology, Integrated_Science, Principles_of_Accounts,
        Mathematics, and English now use the multi-paper 'paper_*' shape
        instead of a top-level 'pages' key, so all six are excluded here
        (covered by TestResolvePaperPages)."""
        cfg_path = ROOT / "tools" / "mark_scheme_page_ranges.json"
        with open(cfg_path) as f:
            cfg = json.load(f)
        for subj, entry in cfg.items():
            if subj in ("Economics", "Principles_of_Business", "Information_Technology",
                        "Integrated_Science", "Principles_of_Accounts", "Mathematics",
                        "English"):
                continue
            self.assertEqual(
                entry["pages"], [None, None],
                f"{subj} should have [null, null] until located",
            )

    def test_principles_of_business_has_multi_paper_shape(self):
        cfg_path = ROOT / "tools" / "mark_scheme_page_ranges.json"
        with open(cfg_path) as f:
            cfg = json.load(f)
        entry = cfg["Principles_of_Business"]
        self.assertNotIn("pages", entry)
        self.assertIn("paper_02", entry)
        self.assertIn("paper_032", entry)
        self.assertEqual(entry["paper_02"]["pages"], [108, 120])
        self.assertEqual(entry["paper_032"]["pages"], [130, 137])


# ═══════════════════════════════════════════════════════════════════════════════
class TestResolvePaperPages(unittest.TestCase):
    """resolve_paper_pages() -- page-range resolution for single-paper
    (Economics-style) vs. multi-paper ('paper_*') subject config entries."""

    def _import_ems(self):
        if "extract_mark_scheme" in sys.modules:
            del sys.modules["extract_mark_scheme"]
        import extract_mark_scheme as ems
        return ems

    def test_single_paper_entry_resolves_without_paper_arg(self):
        """Regression: an Economics-style {'pages': [...]} entry resolves
        unchanged, and --paper is not required (ignored if passed)."""
        ems = self._import_ems()
        entry = {"pdf": "fake.pdf", "pages": [90, 128]}

        pages, paper_key = ems.resolve_paper_pages(entry, "Economics", None)
        self.assertEqual(pages, [90, 128])
        self.assertIsNone(paper_key)

        # Passing --paper is ignored, not an error, for a single-paper entry.
        pages2, paper_key2 = ems.resolve_paper_pages(entry, "Economics", "paper_02")
        self.assertEqual(pages2, [90, 128])
        self.assertIsNone(paper_key2)

    def test_multi_paper_entry_requires_paper_arg(self):
        """A 'paper_*'-only entry with no --paper exits with a clear error
        listing the available paper keys."""
        ems = self._import_ems()
        entry = {
            "pdf": "fake.pdf",
            "paper_02": {"pages": [108, 120], "format": "question_lettered_parts"},
            "paper_032": {"pages": [130, 137], "format": "flat_numbered_items"},
        }
        with self.assertRaises(SystemExit) as ctx:
            ems.resolve_paper_pages(entry, "Principles_of_Business", None)
        message = str(ctx.exception)
        self.assertIn("Principles_of_Business", message)
        self.assertIn("paper_02", message)
        self.assertIn("paper_032", message)

    def test_multi_paper_entry_resolves_matching_paper(self):
        ems = self._import_ems()
        entry = {
            "pdf": "fake.pdf",
            "paper_02": {"pages": [108, 120], "format": "question_lettered_parts"},
            "paper_032": {"pages": [130, 137], "format": "flat_numbered_items"},
        }
        pages, paper_key = ems.resolve_paper_pages(entry, "Principles_of_Business", "paper_02")
        self.assertEqual(pages, [108, 120])
        self.assertEqual(paper_key, "paper_02")

        pages2, paper_key2 = ems.resolve_paper_pages(entry, "Principles_of_Business", "paper_032")
        self.assertEqual(pages2, [130, 137])
        self.assertEqual(paper_key2, "paper_032")

    def test_unrecognized_paper_arg_exits_with_clear_error(self):
        """A --paper value that doesn't match any 'paper_*' key exits with a
        clear error listing the valid options."""
        ems = self._import_ems()
        entry = {
            "pdf": "fake.pdf",
            "paper_02": {"pages": [108, 120], "format": "question_lettered_parts"},
            "paper_032": {"pages": [130, 137], "format": "flat_numbered_items"},
        }
        with self.assertRaises(SystemExit) as ctx:
            ems.resolve_paper_pages(entry, "Principles_of_Business", "paper_99")
        message = str(ctx.exception)
        self.assertIn("Principles_of_Business", message)
        self.assertIn("paper_02", message)
        self.assertIn("paper_032", message)


# ═══════════════════════════════════════════════════════════════════════════════
class TestContdContinuationHeaderFiltering(unittest.TestCase):
    """"Question N cont'd" page-continuation headers must not be treated as
    genuine new-question openers -- confirmed on Principles_of_Business
    Paper 02 (13 raw _RE_QUESTION matches for only 5 real questions, 8 of
    them "cont'd" headers), where one such split landed mid-part with no
    visible part label and mislabeled real content under the default "(a)"
    fallback."""

    def _parse(self, page_text):
        mock_fitz = types.ModuleType("fitz")
        mock_doc = _make_mock_doc([(108, page_text)])
        mock_fitz.open = MagicMock(return_value=mock_doc)

        with patch.dict("sys.modules", {"fitz": mock_fitz}):
            if "extract_mark_scheme" in sys.modules:
                del sys.modules["extract_mark_scheme"]
            import extract_mark_scheme as ems
            ems._FITZ_AVAILABLE = True
            ems.llm_extract_mark_points = MagicMock(return_value=[])
            rows = ems.parse_mark_scheme("fake.pdf", 1, 1, dry_run=True)
        return ems, rows

    def test_contd_header_does_not_start_a_new_block_and_part_attribution_survives(self):
        """A "Question 1 cont'd" line mid-part(b) must not start a second
        block/group, and the bullets on either side of it must both
        attribute to part (b) -- not fall back to a spurious default "(a)"."""
        page_text = """\
Question 1

S.O: 1.1

KC IA APP
(a) An early part.
    • Point one.
    1 mark

(b) The final part, continued across a page break.
    • Point alpha.

Question 1 cont’d

    • Point beta.
    • Point gamma.
    3 marks
"""
        ems, rows = self._parse(page_text)

        # One block, one group -- the cont'd header must not have split Q1.
        block_ids = {r["question_block_id"] for r in rows}
        groups = {r["question_group"] for r in rows}
        self.assertEqual(block_ids, {1}, f"Expected a single block; got {block_ids}")
        self.assertEqual(groups, {1}, f"Expected a single group; got {groups}")

        # No spurious extra part label (e.g. a fallback "(a)" for the
        # cont'd-header fragment) -- only the two real parts exist.
        parts = {r["question_part"] for r in rows}
        self.assertEqual(parts, {"(a)", "(b)"}, f"Unexpected parts: {parts}")

        # All three bullets on either side of the cont'd line attribute to (b).
        b_texts = [r["point_text"] for r in rows if r["question_part"] == "(b)"]
        self.assertIn("Point alpha.", b_texts)
        self.assertIn("Point beta.", b_texts)
        self.assertIn("Point gamma.", b_texts)

        # Part (a)'s own content is untouched by the merge.
        a_texts = [r["point_text"] for r in rows if r["question_part"] == "(a)"]
        self.assertEqual(a_texts, ["Point one."])

    def test_genuine_next_question_still_starts_a_new_block(self):
        """Regression guard: a genuine 'Question 2' opener (no 'cont'd'
        suffix) immediately after Question 1's content must still start a
        new block/group -- only the false-positive 'cont'd' case is
        filtered."""
        page_text = """\
Question 1

S.O: 1.1

KC IA APP
(a) First question's only part.
    • Alpha item.
    1 mark

Question 2

S.O: 2.1

KC IA APP
(a) Second question's only part.
    • Beta item.
    1 mark
"""
        ems, rows = self._parse(page_text)

        q1_rows = [r for r in rows if r["question_num"] == "1"]
        q2_rows = [r for r in rows if r["question_num"] == "2"]
        self.assertTrue(q1_rows and q2_rows)

        q1_blocks = {r["question_block_id"] for r in q1_rows}
        q2_blocks = {r["question_block_id"] for r in q2_rows}
        self.assertEqual(len(q1_blocks), 1)
        self.assertEqual(len(q2_blocks), 1)
        self.assertNotEqual(
            q1_blocks, q2_blocks,
            "Genuine Question 2 opener must start a distinct block from Question 1",
        )

        self.assertEqual([r["point_text"] for r in q1_rows], ["Alpha item."])
        self.assertEqual([r["point_text"] for r in q2_rows], ["Beta item."])


# ═══════════════════════════════════════════════════════════════════════════════
class TestPartLetterToRomanIntroLineBridge(unittest.TestCase):
    """_RE_PART must bridge a short intro/label line between a lettered part
    and its first roman-numeral sub-part (e.g. "(b) \nFeatures of a
    contract:  \n  \n(i) ..."), not just a pure-whitespace gap -- confirmed
    on Principles_of_Business Paper 02 Question 4, part (b).

    NOTE on scope: the fix only extends how the LETTER is associated with
    its FIRST roman numeral. The existing architecture (verified directly
    against the live document) has never split a lettered part into
    separate "(b)(i)" / "(b)(ii)" segments -- _RE_PART captures only ONE
    inline roman group per letter match, so all text from a letter match up
    to the NEXT letter match (including any "(ii)", "(iii)", ... markers
    within it) is already bundled into one segment under that first roman's
    label. Q2's part (b) and Q4's own part (c) -- both cited as "already
    working correctly" -- exhibit exactly this same bundling when checked
    directly (confirmed via a live-PDF enumeration, not assumed), not
    separate (b)(i)/(b)(ii) rows. So the fixture below asserts the fix
    restores Q4(b) to that SAME bundled pattern (one "(b)(i)" segment
    containing both (i)'s and (ii)'s content) -- not a new capability to
    split on every subsequent roman numeral, which is out of scope for a
    change to _RE_PART's letter-to-first-roman association.
    """

    def _parse(self, page_text):
        mock_fitz = types.ModuleType("fitz")
        mock_doc = _make_mock_doc([(108, page_text)])
        mock_fitz.open = MagicMock(return_value=mock_doc)

        with patch.dict("sys.modules", {"fitz": mock_fitz}):
            if "extract_mark_scheme" in sys.modules:
                del sys.modules["extract_mark_scheme"]
            import extract_mark_scheme as ems
            ems._FITZ_AVAILABLE = True
            ems.llm_extract_mark_points = MagicMock(return_value=[])
            rows = ems.parse_mark_scheme("fake.pdf", 1, 1, dry_run=True)
        return ems, rows

    def test_q4b_shape_intro_line_no_longer_produces_spurious_standalone_part(self):
        """Reproduces the confirmed Q4(b) shape: letter, intro line, blank
        lines, first roman numeral, content, more content, second roman
        numeral, content. Must NOT produce an empty (b) or a standalone
        "(i)"/"(ii)" part; both sub-parts' content must fall under (b)(i)."""
        page_text = """\
Question 4

S.O: 4.1

KC IA APP
(a) A simple first part.
    • Point zero.
    1 mark

(b)
Features of a contract:

(i)
    • Offer and acceptance point.
    • Point about acceptance.

(ii)
    • Consideration point.
    • Point about exchange.
4 marks

(c) A final part.
    • Point final.
    1 mark
"""
        ems, rows = self._parse(page_text)

        parts = {r["question_part"] for r in rows if r["question_num"] == "4"}
        self.assertNotIn("(i)", parts, f"Spurious standalone '(i)' part found: {parts}")
        self.assertNotIn("(ii)", parts, f"Spurious standalone '(ii)' part found: {parts}")
        self.assertEqual(parts, {"(a)", "(b)(i)", "(c)"}, f"Unexpected part set: {parts}")

        b_rows = [r for r in rows if r["question_num"] == "4" and r["question_part"] == "(b)(i)"]
        self.assertTrue(b_rows, "Expected (b)(i) to be non-empty")
        b_texts = [r["point_text"] for r in b_rows]
        self.assertIn("Offer and acceptance point.", b_texts)
        self.assertIn("Point about acceptance.", b_texts)
        self.assertIn("Consideration point.", b_texts)
        self.assertIn("Point about exchange.", b_texts)

        # (a) and (c) are untouched by the (b) fix.
        a_texts = [r["point_text"] for r in rows if r["question_part"] == "(a)"]
        c_texts = [r["point_text"] for r in rows if r["question_part"] == "(c)"]
        self.assertEqual(a_texts, ["Point zero."])
        self.assertEqual(c_texts, ["Point final."])

    def test_regression_same_line_letter_and_roman(self):
        """"(a)  (i) text" on one line must still parse as (a)(i)."""
        page_text = """\
Question 1

S.O: 1.1

KC IA APP
(a)  (i) Same-line intro text.
    • Item one.
    • Item two.
    2 marks
"""
        ems, rows = self._parse(page_text)
        parts = {r["question_part"] for r in rows}
        self.assertEqual(parts, {"(a)(i)"})
        texts = [r["point_text"] for r in rows]
        self.assertEqual(texts, ["Item one.", "Item two."])

    def test_regression_whitespace_only_letter_and_roman(self):
        """"(a)\\n(i) text" (pure whitespace/blank-line gap, no intro line)
        must still parse as (a)(i) -- the Q1/Q2/Q5 pattern."""
        page_text = """\
Question 1

S.O: 1.1

KC IA APP
(a)
(i) Whitespace-gap intro text.
    • Item alpha.
    • Item beta.
    2 marks
"""
        ems, rows = self._parse(page_text)
        parts = {r["question_part"] for r in rows}
        self.assertEqual(parts, {"(a)(i)"})
        texts = [r["point_text"] for r in rows]
        self.assertEqual(texts, ["Item alpha.", "Item beta."])

    def test_regression_lettered_part_with_no_roman_numeral(self):
        """A plain lettered part with no roman numeral at all must still
        parse as a bare "(b)", not swallow a nonexistent roman numeral or
        bleed into the next lettered part."""
        page_text = """\
Question 1

S.O: 1.1

KC IA APP
(a) An unrelated first part.
    • First item.
    1 mark

(b)  Some content with no sub-parts.
    • Second item.
    • Third item.
    2 marks

(c) A final part.
    • Fourth item.
    1 mark
"""
        ems, rows = self._parse(page_text)
        parts = {r["question_part"] for r in rows}
        self.assertEqual(parts, {"(a)", "(b)", "(c)"})

        b_texts = [r["point_text"] for r in rows if r["question_part"] == "(b)"]
        self.assertEqual(b_texts, ["Second item.", "Third item."])
        c_texts = [r["point_text"] for r in rows if r["question_part"] == "(c)"]
        self.assertEqual(c_texts, ["Fourth item."])


# ═══════════════════════════════════════════════════════════════════════════════
class TestRubricInstructionFragmentClassification(unittest.TestCase):
    """classify_artifact_and_exclusion must flag CXC rubric-instruction
    fragments (short marking-guidance phrases that _extract_bullets()'s
    inline-numeric-answer pass mistakes for content) as parser_artifact=1
    -- all ten confirmed verbatim from the live Principles_of_Business
    Paper 02 CSV."""

    def _import_ems(self):
        mock_fitz = types.ModuleType("fitz")
        mock_fitz.open = MagicMock()
        with patch.dict("sys.modules", {"fitz": mock_fitz}):
            if "extract_mark_scheme" in sys.modules:
                del sys.modules["extract_mark_scheme"]
            import extract_mark_scheme as ems
        return ems

    CONFIRMED_FRAGMENTS = [
        "Any two services described  each 2 ×",
        "Stating service",
        "Identifying benefit",
        "Elaborating",
        "Explaining any two circumstances,  each",
        "Identifying circumstance,",
        "Describing two measures,  each",
        "Identifying measure,",
        "Outlining three ways,  each",
        "Identifying ways,",
    ]

    def test_all_confirmed_fragments_flagged_as_artifact(self):
        ems = self._import_ems()
        for fragment in self.CONFIRMED_FRAGMENTS:
            with self.subTest(fragment=fragment):
                parser_artifact, excluded_reason = ems.classify_artifact_and_exclusion(fragment)
                self.assertEqual(
                    parser_artifact, "1",
                    f"Expected parser_artifact=1 for {fragment!r}, got {parser_artifact!r}",
                )
                self.assertEqual(excluded_reason, "")

    def test_real_content_starting_with_rubric_verb_not_misclassified(self):
        """A plausible, realistic FULL sentence that happens to start with
        one of the rubric-vocabulary verbs must NOT be misclassified --
        the distinguishing signal is that real content carries substantive
        content beyond the verb, which these short fragments never do."""
        ems = self._import_ems()
        real_sentences = [
            "Explaining that the entrepreneur must take financial risks in starting a new venture.",
            "Explaining the difference between simple and specialty contracts in detail.",
            "Identifying the key stakeholders including managers, employees, and shareholders in the business.",
            "Stating clearly the three main functions of management as outlined in the syllabus.",
            "Describing the process by which a contract becomes legally binding under common law.",
            "Outlining the four main economic systems used across the Caribbean region today.",
            "Elaborating on the positive and negative effects of globalisation on small economies.",
        ]
        for sentence in real_sentences:
            with self.subTest(sentence=sentence):
                parser_artifact, excluded_reason = ems.classify_artifact_and_exclusion(sentence)
                self.assertEqual(
                    parser_artifact, "0",
                    f"Real content wrongly flagged as artifact: {sentence!r}",
                )


# ═══════════════════════════════════════════════════════════════════════════════
class TestBundledSegmentAllocSummation(unittest.TestCase):
    """_extract_mark_alloc() must SUM multiple distinct parenthesized
    "(N marks)" totals within one bundled segment, not take max() of them
    -- confirmed via Principles_of_Business Paper 02 Question 4(c)(i): a
    4-mark continuous-prose passage (no bullet markers) plus a separate
    2-mark bulleted list were bundled into one segment, and the previous
    max()-based alloc (4) was already satisfied by the 2-mark list's
    bullets alone, so the LLM fallback never fired and the prose passage's
    content silently never appeared in the output at all."""

    def _parse(self, page_text, llm_return=None):
        mock_fitz = types.ModuleType("fitz")
        mock_doc = _make_mock_doc([(108, page_text)])
        mock_fitz.open = MagicMock(return_value=mock_doc)

        with patch.dict("sys.modules", {"fitz": mock_fitz}):
            if "extract_mark_scheme" in sys.modules:
                del sys.modules["extract_mark_scheme"]
            import extract_mark_scheme as ems
            ems._FITZ_AVAILABLE = True
            ems.llm_extract_mark_points = MagicMock(return_value=llm_return or [])
            rows = ems.parse_mark_scheme("fake.pdf", 1, 1, dry_run=True)
        return ems, rows

    # Reproduces the real Q4(c)(i) shape: a bundled (c)(i) segment with a
    # continuous unbulletted prose passage (inline "(1)" tags, no bullet
    # markers, its own real "(4 marks)" total) AND a separate bulleted list
    # (its own real "(2 marks)" total) -- both merged under one roman-
    # numeral-bundled part per the previous session's part-merging fix.
    Q4C_SHAPE_PAGE = """\
Question 4

S.O: 4.1

KC IA APP
(c)
(i) A simple contract is entered into on a daily basis (1) which
satisfies ordinary conditions (1). A specialty contract, by contrast,
must be signed, sealed and delivered (1) and is referred to as a
contract under seal (1).

For distinguishing between contracts (2 x 2) = (4 marks)
For full distinction 4 marks
For partial distinction 1 mark

(ii) Ways of terminating contracts:
    - Agreement
    - Performance - Breach
    - Frustration
    - Lapse of time

For listing any two ways; 1 mark each
(2 x 1) = (2 marks)

(d) A final, unrelated part.
    • Final point.
    1 mark
"""

    def test_bundled_alloc_is_summed_not_maxed(self):
        """Direct unit check on _extract_mark_alloc(): the (c)(i) segment's
        real total is 4 + 2 = 6, not max(4, 2) = 4."""
        ems, _ = self._parse(self.Q4C_SHAPE_PAGE)
        # Reconstruct the (c)(i) segment text the same way parse_mark_scheme does.
        full_text = self.Q4C_SHAPE_PAGE
        part_splits = list(ems._RE_PART_WITH_INTRO_BRIDGE.finditer(full_text))
        labels = [
            (f"({pm.group(1)})" if not pm.group(2) else f"({pm.group(1)})({pm.group(2).lower()})", pm.start())
            for pm in part_splits
        ]
        c_start = [pos for lbl, pos in labels if lbl == "(c)(i)"][0]
        d_start = [pos for lbl, pos in labels if lbl == "(d)"][0]
        seg_text = full_text[c_start:d_start]
        self.assertEqual(ems._extract_mark_alloc(seg_text), 6)

    def test_prose_content_is_flagged_for_review_not_silently_dropped(self):
        """End-to-end via parse_mark_scheme(): the corrected alloc (6) now
        exceeds the naive bullet count (4: Agreement/Performance-Breach/
        Frustration/Lapse of time), so the bullet-undercount LLM fallback
        fires instead of emitting only the 4 naive bullets. Under dry_run,
        this means a REVIEW NEEDED row for the full segment -- the prose
        passage's existence is now signalled, never silently absent."""
        ems, rows = self._parse(self.Q4C_SHAPE_PAGE)

        c_rows = [r for r in rows if r["question_num"] == "4" and r["question_part"] == "(c)(i)"]
        self.assertTrue(c_rows, "Expected at least one row for (c)(i), got none")

        # Never the naive-bullets-only outcome (which silently drops the
        # prose passage) -- either genuine content or a REVIEW NEEDED flag.
        review_rows = [r for r in c_rows if "[REVIEW NEEDED:" in r["point_text"]]
        naive_only = (
            len(review_rows) == 0
            and {r["point_text"] for r in c_rows} == {"Agreement", "Performance - Breach", "Frustration", "Lapse of time"}
        )
        self.assertFalse(
            naive_only,
            f"(c)(i) fell back to only the naive 4 termination-method bullets, "
            f"silently dropping the prose passage: {c_rows}",
        )
        self.assertTrue(review_rows, f"Expected a REVIEW NEEDED row for (c)(i); got {c_rows}")

    def test_llm_fallback_receives_the_corrected_alloc_and_extracts_prose(self):
        """A live (non-dry-run) call: with per-group splitting (added in the
        grouping/capping task), the fallback fires for the PROSE group
        specifically (its own 4-mark cap) -- the termination-methods
        group's own bullets (4) already meet its own 2-mark cap, so it
        never needs the fallback at all. This is a precision IMPROVEMENT
        over the prior whole-segment alloc=6 behaviour: the LLM is now
        asked to extract against the correct 4-mark target for the prose
        passage specifically, not an inflated 6-mark target for the whole
        bundled segment."""
        llm_result = [
            {"point_text": "Simple contracts are entered into daily and need only satisfy ordinary conditions.", "marks_value": 2},
            {"point_text": "Specialty contracts must be signed, sealed, delivered, and are contracts under seal.", "marks_value": 2},
        ]
        mock_fitz = types.ModuleType("fitz")
        mock_doc = _make_mock_doc([(108, self.Q4C_SHAPE_PAGE)])
        mock_fitz.open = MagicMock(return_value=mock_doc)

        with patch.dict("sys.modules", {"fitz": mock_fitz}):
            if "extract_mark_scheme" in sys.modules:
                del sys.modules["extract_mark_scheme"]
            import extract_mark_scheme as ems
            ems._FITZ_AVAILABLE = True
            ems.llm_extract_mark_points = MagicMock(return_value=llm_result)
            rows = ems.parse_mark_scheme("fake.pdf", 1, 1, dry_run=False)

        ems.llm_extract_mark_points.assert_called_once()
        called_alloc = ems.llm_extract_mark_points.call_args[0][1]
        self.assertEqual(called_alloc, 4, "LLM fallback must receive the prose group's own 4-mark cap")

        c_rows = [r for r in rows if r["question_num"] == "4" and r["question_part"] == "(c)(i)"]
        point_texts = [r["point_text"] for r in c_rows]
        self.assertIn(
            "Simple contracts are entered into daily and need only satisfy ordinary conditions.",
            point_texts,
        )


# ═══════════════════════════════════════════════════════════════════════════════
class TestMarkGroupAssignment(unittest.TestCase):
    """mark_group_id / group_max_marks assignment (CXC's "any N of M items,
    X marks" convention). Every row gets a real, non-null mark_group_id; a
    bundled multi-cap segment (Q4(c)(i)'s real shape) is split into separate
    groups with their own caps, not one flat sum."""

    def _parse(self, page_text, llm_return=None, dry_run=True):
        mock_fitz = types.ModuleType("fitz")
        mock_doc = _make_mock_doc([(108, page_text)])
        mock_fitz.open = MagicMock(return_value=mock_doc)

        with patch.dict("sys.modules", {"fitz": mock_fitz}):
            if "extract_mark_scheme" in sys.modules:
                del sys.modules["extract_mark_scheme"]
            import extract_mark_scheme as ems
            ems._FITZ_AVAILABLE = True
            ems.llm_extract_mark_points = MagicMock(return_value=llm_return or [])
            rows = ems.parse_mark_scheme("fake.pdf", 1, 1, dry_run=dry_run)
        return ems, rows

    def test_single_group_segment_still_gets_a_real_group_id_and_cap(self):
        """The common single-answer case (one part, one allocation
        statement, no internal sub-grouping) must still get a non-null
        mark_group_id covering all its rows, and group_max_marks equal to
        the segment's total -- grading logic should never have to
        special-case 'no group' vs 'one group'."""
        page_text = """\
Question 1

S.O: 1.1

KC IA APP
(a) A simple part with no internal sub-grouping.
    • First item.
    • Second item.
    2 marks
"""
        ems, rows = self._parse(page_text)
        self.assertEqual(len(rows), 2)
        group_ids = {r["mark_group_id"] for r in rows}
        self.assertEqual(len(group_ids), 1)
        self.assertNotIn(None, group_ids)
        self.assertNotIn("", group_ids)
        for r in rows:
            self.assertEqual(r["group_max_marks"], 2)

    def test_q4c_shape_splits_into_separate_capped_groups(self):
        """Reproduces the real Q4(c)(i) shape: a bundled segment with a
        4-mark continuous-prose group (no bullets) and a 2-mark bulleted
        group. Must split into TWO groups with their own caps (4, 2), not
        one flat 6-mark sum -- and the naive bulleted group (termination
        methods, 4 bullets >= its own 2-mark cap) needs no LLM fallback at
        all, while the prose group does."""
        llm_result = [
            {"point_text": "Define a simple contract as one entered into daily.", "marks_value": 2},
            {"point_text": "Define a specialty contract as one that must be sealed.", "marks_value": 2},
        ]
        ems, rows = self._parse(TestBundledSegmentAllocSummation.Q4C_SHAPE_PAGE,
                                llm_return=llm_result, dry_run=False)

        c_rows = [r for r in rows if r["question_num"] == "4" and r["question_part"] == "(c)(i)"]
        group_ids = {r["mark_group_id"] for r in c_rows}
        self.assertEqual(len(group_ids), 2, f"Expected 2 distinct groups; got {group_ids}")

        caps_by_group = {r["mark_group_id"]: r["group_max_marks"] for r in c_rows}
        self.assertEqual(sorted(caps_by_group.values()), [2, 4])

        # The prose group's rows are the LLM's own points; the bulleted
        # group's rows are the naive termination-method bullets.
        prose_group_id = next(gid for gid, cap in caps_by_group.items() if cap == 4)
        bullet_group_id = next(gid for gid, cap in caps_by_group.items() if cap == 2)

        prose_texts = {r["point_text"] for r in c_rows if r["mark_group_id"] == prose_group_id}
        self.assertEqual(
            prose_texts,
            {"Define a simple contract as one entered into daily.",
             "Define a specialty contract as one that must be sealed."},
        )
        # The naive third-pass "inline numeric-answer" heuristic also picks
        # up the group's own closing "(2 x 1) = (2 marks)" line as a
        # spurious extra "bullet" once "2 marks" is stripped from it (this
        # matches the real confirmed CSV behaviour -- it's flagged
        # parser_artifact=1 downstream, not something this task changes).
        bullet_group_rows = [r for r in c_rows if r["mark_group_id"] == bullet_group_id]
        real_texts = {r["point_text"] for r in bullet_group_rows if r["parser_artifact"] != "1"}
        self.assertEqual(real_texts, {"Agreement", "Performance - Breach", "Frustration", "Lapse of time"})

    def test_q3d_shape_tiered_exclusivity_flagged_needs_manual_entry(self):
        """Reproduces Q3(d)'s real tiered-exclusivity shape: 4 candidate
        items, "fully explaining 3 marks each ... (6 marks) ... For
        partially explaining (1-2 marks each)". A simple sum-then-cap model
        cannot express this -- rows must be flagged needs_manual_entry=1,
        not silently auto-summed as if it were an ordinary flat group."""
        page_text = """\
Question 3

S.O: 3.1

KC IA APP
(d)  Packaging

    • Protection
    By providing an outer wrapper, packaging protects goods.

    • Promotion
    The design of a package makes the item appealing to customers.

    • Provision of customer information
    A package's label provides details on the product.

    • Serving as a functional/keepsake container
    A package can be reused after the item is consumed.

For fully explaining 3 marks each (2 x 3)
(6 marks)
For partially explaining (1-2 marks each)
"""
        ems, rows = self._parse(page_text)
        d_rows = [r for r in rows if r["question_num"] == "3" and r["question_part"] == "(d)"]
        self.assertTrue(d_rows)
        self.assertTrue(
            all(r["needs_manual_entry"] == "1" for r in d_rows),
            f"Expected all Q3(d) rows flagged needs_manual_entry=1; got {d_rows}",
        )
        # Still gets a best-effort group id/cap -- Stage 2 corrects by hand,
        # this doesn't block extraction from proceeding.
        self.assertTrue(all(r["mark_group_id"] for r in d_rows))

    def test_non_tiered_multi_bullet_group_not_flagged(self):
        """Regression guard: an ordinary multi-bullet group (2+ items, a
        flat 'N marks each' allocation with NO partial-credit alternative)
        must NOT be flagged needs_manual_entry -- only genuine full/partial
        tiered-alternative shapes are."""
        page_text = """\
Question 1

S.O: 1.1

KC IA APP
(a) Reasons why firms merge.
    • Increased market share.
    • Reduced competition.
    • Economies of scale.
    2 marks
"""
        ems, rows = self._parse(page_text)
        self.assertTrue(rows)
        self.assertTrue(all(r["needs_manual_entry"] == "0" for r in rows))

    def test_zero_alloc_group_never_hard_capped_at_zero(self):
        """A group where no '(N marks)' statement was found at all (alloc=0)
        must not zero-cap real bullet content -- group_max_marks falls back
        to None (uncapped) rather than 0, and mark_group_id is still set."""
        page_text = """\
Question 1

S.O: 1.1

KC IA APP
(a) A part with bullets but no explicit mark statement.
    • First point.
    • Second point.
"""
        ems, rows = self._parse(page_text)
        self.assertEqual(len(rows), 2)
        for r in rows:
            self.assertIsNotNone(r["mark_group_id"])
            self.assertIsNone(r["group_max_marks"])


# ═══════════════════════════════════════════════════════════════════════════════
class TestPhantomGroupResolution(unittest.TestCase):
    """A duplicate "(N marks)" restatement in the source (confirmed verbatim
    on Principles_of_Business Paper 02 Question 5(a)(i), source page 118:
    "...2 x 2(4 marks) / For partial outline, 1 mark / (4 marks)") splits
    what is really ONE combined answer into three groups -- the middle one
    with zero native bullets, always LLM-fallback-derived, and (confirmed
    from a real run) filled with generic ordinal-placeholder text
    ("Complete outline of the first point/factor", etc.) rather than real
    content. _resolve_phantom_groups() must merge the two real flanking
    groups into one (single cap, not summed), drop the phantom's fabricated
    rows, and flag the result needs_manual_entry=1."""

    # Reproduces the real Q5(a)(i) shape: (i)'s 6-item "ways" list (cap 4,
    # duplicate-restated total -- phantom group between the two real ones),
    # (ii)'s 4-item "measures" list (its own single, non-duplicated cap 4).
    Q5A_SHAPE_PAGE = """\
Question 5

S.O: 5.1

KC IA APP
(a)
(i) Ways in which government can regulate business activity:
    • Passing laws to protect the environment.
    • Setting rules on waste disposal.
    • Insisting on price guidelines.
    • Helping businesses expand via loans.
    • Requiring safety regulations.
    • Setting up training schools.

For any two ways fully outlined, 2 marks each 2 x 2(4 marks)
For partial outline, 1 mark

                                                        (4 marks)

(ii) Measures governments can take to protect consumers:
    • Governments can make laws for a code of conduct.
    • Governments can require business licensing.
    • Governments can set price controls.
    • Governments can require regular inspections.

Describing two measures, 2 marks each

(2 x 2) = (4 marks)
Identifying measure, 1 mark
Elaborating, 1 mark

(b) A final, unrelated part.
    • Final point.
    1 mark
"""

    # The exact fabricated-placeholder shape confirmed from a real run.
    PHANTOM_LLM_RESULT = [
        {"point_text": "Complete outline of the first point/factor", "marks_value": 2},
        {"point_text": "Partial outline of the first point/factor", "marks_value": 1},
        {"point_text": "Complete outline of the second point/factor", "marks_value": 2},
        {"point_text": "Partial outline of the second point/factor", "marks_value": 1},
    ]

    def _parse(self, page_text, llm_return=None):
        mock_fitz = types.ModuleType("fitz")
        mock_doc = _make_mock_doc([(108, page_text)])
        mock_fitz.open = MagicMock(return_value=mock_doc)

        with patch.dict("sys.modules", {"fitz": mock_fitz}):
            if "extract_mark_scheme" in sys.modules:
                del sys.modules["extract_mark_scheme"]
            import extract_mark_scheme as ems
            ems._FITZ_AVAILABLE = True
            ems.llm_extract_mark_points = MagicMock(return_value=llm_return or [])
            rows = ems.parse_mark_scheme("fake.pdf", 1, 1, dry_run=False)
        return ems, rows

    def test_q5a_shape_phantom_group_dropped_and_flanking_groups_merged(self):
        ems, rows = self._parse(self.Q5A_SHAPE_PAGE, llm_return=self.PHANTOM_LLM_RESULT)

        # The LLM is called exactly once -- only for the phantom middle
        # group (cap=4); (ii)'s own 4 bullets already meet its own cap=4,
        # so it never needs the fallback.
        ems.llm_extract_mark_points.assert_called_once()
        called_alloc = ems.llm_extract_mark_points.call_args[0][1]
        self.assertEqual(called_alloc, 4)

        a_rows = [r for r in rows if r["question_num"] == "5" and r["question_part"] == "(a)(i)"]

        # None of the fabricated placeholder text survives.
        point_texts = [r["point_text"] for r in a_rows]
        for fabricated in self.PHANTOM_LLM_RESULT:
            self.assertNotIn(fabricated["point_text"], point_texts)

        # Exactly ONE group remains for (a)(i), not three.
        group_ids = {r["mark_group_id"] for r in a_rows}
        self.assertEqual(len(group_ids), 1, f"Expected 1 merged group; got {group_ids}")

        # The single surviving cap is 4 -- never 8 or 12.
        caps = {r["group_max_marks"] for r in a_rows}
        self.assertEqual(caps, {4})

        # Real content from BOTH flanking groups survived, correctly merged.
        self.assertIn("Passing laws to protect the environment.", point_texts)
        self.assertIn("Governments can make laws for a code of conduct.", point_texts)

        # Every row in the merged group is flagged for manual review -- the
        # underlying structure is itself a tiered/partial-credit case the
        # existing tiered-exclusivity detector cannot re-derive post-merge
        # (the "partial" guidance text lived in the now-dropped group).
        self.assertTrue(
            all(r["needs_manual_entry"] == "1" for r in a_rows),
            f"Expected all merged rows flagged; got {a_rows}",
        )

        # The unrelated (b) part is completely untouched.
        b_rows = [r for r in rows if r["question_num"] == "5" and r["question_part"] == "(b)"]
        self.assertEqual([r["point_text"] for r in b_rows], ["Final point."])
        self.assertEqual(b_rows[0]["needs_manual_entry"], "0")

    def test_q3a_shape_two_genuinely_distinct_groups_unaffected(self):
        """Regression guard: Q3(a)(i)'s real shape (re-verified directly
        against the source PDF this session) -- TWO fully separate lists
        (market structures, capped at 3; retailing methods, capped at 3),
        each with its OWN complete "For listing..., (N marks)" statement
        and its own real bullets, no LLM fallback needed for either. Must
        NOT be merged or flagged -- confirms the phantom-group fix does not
        also collapse a case that only superficially looks similar
        (adjacent groups sharing the same cap value)."""
        page_text = """\
Question 3

S.O: 3.1

KC IA APP
(a)   (i) Examples of market structures are:
    • Perfect competition
    • Monopoly
    • Monopolistic competition
    • Oligopoly

For listing any three examples, 1 mark each (3 x 1)
(3 marks)

(ii) Methods of retailing:
    • Shops
    • Department stores
    • Mail order
    • E-commerce/On-line
    • Telemarketing
    • Vending machines
    • Personal selling

For listing any three examples, 1 mark each (3 x 1)
(3 marks)
"""
        ems, rows = self._parse(page_text)

        ems.llm_extract_mark_points.assert_not_called()

        a_rows = [r for r in rows if r["question_num"] == "3" and r["question_part"] == "(a)(i)"]
        group_ids = {r["mark_group_id"] for r in a_rows}
        self.assertEqual(len(group_ids), 2, f"Expected 2 distinct groups (untouched); got {group_ids}")

        caps_by_group = {r["mark_group_id"]: r["group_max_marks"] for r in a_rows}
        self.assertEqual(sorted(caps_by_group.values()), [3, 3])

        self.assertTrue(
            all(r["needs_manual_entry"] == "0" for r in a_rows),
            f"Q3(a)(i) must not be flagged by the phantom-group fix; got {a_rows}",
        )

        market_group = next(gid for gid in group_ids
                            if any(r["point_text"] == "Perfect competition" for r in a_rows if r["mark_group_id"] == gid))
        retail_group = next(gid for gid in group_ids if gid != market_group)
        market_texts = {r["point_text"] for r in a_rows if r["mark_group_id"] == market_group}
        retail_texts = {r["point_text"] for r in a_rows if r["mark_group_id"] == retail_group}
        self.assertEqual(market_texts, {"Perfect competition", "Monopoly", "Monopolistic competition", "Oligopoly"})
        self.assertEqual(
            retail_texts,
            {"Shops", "Department stores", "Mail order", "E-commerce/On-line",
             "Telemarketing", "Vending machines", "Personal selling"},
        )

    def test_alternate_llm_wording_of_the_same_fabrication_still_merges(self):
        """Confirmed from a real second live run against the SAME source
        text: the non-deterministic LLM fabricated DIFFERENTLY-WORDED
        placeholder text the second time ("Clear and complete outline of
        the first point or concept (1 mark for a partial outline)" instead
        of "Complete outline of the first point/factor") for the identical
        phantom group. The detection pattern must still recognize this
        variant via the shared "outline of the <ordinal> <noun>" core, not
        just the exact first-observed string."""
        alternate_wording_result = [
            {"point_text": "Clear and complete outline of the first point or concept (1 mark for a partial outline)", "marks_value": 2},
            {"point_text": "Clear and complete outline of the second point or concept (1 mark for a partial outline)", "marks_value": 2},
        ]
        ems, rows = self._parse(self.Q5A_SHAPE_PAGE, llm_return=alternate_wording_result)

        a_rows = [r for r in rows if r["question_num"] == "5" and r["question_part"] == "(a)(i)"]
        point_texts = [r["point_text"] for r in a_rows]
        for fabricated in alternate_wording_result:
            self.assertNotIn(fabricated["point_text"], point_texts)

        group_ids = {r["mark_group_id"] for r in a_rows}
        self.assertEqual(len(group_ids), 1, f"Expected 1 merged group; got {group_ids}")
        self.assertEqual({r["group_max_marks"] for r in a_rows}, {4})
        self.assertTrue(all(r["needs_manual_entry"] == "1" for r in a_rows))

    def test_unrecognized_fabrication_wording_flagged_not_merged(self):
        """Safety net: if the LLM fabricates a THIRD, entirely unrecognized
        wording (matching neither observed real placeholder pattern) for
        the same zero-bullet, both-neighbours-matching-cap shape, the fix
        must NOT silently trust it as three independent 4-mark answers --
        it flags the group and both its identically-capped neighbours for
        manual review, but does not merge or drop anything (an unconfirmed
        merge is a worse failure mode than an over-cautious flag)."""
        unrecognized_result = [
            {"point_text": "Something else entirely that does not match the known pattern.", "marks_value": 2},
            {"point_text": "Another fabricated-sounding but unrecognized line.", "marks_value": 2},
        ]
        ems, rows = self._parse(self.Q5A_SHAPE_PAGE, llm_return=unrecognized_result)

        a_rows = [r for r in rows if r["question_num"] == "5" and r["question_part"] == "(a)(i)"]

        # Nothing merged or dropped -- still three groups, three caps of 4.
        group_ids = {r["mark_group_id"] for r in a_rows}
        self.assertEqual(len(group_ids), 3, f"Expected 3 groups (unmerged); got {group_ids}")
        self.assertEqual({r["group_max_marks"] for r in a_rows}, {4})

        # The unrecognized text is still present (not dropped)...
        point_texts = [r["point_text"] for r in a_rows]
        for text in unrecognized_result:
            self.assertIn(text["point_text"], point_texts)

        # ...but EVERY row in all three groups is flagged for manual review,
        # since the (a)+(b) structural signal fired even though (c) did not.
        self.assertTrue(
            all(r["needs_manual_entry"] == "1" for r in a_rows),
            f"Expected all three groups flagged as suspected; got {a_rows}",
        )


# ═══════════════════════════════════════════════════════════════════════════════
class TestOrphanedTotalBulletPartitioning(unittest.TestCase):
    """_split_mark_groups() must correctly partition bullets across groups
    even when a parenthesized total appears in the WRONG raw position --
    confirmed real case: Principles_of_Business Paper 02 Question 1(a)(i)
    (source page 109). (i)'s definition (3 bullets) is followed by
    non-parenthesized guidance with no total of its own; THEN "(ii) Reasons
    why persons may start a business:" begins a new 6-bullet list; ONLY
    THEN does "(2 marks)" appear -- (i)'s own total, PDF-extraction-ordered
    after the unrelated (ii) bullets instead of right after its own.

    Confirmed root cause (re-verified against the real code, NOT the task's
    original hypothesis): _split_mark_groups()'s position-based splitting
    was already correct -- it is not "assigning all bullets to the first
    group" as a standalone bug. The real issue is that the "(2 marks)"
    token's own RAW POSITION in the linearly-extracted text is genuinely
    downstream of (ii)'s bullets, so naive from-previous-total-to-this-total
    slicing swallows both bullet clusters into one span. The fix detects
    this specific "orphaned total" shape (preceded by a bullet-list item,
    not a label/guidance line) and redirects it to close the correct
    earlier span at the intervening roman-numeral marker instead.
    """

    Q1A_SHAPE_PAGE = """\
Question 1

S.O: 1.1

KC IA APP
(a) (i)
Entrepreneurship is defined as:
• Willingness to take risk in the business
• The art of identifying a need and establishing a venture to address that need
• Investing of one's resources to create a business

For complete definition of term 2 marks
For partial definition 1 mark

 (ii) Reasons why persons may start a business:
• To invest surplus money
• To create self-employment
• To satisfy a need in the community
• To utilize his/her expertise
• To be his/her own boss
• To realize a dream

(2 marks)
Any four reasons stated, 1 mark for each 4 x 1 mark        (4 marks)
"""

    def _parse(self, page_text, llm_return=None):
        mock_fitz = types.ModuleType("fitz")
        mock_doc = _make_mock_doc([(108, page_text)])
        mock_fitz.open = MagicMock(return_value=mock_doc)

        with patch.dict("sys.modules", {"fitz": mock_fitz}):
            if "extract_mark_scheme" in sys.modules:
                del sys.modules["extract_mark_scheme"]
            import extract_mark_scheme as ems
            ems._FITZ_AVAILABLE = True
            ems.llm_extract_mark_points = MagicMock(return_value=llm_return or [])
            rows = ems.parse_mark_scheme("fake.pdf", 1, 1, dry_run=False)
        return ems, rows

    def test_q1a_shape_bullets_correctly_partitioned_no_llm_needed(self):
        ems, rows = self._parse(self.Q1A_SHAPE_PAGE)

        a_rows = [r for r in rows if r["question_num"] == "1" and r["question_part"] == "(a)(i)"]
        groups = {}
        for r in a_rows:
            groups.setdefault(r["mark_group_id"], []).append(r)
        self.assertEqual(len(groups), 2, f"Expected 2 groups; got {groups.keys()}")

        g1 = next(g for g in groups.values() if g[0]["group_max_marks"] == 2)
        g2 = next(g for g in groups.values() if g[0]["group_max_marks"] == 4)

        g1_texts = {r["point_text"] for r in g1}
        g2_texts = {r["point_text"] for r in g2}
        self.assertEqual(
            g1_texts,
            {"Willingness to take risk in the business",
             "The art of identifying a need and establishing a venture to address that need",
             "Investing of one's resources to create a business"},
        )
        self.assertEqual(
            g2_texts,
            {"To invest surplus money", "To create self-employment",
             "To satisfy a need in the community", "To utilize his/her expertise",
             "To be his/her own boss", "To realize a dream"},
        )

        # Critically: g2 now has 6 real bullets against a cap of 4, so the
        # LLM fallback must never be invoked for it (or for g1, which has
        # 3 bullets against a cap of 2) -- confirms the misassignment fix
        # eliminates the fabrication risk at the source, not just flags it.
        ems.llm_extract_mark_points.assert_not_called()

    def test_q4c_regression_explicit_rerun(self):
        """Explicit re-run (not just assumed non-interference) of Q4(c)(i)'s
        already-fixed multi-group shape."""
        llm_result = [
            {"point_text": "Define a simple contract as one entered into daily.", "marks_value": 2},
            {"point_text": "Define a specialty contract as one that must be sealed.", "marks_value": 2},
        ]
        ems, rows = self._parse(TestBundledSegmentAllocSummation.Q4C_SHAPE_PAGE, llm_return=llm_result)
        c_rows = [r for r in rows if r["question_num"] == "4" and r["question_part"] == "(c)(i)"]
        group_ids = {r["mark_group_id"] for r in c_rows}
        self.assertEqual(len(group_ids), 2, f"Q4(c)(i) regressed: expected 2 groups, got {group_ids}")
        self.assertEqual(sorted({r["group_max_marks"] for r in c_rows}), [2, 4])

    def test_q5a_regression_explicit_rerun(self):
        """Explicit re-run (not just assumed non-interference) of Q5(a)(i)'s
        already-fixed phantom-group-merge shape."""
        ems, rows = self._parse(
            TestPhantomGroupResolution.Q5A_SHAPE_PAGE,
            llm_return=TestPhantomGroupResolution.PHANTOM_LLM_RESULT,
        )
        a_rows = [r for r in rows if r["question_num"] == "5" and r["question_part"] == "(a)(i)"]
        group_ids = {r["mark_group_id"] for r in a_rows}
        self.assertEqual(len(group_ids), 1, f"Q5(a)(i) regressed: expected 1 merged group, got {group_ids}")
        self.assertEqual({r["group_max_marks"] for r in a_rows}, {4})


# ═══════════════════════════════════════════════════════════════════════════════
class TestUnconditionalLLMFallbackFlag(unittest.TestCase):
    """ANY row produced via the LLM fallback path must be needs_manual_entry=1
    UNCONDITIONALLY -- not just rows matching a known fabrication pattern.
    Confirmed necessary: the LLM's fabrication wording is non-deterministic
    (three distinct templates observed across repeat runs against the same
    source text in prior sessions), so pattern-matching alone is
    fundamentally unreliable as the sole review-worthiness signal."""

    def _parse(self, page_text, llm_return=None):
        mock_fitz = types.ModuleType("fitz")
        mock_doc = _make_mock_doc([(108, page_text)])
        mock_fitz.open = MagicMock(return_value=mock_doc)

        with patch.dict("sys.modules", {"fitz": mock_fitz}):
            if "extract_mark_scheme" in sys.modules:
                del sys.modules["extract_mark_scheme"]
            import extract_mark_scheme as ems
            ems._FITZ_AVAILABLE = True
            ems.llm_extract_mark_points = MagicMock(return_value=llm_return or [])
            rows = ems.parse_mark_scheme("fake.pdf", 1, 1, dry_run=False)
        return ems, rows

    def test_llm_derived_rows_flagged_even_when_content_looks_genuinely_real(self):
        """Content that does NOT match any known fabrication pattern (looks
        like a perfectly plausible, well-grounded real extraction) must
        STILL be flagged, since "came from an LLM" is now the signal, not
        "looks fabricated". Uses Q4(c)(i)'s real shape, whose earlier
        session trusted this exact kind of output as correct without
        flagging it."""
        llm_result = [
            {"point_text": "A simple contract is entered into daily and needs only satisfy ordinary conditions.", "marks_value": 2},
            {"point_text": "A specialty contract must be signed, sealed, delivered, and is a contract under seal.", "marks_value": 2},
        ]
        ems, rows = self._parse(TestBundledSegmentAllocSummation.Q4C_SHAPE_PAGE, llm_return=llm_result)

        llm_rows = [r for r in rows if r["point_text"] in {lp["point_text"] for lp in llm_result}]
        self.assertEqual(len(llm_rows), 2)
        self.assertTrue(
            all(r["needs_manual_entry"] == "1" for r in llm_rows),
            f"LLM-derived rows must be flagged unconditionally; got {llm_rows}",
        )

    def test_naive_bullet_rows_unaffected_by_the_unconditional_flag(self):
        """The unconditional flag applies ONLY to LLM-fallback rows -- naive,
        structural-bullet-derived rows in the SAME question (e.g. Q4(c)(i)'s
        termination-methods group, which never needs the fallback) must NOT
        be flagged by this change."""
        llm_result = [{"point_text": "Filler.", "marks_value": 4}]
        ems, rows = self._parse(TestBundledSegmentAllocSummation.Q4C_SHAPE_PAGE, llm_return=llm_result)

        bullet_rows = [
            r for r in rows
            if r["point_text"] in {"Agreement", "Performance - Breach", "Frustration", "Lapse of time"}
        ]
        self.assertEqual(len(bullet_rows), 4)
        self.assertTrue(all(r["needs_manual_entry"] == "0" for r in bullet_rows))


# ═══════════════════════════════════════════════════════════════════════════════
class TestFallbackTriggerUsesPostClassificationCount(unittest.TestCase):
    """The "call LLM fallback" decision must count only bullets that SURVIVE
    artifact classification, not the raw bullet count -- confirmed real
    cases: Principles_of_Business Paper 02 Question 4(a) (source page 116)
    and Question 4(c)(i)'s group g2 (source pages 116-117). Investigated the
    actual current code directly (not assumed from prior session
    descriptions): the fallback decision lived at
    `needs_fallback = group_cap > 0 and len(bullets) < group_cap`, computed
    from the RAW _extract_bullets() output, with classify_artifact_and_
    exclusion() only ever invoked later, per-row, when building each row --
    after the decision to skip the fallback had already been made.

    A second, deeper finding surfaced while verifying this fix: "Full
    definition"/"Partial definition" (Q4(a)'s exact fabricated "bullets")
    were not flagged as artifacts by ANY existing pattern -- reordering
    classification before the decision, as literally requested, would not
    by itself have fixed Q4(a) at all. A narrow, vocabulary-grounded
    extension (_RE_ARTIFACT_TIER_LABEL_FRAGMENT, restricted to the CXC
    tier-graded noun set: definition/distinction/explanation/outline/
    description/answer -- not [a-z]+ generally, so real content like "Full
    disclosure" or "Full employment" is never caught) was necessary to
    actually achieve the task's required outcome."""

    def _parse(self, page_text, llm_return_by_alloc=None):
        mock_fitz = types.ModuleType("fitz")
        mock_doc = _make_mock_doc([(108, page_text)])
        mock_fitz.open = MagicMock(return_value=mock_doc)

        calls: list[int] = []
        llm_return_by_alloc = llm_return_by_alloc or {}

        def fake_llm(text, alloc):
            calls.append(alloc)
            return llm_return_by_alloc.get(alloc, [])

        with patch.dict("sys.modules", {"fitz": mock_fitz}):
            if "extract_mark_scheme" in sys.modules:
                del sys.modules["extract_mark_scheme"]
            import extract_mark_scheme as ems
            ems._FITZ_AVAILABLE = True
            ems.llm_extract_mark_points = fake_llm
            rows = ems.parse_mark_scheme("fake.pdf", 1, 1, dry_run=False)
        return ems, rows, calls

    # Reproduces Q4(a)'s exact real shape (source page 116): continuous
    # prose with inline (1)(1) tags, no real bullet markers, closed by
    # "Definition (2 marks)" then two rubric tier-label lines that the
    # standalone-mark-value-line heuristic mistakes for bullets.
    Q4A_SHAPE_PAGE = """\
Question 4

S.O: 4.1

KC IA APP
(a)
A contract is a legally binding agreement (1) between two or more
persons by which rights and obligations are created. (1)
Definition                                            (2 marks)
Full definition 2 marks
Partial definition 1 mark

(b) A final, unrelated part.
    • Final point one.
    • Final point two.
    2 marks
"""

    def test_q4a_shape_tier_labels_classified_as_artifacts_and_fallback_triggers(self):
        real_definition = (
            "A contract is a legally binding agreement between two or more "
            "persons by which rights and obligations are created."
        )
        ems, rows, calls = self._parse(
            self.Q4A_SHAPE_PAGE, llm_return_by_alloc={2: [{"point_text": real_definition, "marks_value": 2}]},
        )

        a_rows = [r for r in rows if r["question_num"] == "4" and r["question_part"] == "(a)"]

        # The three candidate "bullets" ("Definition ()", "Full definition",
        # "Partial definition") must all classify as artifacts.
        for text in ("Definition                                            ()", "Full definition", "Partial definition"):
            self.assertEqual(
                ems.classify_artifact_and_exclusion(text, "")[0], "1",
                f"Expected {text!r} to be classified as an artifact",
            )

        # The fallback must have been invoked (with the group's real cap).
        self.assertIn(2, calls)

        # The real LLM-extracted definition is present, NOT suppressed by
        # the (now-artifact) tier-label rubric lines.
        point_texts = [r["point_text"] for r in a_rows]
        self.assertIn(real_definition, point_texts)

        # None of the tier-label fragments survive as their own rows with
        # generic, ungradeable labels -- only the artifact classification
        # for them + the real extracted content.
        self.assertNotIn("Full definition", point_texts)
        self.assertNotIn("Partial definition", point_texts)

    def test_q4c_g2_shape_single_artifact_bullet_does_not_suppress_fallback(self):
        """Reproduces Q4(c)(i)'s g2 shape: one rubric-instruction-only
        candidate bullet ("Any correct example of a simple contract (1
        mark)"), with the real example content ("Purchase of goods",
        "Transportation", "Supply of services") living elsewhere in the
        segment text but not on their own bullet-marked lines (confirmed
        directly against the real source: this specific list has no "•"
        markers, unlike other bulleted lists in the same document)."""
        page_text = """\
Question 4

S.O: 4.1

KC IA APP
(c) (i) A simple contract is entered into on a daily basis (1) which satisfies conditions (1).

For distinguishing between contracts (2 x 2) = (4 marks)

Examples of simple contracts:

Purchase of goods

Transportation

Supply of services

Any correct example of a simple contract             (1 mark)
"""
        ems, rows, calls = self._parse(page_text, llm_return_by_alloc={
            4: [{"point_text": "A simple contract is entered into on a daily basis.", "marks_value": 4}],
            1: [{"point_text": "Purchase of goods.", "marks_value": 1}],
        })

        c_rows = [r for r in rows if r["question_num"] == "4" and r["question_part"] == "(c)(i)"]
        groups = {}
        for r in c_rows:
            groups.setdefault(r["mark_group_id"], []).append(r)
        self.assertEqual(len(groups), 2, f"Expected 2 groups; got {groups.keys()}")

        g2 = next(g for g in groups.values() if g[0]["group_max_marks"] == 1)

        # The lone artifact "bullet" must not have been accepted as
        # sufficient (1 raw >= cap 1) -- the fallback must have fired.
        self.assertIn(1, calls)

        # The real example content is present in g2, not the artifact alone.
        self.assertIn("Purchase of goods.", [r["point_text"] for r in g2])
        self.assertNotIn(
            "Any correct example of a simple contract             ()",
            [r["point_text"] for r in g2],
        )

    def test_regression_real_bullets_alone_satisfying_alloc_do_not_spuriously_trigger_fallback(self):
        """A group with a MIX of real bullets and one rubric-artifact
        bullet, where the REAL bullets alone already satisfy the cap, must
        NOT trigger the fallback -- only when the real survivor count is
        insufficient, never merely because an artifact is present
        alongside sufficient real content."""
        page_text = """\
Question 1

S.O: 1.1

KC IA APP
(a) Reasons why firms merge.
    • Increased market share.
    • Reduced competition.
    • Economies of scale.
Elaborating 1 mark
(2 marks)
"""
        ems, rows, calls = self._parse(page_text)

        a_rows = [r for r in rows if r["question_num"] == "1" and r["question_part"] == "(a)"]

        # No LLM call at all -- 3 real bullets already meet the 2-mark cap.
        self.assertEqual(calls, [])

        point_texts = [r["point_text"] for r in a_rows]
        self.assertIn("Increased market share.", point_texts)
        self.assertIn("Reduced competition.", point_texts)
        self.assertIn("Economies of scale.", point_texts)
        # The artifact ("Elaborating") is still written to the CSV, just
        # correctly flagged, not silently dropped and not causing a
        # spurious fallback trigger.
        self.assertIn("Elaborating", point_texts)
        elaborating_row = next(r for r in a_rows if r["point_text"] == "Elaborating")
        self.assertEqual(elaborating_row["parser_artifact"], "1")


# ═══════════════════════════════════════════════════════════════════════════════
# Tabular-layout parser (Information_Technology) -- see the module note above
# _RE_TAB_QUESTION_LINE for why this is a separate parser, not a tweak to
# parse_mark_scheme(). Canned text below mirrors the CONFIRMED real structure
# of the Information_Technology Paper 02 specimen PDF (pages 1-9), not an
# invented shape.
_TAB_BOILERPLATE_LINES = [
    "- 2 - ", "01229020/KMS/SPEC 2017 ", "Information Technology ",
    "Paper 02 – General Proficiency ", "Key and Mark Scheme ",
    "SPECIMEN PAPER ", "SECTION I  ", "SO ", "Question ", "Key ", "Mark ",
]

# Page 1 (mirrors real Q1: SO-before-label, mixed colon/dot separators, a
# bare part letter directly scored, no roman children).
_TAB_PAGE_1 = "\n".join(_TAB_BOILERPLATE_LINES + [
    "1. ", " ", " ", " ",
    "(3:5) ", " ", "(a) ", " ", "Web developer ", "Social media specialist ", " ", "2 ",
    "(3:5) (b) ", "Some other content ", " ", "2 ",
    "6:3 ", "(c) ", "Any TWO of: ", "email address ", "username ", " ", "2 ",
    "TOTAL ", "6 ",
])

# Page 2 (mirrors real Q3(a)/(b): SO-before-a-bare-group-header inherited by
# its roman children; a roman child with NO preceding SO at all, whose SO
# arrives embedded mid-content instead (Cell E8/Cell E9 shape); a bare part
# label whose SO arrives AFTER the label, not before).
_TAB_PAGE_2 = "\n".join(_TAB_BOILERPLATE_LINES + [
    "2. ", " ", " ", " ",
    "7.6 ", " ", "(a) ", "(i) ", " ", " ", "3 ", "First half content ", "1 mark ",
    "(ii) ", "4 ", "Second half content ", "2 marks ",
    "(b) ", "(i) ", "6 ", "Cell E8 content ", "1 mark ",
    "5.4 ", "Cell E9 content ", "1 mark ",
    "(c) ", "3.3 ", "1 ", "Encrypt or password ",
    "TOTAL ", "14 ",
])


def _tab_import_ems():
    mock_fitz = types.ModuleType("fitz")
    mock_fitz.open = MagicMock()
    with patch.dict("sys.modules", {"fitz": mock_fitz}):
        if "extract_mark_scheme" in sys.modules:
            del sys.modules["extract_mark_scheme"]
        import extract_mark_scheme as ems
    return ems


def _tab_make_mock_doc(pages_text: list[str]):
    mock_doc = MagicMock()
    mock_doc.__len__.return_value = len(pages_text)
    page_objects = []
    for text in pages_text:
        mp = MagicMock()
        mp.get_text.return_value = text
        page_objects.append(mp)
    mock_doc.__getitem__ = lambda self, i: page_objects[i]
    return mock_doc


def _tab_parse_canned(pages_text, *, llm_return=None):
    """Import extract_mark_scheme with fitz mocked, parse canned tabular
    pages, and stub the LLM fallback (never calls a real model)."""
    mock_fitz = types.ModuleType("fitz")
    mock_doc = _tab_make_mock_doc(pages_text)
    mock_fitz.open = MagicMock(return_value=mock_doc)
    with patch.dict("sys.modules", {"fitz": mock_fitz}):
        if "extract_mark_scheme" in sys.modules:
            del sys.modules["extract_mark_scheme"]
        import extract_mark_scheme as ems
        ems._FITZ_AVAILABLE = True
        ems.llm_extract_mark_points = MagicMock(
            return_value=llm_return if llm_return is not None else []
        )
        rows = ems.parse_mark_scheme_tabular("fake.pdf", start_page=1, end_page=len(pages_text))
    return ems, rows


class TestTabularBoilerplateFilter(unittest.TestCase):
    def test_known_header_lines_filtered(self):
        ems = _tab_import_ems()
        for line in _TAB_BOILERPLATE_LINES:
            self.assertTrue(ems._is_tab_boilerplate(line), f"{line!r} should be boilerplate")

    def test_real_content_line_not_filtered(self):
        ems = _tab_import_ems()
        self.assertFalse(ems._is_tab_boilerplate("Web developer"))

    def test_blank_line_is_boilerplate(self):
        ems = _tab_import_ems()
        self.assertTrue(ems._is_tab_boilerplate("   "))


class TestTabularTokenizer(unittest.TestCase):
    def test_question_line_recognized(self):
        ems = _tab_import_ems()
        self.assertTrue(ems._RE_TAB_QUESTION_LINE.match("1. "))
        self.assertFalse(ems._RE_TAB_QUESTION_LINE.match("1. cont’d "))

    def test_contd_header_filtered_out_not_emitted_as_content(self):
        ems = _tab_import_ems()
        with patch.dict("sys.modules", {"fitz": types.ModuleType("fitz")}):
            pass
        doc = _tab_make_mock_doc(["1. \n(a) \nreal content \n2 \n2. cont’d \nmore content \n"])
        with patch.object(ems, "fitz", MagicMock(open=MagicMock(return_value=doc))):
            tokens = ems._tab_tokenize("fake.pdf", 1, 1)
        contents = [t["val"] for t in tokens if t["kind"] == "content"]
        self.assertNotIn("2. cont’d", contents)
        self.assertIn("real content", contents)
        self.assertIn("more content", contents)

    def test_colon_and_dot_so_both_normalised_to_dot(self):
        ems = _tab_import_ems()
        m1 = ems._RE_TAB_SO_ONLY.match("(3:5)")
        m2 = ems._RE_TAB_SO_ONLY.match("4.11")
        self.assertEqual(f"{m1.group(1)}.{m1.group(2)}", "3.5")
        self.assertEqual(f"{m2.group(1)}.{m2.group(2)}", "4.11")


class TestParseMarkSchemeTabular(unittest.TestCase):
    """End-to-end: parse_mark_scheme_tabular() against canned pages mirroring
    the confirmed real Information_Technology structure."""

    def test_question_and_part_labels_extracted(self):
        ems, rows = _tab_parse_canned([_TAB_PAGE_1], llm_return=[])
        self.assertTrue(all(r["question_num"] == "1" for r in rows))
        parts = {r["question_part"] for r in rows}
        self.assertEqual(parts, {"(a)", "(b)", "(c)"})

    def test_so_before_label_colon_and_bare_forms_normalised(self):
        ems, rows = _tab_parse_canned([_TAB_PAGE_1], llm_return=[])
        a_rows = [r for r in rows if r["question_part"] == "(a)"]
        c_rows = [r for r in rows if r["question_part"] == "(c)"]
        self.assertTrue(all(r["so_codes"] == "3.5" for r in a_rows))
        self.assertTrue(all(r["so_codes"] == "6.3" for r in c_rows))

    def test_marks_value_reflects_table_column_not_inline_guesswork(self):
        ems, rows = _tab_parse_canned([_TAB_PAGE_1], llm_return=[])
        a_rows = [r for r in rows if r["question_part"] == "(a)"]
        # Two real bullet-like content lines, cap=2 -> one mark each, no LLM needed.
        self.assertEqual(sum(int(r["marks_value"]) for r in a_rows), 2)

    def test_verified_defaults_to_zero(self):
        _, rows = _tab_parse_canned([_TAB_PAGE_1], llm_return=[])
        self.assertTrue(all(r["verified"] == 0 for r in rows))

    def test_mapped_objective_id_starts_empty(self):
        _, rows = _tab_parse_canned([_TAB_PAGE_1], llm_return=[])
        self.assertTrue(all(r["mapped_objective_id"] == "" for r in rows))

    def test_group_header_so_inherited_by_first_roman_child(self):
        """Q(a) opens with SO 7.6 but is itself a pure group header for
        (a)(i)/(a)(ii) -- (a)(i) must inherit 7.6 (the confirmed real Q3(a)
        shape); (a)(ii) gets none of its own here (no SO precedes it in this
        canned page), so it is empty rather than incorrectly inheriting."""
        _, rows = _tab_parse_canned([_TAB_PAGE_2], llm_return=[])
        ai_rows = [r for r in rows if r["question_part"] == "(a)(i)"]
        self.assertTrue(ai_rows)
        self.assertTrue(all(r["so_codes"] == "7.6" for r in ai_rows))

    def test_bare_group_header_part_never_emitted_as_phantom_row(self):
        """The bare '(a)' opener itself (before its roman children) must
        never appear as its own marks=None/empty row."""
        _, rows = _tab_parse_canned([_TAB_PAGE_2], llm_return=[])
        self.assertNotIn("(a)", {r["question_part"] for r in rows})
        self.assertNotIn("(b)", {r["question_part"] for r in rows if r["question_part"] == "(b)"})

    def test_embedded_mid_content_so_does_not_leak_into_unrelated_later_part(self):
        """(b)(i) has no SO before its label at all; '5.4' arrives embedded
        mid-content (the confirmed real Cell E8/Cell E9 shape) and must
        attach to (b)(i) itself, not leak forward into the next part (c),
        which has its own SO ('3.3') printed AFTER its own label."""
        _, rows = _tab_parse_canned([_TAB_PAGE_2], llm_return=[])
        bi_rows = [r for r in rows if r["question_part"] == "(b)(i)"]
        c_rows = [r for r in rows if r["question_part"] == "(c)"]
        self.assertTrue(all(r["so_codes"] == "5.4" for r in bi_rows))
        self.assertTrue(all(r["so_codes"] == "3.3" for r in c_rows))

    def test_llm_derived_rows_flagged_needs_manual_entry(self):
        """A segment whose content has no extractable bullets must go
        through the LLM fallback, and every resulting row must be flagged
        for manual review (same unconditional safety net as the prose
        parser)."""
        page = "\n".join(_TAB_BOILERPLATE_LINES + [
            "1. ", "1.9 ", "(a) ", "unstructured prose with no bullet markers at all ", "2 ",
            "TOTAL ", "2 ",
        ])
        _, rows = _tab_parse_canned(
            [page],
            llm_return=[{"point_text": "First point", "marks_value": 1},
                        {"point_text": "Second point", "marks_value": 1}],
        )
        self.assertTrue(rows)
        self.assertTrue(all(r["needs_manual_entry"] == "1" for r in rows))

    def test_dry_run_never_calls_llm(self):
        page = "\n".join(_TAB_BOILERPLATE_LINES + [
            "1. ", "1.9 ", "(a) ", "unstructured prose with no bullet markers at all ", "2 ",
            "TOTAL ", "2 ",
        ])
        mock_fitz = types.ModuleType("fitz")
        mock_doc = _tab_make_mock_doc([page])
        mock_fitz.open = MagicMock(return_value=mock_doc)
        with patch.dict("sys.modules", {"fitz": mock_fitz}):
            if "extract_mark_scheme" in sys.modules:
                del sys.modules["extract_mark_scheme"]
            import extract_mark_scheme as ems
            ems._FITZ_AVAILABLE = True
            llm_mock = MagicMock(side_effect=AssertionError("must not be called under --dry-run"))
            ems.llm_extract_mark_points = llm_mock
            rows = ems.parse_mark_scheme_tabular("fake.pdf", 1, 1, dry_run=True)
        llm_mock.assert_not_called()
        self.assertTrue(any(r["point_text"].startswith("[REVIEW NEEDED:") for r in rows))


if __name__ == "__main__":
    unittest.main()
