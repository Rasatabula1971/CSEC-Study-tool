"""
tools/extract_mark_scheme.py
=============================
PHASE: build

Parse the embedded mark-scheme pages from a CXC syllabus PDF and produce a
reviewable CSV at {REPORTS_ROOT}/{subject}_mark_scheme_review.csv.

Writes NOTHING to mark_points or any locked DB table — output is CSV only.

Usage:
    python tools/extract_mark_scheme.py --subject Economics
    python tools/extract_mark_scheme.py --subject Economics --dry-run

Subjects whose mark scheme is embedded as a single continuous section (e.g.
Economics) configure a top-level "pages": [start, end] key in
mark_scheme_page_ranges.json. Subjects with more than one embedded
mark-scheme section (e.g. Principles_of_Business's Paper 02 and Paper 03/2)
instead configure one or more "paper_*" keys, each its own {"pages": [...]}
dict, and require --paper to select which one to parse:
    python tools/extract_mark_scheme.py --subject Principles_of_Business --paper paper_02
"""

import argparse
import csv
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(dotenv_path=Path(__file__).resolve().parents[1] / ".env")

# ── LLM fallback ────────────────────────────────────────────────────────────
# Reuse the existing prose-extractor helper rather than re-implementing routing.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "db"))

try:
    from extract_prose_markpoints import parse_points  # defensive JSON parser
    from ollama_client import ollama_chat
    _OLLAMA_AVAILABLE = True
except ImportError:
    _OLLAMA_AVAILABLE = False

# Reuse the existing two-pass keyword-overlap objective matcher rather than
# re-implementing it -- see fill_objective_ids()'s content-based fallback.
from ingest import best_objective, load_objectives

try:
    import fitz  # PyMuPDF
    _FITZ_AVAILABLE = True
except ImportError:
    _FITZ_AVAILABLE = False

# ── Constants ────────────────────────────────────────────────────────────────
PAGE_RANGES_FILE = Path(__file__).parent / "mark_scheme_page_ranges.json"
# mark_group_id / group_max_marks (added for CXC's "any N of M items, X
# marks total" convention -- see _split_mark_groups()) are DELIBERATELY
# named differently from mark_points.point_group_id (m020): that existing
# column is the multi-objective FANOUT dedup key grade.py's
# fetch_mark_points() already uses (rows sharing one point_group_id are
# copies of the SAME mark point across several objectives, and only ONE
# representative is kept for scoring). mark_group_id is a different
# relation entirely -- it ties together several DIFFERENT mark points
# (different point_text/mark_point_id) that share one marks CAP. Reusing
# point_group_id for both would silently corrupt fanout dedup for any
# future multi-objective grouped row, so this task uses its own column.
CSV_COLUMNS = [
    "question_num", "question_group", "question_block_id",
    "question_part", "part_occurrence", "so_codes", "point_text",
    "marks_value", "mark_group_id", "group_max_marks", "point_order",
    "profile", "source_page",
    "raw_excerpt", "mapped_objective_id", "verified",
    "parser_artifact", "excluded_reason", "needs_manual_entry",
]

# Stage 3 mark_point_id formula (documented here as the canonical reference):
#   {subject_prefix}-{objective_num}-qb{question_block_id}{question_part}v{part_occurrence}-mp{point_order}
#   e.g.  ECON-1.6-qb1(b)(i)v1-mp1
#          ECON-6.9-qb6(a)v2-mp1   ← second (a) alternative within the same Q6 block

# Regex patterns
_RE_QUESTION   = re.compile(r"^\s*Question\s+(\d+)", re.IGNORECASE | re.MULTILINE)
# The capture class includes ':' so a colon-separated code (e.g. 'S.O: 3:5')
# is captured whole and reaches parse_so_codes() for normalisation, rather
# than the preamble's own '[:\s]+' run swallowing only the first separator
# and truncating the capture at the first digit run. See parse_so_codes().
_RE_SO         = re.compile(r"S\.O[:\s]+([0-9.,:\s]+)", re.IGNORECASE)
# _RE_PART is a shared, externally-relied-upon pattern -- tools/
# ingest_econ_specimen_questions.py imports it directly and computes
# `label_body_start = match.end() - seg_start` from it (see that module's
# _parse_question_block), meaning it depends on match.end() marking exactly
# the end of the "(letter)"/"(letter)(roman)" label itself, never anything
# past it. Left UNCHANGED here for that reason -- the intro-line bridge
# below is a separate pattern used only for this module's own part
# splitting (see _RE_PART_WITH_INTRO_BRIDGE).
_RE_PART       = re.compile(r"^\s*\(([a-z])\)\s*(?:\(([ivxlIVXL]+)\))?", re.MULTILINE)
# Same as _RE_PART, but the middle `(?:[^\(\n]*\n\s*)?` group additionally
# bridges a SINGLE short intro/label line (e.g. "Features of a contract:")
# that can sit between a lettered part and its first roman-numeral
# sub-part, on top of the pure whitespace gap _RE_PART already handles. It
# is bounded to one line (`[^\(\n]*` stops at the first '(' or '\n') so it
# can never swallow past a genuine next lettered part or another
# roman-numeral marker -- if the intro text itself contains a '(' (e.g. an
# inline parenthetical), the group simply fails to match and the pattern
# falls back to _RE_PART's original, narrower whitespace-only behaviour.
# Confirmed necessary for exactly one location in Principles_of_Business
# Paper 02 (Question 4, part (b): "(b) \nFeatures of a contract:  \n  \n(i)
# ...") -- without it, (b)'s match closed with no roman numeral, producing
# an empty (b) segment, and the following "(i)" line matched as a spurious
# standalone top-level part (`[a-z]` matches the single letter "i" just as
# readily as a real part letter). Used ONLY for this module's own
# part-splitting (parse_mark_scheme) -- never imported elsewhere, so its
# wider match.end() span (which _RE_PART's external consumer cannot
# tolerate) is safe here.
_RE_PART_WITH_INTRO_BRIDGE = re.compile(
    r"^\s*\(([a-z])\)\s*(?:[^\(\n]*\n\s*)?(?:\(([ivxlIVXL]+)\))?", re.MULTILINE
)
_RE_MARK_ALLOC = re.compile(r"(\d+)\s+marks?", re.IGNORECASE)
# The PARENTHESIZED subset of _RE_MARK_ALLOC matches, e.g. "(4 marks)" --
# CXC's own closing statement for one distinct answer component's total,
# as opposed to a non-parenthesized partial-credit breakdown line like
# "For full distinction 4 marks" / "For partial distinction 1 mark" (which
# describes HOW an already-counted total is awarded, not additional
# marks). See _extract_mark_alloc().
_RE_MARK_ALLOC_PARENTHESIZED = re.compile(r"\((\d+)\s+marks?\)", re.IGNORECASE)
_RE_BULLET     = re.compile(r"^\s*[•\-\*?]\s+(.+)", re.MULTILINE)
# A bare roman-numeral sub-part marker on its own line (e.g. "(ii)"), used
# ONLY by _split_mark_groups()'s orphaned-total redirection (see there) --
# distinct from _RE_PART_WITH_INTRO_BRIDGE's INLINE roman group, which
# only fires immediately after a letter ("(a) (i)"). This one detects a
# LATER, bare roman marker appearing further down within an already
# letter-bound, multi-roman-numeral-bundled segment (e.g. Q1(a)(i)+(ii)'s
# "(ii) Reasons why persons may start a business:").
_RE_ROMAN_SECTION_MARKER = re.compile(r"^\s*\(([ivxlIVXL]+)\)", re.MULTILINE)
# A standalone question-level "Total N marks" summary line, e.g. "Total 20
# marks" -- confirmed verbatim (own line, no other content) on
# Principles_of_Business Paper 02 pages 111/113/115/117/120, one per
# question, immediately before the next "Question N" header. Anchored to a
# whole line (^...$, MULTILINE) so it never matches an inline per-part
# allocation like "(6 marks)" or "3 marks each" that shares a line with
# other text.
_RE_TOTAL_MARKS = re.compile(r"^\s*Total\s+\d+\s+marks?\s*$", re.IGNORECASE | re.MULTILINE)
# A "Question N cont'd" page-continuation header -- confirmed verbatim as
# "Question N cont’d" (U+2019 curly right single quote, not a straight ')
# on Principles_of_Business Paper 02, immediately after the question number
# and a run of whitespace/newlines. Matched against the text right after a
# _RE_QUESTION match's end to tell a genuine new-question opener apart from
# a mid-question page-break header. Tolerates a straight apostrophe, the
# modifier-letter apostrophe (U+02BC), or no apostrophe at all, since PDF
# text extraction can render this glyph differently across documents.
_RE_CONTD_SUFFIX = re.compile(r"^\s*cont[’'ʼ]?d\b", re.IGNORECASE)
_RE_NUMBERED   = re.compile(r"^\s*\d+\.\s+(.+)", re.MULTILINE)
_RE_FOR_EACH   = re.compile(
    r"[Ff]or\s+(?:a\s+)?(?:correct|each|complete|partial|excellent|clear|stating|listing|identifying).*?(\d+)\s+marks?",
    re.IGNORECASE | re.DOTALL,
)
_RE_PROFILE_COL = re.compile(r"\b(KC|IA|APP)\b")

# ── Row classification (parser_artifact / excluded_reason) ──────────────────
# See MARK_SCHEME_BUILD_PLAN.md "Row classification scheme" — the four states
# are mutually exclusive.  parser_artifact=1 means "structural rubric noise the
# parser captured as if it were content" (e.g. the bare word "Total", a bracket
# placeholder).  excluded_reason means "the row's *source* is wrong" — usually
# exam-cover boilerplate absorbed from a document-structure overrun.  A row can
# match both heuristics (a bare "Total" line that happens to sit inside a
# contaminated block) -- excluded_reason wins, because it is the stronger
# signal (the source is wrong, which subsumes "the text itself is noise").
_ARTIFACT_EXACT_PATTERNS = {"total", "totals", "each"}
_ARTIFACT_BRACKET_RE = re.compile(r"^\[\d+\]$")

# PDF line-break fragmentation patterns: text that reads like a formula echo
# or a sentence fragment torn out of its surrounding context by a column/line
# break, rather than a complete, checkable mark point. CXC mark points are
# written as complete clauses starting with a capital letter or a command
# word -- a bare arithmetic residue, a dangling empty parenthetical, or a
# fragment starting mid-clause (lowercase) are all symptoms of the same
# underlying failure, not three unrelated ones.
_ARTIFACT_ARITHMETIC_ECHO_RE      = re.compile(r"^[\d\s=x+\-*/]+$", re.IGNORECASE)
_ARTIFACT_EMPTY_PARENTHETICAL_RE = re.compile(r"\(\)\s*$")

# CXC rubric-instruction fragments: short marking-guidance phrases that
# _extract_bullets()'s inline-numeric-answer pass captures as if they were
# content because they share the "short line + N marks" shape with genuine
# short answers (e.g. "Stating service 1 mark" -> after stripping "1 mark",
# "Stating service" remains and looks like a standalone point). Confirmed
# verbatim from the live Principles_of_Business Paper 02 CSV: "Stating
# service", "Identifying benefit", "Elaborating", "Identifying
# circumstance,", "Identifying measure,", "Identifying ways,", "Explaining
# any two circumstances,  each", "Describing two measures,  each",
# "Outlining three ways,  each", "Any two services described  each 2 x".
#
# _RE_ARTIFACT_RUBRIC_VERB_FRAGMENT requires the ENTIRE (stripped) text to
# be one of a short, closed list of CXC marking-vocabulary gerunds,
# optionally followed by AT MOST one quantifier + one noun word, then
# optional trailing comma/"each"/punctuation -- never an open-ended
# `.*`, so a real mark point that happens to start with one of these verbs
# (e.g. "Explaining that the entrepreneur must take financial risks...")
# cannot match: its remaining words can't be swallowed by a pattern that
# only tolerates ONE trailing noun. `[a-z]+` matches a single contiguous
# run of letters (one word), so longer real content always leaves
# unconsumed text before the mandatory `$`.
_ARTIFACT_RUBRIC_VERBS = ("Identifying", "Elaborating", "Stating", "Describing", "Explaining", "Outlining")
_RE_ARTIFACT_RUBRIC_VERB_FRAGMENT = re.compile(
    r"^(?:" + "|".join(_ARTIFACT_RUBRIC_VERBS) + r")"
    r"(?:\s+(?:any\s+|a\s+)?(?:one|two|three|four|five)?\s*[a-z]+)?"
    r",?\s*(?:each)?[.,]?$",
    re.IGNORECASE,
)
# A separate, narrower shape for the "Any N <noun> described ... each ..."
# fragment -- doesn't start with a rubric gerund, so it needs its own
# pattern. Everything after "described" is restricted to digits/spaces/
# multiplication symbols/dashes only (never letters), so it cannot match a
# real sentence that happens to start "Any two X described as/because/...".
_RE_ARTIFACT_ANY_DESCRIBED_FRAGMENT = re.compile(
    r"^Any\s+(?:one|two|three|four|five)\s+[a-z]+\s+described"
    r"\s*(?:each)?\s*[\d x×\-]*$",
    re.IGNORECASE,
)
# A third rubric-fragment shape, confirmed on Principles_of_Business Paper
# 02 Question 4(a): "Full definition"/"Partial definition" -- the standalone
# CXC full/partial-credit TIER LABEL for a single-answer definition/
# explanation, stripped of its "N marks" suffix by _extract_bullets()'s
# inline-numeric-answer pass, same failure mode as the verb-led fragments
# above. This is the tier-label half of the SAME "full X marks .../ partial
# Y marks..." vocabulary _RE_TIERED_FULL_CREDIT/_RE_TIERED_PARTIAL_CREDIT
# already recognize elsewhere for the MULTI-item case -- here covering the
# single-item "Full <noun>" / "Partial <noun>" shape specifically (CXC
# rubric lines like "For complete definition of term 2 marks" /
# "For partial definition 1 mark" already start with "for " and never
# reach this point at all, since _extract_bullets()'s third pass excludes
# any line containing "for "). Restricted to the confirmed tier-graded
# noun vocabulary (not [a-z]+ generally) specifically so this does NOT
# match real short content that happens to start "Full <noun>" for an
# unrelated reason (e.g. "Full disclosure" or "Full employment" as a
# genuine listed answer item) -- those nouns are not in this list.
_RE_ARTIFACT_TIER_LABEL_FRAGMENT = re.compile(
    r"^(?:Full|Partial|Complete)\s+"
    r"(?:definition|distinction|explanation|outline|description|answer)s?"
    r"[.,]?$",
    re.IGNORECASE,
)

_EXCLUDED_BOILERPLATE_PATTERNS = [
    "answer all the questions",
    "silent electronic calculators may be used",
    "number each answer in your booklet correctly",
]


def classify_artifact_and_exclusion(point_text: str, raw_excerpt: str = "",
                                    *, is_list_continuation: bool = False) -> tuple[str, str]:
    """Classify a freshly-extracted row as parser_artifact and/or excluded_reason.

    `point_text` is checked against known structural-noise patterns:
      - exact rubric-label matches ("total", "each", ...) or a bare bracket
        placeholder ("[1]")
      - a bare arithmetic echo left behind by a line break inside a worked
        calculation (e.g. "= 2 x 2 =", "2 x 3 =")
      - a dangling empty parenthetical at the end of the text (e.g.
        "be poor. ()") -- the PDF's citation/example marker survived, its
        content did not
      - text starting with a lowercase letter -- CXC mark-scheme prose is
        written as complete clauses starting with a capital letter or a
        command word, so a lowercase start is a strong signal the row is a
        torn-off continuation of a line/column-wrapped sentence (e.g.
        "of living each", "a small food stall holder to a restaurant.()").
        Pass `is_list_continuation=True` when the caller already knows a
        lowercase-leading fragment is a deliberate, legitimate continuation
        (e.g. a bullet whose source line always starts mid-clause) so this
        specific check is skipped for that row; the other checks still apply.
      - CXC rubric-instruction fragments -- short marking-guidance phrases
        (e.g. "Stating service", "Identifying benefit", "Elaborating",
        "Explaining any two circumstances,  each") that
        _extract_bullets()'s inline-numeric-answer pass captures as if they
        were content, because a rubric line like "Stating service 1 mark"
        has the same "short line + N marks" shape as a genuine short
        answer. See _RE_ARTIFACT_RUBRIC_VERB_FRAGMENT /
        _RE_ARTIFACT_ANY_DESCRIBED_FRAGMENT for the exact, narrowly-scoped
        matching rules (require the WHOLE stripped text to fit the
        fragment shape, never a substring match).

    `raw_excerpt` (the surrounding ~200 chars of the segment) is checked against
    known exam-booklet boilerplate -- contamination is a property of the
    *source section*, not the isolated point text, so it can fire even when
    point_text itself looks like inert noise (e.g. "Total").

    Precedence: if excluded_reason fires, parser_artifact is forced to "0"
    regardless of whether any artifact pattern also matched.  The two fields
    are mutually exclusive in the CSV -- lock_mark_scheme.py refuses to lock
    any row that violates this invariant. Among the artifact checks
    themselves, they are combined with OR into a single "0"/"1" flag, so a
    row matching more than one pattern (e.g. the bare word "each", which is
    both an exact-match rubric label and lowercase-leading) is still just
    parser_artifact=1 once -- never double-counted.

    Returns (parser_artifact, excluded_reason) as ("0"|"1", str).
    """
    haystack = raw_excerpt.lower()
    excluded_reason = ""
    for phrase in _EXCLUDED_BOILERPLATE_PATTERNS:
        if phrase in haystack:
            excluded_reason = "contaminated_exam_instructions"
            break

    if excluded_reason:
        return "0", excluded_reason

    stripped = point_text.strip()
    normalized = stripped.lower().rstrip(".:")

    is_artifact = (
        normalized in _ARTIFACT_EXACT_PATTERNS
        or bool(_ARTIFACT_BRACKET_RE.match(normalized))
        or bool(_ARTIFACT_ARITHMETIC_ECHO_RE.match(stripped))
        or bool(_ARTIFACT_EMPTY_PARENTHETICAL_RE.search(stripped))
        or (not is_list_continuation and bool(stripped) and stripped[0].islower())
        or bool(_RE_ARTIFACT_RUBRIC_VERB_FRAGMENT.match(stripped))
        or bool(_RE_ARTIFACT_ANY_DESCRIBED_FRAGMENT.match(stripped))
        or bool(_RE_ARTIFACT_TIER_LABEL_FRAGMENT.match(stripped))
    )
    return ("1" if is_artifact else "0"), ""


LLM_SYSTEM = (
    "You are a CSEC examiner assistant. You will be given a section of an official "
    "CXC mark scheme for an Economics Paper 2 question part. Extract each individual "
    "mark point a student must state to earn marks. Each mark point should be one "
    "clear, concise statement. Return ONLY a JSON array of objects, each with keys "
    '"point_text" (string) and "marks_value" (integer, usually 1 or 2). '
    'Example: [{"point_text": "GDP = C + I + G + (X - M)", "marks_value": 1}]'
)


# ── DB helpers ───────────────────────────────────────────────────────────────
def open_db() -> sqlite3.Connection:
    db_path = os.getenv("DB_PATH")
    if not db_path or not Path(db_path).exists():
        sys.exit(f"ERROR: database not found at {db_path!r}. Check .env DB_PATH.")
    try:
        import sqlite_vec
        db = sqlite3.connect(db_path)
        db.enable_load_extension(True)
        sqlite_vec.load(db)
        db.enable_load_extension(False)
    except ImportError:
        db = sqlite3.connect(db_path)
    db.execute("PRAGMA foreign_keys = ON")
    db.row_factory = sqlite3.Row
    return db


def map_so_to_objective(db: sqlite3.Connection, subject_id: str, so_codes: list[str]) -> str:
    """Resolve S.O. codes like ['1.6', '1.8'] -> 'ECON-1.6,ECON-1.8'.

    The DB stores objective_num as the bare number within the section ('6'),
    not the dotted 'section.num' form ('1.6').  The objective_id IS the dotted
    form prefixed by the subject code (e.g. 'ECON-1.6'), so we construct the
    candidate id directly and validate it exists — no objective_num join needed.
    """
    # Build the subject prefix once (e.g. 'Economics' -> 'ECON')
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "ingest_v2"))
    try:
        from subject_prefix import prefix_for
        prefix = prefix_for(subject_id)
    except Exception:
        # Fallback: take uppercase first four chars (never reached on a locked subject)
        prefix = subject_id[:4].upper()

    mapped = []
    for code in so_codes:
        code = code.strip()
        candidate_id = f"{prefix}-{code}"
        row = db.execute(
            "SELECT objective_id FROM objectives WHERE objective_id = ? LIMIT 1",
            (candidate_id,),
        ).fetchone()
        if row:
            mapped.append(row["objective_id"])
    return ",".join(mapped)


# ── S.O. parsing ─────────────────────────────────────────────────────────────
def parse_so_codes(so_text: str) -> list[str]:
    """Parse 'S.O: 1.6, 1.8, 2.3' into ['1.6', '1.8', '2.3'].

    Also accepts a colon as the section/objective separator (e.g. '3:5') and
    normalises it to dot notation before returning. Confirmed necessary for
    Information_Technology's mark scheme, which mixes both forms in the same
    document -- e.g. '(3:5)', '6:3', '6:4' alongside '4.11', '7.6', '1.9'
    (verified directly against the source PDF, pages 1-9). Economics and
    Principles_of_Business only ever use the dot form, so this is additive --
    it does not change behaviour for either.
    """
    codes = []
    for token in re.split(r"[,\s]+", so_text.strip()):
        token = token.strip().rstrip(".")
        if not token:
            continue
        if re.match(r"^\d+:\d+$", token):
            token = token.replace(":", ".")
        if re.match(r"^\d+\.\d+$", token):
            codes.append(token)
    return codes


# ── Mark-point extraction from one part's text ───────────────────────────────
def _extract_mark_alloc(text: str) -> int:
    """Compute the total marks a segment's text is worth.

    A bundled multi-roman-numeral segment (see the previous session's
    part-merging fix -- e.g. one "(c)(i)" segment spanning both a (i) and a
    (ii) sub-answer) can contain MULTIPLE distinct, separately-marked
    answer components, each closed with its own CXC parenthesized total,
    e.g. "(4 marks)". When more than one such parenthesized total is
    present, they are SUMMED -- each one is CXC's own closing statement for
    one distinct answer component, so the segment's real total is their
    sum, not any single one of them. A plain max() over every "N marks"
    match in the segment (the previous approach) conflates "the single
    biggest N-marks statement anywhere in this segment" with "the
    segment's real total" -- correct when there's exactly one allocation
    statement, silently wrong whenever there's more than one, since it
    ignores every OTHER answer component's marks (and, downstream, risks
    never triggering the bullet-undercount check for that missing content
    at all if the visible bullets happen to already reach the single
    biggest number).

    Confirmed via Principles_of_Business Paper 02 Question 4(c)(i): a
    4-mark continuous-prose passage distinguishing simple vs. specialty
    contracts (with no bullet markers, so _extract_bullets() cannot find
    it at all) plus two 1-mark "any correct example" citations plus a
    2-mark bulleted list of contract-termination methods sum to 8 marks --
    confirmed against the question's own "Total 20 marks" line
    (2 + 4 + 8 + 6 = 20). The previous max()-based alloc returned only 4
    (the single largest "(N marks)" statement), which the 6 bullets found
    for the *unrelated* termination-methods list already satisfied,
    masking the fact that the whole 4-mark prose passage was never
    extracted or flagged at all.

    Non-parenthesized "N marks" mentions (e.g. "For full distinction 4
    marks", "For partial distinction 1 mark") are CXC's own partial-credit
    BREAKDOWN of an already-counted parenthesized total, not additional
    marks -- summing every "N marks" match indiscriminately (not just the
    parenthesized ones) would double-count these and inflate the total
    (verified this does NOT happen for any of Principles_of_Business
    Paper 02's other 17 segments: switching to a sum-of-parenthesized-
    totals alloc changes the bullet-undercount decision for exactly this
    one segment, nowhere else).

    Falls back to the original max()-over-all-matches behaviour when no
    parenthesized "(N marks)" total exists in the text at all, to avoid
    silently changing behaviour for text that doesn't use this convention
    (e.g. a future subject's differently-formatted mark scheme).
    """
    paren_allocs = [int(m.group(1)) for m in _RE_MARK_ALLOC_PARENTHESIZED.finditer(text)]
    if paren_allocs:
        return sum(paren_allocs)
    allocs = [int(m.group(1)) for m in _RE_MARK_ALLOC.finditer(text)]
    return max(allocs) if allocs else 0


def _preceding_nonblank_line_is_bullet(text: str, pos: int) -> bool:
    """True if the nearest non-blank line before `pos` in `text` starts
    with a bullet marker (the same marker class _RE_BULLET matches).

    Used only to detect an "orphaned" parenthesized total -- see
    _split_mark_groups(). A total following a bullet-list item is a strong
    signal it closes an unrelated, later list rather than the group its
    raw position would naturally fall into; a total following a plain
    label/guidance line (bulleted or not) is not orphaned.
    """
    for line in reversed(text[:pos].splitlines()):
        stripped = line.strip()
        if not stripped:
            continue
        return bool(re.match(r"^[•\-\*?]\s*\S", stripped))
    return False


def _split_mark_groups(text: str) -> list[tuple[str, int]]:
    """Split a segment's text into (group_text, group_cap) pairs, one per
    distinct parenthesized "(N marks)" total found in document order.

    This is the group-BOUNDARY half of the same detection _extract_mark_alloc()
    already uses to SUM parenthesized totals -- reused here, not
    reimplemented, to cut a bundled multi-roman-numeral segment into its
    constituent answer-components instead of just totalling them. Each
    group's text spans from the end of the PREVIOUS group's own
    parenthesized total (or the segment start, for the first group) up to
    and including THIS group's own parenthesized total, so a group's
    trailing partial-credit breakdown guidance (e.g. "For full distinction
    4 marks / For partial distinction 1 mark", which always follows -- never
    precedes -- its own group's "(N marks)" statement in the confirmed real
    text) stays attributed to the group it describes, never the next one.
    Any content after the LAST parenthesized total (e.g. leftover guidance
    with no further total) is folded into the last group.

    A segment with zero or exactly one parenthesized total returns a SINGLE
    (whole_text, alloc) group -- exactly reproducing today's one-group-per-
    part behaviour (alloc computed the same way _extract_mark_alloc() always
    has), so this changes nothing for the common single-answer case.

    ── Orphaned-total redirection (confirmed real case: Principles_of_Business
    Paper 02 Question 1(a)(i), source page 109) ──────────────────────────
    A parenthesized total can appear in the WRONG raw position relative to
    the content it actually closes -- not a duplicate restatement (see the
    separate phantom-group handling in _resolve_phantom_groups), but a
    single, genuinely misplaced token. Confirmed verbatim: (i)'s definition
    (3 bullets) is followed by non-parenthesized guidance ("For complete
    definition of term 2 marks / For partial definition 1 mark", no
    "(N marks)" of its own there), THEN "(ii) Reasons why persons may start
    a business:" begins a new bulleted list (6 bullets), and ONLY THEN does
    "(2 marks)" appear -- the definition's own total, PDF-extraction-ordered
    after the unrelated REASONS bullets instead of right after its own.
    Naive position-based splitting (the plain logic above) would swallow
    ALL 9 bullets into group 1 (cap 2), leaving group 2 (cap 4, the real
    reasons cap from the following "(4 marks)") with zero bullets of its own.

    Distinguishing signal, verified directly against BOTH this case and
    every other confirmed multi-group segment (Q4(c)(i), Q5(a)(i)): a total
    is "orphaned" specifically when the nearest preceding non-blank line is
    itself a BULLET-LIST ITEM (e.g. "• To realize a dream") rather than a
    plain label/guidance line (e.g. "Any correct example of a specialty
    contract", "For partial outline, 1 mark") -- every total in Q4(c)(i)
    and Q5(a)(i) (including Q5(a)(i)'s separately-handled duplicate-
    restated total) is preceded by a label/guidance line, never a bullet,
    so this redirection never fires for those segments at all.

    When a total is orphaned AND a bare roman-numeral section marker (e.g.
    "(ii)") appears between the current accumulating span's start and this
    total, the span is split there instead: the portion BEFORE the roman
    marker is closed off as its own group using this total's cap, and
    accumulation continues from the roman marker onward (to be closed
    normally by whichever total comes next). With no such marker to redirect
    to, the total is treated as an ordinary (non-orphaned) one -- this
    redirection only ever narrows behaviour for the one confirmed shape, it
    never changes anything when there is nothing to redirect to.
    """
    matches = list(_RE_MARK_ALLOC_PARENTHESIZED.finditer(text))
    if len(matches) <= 1:
        return [(text, _extract_mark_alloc(text))]

    roman_marker_positions = [m.start() for m in _RE_ROMAN_SECTION_MARKER.finditer(text)]

    groups: list[tuple[str, int]] = []
    prev_end = 0
    for m in matches:
        cap = int(m.group(1))
        if _preceding_nonblank_line_is_bullet(text, m.start()):
            redirect_candidates = [p for p in roman_marker_positions if prev_end < p < m.start()]
            if redirect_candidates:
                split_pos = redirect_candidates[0]
                groups.append((text[prev_end:split_pos], cap))
                prev_end = split_pos
                continue  # span stays open past split_pos -- next total closes it
        groups.append((text[prev_end:m.end()], cap))
        prev_end = m.end()
    if prev_end < len(text):
        last_text, last_cap = groups[-1]
        groups[-1] = (last_text + text[prev_end:], last_cap)
    return groups


# ── Tiered-exclusivity detection (needs_manual_entry, not auto-summed) ──────
# CXC's "any N of M items, X marks" convention (handled by _split_mark_groups
# above) assumes each creditable item is worth a FLAT per-item mark value.
# A small number of parts instead present a genuinely different structure:
# several listed candidate items, each independently markable at ONE OF
# SEVERAL mutually-exclusive credit tiers (e.g. "fully explaining 3 marks
# each ... partially explaining 1-2 marks each"). A simple sum-then-cap
# model cannot express this -- which tier a given item earned depends on
# answer QUALITY, not just whether it was mentioned, and the current
# boolean-per-point grading schema (GRADING_SCHEMA in grade.py) has no
# mechanism for partial credit on a single mark point at all. Confirmed via
# a full re-enumeration of Principles_of_Business Paper 02 (see the task
# history): Q2(c), Q3(d), and Q5(a)(i) all match this shape; the earlier
# single-part assumption (Q3(d) alone) undercounted by two. Rows in these
# groups get needs_manual_entry=1 so Stage 2 review corrects them by hand
# rather than trusting an automatic (and here, wrong) sum.
_RE_TIERED_FULL_CREDIT = re.compile(
    r"\b(?:full|comprehensive|complete)\w*\b[^\n]{0,60}?\bmarks?\s*each\b", re.IGNORECASE
)
_RE_TIERED_PARTIAL_CREDIT = re.compile(
    r"\bpartial\w*\b[^\n]{0,60}?\b(?:marks?\s*each|marks?)\b", re.IGNORECASE
)


def _is_tiered_exclusivity_group(group_text: str, bullets: list[str]) -> bool:
    """True when a group's text presents multiple listed candidate items
    (2+ real bullets) AND both a "full/comprehensive ... marks each" and a
    "partial ... marks" statement -- CXC's mutually-exclusive-tier shape a
    flat sum-then-cap model cannot express (see module note above).

    The bullets>=2 requirement is what separates this from ordinary
    single-answer full/partial credit ladders (e.g. "Full definition 2
    marks / Partial definition 1 mark" for a single definition, or "For
    full distinction 4 marks / For partial distinction 1 mark" for one
    holistic comparison passage) -- those have exactly one gradeable
    answer-slot, so a flat cap already behaves correctly; there is no
    "which of several items earned which tier" ambiguity to get wrong.
    """
    return (
        len(bullets) >= 2
        and bool(_RE_TIERED_FULL_CREDIT.search(group_text))
        and bool(_RE_TIERED_PARTIAL_CREDIT.search(group_text))
    )


# ── Phantom-group detection (duplicate "(N marks)" restatement) ─────────────
# CXC occasionally restates one sub-answer's total TWICE -- once inline
# ("...2 x 2(4 marks)") and again a few lines later on its own line
# ("(4 marks)") after the partial-credit guidance line -- confirmed
# verbatim on Principles_of_Business Paper 02 Question 5(a)(i) (source
# page 118): "For any two ways fully outlined, 2 marks each 2 x 2(4 marks)
# / For partial outline, 1 mark / (4 marks)". _split_mark_groups() treats
# every parenthesized total as an independent boundary, so this produces a
# THIRD, PHANTOM group between the two real flanking groups: no bullets of
# its own (they're all in the group before it), so it always needs the LLM
# fallback, and the LLM -- given only guidance text and no real content to
# ground itself in -- fabricates generic, ordinal-templated placeholder
# text ("Complete outline of the first point/factor", "Partial outline of
# the second point/factor", confirmed verbatim from a real run). Left
# unhandled, this both invents ungradeable content AND lets the SAME
# 4-mark answer be capped three times over (4+4+4=12) instead of once.
#
# Distinguishing this from a GENUINELY separate group that happens to
# share an adjacent group's cap value (e.g. Q3(a)(i)'s two real,
# structural-bullet-derived 3-mark groups -- confirmed by direct re-check
# of the source text, NOT the same shape) uses three signals:
#   (a) the group's rows came ENTIRELY from the LLM fallback with ZERO
#       structural bullets found before the fallback ran (a real group can
#       also be LLM-derived with zero native bullets -- e.g. Q4(c)(i)'s
#       "any correct example of a specialty contract" group -- so this
#       alone is not sufficient);
#   (b) its cap is IDENTICAL to BOTH the immediately preceding AND
#       immediately following group's cap in the same part (Q3(a)(i)'s two
#       groups are adjacent to each other with matching caps too, so this
#       alone is not sufficient either -- but Q4(c)(i)'s zero-bullet group
#       is ALREADY excluded by (a)+(b) together, since its two neighbours
#       have DIFFERENT caps: this pair is the strong signal);
#   (c) its own content matches the recognized generic/templated
#       placeholder shape.
#
# (c) is confirmed NOT robust on its own across repeated live runs: the
# non-deterministic LLM produced two differently-worded fabrications for
# the SAME source text in two separate runs -- "Complete outline of the
# first point/factor" the first time, "Clear and complete outline of the
# first point or concept (1 mark for a partial outline)" the second --
# sharing only the "outline of the <ordinal> <generic noun>" core, which
# is what this pattern anchors on (a `.search()`, not a full-string
# `.match()`, specifically so lead-in/trailing wording can vary). Because
# a THIRD run could still phrase it differently again, (a)+(b)+(c) all
# matching triggers the full merge+drop treatment (see
# _resolve_phantom_groups), but (a)+(b) matching WITHOUT (c) still flags
# the suspect group for manual review rather than silently trusting it as
# three independently-capped real answers -- (a)+(b) alone never produced
# a false positive against either confirmed real case (Q3(a)(i), Q4(c)(i))
# when checked directly, so it is trusted as the flagging (not
# auto-merging) threshold.
_RE_GENERIC_PLACEHOLDER_CONTENT = re.compile(
    r"\boutline\s+of\s+the\s+(?:first|second|third|fourth|fifth)\s+"
    r"(?:point|factor|way|measure|item|example|concept|aspect|element)\b",
    re.IGNORECASE,
)


def _is_generic_placeholder_text(text: str) -> bool:
    return bool(_RE_GENERIC_PLACEHOLDER_CONTENT.search(text.strip()))


def _resolve_phantom_groups(
    group_order: list[str],
    rows_by_group: dict[str, list[dict]],
    cap_by_group: dict[str, int | None],
    llm_zero_bullet_by_group: dict[str, bool],
) -> list[dict]:
    """Detect and resolve phantom (duplicate-total-restatement) groups
    within one part's already-built groups, in document order.

    Two tiers, both requiring signals (a) [zero-bullet, LLM-fallback-
    derived] and (b) [cap identical to BOTH neighbours] together -- see the
    module note above for why (a)+(b) alone is already a strong, so-far
    false-positive-free signal:

      CONFIRMED (a+b+c, content matches the recognized placeholder shape):
      the flanking groups are merged into one (the earlier group's
      mark_group_id/cap wins; the later group's rows are relabelled onto
      it), the phantom group's fabricated rows are dropped entirely, and
      needs_manual_entry=1 is set on every row in the merged result -- the
      underlying duplicate-restatement structure is itself a tiered/
      partial-credit case (2 marks full, 1 mark partial) the existing
      tiered-exclusivity detector cannot independently re-derive post-merge,
      since the "partial" guidance text lived in the now-dropped phantom
      group's own span.

      SUSPECTED (a+b hold, but (c) does not match): the LLM's fabrication
      wording is confirmed non-deterministic across runs (see module note),
      so a THIRD unrecognized phrasing is possible -- rather than silently
      trust an unconfirmed zero-content group as a genuine independent cap,
      flag it (and its two identically-capped neighbours) needs_manual_entry=1
      WITHOUT merging or dropping anything, so Stage 2 review is guaranteed
      to look at it instead of a confident-looking but unverified triple cap.

    Returns the final row list for the part, in original document order
    minus any dropped phantom rows. When neither tier applies to any group,
    this is exactly `sum(rows_by_group[g] for g in group_order)` -- e.g.
    Q3(a)(i)'s two genuinely distinct, structural-bullet-derived groups are
    untouched, since neither is LLM-zero-bullet-derived at all.
    """
    n = len(group_order)
    drop: set = set()
    merge_later_into_earlier: dict = {}
    suspected: set = set()

    for i, gid in enumerate(group_order):
        if not llm_zero_bullet_by_group.get(gid):
            continue
        cap = cap_by_group.get(gid)
        if cap is None:
            continue
        if i == 0 or i + 1 >= n:
            continue  # no group on one side -- not the confirmed flanked shape
        prev_gid, next_gid = group_order[i - 1], group_order[i + 1]
        if cap_by_group.get(prev_gid) != cap or cap_by_group.get(next_gid) != cap:
            continue  # (a)+(b) both required; neither side matches -> not this shape

        own_rows = rows_by_group[gid]
        non_artifact_texts = [r["point_text"] for r in own_rows if r.get("parser_artifact") != "1"]
        if non_artifact_texts and all(_is_generic_placeholder_text(t) for t in non_artifact_texts):
            # CONFIRMED: (a) + (b) + (c) all hold.
            drop.add(gid)
            merge_later_into_earlier[next_gid] = prev_gid
        else:
            # SUSPECTED: (a) + (b) hold, (c) inconclusive -- flag, don't merge.
            suspected.update({gid, prev_gid, next_gid})

    if not drop and not suspected:
        out: list[dict] = []
        for gid in group_order:
            out.extend(rows_by_group[gid])
        return out

    merged_targets = set(merge_later_into_earlier.values())
    out = []
    for gid in group_order:
        if gid in drop:
            continue
        target = merge_later_into_earlier.get(gid, gid)
        if target != gid:
            for r in rows_by_group[gid]:
                r["mark_group_id"] = target
                r["group_max_marks"] = cap_by_group[target]
                r["needs_manual_entry"] = "1"
        elif gid in merged_targets or gid in suspected:
            for r in rows_by_group[gid]:
                r["needs_manual_entry"] = "1"
        out.extend(rows_by_group[gid])
    return out


def _extract_bullets(text: str) -> list[str]:
    """Extract bullet/dash/numbered points from text."""
    points = []
    for m in _RE_BULLET.finditer(text):
        pt = m.group(1).strip()
        if pt:
            points.append(pt)
    for m in _RE_NUMBERED.finditer(text):
        pt = m.group(1).strip()
        if pt:
            points.append(pt)
    # Also pick up inline numeric-answer lines like "0 tons of sugar  1 mark"
    for line in text.splitlines():
        line = line.strip()
        if _RE_MARK_ALLOC.search(line) and not any(
            kw in line.lower() for kw in ["for ", "mark scheme", "question", "s.o"]
        ):
            # Line contains a standalone answer + mark value
            answer = _RE_MARK_ALLOC.sub("", line).strip().rstrip(" /-")
            if answer and len(answer) > 2:
                points.append(answer)
    return list(dict.fromkeys(points))  # deduplicate, preserve order


def _detect_profile(text: str) -> str | None:
    """Detect KC/IA/APP profile tag on the page (very rough — column headers)."""
    m = _RE_PROFILE_COL.search(text)
    return m.group(1) if m else None


def llm_extract_mark_points(section_text: str, expected_marks: int) -> list[dict]:
    """
    LLM fallback for parts where structural parse found fewer points than expected.
    Returns list of {point_text, marks_value} dicts.
    Raises on malformed JSON (caller handles).
    """
    if not _OLLAMA_AVAILABLE:
        raise RuntimeError("ollama_client not available for LLM fallback")

    # Check CLOUD_MODE for routing (mirrors grade.py / llm_router pattern)
    cloud_mode = os.getenv("CLOUD_MODE", "0").strip() == "1"
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()

    prompt = (
        f"The following is a section of a CXC Economics mark scheme for a question "
        f"part worth {expected_marks} mark(s). Extract every individual mark point.\n\n"
        f"{section_text}"
    )

    _GEMINI_TIMEOUT = 60  # seconds — prevents a hung Gemini call blocking the whole run

    if cloud_mode and gemini_key:
        try:
            from gemini_client import gemini_chat
            import threading

            result_holder: list = []
            exc_holder:    list = []

            def _call():
                try:
                    result_holder.append(
                        gemini_chat([{"role": "user", "content": prompt}], system=LLM_SYSTEM)
                    )
                except Exception as e:
                    exc_holder.append(e)

            t = threading.Thread(target=_call, daemon=True)
            t.start()
            t.join(timeout=_GEMINI_TIMEOUT)
            if t.is_alive():
                raise RuntimeError(f"Gemini call timed out after {_GEMINI_TIMEOUT}s")
            if exc_holder:
                raise exc_holder[0]
            raw = result_holder[0]
        except Exception:
            raw = ollama_chat([{"role": "user", "content": prompt}], system=LLM_SYSTEM)
    else:
        raw = ollama_chat([{"role": "user", "content": prompt}], system=LLM_SYSTEM)

    # parse_points returns list[str]; we need list[dict]
    # Try full JSON parse first, then fall back to the robust parse_points helper
    import json as _json
    try:
        data = _json.loads(raw.strip().lstrip("```json").rstrip("```").strip())
        if isinstance(data, list):
            result = []
            for item in data:
                if isinstance(item, dict) and "point_text" in item:
                    result.append({
                        "point_text": str(item["point_text"]).strip(),
                        "marks_value": int(item.get("marks_value", 1)),
                    })
                elif isinstance(item, str):
                    result.append({"point_text": item.strip(), "marks_value": 1})
            if result:
                return result
    except Exception:
        pass

    # Fallback: treat each string from parse_points as a 1-mark point
    strings = parse_points(raw)
    return [{"point_text": s, "marks_value": 1} for s in strings]


# ── Main structural parser ───────────────────────────────────────────────────
def parse_mark_scheme(
    pdf_path: str,
    start_page: int,
    end_page: int,
    *,
    dry_run: bool = False,
) -> list[dict]:
    """
    Parse the mark-scheme pages from a CXC syllabus PDF.

    Returns a list of row dicts matching CSV_COLUMNS (except mapped_objective_id
    and verified, which are filled in later).
    """
    if not _FITZ_AVAILABLE:
        sys.exit("ERROR: PyMuPDF not installed. Run: pip install pymupdf")

    doc = fitz.open(pdf_path)
    rows: list[dict] = []

    # ── Collect text per page in the range ──────────────────────────────────
    pages_text: list[tuple[int, str]] = []  # (1-based page num, text)
    for i in range(start_page - 1, min(end_page, len(doc))):
        pages_text.append((i + 1, doc[i].get_text()))

    full_text = "\n".join(text for _, text in pages_text)

    # Build a page-lookup so we can record source_page per extracted point
    page_starts: list[tuple[int, int]] = []  # (char_offset, page_num)
    offset = 0
    for page_num, text in pages_text:
        page_starts.append((offset, page_num))
        offset += len(text) + 1  # +1 for the join "\n"

    def _char_to_page(char_pos: int) -> int:
        page_num = page_starts[0][1]
        for off, pn in page_starts:
            if off > char_pos:
                break
            page_num = pn
        return page_num

    # ── Split into per-question blocks ──────────────────────────────────────
    # _RE_QUESTION also matches "Question N cont'd" page-continuation
    # headers -- these are NOT new question openers, just a repeated
    # running header at a page break within the SAME question. Filtering
    # them out here means the content following a "cont'd" header (which
    # would otherwise start a spurious extra block/group with zero
    # question_group real content and, if it lands mid-part, zero _RE_PART
    # matches -- silently mislabeling real content under the default "(a)"
    # fallback label) is instead treated as ordinary inert text inside the
    # current genuine question's block, exactly like any other non-matching
    # text. Confirmed on Principles_of_Business Paper 02: 13 raw matches
    # for only 5 real questions, 8 of them "cont'd" headers.
    q_splits_raw = list(_RE_QUESTION.finditer(full_text))
    q_splits = [
        m for m in q_splits_raw
        if not _RE_CONTD_SUFFIX.match(full_text[m.end(): m.end() + 20])
    ]
    if not q_splits:
        return rows

    question_blocks: list[tuple[str, int, int, int]] = []  # (text, q_num, start, end)
    for idx, m in enumerate(q_splits):
        q_num = int(m.group(1))
        block_start = m.start()
        block_end = q_splits[idx + 1].start() if idx + 1 < len(q_splits) else len(full_text)
        question_blocks.append((full_text[block_start:block_end], q_num, block_start, block_end))

    # ── Assign question_group: counts how many times each question_num has
    #    appeared so far in document order. The first Q1 = group 1, the second
    #    Q1 (a fresh "Question 1" header encountered later in the same PDF
    #    range, e.g. a second specimen paper) = group 2.
    # ── question_block_id: globally-incrementing counter across ALL question
    #    headers in document order, regardless of question_num.  Unique per
    #    "Question N" opener — used as the stable key in Stage 3 mark_point_id.
    question_group_counter: dict[int, int] = {}
    block_id_counter = 0

    # ── Process each question ────────────────────────────────────────────────
    for q_text, q_num, q_start_char, _ in question_blocks:
        # Track occurrence count for this question_num (1-based)
        question_group_counter[q_num] = question_group_counter.get(q_num, 0) + 1
        q_group = question_group_counter[q_num]

        block_id_counter += 1
        q_block_id = block_id_counter

        # Extract S.O. codes
        so_match = _RE_SO.search(q_text)
        so_codes_str = ""
        so_codes: list[str] = []
        if so_match:
            so_codes = parse_so_codes(so_match.group(1))
            so_codes_str = ",".join(so_codes)

        # Detect profile column header (KC/IA/APP) — best-effort
        profile = _detect_profile(q_text)

        # Split into parts via (a), (b), (c) etc. Uses the intro-line-bridging
        # variant (see _RE_PART_WITH_INTRO_BRIDGE) -- this module only needs
        # match.start() and the captured groups for segment boundaries, so
        # the wider match span is safe here (unlike _RE_PART's external
        # consumer in ingest_econ_specimen_questions.py).
        part_splits = list(_RE_PART_WITH_INTRO_BRIDGE.finditer(q_text))

        # A question-level "Total N marks" summary line (e.g. "Total 20
        # marks") can appear after the last lettered part's own content and
        # before the next "Question N" header (or end of the page range).
        # Whichever segment ends up LAST -- the final lettered part, or the
        # single fallback "(a)" segment used when no part labels are found
        # at all -- is the only one whose span runs to len(q_text) rather
        # than the next part's own start, so it is the only one that can
        # absorb this trailing line. "Total N marks" is never itself
        # parenthesized, so _extract_mark_alloc()'s parenthesized-sum path
        # ignores it when the segment already has a real "(N marks)" total
        # -- but a segment with NO parenthesized total at all falls back to
        # max() over every "N marks" match, which an un-truncated last
        # segment would still pick "Total N marks" up into (confirmed on
        # Principles_of_Business Paper 02 before this fix: Q1(d), Q2(c),
        # Q4(d), Q5(c) all showed alloc=20 instead of their real 6-mark
        # allocations). Earlier per-part "(N marks)" /
        # "(N x N) = (N marks)" lines are untouched here -- they already sit
        # inside every segment's own span, well before this trailing line.
        total_match = _RE_TOTAL_MARKS.search(q_text)

        # Also capture everything before first labelled part as part "(intro)"
        intro_end = part_splits[0].start() if part_splits else len(q_text)
        if not part_splits and total_match and total_match.start() < intro_end:
            intro_end = total_match.start()
        intro_text = q_text[:intro_end].strip()

        # If intro text has bullets and mark allocations, treat as unlabelled part
        segments: list[tuple[str, str, int]] = []  # (part_label, text, char_offset_in_q)
        if part_splits:
            for idx, pm in enumerate(part_splits):
                letter = pm.group(1)
                roman  = pm.group(2) or ""
                label  = f"({letter})" if not roman else f"({letter})({roman.lower()})"
                seg_start = pm.start()
                is_last_part = idx + 1 >= len(part_splits)
                seg_end = part_splits[idx + 1].start() if not is_last_part else len(q_text)
                if is_last_part and total_match and total_match.start() >= seg_start:
                    seg_end = total_match.start()
                segments.append((label, q_text[seg_start:seg_end], q_start_char + seg_start))
        else:
            segments.append(("(a)", intro_text, q_start_char))

        # part_occurrence: 1-based counter per (question_block_id, question_part).
        # Increments each time the same part label is seen again within this block.
        # Distinguishes Section B essay alternatives that share one "Question 6"
        # header but repeat (a)/(b)/(c) for each alternative.
        part_occurrence_counter: dict[str, int] = {}

        # ── Process each part ────────────────────────────────────────────────
        for part_label, seg_text, seg_char_abs in segments:
            part_occurrence_counter[part_label] = part_occurrence_counter.get(part_label, 0) + 1
            part_occ = part_occurrence_counter[part_label]

            source_page = _char_to_page(seg_char_abs)
            raw_excerpt = seg_text[:200].replace("\n", " ").strip()

            def _row(**extra) -> dict:
                parser_artifact, excluded_reason = classify_artifact_and_exclusion(
                    extra.get("point_text", ""), raw_excerpt
                )
                return {
                    "question_num":        str(q_num),
                    "question_group":      q_group,
                    "question_block_id":   q_block_id,
                    "question_part":       part_label,
                    "part_occurrence":     part_occ,
                    "so_codes":            so_codes_str,
                    "profile":             profile or "",
                    "source_page":         source_page,
                    "raw_excerpt":         raw_excerpt,
                    "mapped_objective_id": "",
                    "verified":            0,
                    "parser_artifact":     parser_artifact,
                    "excluded_reason":     excluded_reason,
                    "needs_manual_entry":  "0",
                    **extra,
                }

            # point_order counts POSITION WITHIN THE WHOLE PART (never reset
            # per group below) -- Stage 3's mark_point_id formula
            # (qb{block_id}{part}v{occ}-mp{point_order}) has no group_index
            # component, so two different groups both starting at
            # point_order=1 would collide. A single running counter across
            # every group in this part guarantees uniqueness exactly as it
            # already did across a whole (single-group) part before groups
            # existed.
            point_order = 1

            # Rows are accumulated PER GROUP (not appended straight to `rows`)
            # so that, once every group in this part is built, a single
            # _resolve_phantom_groups() pass can detect and merge a
            # duplicate-"(N marks)"-restatement phantom group (see that
            # function's docstring) before anything is committed to the
            # part's final output. group_order preserves document order.
            part_group_order: list[str] = []
            part_group_rows: dict[str, list[dict]] = {}
            part_group_cap: dict[str, int | None] = {}
            part_group_llm_zero_bullet: dict[str, bool] = {}

            # A bundled segment can contain MULTIPLE distinct, separately-
            # capped answer components (see _split_mark_groups) -- e.g.
            # Q4(c)(i)'s 4/1/1/2-mark groups. The common case (one part, one
            # allocation statement) yields exactly one group spanning the
            # whole segment, so this loop reduces to today's single-pass
            # behaviour whenever there is nothing to split.
            for group_index, (group_text, group_cap) in enumerate(_split_mark_groups(seg_text), start=1):
                mark_group_id = f"{q_block_id}{part_label}-g{group_index}"
                bullets = _extract_bullets(group_text)

                # The fallback-trigger decision below must count only
                # bullets that SURVIVE artifact classification, not the raw
                # bullet count -- confirmed real cases: Q4(a) ("Full
                # definition 2 marks" / "Partial definition 1 mark" are
                # rubric guidance, not the real prose definition, but
                # _extract_bullets()'s standalone-mark-value-line heuristic
                # matched them as 2 "bullets", meeting a cap of 2 and wrongly
                # suppressing the LLM fallback that would have extracted the
                # real sentence) and Q4(c)(i)'s g2 ("Any correct example of
                # a simple contract (1 mark)" is the rubric instruction
                # itself, correctly parser_artifact=1, but being the ONLY
                # "bullet" found it satisfied a cap of 1 and suppressed the
                # fallback that sibling group g3 correctly went through).
                # `bullets` itself is left untouched -- artifact rows are
                # still written to the CSV downstream (flagged
                # parser_artifact=1 by _row()), only the DECISION changes.
                real_bullet_count = sum(
                    1 for pt in bullets
                    if classify_artifact_and_exclusion(pt, raw_excerpt) == ("0", "")
                )

                # A cap of 0 means no "(N marks)" statement was found for
                # this specific group -- never hard-cap real content at
                # zero; fall back to "cap = whatever this group actually
                # produces" (self-consistently uncapped). Every row still
                # gets a real mark_group_id either way (task requirement:
                # every row belongs to exactly one group).
                group_max_marks = group_cap if group_cap > 0 else None

                needs_manual_entry = "1" if _is_tiered_exclusivity_group(group_text, bullets) else "0"

                part_group_order.append(mark_group_id)
                group_rows: list[dict] = []
                part_group_rows[mark_group_id] = group_rows
                part_group_cap[mark_group_id] = group_max_marks
                part_group_llm_zero_bullet[mark_group_id] = False

                def _grouped_row(*, manual_override: str | None = None, **extra) -> dict:
                    return _row(
                        mark_group_id=mark_group_id,
                        group_max_marks=group_max_marks,
                        needs_manual_entry=manual_override if manual_override is not None else needs_manual_entry,
                        **extra,
                    )

                # The naive "one bullet = one mark" count is only trustworthy
                # when the count of REAL (non-artifact, non-excluded) bullets
                # meets or exceeds this group's stated allocation. The LLM
                # fallback is needed whenever real_bullet_count falls short,
                # which covers:
                #   - no bullets found at all,
                #   - bullets WERE found but their naive 1-mark-each count
                #     still undercounts the cap (e.g. CXC prose bullets
                #     carrying inline "(1)(1)(1)" tags worth 3 marks each) --
                #     confirmed on Principles_of_Business Paper 02 Q1(d), and
                #   - the ONLY bullets found are rubric-instruction artifacts
                #     that happen to satisfy the raw count but carry zero
                #     real content (confirmed Q4(a), Q4(c)(i)-g2).
                # In all three situations the naive bullet rows must be
                # discarded, not emitted alongside the fallback's rows --
                # emitting both would double-count the same marks.
                needs_fallback = group_cap > 0 and real_bullet_count < group_cap

                if not needs_fallback:
                    # Common, correctly-handled case: bullets (if any) already
                    # meet/exceed the cap, or there's no stated allocation to
                    # check against. Use the naive one-bullet-per-mark rows.
                    extracted_marks = sum(1 for _ in bullets)
                    for pt in bullets:
                        group_rows.append(_grouped_row(point_text=pt, marks_value=1, point_order=point_order))
                        point_order += 1
                else:
                    # Zero REAL native bullets (not raw bullets -- a group
                    # can have only artifact "bullets", per this fix) is one
                    # of the three phantom-group signals (see
                    # _resolve_phantom_groups) -- a real group can also be
                    # zero-bullet-derived (e.g. Q4(c)(i)'s "specialty
                    # contract example" group), so this alone never decides
                    # anything; it's just tracked for that later check.
                    part_group_llm_zero_bullet[mark_group_id] = real_bullet_count == 0

                    # Progress line always printed so long-running real runs look alive.
                    print(f"  Processing Q{q_num}g{q_group}{part_label}g{group_index} ({group_cap} marks)...")

                    if dry_run:
                        print(f"  [dry-run: skipping LLM fallback for Q{q_num}g{q_group}{part_label}g{group_index}]")
                        group_rows.append(_grouped_row(
                            point_text=f"[REVIEW NEEDED: parsed only 0 of {group_cap} marks]",
                            marks_value=group_cap, point_order=point_order,
                        ))
                        point_order += 1
                        continue

                    # Live run: one attempt + max 1 retry on malformed JSON, then REVIEW NEEDED.
                    llm_points: list[dict] = []
                    for _attempt in range(2):  # attempt 0 = first try, attempt 1 = one retry
                        try:
                            llm_points = llm_extract_mark_points(group_text, group_cap)
                            break  # succeeded — stop retrying
                        except Exception as exc:
                            if _attempt == 0:
                                print(f"  [LLM fallback attempt 1 failed for Q{q_num}g{q_group}{part_label}g{group_index}: {exc}; retrying once]")
                            else:
                                print(f"  [LLM fallback attempt 2 failed for Q{q_num}g{q_group}{part_label}g{group_index}: {exc}; falling back to REVIEW NEEDED]")

                    if llm_points:
                        for lp in llm_points:
                            # Unconditional safety net (replaces reliance on
                            # pattern-matching fabricated text, which is
                            # confirmed non-deterministic across runs -- see
                            # _is_generic_placeholder_text's docstring): ANY
                            # row produced via the LLM fallback is flagged
                            # for manual review, whether or not it matches a
                            # known fabrication template. This is
                            # independent of (and does not replace) the
                            # phantom-group merge/drop logic above, which
                            # still handles the confirmed duplicate-cap-
                            # restatement case on its own.
                            group_rows.append(_grouped_row(
                                point_text=lp["point_text"],
                                marks_value=lp.get("marks_value", 1),
                                point_order=point_order,
                                manual_override="1",
                            ))
                            point_order += 1
                        extracted_marks = sum(lp.get("marks_value", 1) for lp in llm_points)
                    else:
                        # Neither structural nor LLM succeeded — flag for review.
                        # The naive bullet rows (if any) are intentionally NOT
                        # appended here either, for the same double-counting reason.
                        group_rows.append(_grouped_row(
                            point_text=f"[REVIEW NEEDED: parsed only 0 of {group_cap} marks]",
                            marks_value=group_cap, point_order=point_order,
                        ))
                        point_order += 1
                        continue

                # If the rows appended above still don't sum to this group's
                # stated allocation, flag the gap. Reached by the naive-
                # bullets branch (rare in practice, since needs_fallback
                # already screens out the undercount case) and by the
                # LLM-success branch (the LLM's own output may still
                # under-deliver against the cap). No retry loop here — one
                # pass is enough.
                if group_cap > 0 and extracted_marks < group_cap:
                    group_rows.append(_grouped_row(
                        point_text=f"[REVIEW NEEDED: parsed only {extracted_marks} of {group_cap} marks]",
                        marks_value=group_cap - extracted_marks,
                        point_order=point_order,
                    ))
                    point_order += 1

            rows.extend(_resolve_phantom_groups(
                part_group_order, part_group_rows, part_group_cap, part_group_llm_zero_bullet,
            ))

    return rows


# ── Tabular-layout parser (Information_Technology and future table-format
#    subjects; selected via "layout": "tabular" on a subject/paper's config
#    entry -- see resolve_paper_pages) ────────────────────────────────────────
# Economics and Principles_of_Business's mark schemes are PROSE: "Question N"
# -> "S.O: x.y" -> "(a) ... (b) ...", which parse_mark_scheme() above is built
# for. Information_Technology's mark scheme is a 4-column TABLE (SO | Question
# | Key | Mark) with bare numbered rows ("1.", "2.") instead of the literal
# word "Question", and S.O. codes sitting in their own table cells with no
# "S.O:" label text anywhere near them -- confirmed empirically: both
# _RE_QUESTION and _RE_SO produce ZERO matches against the real IT PDF text.
# The table format also needs its own mark-value handling: each row's total
# is given directly by the table's own "Mark" column (a bare integer), so --
# unlike the prose format -- there is no need to derive a cap from embedded
# "(N marks)" annotations or to split one segment into multiple mark_group_id
# groups; each tabular segment is exactly one group by construction.
_RE_TAB_QUESTION_LINE = re.compile(r"^(\d+)\.\s*$")
# "N. cont'd" (verbatim confirmed, curly apostrophe) is a page-continuation
# repeat of the running question header, not a new question -- mirrors
# _RE_CONTD_SUFFIX's role for the prose parser, but here it must be filtered
# out entirely (not just excluded from re-triggering a block) because it
# doesn't match _RE_TAB_QUESTION_LINE's strict end-of-line anchor in the
# first place and would otherwise fall through and contaminate whichever
# segment happens to be open at the page break.
_RE_TAB_CONTD = re.compile(r"^\d+\.\s*cont[’'ʼ]?d\b", re.IGNORECASE)
# An S.O. code and its part letter can appear combined on one line (e.g.
# "(3:5) (b)") or on separate lines (e.g. "(3:5)" then "(a)") -- both are
# confirmed verbatim on the real PDF. The code itself is inconsistently
# parenthesized ("(3:5)" vs bare "6:3") and inconsistently uses ':' or '.' as
# the section/objective separator within the SAME document (see
# parse_so_codes' docstring) -- both separators are normalised to dot
# notation here directly, at the point of capture, rather than deferring to
# parse_so_codes (the tabular segments never go through S.O.-header text at
# all, so that function is never reached for these rows).
_RE_TAB_SO_AND_PART = re.compile(r"^\(?(\d+)[:.](\d+)\)?\s*\(([a-z])\)\s*$", re.IGNORECASE)
_RE_TAB_SO_ONLY = re.compile(r"^\(?(\d+)[:.](\d+)\)?\s*$")
_RE_TAB_PART_LABEL = re.compile(r"^\(([a-z])\)\s*$", re.IGNORECASE)
# A roman-numeral sub-part label can be alone on its line ("(i)", content
# follows on subsequent lines) or have content appended on the SAME line
# ("(i) Merge [1] and center [1]") -- both confirmed verbatim. Matched only
# when a part letter is already open (see _tab_tokenize's part_open guard),
# because a bare single-character token like "(i)" or "(v)" is syntactically
# identical to a hypothetical lettered part "(i)"/"(v)" -- CXC's own
# convention nests roman numerals under an already-opened lettered part, so
# requiring part_open disambiguates without needing a fixed roman-numeral
# vocabulary check beyond the character class itself.
_RE_TAB_ROMAN_LABEL = re.compile(r"^\(([ivxlIVXL]+)\)\s*(.*)$")
# The table's own "Mark" column value: a bare integer alone on its line.
# Never collides with an S.O. code, which always contains ':' or '.'.
_RE_TAB_MARK_VALUE = re.compile(r"^(\d+)\s*$")
_RE_TAB_TOTAL = re.compile(r"^total\s*$", re.IGNORECASE)

# Confirmed verbatim (case-insensitive, after strip) repeating page-header/
# footer furniture on Information_Technology's Paper 02 specimen key-and-
# mark-scheme pages 1-9 -- must be stripped before tokenising or it
# contaminates whichever segment happens to be open at a page break (the
# table's column headers "SO"/"Question"/"Key"/"Mark" repeat on every page,
# and a bare "SO"/"Mark" line would otherwise be indistinguishable from real
# content). A future tabular subject's mark scheme will very likely use
# different running-header text -- do not assume this exact set is universal
# without checking that subject's own PDF first.
_TAB_BOILERPLATE_EXACT = {
    "information technology", "key and mark scheme", "specimen paper",
    "so", "question", "key", "mark", "section i",
    "caribbean secondary education certificate®", "examination",
}
_RE_TAB_BOILERPLATE_PAGE_NUM = re.compile(r"^-\s*\d+\s*-$")
_RE_TAB_BOILERPLATE_DOC_CODE = re.compile(r"^0\d{6,}/")
_RE_TAB_BOILERPLATE_PAPER_TITLE = re.compile(r"^paper\s*0?2\b", re.IGNORECASE)


def _is_tab_boilerplate(line: str) -> bool:
    s = line.strip()
    if not s:
        return True
    low = s.lower()
    return (
        low in _TAB_BOILERPLATE_EXACT
        or bool(_RE_TAB_BOILERPLATE_PAGE_NUM.match(s))
        or bool(_RE_TAB_BOILERPLATE_DOC_CODE.match(s))
        or bool(_RE_TAB_BOILERPLATE_PAPER_TITLE.match(s))
    )


def _tab_tokenize(pdf_path: str, start_page: int, end_page: int) -> list[dict]:
    """Turn the tabular mark scheme's lines (across the page range) into a
    flat list of classified tokens: {"kind": ..., "val": ..., "page": ...}.

    kind is one of: question_open, total_marker, so_and_part, so_code,
    part_label, roman_label, mark_value, content. Boilerplate and "N. cont'd"
    continuation-header lines are dropped entirely (never emitted as tokens),
    exactly like the prose parser drops "Question N cont'd" -- but here via
    filtering at tokenize time rather than a post-hoc block-opener exclusion,
    because a "cont'd" line doesn't match any other token pattern and would
    otherwise be captured as spurious "content".
    """
    doc = fitz.open(pdf_path)
    tokens: list[dict] = []
    part_open = False
    for i in range(start_page - 1, min(end_page, len(doc))):
        page_num = i + 1
        for raw_line in doc[i].get_text().split("\n"):
            s = raw_line.strip()
            if _is_tab_boilerplate(raw_line) or _RE_TAB_CONTD.match(s):
                continue
            m = _RE_TAB_QUESTION_LINE.match(s)
            if m:
                tokens.append({"kind": "question_open", "val": m.group(1), "page": page_num})
                part_open = False
                continue
            if _RE_TAB_TOTAL.match(s):
                tokens.append({"kind": "total_marker", "val": None, "page": page_num})
                part_open = False
                continue
            m = _RE_TAB_SO_AND_PART.match(s)
            if m:
                tokens.append({
                    "kind": "so_and_part",
                    "val": (f"{m.group(1)}.{m.group(2)}", m.group(3).lower()),
                    "page": page_num,
                })
                part_open = True
                continue
            m = _RE_TAB_SO_ONLY.match(s)
            if m:
                tokens.append({"kind": "so_code", "val": f"{m.group(1)}.{m.group(2)}", "page": page_num})
                continue
            m = _RE_TAB_MARK_VALUE.match(s)
            if m:
                tokens.append({"kind": "mark_value", "val": int(m.group(1)), "page": page_num})
                continue
            m = _RE_TAB_ROMAN_LABEL.match(s)
            if m and part_open and re.match(r"^[ivxlIVXL]+$", m.group(1)):
                tokens.append({
                    "kind": "roman_label",
                    "val": (m.group(1).lower(), m.group(2).strip()),
                    "page": page_num,
                })
                continue
            m = _RE_TAB_PART_LABEL.match(s)
            if m:
                tokens.append({"kind": "part_label", "val": m.group(1).lower(), "page": page_num})
                part_open = True
                continue
            tokens.append({"kind": "content", "val": s, "page": page_num})
    return tokens


def _tab_resolve_so_attachment(tokens: list[dict]) -> list[dict]:
    """Mutate tokens in-place, adding "boundary" (so_code tokens only) and
    "attached_so" (part_label/roman_label/so_and_part tokens only).

    An S.O. code that immediately precedes a label (nothing but the label
    itself as the very next token) is that label's own so -- "boundary=True".
    An S.O. code NOT immediately followed by a label is "embedded": it
    belongs to content already inside an open segment (see
    Information_Technology Q3(b)(i) -- Cell E8 has no S.O. of its own, Cell
    E9's "5.4" appears mid-content between them) and is picked up by
    _tab_build_segments while that segment is open, never by this function.

    A bare part letter that turns out to be a pure group header for its own
    roman-numeral children (e.g. Q3(a) opening (a)(i)/(a)(ii), itself never
    scored) passes its attached_so DOWN to its first roman child -- but ONLY
    when nothing (no content, no mark value) came between the part letter and
    that first roman label, i.e. the part letter never accumulated any
    content of its own. This is deliberately narrow: it must not leak a stale
    S.O. across a genuinely new, later part letter that has no S.O. of its
    own (confirmed real case: IT Q3(b) opens (b)(i) with no preceding S.O. at
    all -- inheriting Q3(a)(ii)'s "7.2" here would be wrong).
    """
    n = len(tokens)
    for i, t in enumerate(tokens):
        if t["kind"] != "so_code":
            continue
        nxt = tokens[i + 1] if i + 1 < n else None
        t["boundary"] = bool(nxt and nxt["kind"] in ("part_label", "roman_label", "so_and_part"))

    last_part_so = None
    last_part_had_content = True
    for i, t in enumerate(tokens):
        k = t["kind"]
        if k in ("question_open", "total_marker"):
            last_part_so = None
            last_part_had_content = True
        elif k == "so_and_part":
            t["attached_so"] = t["val"][0]
            last_part_so = None
            last_part_had_content = True
        elif k == "part_label":
            prev = tokens[i - 1] if i > 0 else None
            attached = prev["val"] if (prev and prev["kind"] == "so_code" and prev["boundary"]) else None
            t["attached_so"] = attached
            last_part_so = attached
            last_part_had_content = False
        elif k == "roman_label":
            prev = tokens[i - 1] if i > 0 else None
            attached = prev["val"] if (prev and prev["kind"] == "so_code" and prev["boundary"]) else None
            if attached is None and not last_part_had_content:
                attached = last_part_so
            t["attached_so"] = attached
            last_part_had_content = True
        elif k in ("content", "mark_value"):
            last_part_had_content = True
    return tokens


def _tab_build_segments(tokens: list[dict]) -> tuple[list[dict], list[str]]:
    """Group SO-resolved tokens into scored segments -- one per genuinely
    marked table row (a bare part letter with no roman children, or one
    roman-numeral sub-part).

    A segment's mark value is NOT necessarily the first bare integer seen
    since it opened: a roman/part label followed IMMEDIATELY by its Mark-
    column value (no content yet -- confirmed real case: IT Q3(a)(i) opens
    "(i)" then "6" appears before any of the algorithm content that follows)
    must still accumulate that following content, not treat the early
    integer as an empty-content close. So a bare integer only ever sets a
    *candidate* mark value; the segment only actually closes -- and commits
    that candidate -- when the NEXT real boundary token (a new label, S.O.,
    total, or question) is reached. A segment that opens and closes with no
    candidate mark ever set (a pure group-header part letter, e.g. Q3(a)
    itself before its (i)/(ii) children) is discarded, not emitted as a
    marks=None phantom row.

    A second bare-integer line seen after a candidate is already set is
    virtually always a word-wrapped content line that happens to be a lone
    digit (confirmed real case: "...becomes data in row" / "5", where "5" is
    part of the sentence, not a second mark value) -- it is folded back into
    the segment's text rather than silently dropped, and logged as a warning
    for visibility.
    """
    tokens = _tab_resolve_so_attachment(tokens)
    segments: list[dict] = []
    warnings: list[str] = []

    cur_q = None
    cur_part = None
    cur_roman = None
    segment_open = False
    seg_so_codes: list[str] = []
    candidate_mark = None
    content: list[str] = []
    seg_page = None

    def close():
        nonlocal segment_open, seg_so_codes, candidate_mark, content, seg_page
        if segment_open and candidate_mark is not None:
            text = " ".join(t for t in content if t).strip()
            distinct_so = list(dict.fromkeys(x for x in seg_so_codes if x))
            segments.append({
                "question_num": cur_q, "part": cur_part, "roman": cur_roman,
                "so_codes": distinct_so, "mark_value": candidate_mark,
                "text": text, "source_page": seg_page,
                "mid_so_shift": len(distinct_so) > 1,
            })
        segment_open, content, candidate_mark, seg_so_codes, seg_page = False, [], None, [], None

    for t in tokens:
        k, val, pg = t["kind"], t["val"], t["page"]
        if k == "question_open":
            close()
            cur_q = val
        elif k == "total_marker":
            close()
        elif k == "so_and_part":
            close()
            so, part = val
            cur_part, cur_roman = part, None
            segment_open = True
            seg_so_codes = [t["attached_so"]]
            seg_page = pg
        elif k == "so_code":
            if not t["boundary"] and segment_open:
                seg_so_codes.append(val)
        elif k == "part_label":
            close()
            cur_part, cur_roman = val, None
            segment_open = True
            seg_so_codes = [t["attached_so"]]
            seg_page = pg
        elif k == "roman_label":
            close()
            roman, trailing = val
            cur_roman = roman
            segment_open = True
            seg_so_codes = [t["attached_so"]]
            seg_page = pg
            if trailing:
                content.append(trailing)
        elif k == "mark_value":
            if not segment_open:
                continue
            if candidate_mark is None:
                candidate_mark = val
            else:
                label = f"Q{cur_q}({cur_part})" + (f"({cur_roman})" if cur_roman else "")
                warnings.append(
                    f"{label} page {pg}: second bare mark-value line {val} seen after "
                    f"{candidate_mark} was already captured -- treated as wrapped "
                    "content text, not a new mark value."
                )
                content.append(str(val))
        elif k == "content":
            if not segment_open:
                continue
            if seg_page is None:
                seg_page = pg
            content.append(val)

    close()
    return segments, warnings


def _tab_extract_points_for_segment(
    segment_text: str, cap: int, *, dry_run: bool, log_label: str,
) -> list[tuple[str, int, bool]]:
    """Given one tabular segment's Key-column text and its authoritative
    Mark-column total, return [(point_text, marks_value, is_llm_derived), ...].

    Reuses the same bullet-extraction / LLM-fallback building blocks the
    prose parser's per-group loop uses (_extract_bullets,
    classify_artifact_and_exclusion, llm_extract_mark_points) -- this part of
    the problem ("given text and a mark cap, extract points") is genuinely
    format-agnostic. What tabular segments do NOT need is the prose parser's
    _split_mark_groups()/phantom-group machinery: that exists specifically to
    infer a cap from embedded "(N marks)" annotations and detect when one
    prose block bundles multiple differently-capped answers. A tabular
    segment's cap is already given directly and authoritatively by the
    table's own Mark column, so it is always exactly one group by
    construction -- there is nothing to split.
    """
    raw_excerpt = segment_text[:200].strip()
    bullets = _extract_bullets(segment_text)
    real_bullet_count = sum(
        1 for pt in bullets
        if classify_artifact_and_exclusion(pt, raw_excerpt) == ("0", "")
    )
    needs_fallback = cap > 0 and real_bullet_count < cap

    if not needs_fallback:
        points = [(pt, 1, False) for pt in bullets]
        extracted = len(bullets)
    else:
        print(f"  Processing {log_label} ({cap} marks)...")
        if dry_run:
            print(f"  [dry-run: skipping LLM fallback for {log_label}]")
            return [(f"[REVIEW NEEDED: parsed only 0 of {cap} marks]", cap, False)]

        llm_points: list[dict] = []
        for attempt in range(2):  # attempt 0 = first try, attempt 1 = one retry
            try:
                llm_points = llm_extract_mark_points(segment_text, cap)
                break
            except Exception as exc:
                if attempt == 0:
                    print(f"  [LLM fallback attempt 1 failed for {log_label}: {exc}; retrying once]")
                else:
                    print(f"  [LLM fallback attempt 2 failed for {log_label}: {exc}; falling back to REVIEW NEEDED]")

        if not llm_points:
            return [(f"[REVIEW NEEDED: parsed only 0 of {cap} marks]", cap, False)]
        points = [(lp["point_text"], lp.get("marks_value", 1), True) for lp in llm_points]
        extracted = sum(lp.get("marks_value", 1) for lp in llm_points)

    if cap > 0 and extracted < cap:
        points.append((f"[REVIEW NEEDED: parsed only {extracted} of {cap} marks]", cap - extracted, False))
    return points


def _tab_segments_to_rows(segments: list[dict], warnings: list[str], *, dry_run: bool = False) -> list[dict]:
    """Turn a list of scored segments (the shared shape both
    parse_mark_scheme_tabular's and parse_mark_scheme_syllref's segment
    builders produce -- {question_num, part, roman, so_codes, mark_value,
    text, source_page, mid_so_shift}) into CSV row dicts.

    Extracted from parse_mark_scheme_tabular so a second tabular-style
    layout (a different table structure entirely -- see
    parse_mark_scheme_syllref) can reuse the same segment->row logic without
    duplicating it. Nothing here is Information_Technology-specific; the
    block-id/question_group counters, mark_group_id/point_group formula, and
    point-splitting call are all format-agnostic given a segment in the
    shape above.
    """
    for w in warnings:
        print(f"  [warning] {w}")

    rows: list[dict] = []
    question_group_counter: dict[str, int] = {}
    block_id_by_q: dict[str, int] = {}
    block_id_counter = 0
    part_occurrence_counter: dict[tuple, int] = {}

    for seg in segments:
        q_num = seg["question_num"]
        if q_num not in block_id_by_q:
            question_group_counter[q_num] = question_group_counter.get(q_num, 0) + 1
            block_id_counter += 1
            block_id_by_q[q_num] = block_id_counter
        q_block_id = block_id_by_q[q_num]
        q_group = question_group_counter[q_num]

        part_label = f"({seg['part']})" + (f"({seg['roman']})" if seg["roman"] else "")
        occ_key = (q_block_id, part_label)
        part_occurrence_counter[occ_key] = part_occurrence_counter.get(occ_key, 0) + 1
        part_occ = part_occurrence_counter[occ_key]

        so_codes_str = ",".join(seg["so_codes"])
        cap = seg["mark_value"] or 0
        raw_excerpt = seg["text"][:200].strip()
        log_label = f"Q{q_num}g{q_group}{part_label}"

        points = _tab_extract_points_for_segment(seg["text"], cap, dry_run=dry_run, log_label=log_label)

        mark_group_id = f"{q_block_id}{part_label}-g1"
        group_max_marks = cap if cap > 0 else None

        for point_order, (point_text, marks_value, is_llm) in enumerate(points, start=1):
            parser_artifact, excluded_reason = classify_artifact_and_exclusion(point_text, raw_excerpt)
            # Every LLM-derived row is flagged for manual review (same
            # unconditional safety net the prose parser uses -- see
            # parse_mark_scheme's needs_fallback branch); a segment that saw
            # more than one distinct S.O. code while open is ALSO flagged,
            # since which code applies to which part of its content is
            # genuinely ambiguous and must not be silently guessed.
            needs_manual = "1" if (is_llm or seg["mid_so_shift"]) else "0"
            rows.append({
                "question_num": str(q_num),
                "question_group": q_group,
                "question_block_id": q_block_id,
                "question_part": part_label,
                "part_occurrence": part_occ,
                "so_codes": so_codes_str,
                "point_text": point_text,
                "marks_value": marks_value,
                "mark_group_id": mark_group_id,
                "group_max_marks": group_max_marks,
                "point_order": point_order,
                "profile": "",
                "source_page": seg["source_page"],
                "raw_excerpt": raw_excerpt,
                "mapped_objective_id": "",
                "verified": 0,
                "parser_artifact": parser_artifact,
                "excluded_reason": excluded_reason,
                "needs_manual_entry": needs_manual,
            })

    return rows


def parse_mark_scheme_tabular(
    pdf_path: str, start_page: int, end_page: int, *, dry_run: bool = False,
) -> list[dict]:
    """Parse a tabular-layout (SO | Question | Key | Mark) mark scheme --
    Information_Technology's format, confirmed incompatible with
    parse_mark_scheme()'s prose-oriented structural parser (see the module
    note above _RE_TAB_QUESTION_LINE). Same return contract as
    parse_mark_scheme(): a list of row dicts matching CSV_COLUMNS except
    mapped_objective_id and verified, filled in later by the shared
    fill_objective_ids()/write_csv() pipeline -- print_summary() and
    _print_page_gap_report() are also shared unchanged, since every field
    they read is present in these rows too.
    """
    if not _FITZ_AVAILABLE:
        sys.exit("ERROR: PyMuPDF not installed. Run: pip install pymupdf")

    tokens = _tab_tokenize(pdf_path, start_page, end_page)
    segments, warnings = _tab_build_segments(tokens)
    return _tab_segments_to_rows(segments, warnings, dry_run=dry_run)


# ── Syll.-Ref tabular layout (Integrated_Science) ────────────────────────────
# Integrated_Science's embedded Paper 02 key-and-mark-scheme (pages 163-174 of
# csec-integrated-science-syllabus_effectiveforexamsfrom2027.pdf) is tabular
# like Information_Technology's, but a DIFFERENT table shape -- confirmed by
# direct page-by-page reading, not assumed from IT's pattern (per this
# project's own rule: one subject's clean layout is not evidence for the
# next's). Four columns: "Syll. Ref." | "Possible Response" | "Instructions
# or Comments" | "Marks (KC UK XS)". Differences from IT's layout that make
# IT's tokenizer/regex set the wrong fit here, not just a smaller variant of
# it:
#   - The part label combines letter+roman on ONE line ("(a) (i)"), with the
#     Syll. Ref CODE appearing on the line immediately AFTER the label --
#     the reverse order from IT, where the SO code precedes the label.
#   - Syll. Ref codes are bare dotted TRIPLES ("1.2.3" = module.topic.obj,
#     matching this subject's objective_id scheme directly), never "S.O:"-
#     prefixed and never colon-separated.
#   - The literal "Question N" header repeats on EVERY page as table-header
#     furniture (not just once, and never suffixed "cont'd") -- a genuinely
#     new question always has a new N; the same N repeating is page
#     continuation, not a new question, and must not reset which lettered
#     part is "open" (see _syllref_tokenize's last_q_num guard). Getting
#     this wrong silently drops every segment that continues onto a second
#     page with no letter of its own (e.g. Q1(b)(iii) on page 165, Q6(b)(iii)
#     on page 174), which is exactly the defect a first extraction pass (no
#     layout set, fell through to the prose parser) produced -- entire
#     sub-parts absorbed as unattributed text or dropped outright, confirmed
#     against pages 164-174 directly (Q1(a)(iii)/(a)(iv), Q1(b)(i)/(b)(ii),
#     Q2(a)(i)/(a)(iii) were missing from that CSV entirely).
_RE_SYLLREF_QUESTION      = re.compile(r"^Question\s+(\d+)\s*$", re.IGNORECASE)
_RE_SYLLREF_LABEL_FULL    = re.compile(r"^\(([a-zA-Z])\)\s*\(([ivxlIVXL]+)\)\s*$")
_RE_SYLLREF_LABEL_ROMAN   = re.compile(r"^\(([ivxlIVXL]+)\)\s*$")
_RE_SYLLREF_LABEL_PART    = re.compile(r"^\(([a-zA-Z])\)\s*$")
_RE_SYLLREF_CODE          = re.compile(r"^(\d+)\.(\d+)\.(\d+)\s*$")
_RE_SYLLREF_MARK_VALUE    = re.compile(r"^(\d+)\s*$")
_RE_SYLLREF_TOTAL         = re.compile(r"^total\s*$", re.IGNORECASE)
_RE_SYLLREF_DOC_CODE      = re.compile(r"^0\d{6,}/")
# Confirmed verbatim (case-insensitive, after strip) repeating page furniture
# on pages 163-174. "integrated scoence" is a real typo in the source PDF's
# running header -- kept verbatim, not "corrected", since matching must be
# against what the PDF text layer actually emits.
_SYLLREF_BOILERPLATE_EXACT = {
    "syll.", "ref.", "possible response", "instructions or comments", "marks",
    "kc uk xs", "paper 02", "key and mark scheme",
    "integrated scoence", "integrated science",
    "caribbean secondary education certificate", "examination", "specimen paper",
}


def _syllref_tokenize(pdf_path: str, start_page: int, end_page: int) -> list[dict]:
    """Turn the Syll.-Ref table's lines into a flat token list, same {kind,
    val, page} shape as _tab_tokenize. kind is one of: question_open,
    total_marker, label, so_code, mark_value, content.

    label's val is (part_letter_or_None, roman_or_None): a fresh lettered
    part with no roman yet is (letter, None); a combined "(a) (i)" opener is
    (letter, roman); a bare roman continuation ("(ii)") is (None, roman).
    Unlike IT's tokenizer, no SO-attachment pass is needed downstream -- the
    code always follows its label directly in this layout, so it is simply
    appended to whichever segment is open (see _syllref_build_segments).

    part_open only resets on a genuinely NEW question number or a "Total"
    marker -- never on a same-number "Question N" repeat, which is page
    furniture here (see module note above). The leading line of every page
    is unconditionally dropped when it is a bare integer (the printed page
    number) so it can never be misread as a Marks-column value.
    """
    doc = fitz.open(pdf_path)
    tokens: list[dict] = []
    part_open = False
    last_q_num: str | None = None
    for i in range(start_page - 1, min(end_page, len(doc))):
        page_num = i + 1
        first_line = True
        for raw_line in doc[i].get_text().split("\n"):
            s = raw_line.strip()
            if not s:
                continue
            if first_line:
                first_line = False
                if re.match(r"^\d+$", s):
                    continue  # printed page number -- never content
            low = s.lower()
            if low in _SYLLREF_BOILERPLATE_EXACT or _RE_SYLLREF_DOC_CODE.match(s):
                continue
            m = _RE_SYLLREF_QUESTION.match(s)
            if m:
                qn = m.group(1)
                tokens.append({"kind": "question_open", "val": qn, "page": page_num})
                if qn != last_q_num:
                    part_open = False
                last_q_num = qn
                continue
            if _RE_SYLLREF_TOTAL.match(s):
                tokens.append({"kind": "total_marker", "val": None, "page": page_num})
                part_open = False
                continue
            m = _RE_SYLLREF_LABEL_FULL.match(s)
            if m and re.match(r"^[ivxlIVXL]+$", m.group(2)):
                tokens.append({
                    "kind": "label",
                    "val": (m.group(1).lower(), m.group(2).lower()),
                    "page": page_num,
                })
                part_open = True
                continue
            if part_open:
                m = _RE_SYLLREF_LABEL_ROMAN.match(s)
                if m and re.match(r"^[ivxlIVXL]+$", m.group(1)):
                    tokens.append({"kind": "label", "val": (None, m.group(1).lower()), "page": page_num})
                    continue
            m = _RE_SYLLREF_LABEL_PART.match(s)
            if m:
                tokens.append({"kind": "label", "val": (m.group(1).lower(), None), "page": page_num})
                part_open = True
                continue
            m = _RE_SYLLREF_CODE.match(s)
            if m:
                tokens.append({
                    "kind": "so_code",
                    "val": f"{m.group(1)}.{m.group(2)}.{m.group(3)}",
                    "page": page_num,
                })
                continue
            m = _RE_SYLLREF_MARK_VALUE.match(s)
            if m:
                tokens.append({"kind": "mark_value", "val": int(m.group(1)), "page": page_num})
                continue
            tokens.append({"kind": "content", "val": s, "page": page_num})
    return tokens


def _syllref_build_segments(tokens: list[dict]) -> tuple[list[dict], list[str]]:
    """Group Syll.-Ref tokens into scored segments -- one per lettered/roman
    part. Same segment shape _tab_build_segments produces (question_num,
    part, roman, so_codes, mark_value, text, source_page, mid_so_shift), so
    _tab_segments_to_rows can consume either's output unchanged.

    A segment closes -- committing its candidate mark value -- on the next
    label, total marker, or question_open token, exactly like
    _tab_build_segments; a bare mark-value line seen after a candidate is
    already set is folded back into content with a warning rather than
    silently overwriting (same "second bare integer is wrapped content, not
    a second mark" reasoning IT's build_segments documents). This is what
    makes page-boundary furniture (a repeated "Question N", or a stray
    Marks-column digit belonging to a DIFFERENT already-closed segment)
    harmless even without being exhaustively filtered: it either lands while
    segment_open is False (silently dropped, per the same guard IT's segments
    use) or, in the one case where a segment is still open across a page
    break (its own mark value not yet followed by the next label), gets
    folded into that segment's trailing content instead of corrupting its
    mark value.
    """
    segments: list[dict] = []
    warnings: list[str] = []

    cur_q = None
    cur_part = None
    cur_roman = None
    segment_open = False
    seg_so_codes: list[str] = []
    candidate_mark = None
    content: list[str] = []
    seg_page = None

    def close():
        nonlocal segment_open, seg_so_codes, candidate_mark, content, seg_page
        if segment_open and candidate_mark is not None:
            text = " ".join(t for t in content if t).strip()
            distinct_so = list(dict.fromkeys(x for x in seg_so_codes if x))
            segments.append({
                "question_num": cur_q, "part": cur_part, "roman": cur_roman,
                "so_codes": distinct_so, "mark_value": candidate_mark,
                "text": text, "source_page": seg_page,
                "mid_so_shift": len(distinct_so) > 1,
            })
        segment_open, content, candidate_mark, seg_so_codes, seg_page = False, [], None, [], None

    for t in tokens:
        k, val, pg = t["kind"], t["val"], t["page"]
        if k == "question_open":
            close()
            cur_q = val
        elif k == "total_marker":
            close()
        elif k == "label":
            close()
            part, roman = val
            if part is not None:
                cur_part = part
            cur_roman = roman
            segment_open = True
            seg_so_codes = []
            seg_page = pg
        elif k == "so_code":
            if segment_open:
                seg_so_codes.append(val)
        elif k == "mark_value":
            if not segment_open:
                continue
            if candidate_mark is None:
                candidate_mark = val
            else:
                label = f"Q{cur_q}({cur_part})" + (f"({cur_roman})" if cur_roman else "")
                warnings.append(
                    f"{label} page {pg}: second bare mark-value line {val} seen after "
                    f"{candidate_mark} was already captured -- treated as wrapped "
                    "content text, not a new mark value."
                )
                content.append(str(val))
        elif k == "content":
            if not segment_open:
                continue
            if seg_page is None:
                seg_page = pg
            content.append(val)

    close()
    return segments, warnings


def parse_mark_scheme_syllref(
    pdf_path: str, start_page: int, end_page: int, *, dry_run: bool = False,
) -> list[dict]:
    """Parse Integrated_Science's Syll.-Ref tabular layout -- see the module
    note above _RE_SYLLREF_QUESTION for why this needs its own tokenizer/
    segment-builder rather than reusing Information_Technology's tabular
    parser. Shares point-splitting and row assembly (_tab_segments_to_rows)
    with parse_mark_scheme_tabular unchanged.
    """
    if not _FITZ_AVAILABLE:
        sys.exit("ERROR: PyMuPDF not installed. Run: pip install pymupdf")

    tokens = _syllref_tokenize(pdf_path, start_page, end_page)
    segments, warnings = _syllref_build_segments(tokens)
    return _tab_segments_to_rows(segments, warnings, dry_run=dry_run)


# ── Profile-annotation layout (Mathematics) ──────────────────────────────────
# Mathematics' embedded Paper 02 Key and Mark Scheme (pages 4-24 of the
# dedicated "Official CXC Mathematics Mark Schemes and Keys from Syllabus
# Bundle.pdf", NOT the syllabus PDF itself -- same bundle pattern as
# Information_Technology/Principles_of_Accounts) is a THIRD distinct table
# shape, confirmed by direct page-by-page reading of pages 4-24 (per this
# project's own rule: neither IT's SO|Question|Key|Mark table nor
# Integrated_Science's Syll.-Ref table is assumed to fit here without
# checking).
#
# Each question has a "Profiles / Total" header with CK / AK / R columns
# (Conceptual Knowledge / Algorithmic Knowledge / Reasoning -- CXC's own
# profile-dimension abbreviations for Mathematics), and the actual gradeable
# content is a PROSE FOOTNOTE per criterion, e.g. "CK1 – CAO",
# "AK1 – multiplying BBD equivalent of TT$1 by 6.45", or occasionally a bare
# "AK1" / a compound "AK1R1" (one criterion credited in two profile columns
# at once) with no explanation text at all. A parallel isolated-digit table
# (a lone "1" or "2" positioned under the CK/AK/R/Total column headers)
# duplicates the same values for visual table alignment -- it is NOT used
# as the primary parsing source here (see _math_group_words_into_lines'
# docstring for why word-level, Y-sorted extraction is used at all).
#
# Word-order vs visual order: PyMuPDF's own get_text() stream does NOT
# preserve top-to-bottom visual order for this PDF -- confirmed on page 5,
# where "R1 – in standard form" (visually BELOW "CK1 – CAO") is emitted
# BEFORE it in the flat text stream, because the two footnotes are
# separate text runs that get flushed in a different order than their
# visual Y-position. Every other layout in this module (prose, tabular,
# syllref) can safely iterate get_text()'s own line order; this one cannot,
# so it groups PyMuPDF words by their own (block, line) index (reliable at
# the within-line level) and then explicitly re-sorts the resulting lines
# by (page, y) before tokenising -- see _math_group_words_into_lines.
#
# Attribution granularity is the LETTERED PART ("(a)", "(b)", "(c)"), never
# the roman sub-part ("(a)(i)" vs "(a)(ii)") -- confirmed necessary, not
# just simpler: some footnote blocks genuinely span more than one roman
# sub-part with no reliable way to split them (e.g. Question 9(a)'s block on
# page 23 -- "CK1 / R1 / CK1 / AK2 / AK1 – computation/method/process /
# R1 – correct numerator / CK1 – CAO", 7 annotations covering BOTH (a)(i)'s
# graph criteria and (a)(ii)'s probability calculation, appearing as one
# trailing block well after both romans' own content -- Y-position alone
# cannot resolve which annotation belongs to which roman without guessing).
# CXC's own mark scheme frequently groups its footnotes this way even for
# single-roman-per-annotation cases (e.g. Question 1(c)'s footnote block on
# page 6 covers BOTH (c)(i) and (c)(ii) as one list) -- part-level
# attribution matches the source's own grouping far more often than it
# loses roman-level detail.
#
# A "Specific Objectives: 1.1.3., 1.1.9., ..." line appears once per
# question (never per part), giving REAL S.O. codes -- confirmed to match
# this subject's own objective_id scheme directly (Mathematics uses
# 3-part dotted ids, e.g. MATH-2.3.17, module.section.objective -- unlike
# Economics/Principles_of_Business's 2-part ids). so_codes is therefore
# populated at question granularity for every row in that question, the
# same coarseness Economics already uses (one "S.O:" header per question,
# not per part) -- not a new precedent.
#
# A bare annotation with no "– description" (e.g. a lone "AK1") has no
# describable point_text beyond the profile code itself -- Rule 2 forbids
# inventing content the source doesn't state, so these are written with a
# "[REVIEW NEEDED: ...]" point_text and needs_manual_entry=1 rather than a
# guessed description, exactly mirroring parse_mark_scheme's own
# flagged-for-review tier. A compound annotation (e.g. "AK1R1", one
# criterion credited across two profile columns) is ALSO flagged for
# manual entry even when it carries a description, since collapsing two
# profile dimensions into one row is a judgement call worth a human check.
#
# Two further defects were found by visually reading pages 15, 18, and 23
# after the first extraction (not from CSV/DB-side counting -- exactly the
# case the Verification Protocol's Rule 1 exists for: the first pass had
# zero collisions and zero unmapped ids, and was still wrong):
#
# (1) A CXC "OR" alternate-method block can repeat its own copy of the SAME
#     annotations already awarded by the first method -- confirmed on
#     Question 6(a)(i), page 15: two full derivations of the same equation
#     each carry their own "AK1"/"CK1", but the page's own printed profile
#     tally (CK2 AK2 R0 Total4 for the whole of part (a)) proves only ONE
#     of the two derivations' marks counts, not both. Naive annotation
#     counting summed 6 marks for part (a) where the source states 4. A
#     general "suppress everything after OR until the next boundary" rule
#     was tried and REJECTED: Question 7(a)(ii), page 18, ALSO contains an
#     "OR" block, but its annotations are consolidated into one trailing
#     footnote list placed after both methods (never duplicated per
#     method) -- and that footnote list's own internal line order is
#     ALSO not reliably Y-sorted relative to the "OR" marker (the same
#     PyMuPDF block-flush quirk documented in the module note above), so a
#     stateful "after OR" flag silently ate one of Question 7's four
#     genuine, non-duplicate annotations in testing. Fixed instead by a
#     small, explicit, hand-verified exclusion (_MATH_OR_DUPLICATE_ANNOTATIONS
#     below) naming exactly the 2 confirmed duplicate segments on Question
#     6(a) -- the same "narrow, hand-checked list, not a general rule"
#     discipline used elsewhere in this pipeline (e.g. Principles_of_
#     Accounts' `_SCENARIO_BLEED_FIXES`) precisely because the general
#     shape can't be told apart from the safe case without guessing.
# (2) A criterion can be stated as its own short descriptive line
#     ("Labels – both labels correct, 1 mark") with the profile+count label
#     ("CK1") as a SEPARATE trailing text run rather than sharing one line
#     ("CK1 – CAO") -- confirmed on Question 9(a)(i), page 23 (the
#     graph-marking criteria: Labels/Plotted points/Scale/Smooth curve).
#     This produced 4 bare, undescribed annotations even though real
#     descriptive text sits right there on the page. Fixed by pairing a
#     bare annotation with the immediately preceding content line when
#     that line matches CXC's own "<criterion> – <detail>, N mark(s)"
#     phrasing -- the criterion text before the dash becomes point_text
#     and the row is no longer flagged.
# (3) The digit suffixed to a profile code is not always a mark COUNT --
#     confirmed on the same Question 9(a)(i) block: "AK2" sits beside
#     "Plotted points – every 3 points plotted correctly, 1 mark", and the
#     page's own printed profile tally for the whole of part (a)
#     (CK3 AK2 R2 Total7) only reconciles if that criterion is worth 1
#     mark, not 2 -- "AK2" is CXC's ordinal label ("the 2nd AK mark in this
#     question"), not "AK, 2 marks", and every other multi-digit-subscript
#     annotation in this Paper 02 is a genuine mark count (there is no
#     general rule that distinguishes the two from the subscript alone).
#     Whenever the criterion-line pairing in (2) succeeds, the criterion's
#     own explicit "N mark(s)" text is authoritative and overrides the
#     subscript-derived count -- prose stating a mark value outranks a
#     compact notation whose meaning has just been shown to vary.
_RE_MATH_QUESTION = re.compile(r"^Question\s+(\d+)", re.IGNORECASE)
_RE_MATH_PART_ONLY = re.compile(r"^\(([a-z])\)$")
# Paper 032's first sub-part sometimes combines the letter and its roman
# numeral on ONE line ("(a) (i)") rather than Paper 02's convention of
# always splitting them onto separate lines -- confirmed on Question 2 and
# Question 3, both of which silently produced ZERO segments before this
# was added, because "(a) (i)" doesn't match the exact bare-letter shape
# _RE_MATH_PART_ONLY requires and fell through to "content", leaving
# cur_part permanently None (reset by the preceding "Question N" line) for
# the whole question.
_RE_MATH_PART_WITH_ROMAN = re.compile(r"^\(([a-z])\)\s*\([ivxlIVXL]+\)$")
_RE_MATH_OR_MARKER = re.compile(r"^OR$", re.IGNORECASE)
_RE_MATH_ANNOTATION = re.compile(
    r"^(?:(?:CK|AK|R)\d+\s*)+(?:[–—-]\s*(.+))?$"
)
_RE_MATH_ANNOTATION_TOKEN = re.compile(r"(CK|AK|R)(\d+)")
_RE_MATH_CRITERION_LINE = re.compile(
    r"^(?P<category>.+?)\s*[–—-]\s*(?:(?P<detail>.+?)\s*,\s*)?(?P<count>\d+)\s*marks?\.?$",
    re.IGNORECASE,
)
_RE_MATH_SO_LIST = re.compile(r"^Specific Objectives?:\s*(.+)$", re.IGNORECASE)
_RE_MATH_SO_CODE = re.compile(r"^\d+\.\d+\.\d+$")
_RE_MATH_DOC_CODE = re.compile(r"^0\d{6,}/")
_RE_MATH_SECTION = re.compile(r"^section\s+[ivx]+$", re.IGNORECASE)
_RE_MATH_MODULE = re.compile(r"^module\s+\d+", re.IGNORECASE)
_RE_MATH_TOTAL_SECTION = re.compile(r"^total section", re.IGNORECASE)
_RE_MATH_BARE_NUMBER = re.compile(r"^-?\d+(\.\d+)?$")
_MATH_BOILERPLATE_EXACT = {
    "mathematics", "paper 02 – general proficiency", "key and mark scheme",
    "profiles", "total", "ck ak r", "ck", "ak", "r",
    "caribbean secondary education certificate®", "examination",
    "caribbean examinations council",
}
# Confirmed by direct comparison against page 15's printed profile tally
# (CK2 AK2 R0 Total4 for the whole of Question 6 part (a)): the "OR"
# alternate-derivation block restates its own copy of the AK/CK marks the
# first method already earns, rather than adding new ones. Keyed on
# (question_num, part, profile, text) exactly as extracted -- the bare
# "" text for the undescribed CK1 restatement is the literal extracted
# value, not a placeholder. See the "Two further defects" module note
# above for why this is a narrow exclusion rather than a general rule.
_MATH_OR_DUPLICATE_ANNOTATIONS = {
    ("6", "a", "AK", "computation/method/process"),
    ("6", "a", "CK", ""),
}


def _math_group_words_into_lines(pdf_path: str, start_page: int, end_page: int) -> list[dict]:
    """Group PyMuPDF word boxes into visual lines, then sort those lines by
    (page, y-row-bucket, x0) -- see the module note above for why sorting
    is required at all (PyMuPDF's own text-stream order is NOT visual
    order for this PDF).

    Grouping by PyMuPDF's own (block_no, line_no) index (words 6th/7th
    tuple elements) is reliable at the within-line level -- confirmed
    directly: "R1", "–", "in", "standard", "form" all share one
    (block, line) key, as do "CK1", "–", "CAO" for the adjacent footnote --
    only the ordering of different (block, line) groups relative to each
    other is unreliable, which the sort fixes.

    A plain sort on raw y alone is not quite enough: a profile label and
    its own criterion text can sit on the SAME visual row (a wide table
    row with the label off to the right) with y-values only a fraction of
    a point apart, and which one PyMuPDF's extraction happens to report
    first is effectively noise at that scale -- confirmed on page 23,
    where "CK1" (y=283.3) sorts fractionally BEFORE its own criterion
    "Smooth curve – 1 mark" (y=283.8), and "AK2" (y=246.7) sorts fractionally
    before the wrapped tail "correctly, 1 mark" (y=246.8) of ITS criterion.
    Clustering same-row items (rather than a fixed-size y bucket) before
    sorting groups them together and lets x0 (left-to-right reading order)
    break the tie correctly, without disturbing genuinely different rows.
    A fixed-size bucket (e.g. round(y/3)) was tried and rejected: a pair
    3pt apart can straddle a bucket boundary by coincidence of absolute
    position (confirmed: y=283.3/283.8 rounded to DIFFERENT buckets,
    94 vs 95, despite being 0.5pt apart) and land back in stream order.
    Clustering measures the gap to the PREVIOUS item in y-sorted order
    instead, which has no absolute-position boundary to straddle.
    """
    doc = fitz.open(pdf_path)
    lines: list[dict] = []
    for i in range(start_page - 1, min(end_page, len(doc))):
        page_num = i + 1
        words = doc[i].get_text("words")
        by_line: dict[tuple, list] = {}
        for w in words:
            by_line.setdefault((w[5], w[6]), []).append(w)
        for ws in by_line.values():
            ws.sort(key=lambda w: w[0])
            text = " ".join(w[4] for w in ws).strip()
            if not text:
                continue
            lines.append({
                "page": page_num,
                "y": min(w[1] for w in ws),
                "x0": min(w[0] for w in ws),
                "text": text,
            })
    lines.sort(key=lambda l: (l["page"], l["y"]))
    row_id = 0
    for idx, ln in enumerate(lines):
        if idx > 0:
            prev = lines[idx - 1]
            if ln["page"] != prev["page"] or ln["y"] - prev["y"] > 3:
                row_id += 1
        ln["_row"] = row_id
    lines.sort(key=lambda l: (l["page"], l["_row"], l["x0"]))
    for ln in lines:
        del ln["_row"]
    return lines


def _math_parse_so_list(text: str) -> list[str]:
    """Parse 'Specific Objectives: 1.1.3., 1.1.9., 1.1.12.' into
    ['1.1.3', '1.1.9', '1.1.12'] -- Mathematics' 3-part dotted codes match
    this subject's objective_id scheme directly (module.section.objective),
    unlike parse_so_codes()'s 2-part-only pattern (built for Economics/
    Principles_of_Business), so a dedicated parser is used rather than
    reusing that one against a format it would silently reject.
    """
    codes = []
    for token in re.split(r"[,\s]+", text.strip()):
        token = token.strip().rstrip(".")
        if _RE_MATH_SO_CODE.match(token):
            codes.append(token)
    return codes


def _math_build_segments(lines: list[dict]) -> tuple[list[dict], dict[str, list[str]]]:
    """Turn Y-sorted lines into a flat list of annotation segments plus a
    per-question so_codes lookup (built as a separate pass-independent dict
    rather than attached inline, since a question's "Specific Objectives"
    line can appear before OR after some of its own annotation lines in
    Y-order -- see the module note on attribution).

    Each segment: {question_num, part, profile, marks_value, text,
    source_page, compound, content}. "content" carries the part's own
    accumulated worked-solution text up to this point, used as raw_excerpt
    context for rows whose annotation has no description of its own.

    A bare single-letter parenthesised line ("(a)", "(i)", "(v)") is
    genuinely ambiguous on its own -- 'i' and 'v' are valid CXC part
    letters AND valid roman-numeral sub-part markers. Resolved the same way
    the tabular/syllref layouts resolve label ambiguity: parts are always
    assigned in strict alphabetical sequence starting at 'a' within a
    question, so a bare letter is only accepted as a NEW part when it
    matches the next expected letter; anything else (almost always a roman
    sub-part like "(i)"/"(ii)"/"(iii)") is treated as a sub-label and does
    NOT change the current part -- confirmed necessary: without this guard,
    "(i)" and "(v)" were mis-read as fresh parts named "i"/"v", splitting
    Question 1(b)(i)'s and 5(b)(ii)'s annotations away from their real
    parent part.
    """
    segments: list[dict] = []
    so_by_question: dict[str, list[str]] = {}
    part_content: dict[tuple, list[str]] = {}
    # Lines accumulated since the LAST annotation consumed them -- separate
    # from part_content (which never clears, and backs raw_excerpt for the
    # whole part). Cleared after every annotation so each one only pairs
    # with the criterion text that appeared between it and the previous
    # annotation, never a stale match from an earlier criterion in the
    # same part. Joined (not just the single last line) because a long
    # criterion description word-wraps onto a second physical line whose
    # own Y-position can sort AFTER the trailing profile label that closes
    # it -- confirmed on Question 9(a)(i), page 23: "Plotted points – every
    # 3 points plotted" / "correctly, 1 mark" / "AK2" sort in exactly that
    # order, so a single-line lookback misses the "correctly, 1 mark" tail
    # entirely and never matches the criterion pattern.
    desc_buffer: dict[tuple, list[str]] = {}
    # Lines already absorbed as a wrapped-annotation continuation (see the
    # lookahead below) -- skipped when the main loop reaches them so they
    # are not ALSO appended as generic content.
    consumed: set[int] = set()

    cur_q: str | None = None
    cur_part: str | None = None
    expected_letter = "a"

    idx = 0
    n_lines = len(lines)
    while idx < n_lines:
        if idx in consumed:
            idx += 1
            continue
        line = lines[idx]
        text, page, x0 = line["text"], line["page"], line["x0"]
        low = text.lower()

        if low in _MATH_BOILERPLATE_EXACT or _RE_MATH_DOC_CODE.match(text) \
                or _RE_MATH_SECTION.match(text) or _RE_MATH_MODULE.match(text) \
                or _RE_MATH_TOTAL_SECTION.match(low):
            idx += 1
            continue

        m = _RE_MATH_QUESTION.match(text)
        if m:
            if m.group(1) != cur_q:
                expected_letter = "a"
            cur_q = m.group(1)
            cur_part = None
            idx += 1
            continue
        if cur_q is None:
            idx += 1
            continue  # front matter / Paper 01 pages before the first "Question N"

        m = _RE_MATH_PART_ONLY.match(text) or _RE_MATH_PART_WITH_ROMAN.match(text)
        if m and m.group(1) == expected_letter:
            cur_part = m.group(1)
            expected_letter = chr(ord(expected_letter) + 1)
            idx += 1
            continue

        if _RE_MATH_OR_MARKER.match(text):
            idx += 1
            continue  # see module note: bare "OR" is not gradeable content

        m = _RE_MATH_SO_LIST.match(text)
        if m:
            so_by_question[cur_q] = _math_parse_so_list(m.group(1))
            idx += 1
            continue

        if _RE_MATH_BARE_NUMBER.match(text):
            idx += 1
            continue  # an isolated CK/AK/R/Total table-cell digit -- see module note

        m = _RE_MATH_ANNOTATION.match(text)
        if m and cur_part is not None:
            tokens = _RE_MATH_ANNOTATION_TOKEN.findall(text)
            profile = ",".join(t[0] for t in tokens)
            marks_value = sum(int(t[1]) for t in tokens)
            desc = (m.group(1) or "").strip()
            if (cur_q, cur_part, profile, desc) in _MATH_OR_DUPLICATE_ANNOTATIONS:
                desc_buffer[(cur_q, cur_part)] = []
                idx += 1
                continue
            compound = len(tokens) > 1
            if desc and x0 > 300:
                # A dash-description can itself word-wrap onto further
                # physical lines confined to the SAME narrow annotation
                # column (identical x0, tolerance 1.5pt -- confirmed tight
                # enough to never merge two adjacent, genuinely separate
                # annotations, which sit 3pt+ apart in every confirmed
                # case) -- confirmed on Paper 032, Question 2(b)(ii), page
                # 30: "AK1 – both" / "tallies" / "correct" are three
                # physical lines of ONE annotation, interleaved in the
                # extracted line order with unrelated table-header text
                # ("Tally", "f × x", "(°C)") at other x-positions. Scanned
                # forward (not just the next line) and skipped over,
                # since those interleaved lines belong to a different
                # column, not a break in this annotation's own column.
                #
                # Gated to x0 > 300 (a right-margin annotation column,
                # clearly separate from the main content flow) after this
                # was tried unconditionally and produced a false merge:
                # Question 1(a)'s "CK1 – title given somewhat clear and
                # suitable" (x0=133.7) sits only 1.2pt from an unrelated
                # bullet fragment two answer-components later
                # ("getting/collecting the information.", x0=134.9) --
                # ordinary left-margin footnote lists and ordinary
                # left-margin prose share the same x-range, so x0 alone
                # cannot distinguish them there. The one confirmed
                # wrapping case is specifically a narrow right-hand table
                # column; left-margin annotations never wrap across lines
                # in any subject built so far, so gating removes the false
                # -merge risk without losing the fix it was added for.
                j = idx + 1
                scanned = 0
                while j < n_lines and scanned < 20:
                    nxt = lines[j]
                    if abs(nxt["x0"] - x0) <= 1.5:
                        nxt_text = nxt["text"]
                        if (_RE_MATH_ANNOTATION.match(nxt_text)
                                or _RE_MATH_PART_ONLY.match(nxt_text)
                                or _RE_MATH_PART_WITH_ROMAN.match(nxt_text)
                                or _RE_MATH_QUESTION.match(nxt_text)
                                or _RE_MATH_SO_LIST.match(nxt_text)
                                or _RE_MATH_BARE_NUMBER.match(nxt_text)):
                            break
                        desc = f"{desc} {nxt_text}".strip()
                        consumed.add(j)
                    j += 1
                    scanned += 1
            else:
                # A criterion can be its own line ("Labels – both labels
                # correct, 1 mark") with the profile+count as a SEPARATE
                # trailing text run -- see module note. Use the criterion
                # detail (or the category, if the line has no separate
                # detail -- e.g. "Smooth curve – 1 mark") rather than
                # flagging a real, sourced description as missing.
                buffered = " ".join(desc_buffer.get((cur_q, cur_part), []))
                crit = _RE_MATH_CRITERION_LINE.match(buffered)
                if crit:
                    desc = (crit.group("detail") or crit.group("category")).strip()
                    # The criterion's own explicit "N mark(s)" text is
                    # authoritative over the subscript digit -- see module
                    # note (3): a subscript can be an ordinal, not a count.
                    marks_value = int(crit.group("count"))
            desc_buffer[(cur_q, cur_part)] = []
            segments.append({
                "question_num": cur_q,
                "part": cur_part,
                "profile": profile,
                "marks_value": marks_value,
                "text": desc,
                "source_page": page,
                "compound": compound,
                "content": " ".join(part_content.get((cur_q, cur_part), []))[:200],
            })
            idx += 1
            continue

        if cur_part is not None:
            part_content.setdefault((cur_q, cur_part), []).append(text)
            desc_buffer.setdefault((cur_q, cur_part), []).append(text)
        idx += 1

    return segments, so_by_question


def _math_segments_to_rows(segments: list[dict], so_by_question: dict[str, list[str]]) -> list[dict]:
    """Convert profile-annotation segments into CSV row dicts. Each segment
    is already one atomic, gradeable criterion (unlike the tabular/syllref
    layouts' segments, which can bundle several bulleted points needing
    further splitting) -- so this assembles rows directly rather than
    reusing _tab_segments_to_rows' bullet-splitting/LLM-fallback pipeline,
    which would misfire against short criterion text like "CAO".
    """
    rows: list[dict] = []
    block_id_by_q: dict[str, int] = {}
    block_id_counter = 0
    part_occurrence_counter: dict[tuple, int] = {}
    point_order_counter: dict[tuple, int] = {}

    for seg in segments:
        q_num = seg["question_num"]
        if q_num not in block_id_by_q:
            block_id_counter += 1
            block_id_by_q[q_num] = block_id_counter
        q_block_id = block_id_by_q[q_num]

        part_label = f"({seg['part']})"
        occ_key = (q_block_id, part_label)
        part_occurrence_counter.setdefault(occ_key, 1)
        part_occ = part_occurrence_counter[occ_key]

        order_key = (q_block_id, part_label, part_occ)
        point_order_counter[order_key] = point_order_counter.get(order_key, 0) + 1
        point_order = point_order_counter[order_key]

        so_codes = so_by_question.get(q_num, [])
        needs_manual = "1" if (seg["compound"] or not seg["text"]) else "0"
        point_text = seg["text"] if seg["text"] else (
            f"[REVIEW NEEDED: {seg['profile']} mark, no description in source "
            f"-- verify against page {seg['source_page']}]"
        )
        raw_excerpt = seg["content"] or point_text

        rows.append({
            "question_num": q_num,
            "question_group": 1,
            "question_block_id": q_block_id,
            "question_part": part_label,
            "part_occurrence": part_occ,
            "so_codes": ",".join(so_codes),
            "point_text": point_text,
            "marks_value": seg["marks_value"],
            "mark_group_id": "",
            "group_max_marks": None,
            "point_order": point_order,
            "profile": seg["profile"],
            "source_page": seg["source_page"],
            "raw_excerpt": raw_excerpt,
            "mapped_objective_id": "",
            "verified": 0,
            "parser_artifact": "0",
            "excluded_reason": "",
            "needs_manual_entry": needs_manual,
        })

    return rows


def parse_mark_scheme_math_profile(
    pdf_path: str, start_page: int, end_page: int, *, dry_run: bool = False,
) -> list[dict]:
    """Parse Mathematics' CK/AK/R profile-annotation layout -- see the
    module note above _RE_MATH_QUESTION for the full format description and
    why it needs word-coordinate (not text-stream-order) extraction.
    """
    if not _FITZ_AVAILABLE:
        sys.exit("ERROR: PyMuPDF not installed. Run: pip install pymupdf")

    lines = _math_group_words_into_lines(pdf_path, start_page, end_page)
    segments, so_by_question = _math_build_segments(lines)
    return _math_segments_to_rows(segments, so_by_question)


# ── Resolve objective_ids ────────────────────────────────────────────────────
def fill_objective_ids(rows: list[dict], db: sqlite3.Connection, subject_id: str) -> None:
    """Mutate rows in-place to populate mapped_objective_id.

    Primary path: S.O.-code-based mapping via map_so_to_objective(), for
    subjects whose mark scheme embeds real S.O. codes (e.g. Economics).

    Content-based fallback: for rows with NO so_codes (e.g. every
    Principles_of_Business row -- POB's embedded mark scheme carries no S.O.
    codes at all), fall back to the two-pass keyword-overlap matcher
    (backend/ingest.py's best_objective(), reused directly rather than
    reimplemented) against the objectives already locked for this subject.
    Economics rows all carry so_codes and so never reach this branch --
    behavior there is unchanged.

    Only rows that could ever reach mark_points are matched: parser_artifact
    == '1' or a non-empty excluded_reason means the row is permanently
    excluded regardless of mapping (see check_unmapped_eligible_rows() in
    lock_mark_scheme.py), so mapping it would be wasted work. needs_manual_
    entry rows ARE matched -- manual-entry only means the extracted text
    needed a human look, not that the row is excluded from mark_points.

    Match text: raw_excerpt (up to 200 chars of the source segment
    surrounding this part, e.g. "(b) Potential stakeholders: ...") is used
    in preference to point_text. Individual point_text values in POB's mark
    scheme are frequently single answer-bullet words ("Managers",
    "Directing", "Contractors") with too little vocabulary to clear
    MIN_KEYWORD_OVERLAP against any objective's content_stmt, whereas
    raw_excerpt carries the actual question-part prompt text shared by every
    bullet in that part -- confirmed directly against the live POB CSV
    before choosing this (see Q1(b): point_text values are bare stakeholder
    names, raw_excerpt is "(b) Potential stakeholders: ... Any four
    stakeho[lders]"). Falls back to point_text only if raw_excerpt is empty.
    No confidence/method column is added (lean-build discipline) -- a row
    with no candidate clearing the matcher's threshold is left with an empty
    mapped_objective_id, which correctly continues to block locking via the
    Rule 1 gate in lock_mark_scheme.py rather than writing a low-confidence
    guess.
    """
    cache: dict[str, str] = {}
    objectives: list[dict] | None = None  # lazily loaded only if needed
    for row in rows:
        codes_str = row.get("so_codes", "")
        if codes_str:
            if codes_str in cache:
                row["mapped_objective_id"] = cache[codes_str]
            else:
                codes = [c.strip() for c in codes_str.split(",") if c.strip()]
                mapped = map_so_to_objective(db, subject_id, codes)
                cache[codes_str] = mapped
                row["mapped_objective_id"] = mapped
            continue

        # No S.O. codes -- content-based fallback.
        if row.get("parser_artifact", "") == "1" or row.get("excluded_reason", ""):
            continue  # can never reach mark_points regardless of mapping

        if objectives is None:
            objectives = load_objectives(db, subject_id)
        if not objectives:
            continue  # nothing to match against

        text = row.get("raw_excerpt") or row.get("point_text", "")
        obj_id, _score = best_objective(text, objectives)
        if obj_id:
            row["mapped_objective_id"] = obj_id


# ── CSV writer ───────────────────────────────────────────────────────────────
def write_csv(rows: list[dict], output_path: Path) -> None:
    """utf-8-sig (BOM-prefixed UTF-8): these review CSVs are meant to be
    opened directly in Excel/Notepad for Stage 2 review, and a plain UTF-8
    file with no BOM gets its non-ASCII bytes (accented characters, en-dashes,
    the degree symbol) silently misread as the system codepage by both --
    the classic 'â€"' mojibake. A BOM makes them auto-detect UTF-8 correctly.
    Every reader of these CSVs in this module uses utf-8-sig too, which
    strips the BOM transparently -- this is a one-way improvement, not a
    breaking change for any existing subject's non-BOM'd CSV.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        w.writeheader()
        w.writerows(rows)


# ── Page-gap report ──────────────────────────────────────────────────────────
def _print_page_gap_report(rows: list[dict]) -> None:
    """
    Identify (question_num, question_part) groups whose rows span non-contiguous
    pages (gap > 1).  Non-contiguity almost always means the same label is reused
    for genuinely different questions (e.g. two specimen papers embedded back-to-back,
    or multiple Section B alternatives all numbered Q6).

    Also checks whether non-contiguous groups create collisions in the Stage 3
    mark_point_id formula: {prefix}-{objective_num}-q{num}{part}-mp{order}.
    The new question_group field resolves this — this report confirms it does so.
    """
    from collections import defaultdict, Counter

    # Group by (question_num, question_part) — ignoring question_group intentionally
    # (we want to see what the old formula would have collided on)
    raw_groups: dict = defaultdict(list)
    for r in rows:
        raw_groups[(r["question_num"], r["question_part"])].append(r["source_page"])

    non_contig = {}
    for key, pg_list in sorted(raw_groups.items()):
        sp = sorted(set(pg_list))
        gaps = [(sp[i], sp[i + 1]) for i in range(len(sp) - 1) if sp[i + 1] - sp[i] > 1]
        if gaps:
            non_contig[key] = (sp, gaps)

    print("\n" + "=" * 60)
    print("Page-gap analysis (non-contiguous (question_num, question_part) groups)")
    print("Each entry below is a candidate for two distinct questions sharing the")
    print("same label — confirmed by gap size relative to 1-page content chunks.")
    print("=" * 60)
    if non_contig:
        for (qn, qp), (sp, gaps) in sorted(non_contig.items()):
            print(f"  Q{qn}{qp}: pages {sp}")
            for a, b in gaps:
                print(f"    gap {a}->{b}  ({b - a} pages apart)")
    else:
        print("  No non-contiguous groups detected.")

    print(f"\n  {len(non_contig)} of {len(raw_groups)} groups are non-contiguous.")

    # Collision check: original formula (no disambiguation columns)
    orig_key: Counter = Counter()
    for r in rows:
        first_so = r["so_codes"].split(",")[0].strip() if r["so_codes"] else ""
        orig_key[(r["question_num"], r["question_part"], first_so, r["point_order"])] += 1
    orig_collisions = {k: v for k, v in orig_key.items() if v > 1}

    # Collision check: full new formula
    #   key = (question_block_id, question_part, part_occurrence, first_so_code, point_order)
    #   -> mark_point_id = {prefix}-{obj}-qb{block_id}{part}v{part_occ}-mp{order}
    new_key: Counter = Counter()
    for r in rows:
        first_so = r["so_codes"].split(",")[0].strip() if r["so_codes"] else ""
        new_key[(
            r["question_block_id"],
            r["question_part"],
            r["part_occurrence"],
            first_so,
            r["point_order"],
        )] += 1
    new_collisions = {k: v for k, v in new_key.items() if v > 1}

    print("\n" + "=" * 60)
    print("Stage 3 mark_point_id collision analysis")
    print("Formula: {prefix}-{obj}-qb{block_id}{part}v{part_occ}-mp{order}")
    print("=" * 60)
    print(f"  Original formula (no disambiguation) : {len(orig_collisions)} collision key(s)")
    if orig_collisions:
        for (qn, qp, so, po), cnt in sorted(orig_collisions.items())[:6]:
            so_str = so or "(empty SO)"
            print(f"    {so_str}-q{qn}{qp}-mp{po}  x{cnt}")
        if len(orig_collisions) > 6:
            print(f"    ... and {len(orig_collisions) - 6} more")
    print(f"  New formula (block_id + part_occ)    : {len(new_collisions)} collision key(s)")
    if new_collisions:
        for k, cnt in sorted(new_collisions.items()):
            print(f"    {k}  x{cnt}")
    else:
        print("    -> Zero collisions. All mark_point_ids are unique.")

    # Flag known part-label artifact candidates for Stage 2 manual review
    artifact_candidates = []
    seen_artifacts: set = set()
    for r in rows:
        qn, qp = r["question_num"], r["question_part"]
        blk = r["question_block_id"]
        # Bare "(b)" on Q2 and Q8: suspect missing roman-numeral suffix (i)/(ii)
        if qp == "(b)" and qn in ("2", "8") and (qn, blk) not in seen_artifacts:
            seen_artifacts.add((qn, blk))
            artifact_candidates.append((qn, r["question_group"], blk, r["source_page"]))
    if artifact_candidates:
        print()
        print("  Part-label artifact candidates (Stage 2 manual check):")
        print("  These bare '(b)' labels may be missing a roman-numeral suffix --")
        print("  verify against the source PDF page.")
        for qn, g, blk, pg in sorted(artifact_candidates):
            print(f"    Q{qn} group {g} block_id {blk}  first seen page {pg}")


# ── Summary printer ──────────────────────────────────────────────────────────
def print_summary(rows: list[dict], *, page_gap_report: bool = False) -> None:
    questions     = sorted({r["question_num"] for r in rows})
    review_needed = [r for r in rows if r["point_text"].startswith("[REVIEW NEEDED:")]
    unmapped      = [r for r in rows if not r.get("mapped_objective_id")]
    print("\n" + "=" * 60)
    print("Mark scheme extraction summary")
    print("=" * 60)
    print(f"  Questions parsed      : {len(questions)}  ({', '.join(questions)})")
    print(f"  Total rows produced   : {len(rows)}")
    print(f"  Points for review     : {len(review_needed)}")
    print(f"  Unmapped objective_id : {len(unmapped)}")
    if page_gap_report:
        _print_page_gap_report(rows)


# ── Page-range config resolution (multi-paper subjects) ─────────────────────
def resolve_paper_pages(entry: dict, subject: str, paper: str | None) -> tuple[list, str | None]:
    """Resolve the [start, end] page list to parse from a subject's config entry.

    Two config shapes are supported (see tools/mark_scheme_page_ranges.json):

      - Economics-style (single embedded mark-scheme section): a top-level
        "pages": [start, end] key. --paper is not required and is ignored if
        passed.
      - Multi-paper (more than one embedded mark-scheme section, e.g.
        Principles_of_Business's Paper 02 + Paper 03/2): no top-level "pages"
        key, but one or more "paper_*" keys, each a dict with its own "pages"
        list (e.g. "paper_02": {"pages": [108, 120], "format": "..."})).
        --paper is REQUIRED and must exactly match one of these keys.

    Returns (pages, paper_key). paper_key is None for the Economics-style
    shape (so the output CSV filename stays unchanged) or the matched paper
    key for the multi-paper shape (used to disambiguate the output CSV
    filename: {subject}_{paper_key}_mark_scheme_review.csv).

    Exits (sys.exit) with a clear error listing the available paper keys if
    the entry needs --paper and it is missing or doesn't match one of them.
    The "format" field inside each paper entry (e.g. "question_lettered_parts")
    is metadata for a future parsing task -- it is not consulted here.
    """
    if "pages" in entry:
        return entry["pages"], None

    paper_keys = sorted(
        k for k, v in entry.items()
        if k.startswith("paper_") and isinstance(v, dict) and "pages" in v
    )
    if not paper_keys:
        # Neither shape present (e.g. a bare {"pdf": ..., "source": "..."}
        # entry still awaiting locate_mark_scheme_pages.py) -- fall through to
        # the existing null-page guard in main() rather than inventing a new
        # error path here.
        return [None, None], None

    if paper not in paper_keys:
        sys.exit(
            f"ERROR: subject '{subject}' has multiple mark-scheme papers "
            f"({', '.join(paper_keys)}) -- pass --paper to select one, e.g. "
            f"--paper {paper_keys[0]}."
        )
    return entry[paper]["pages"], paper


# ── CLI ──────────────────────────────────────────────────────────────────────
def main() -> None:
    ap = argparse.ArgumentParser(
        description="Parse CXC syllabus-embedded mark scheme → reviewable CSV."
    )
    ap.add_argument("--subject", required=True, help="Subject ID (e.g. Economics)")
    ap.add_argument("--paper", default=None,
                    help="Paper key to select when the subject config has multiple "
                         "embedded mark-scheme sections (e.g. paper_02). Required "
                         "for such subjects; ignored (with no effect) for "
                         "single-paper, Economics-style configs.")
    ap.add_argument("--dry-run", action="store_true",
                    help="Parse and print summary but do not write CSV")
    ap.add_argument("--remap-only", action="store_true",
                    help="Re-run S.O.-to-objective mapping on the existing CSV "
                         "(no PDF parsing, no LLM calls). Overwrites "
                         "mapped_objective_id in place; all other columns unchanged.")
    args = ap.parse_args()

    # Load page range config
    if not PAGE_RANGES_FILE.exists():
        sys.exit(f"ERROR: {PAGE_RANGES_FILE} not found. Run locate_mark_scheme_pages.py first.")

    with open(PAGE_RANGES_FILE, encoding="utf-8") as f:
        config = json.load(f)

    if args.subject not in config:
        sys.exit(f"ERROR: subject '{args.subject}' not in {PAGE_RANGES_FILE}. "
                 f"Available: {list(config)}")

    entry = config[args.subject]
    pdf   = entry.get("pdf")
    pages, paper_key = resolve_paper_pages(entry, args.subject, args.paper)
    # "layout": "tabular" selects parse_mark_scheme_tabular() over the default
    # prose parser -- read from the matched paper's own sub-dict when this is
    # a multi-paper subject, else from the top-level entry. Unlike "format"
    # (documented as never consulted -- purely human-facing metadata),
    # "layout" IS consulted here; the two keys are deliberately distinct so
    # existing "format" values are never silently reinterpreted as a parser
    # selector.
    layout = (entry.get(paper_key, {}).get("layout") if paper_key else entry.get("layout"))

    if pages[0] is None or pages[1] is None:
        sys.exit(
            f"ERROR: page range for '{args.subject}' is [null, null]. "
            f"Run tools/locate_mark_scheme_pages.py --pdf <path> to find the range, "
            f"then update tools/mark_scheme_page_ranges.json."
        )
    if not pdf or not Path(pdf).exists():
        sys.exit(f"ERROR: PDF not found: {pdf!r}")

    # ── --remap-only: reload CSV, fix mapping, overwrite in place ────────────
    if args.remap_only:
        reports_root = os.getenv("REPORTS_ROOT")
        if not reports_root:
            sys.exit("ERROR: REPORTS_ROOT not set in .env")
        csv_name = (f"{args.subject}_{paper_key}_mark_scheme_review.csv" if paper_key
                    else f"{args.subject}_mark_scheme_review.csv")
        csv_path = Path(reports_root) / csv_name
        if not csv_path.exists():
            sys.exit(f"ERROR: CSV not found: {csv_path}\nRun without --remap-only first.")

        with open(csv_path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            rows = list(reader)
            fieldnames = reader.fieldnames or []

        before = sum(1 for r in rows if r.get("mapped_objective_id", "").strip())
        print(f"Remapping: {args.subject}")
        print(f"CSV      : {csv_path}")
        print(f"Rows     : {len(rows)}")
        print(f"Mapped before fix: {before} / {len(rows)}")

        db = open_db()
        # Clear old (wrong) mappings so fill_objective_ids re-evaluates all rows
        for r in rows:
            r["mapped_objective_id"] = ""
        fill_objective_ids(rows, db, args.subject)
        db.close()

        after = sum(1 for r in rows if r.get("mapped_objective_id", "").strip())
        print(f"Mapped after fix : {after} / {len(rows)}")

        with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
        print(f"CSV updated: {csv_path}")
        return

    start_page, end_page = int(pages[0]), int(pages[1])
    print(f"Parsing: {args.subject}")
    if paper_key:
        print(f"Paper  : {paper_key}")
    if layout:
        print(f"Layout : {layout}")
    print(f"PDF    : {pdf}")
    print(f"Pages  : {start_page}–{end_page}")

    if layout == "tabular":
        rows = parse_mark_scheme_tabular(pdf, start_page, end_page, dry_run=args.dry_run)
    elif layout == "syllref_table":
        rows = parse_mark_scheme_syllref(pdf, start_page, end_page, dry_run=args.dry_run)
    elif layout == "math_profile":
        rows = parse_mark_scheme_math_profile(pdf, start_page, end_page, dry_run=args.dry_run)
    else:
        rows = parse_mark_scheme(pdf, start_page, end_page, dry_run=args.dry_run)

    # Objective-id mapping
    try:
        db = open_db()
        fill_objective_ids(rows, db, args.subject)
        db.close()
    except SystemExit:
        print("WARNING: could not open DB — mapped_objective_id will be empty.")

    print_summary(rows, page_gap_report=args.dry_run)

    if args.dry_run:
        print("\n[dry-run] CSV not written.")
        return

    reports_root = os.getenv("REPORTS_ROOT")
    if not reports_root:
        sys.exit("ERROR: REPORTS_ROOT not set in .env")

    csv_name = (f"{args.subject}_{paper_key}_mark_scheme_review.csv" if paper_key
                else f"{args.subject}_mark_scheme_review.csv")
    output_path = Path(reports_root) / csv_name
    write_csv(rows, output_path)
    print(f"\nCSV written: {output_path}")


if __name__ == "__main__":
    main()
