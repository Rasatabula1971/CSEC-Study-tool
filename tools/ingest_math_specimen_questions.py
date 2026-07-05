"""
tools/ingest_math_specimen_questions.py
=========================================
PHASE: build

Stage 4 "Wire" extract step for Mathematics, mirroring
tools/ingest_poa_specimen_questions.py.

Source: `Official CXC Mathematics Specimen Papers from Syllabus Bundle.pdf`
(pages 33-60 of Paper 02, a SEPARATE document from the Mark Schemes bundle
the mark scheme was locked from -- same two-bundle pattern as IT/POA/Econ).

Unlike the other subjects' ingest_*_specimen_questions.py scripts, this one
does NOT run a general structural parser over the whole paper -- it hand-
transcribes each question_id individually, since the set is small (18 of
21) and each one needed its own real-source verification anyway.

Session 1 wired the 10 question_ids fully self-contained in text (the
source diagram, where one exists, is a visual aid only -- every fact the
mark scheme's own reasoning actually uses is already stated in the stem's
own words). Session 2 (image support, m024/question_images) added 8 more:
7 that depend on a diagram whose DATA the mark scheme's reasoning needs
(bar graph, coordinate graphs, circle diagram, Venn/map diagrams,
velocity-time graph) -- now servable via GET /api/question-image/{chunk_id}
-- plus Question 1(c), whose "diagram" turned out to be plain digital-
readout digits ("01 March | 03011 | kWh") extractable as text once actually
rendered and read, not a real graphic at all. `image_path` is set (an
absolute SSD path under 08_QUESTION_IMAGES/Mathematics) only for the 7 that
need one; empty for everything else. Remaining question_ids stay deferred
-- see KNOWN_CONTENT_GAPS.md's "Mathematics" section for the full
per-question breakdown, including two (Q8(a)/Q8(b)) an initial pass wrongly
judged answerable, and three (qb5(a), qb8(b), qb9(a)) where the locked
mark_points bundle a physical drawing/annotation mark that no image can
make text-gradeable. Each row's stem_text is transcribed directly from the
rendered source page (page numbers cited below), not reconstructed or
paraphrased.

Two confirmed CXC production defects corrected here, not left verbatim:
- Question 1(a) prints "(3.29)^2" in the question paper, but the already-
  locked mark scheme's own worked answer (3589.7 = 3.5897x10^3) only works
  with "(32.9)^2" (3.29^2 gives ~17.7, nothing like the mark scheme's
  answer) -- a genuine digit transposition, same class of defect as
  Economics' qb6(d) mislabel. Ricky confirmed: use 32.9, matching the mark
  scheme, so the question is actually gradeable.
- Question 7(a)'s diagram places point P exactly on the gridline (4, -1)
  (confirmed via a tight zoomed render, word-for-word against the plotted
  lines), but the already-locked mark scheme's own answer states
  OP=(3, -1). Ricky confirmed: show the diagram as printed (P at (4, -1))
  rather than omit or alter it, and handle the mismatch as a manual
  re-grading note later if it surfaces -- not blocking, since the grading
  model never receives the stem text or mark scheme answer value anyway
  (see grade.py's _build_user_message: it only sees the student's answer
  and each mark point's point_text, e.g. "CAO" with no embedded value), so
  CAO-style grading is already coherence-based rather than exact-match for
  every subject, not something this discrepancy makes newly unreliable.

Writes NOTHING to the DB -- output is CSV only, for review before locking
via tools/lock_math_specimen_stems.py.

Usage:
    python tools/ingest_math_specimen_questions.py
"""

import csv
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

_REPO_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(_REPO_ROOT / ".env")

CSV_COLUMNS = ["question_id", "question_num", "question_part", "page", "stem_text",
               "image_path", "verified"]

SOURCE_FILE = (
    r"D:\GPT Folder CSEC\Organized_CSEC_2027\Mathematics\Specimen Papers"
    r"\Official CXC Mathematics Specimen Papers from Syllabus Bundle.pdf"
)

# (question_id, question_num, question_part, page, stem_text)
# page = the PDF page (1-based) where the part BEGINS.
ROWS: list[tuple[str, str, str, int, str]] = [
    (
        "MATH-qb1(a)v1-stem", "1", "(a)", 33,
        "Determine the value of the following, giving your answer in "
        "standard form.\n\n"
        "(32.9)² – 5.5\n"
        "√(1.5 × 0.06)\n\n"
        "(2 marks)",
    ),
    (
        "MATH-qb1(b)v1-stem", "1", "(b)", 33,
        "The diagram below shows rates of exchange at a cambio.\n\n"
        "US$1.00 = TT$6.45\n"
        "BBD$1.00 = TT$3.00\n\n"
        "(i) Using the table, calculate the BBD equivalent of US$1.00. "
        "(2 marks)\n\n"
        "(ii) Gail exchanged BBD$1 806.00 for US dollars. Calculate the "
        "amount she received in US dollars. (1 mark)",
    ),
    (
        "MATH-qb2(a)v1-stem", "2", "(a)", 35,
        "Desron forms a sequence using natural numbers, the cubes of these "
        "numbers and operations on these numbers and their cubes.\n\n"
        "Firstly, Desron cubed the natural numbers (1, 2, 3, 4, 5, ...) and "
        "calculated the sum of the cubes of the first 2, then the first 3, "
        "the first 4 and so on. He then put these sums together with the "
        "cube of the number 1 to form a sequence. The first 5 terms of the "
        "sequence are shown in the table below.\n\n"
        "n | Series | Sum\n"
        "1 | 1³ | [1/2(1+1)]² = 1\n"
        "2 | 1³+2³ | [2/2(1+2)]² = 9\n"
        "3 | 1³+2³+3³ | [3/2(1+3)]² = 36\n"
        "4 | 1³+2³+3³+4³ | [4/2(1+4)]² = 100\n"
        "5 | 1³+2³+3³+4³+5³ | [5/2(1+5)]² = 225\n"
        "8 | ............... | [8/2(1+8)]² = ...............\n"
        "n | ...... | [n/2(1+......)]² = ...............\n\n"
        "Study the pattern of numbers in each row of the table above. Each "
        "row relates to one of the terms (cubed numbers) in the sequence of "
        "numbers. Some rows have not been included in the table.\n\n"
        "Complete the table by filling in the missing information. "
        "(6 marks)",
    ),
    (
        "MATH-qb2(b)v1-stem", "2", "(b)", 36,
        "Desron added the first 2 natural numbers, then the first 3, the "
        "first 4 and so on. He noted that\n\n"
        "1 + 2 = 3 = √9\n"
        "1 + 2 + 3 = 6 = √36\n"
        "1 + 2 + 3 + 4 = 10 = √100\n\n"
        "Using the information in the table on page 8 and the pattern "
        "derived from the 3 statements, determine\n\n"
        "(i) the value of x for which 1 + 2 + 3 + 4 + 5 + 6 = √x "
        "(2 marks)\n\n"
        "(ii) a formula in terms of n for the series "
        "1 + 2 + 3 + 4 + ... + n. (1 mark)",
    ),
    (
        "MATH-qb3(a)v1-stem", "3", "(a)", 37,
        "(i) Factorize completely\n"
        "p³q² + pq⁵m. (1 mark)\n\n"
        "(ii) If a * b = 2a – 5b, calculate the value of\n"
        "a) 3 * 4 (1 mark)\n"
        "b) (3 * 4) * 1. (1 mark)",
    ),
    (
        "MATH-qb3(b)v1-stem", "3", "(b)", 38,
        "The incomplete Venn diagram below shows the number of students in "
        "a class of 28 who play football and tennis.\n\n"
        "U = {all students in the class}\n"
        "F = {students who play football}\n"
        "T = {students who play tennis}\n\n"
        "Additional information about the class is that\n"
        "12 students play tennis\n"
        "15 students play football\n"
        "8 students play neither football nor tennis\n"
        "x students play BOTH football and tennis.\n\n"
        "(i) Complete the Venn diagram above to represent the information, "
        "showing the number of students in EACH subset. (2 marks)\n\n"
        "(ii) Calculate the value of x. (2 marks)",
    ),
    (
        "MATH-qb4(b)v1-stem", "4", "(b)", 43,
        "In a football tournament, points are awarded as follows: "
        "3 points for a win, 1 point for a draw and 0 points for a loss.\n\n"
        "(i) Write a 3 × 1 matrix, P, to represent this information. "
        "(1 mark)\n\n"
        "(ii) During the tournament, Team Alpha recorded 5 wins, 1 draw "
        "and 3 losses, while Team Beta recorded 3 wins, 4 draws and 2 "
        "losses. Write a 2 × 3 matrix, R, to represent this "
        "information. (1 mark)\n\n"
        "(iii) Calculate the matrix product RP. (2 marks)\n\n"
        "(iv) What does the matrix product RP represent? (1 mark)",
    ),
    (
        "MATH-qb6(a)v1-stem", "6", "(a)", 47,
        "The line BC passes through the point A (–5, 3) and has a "
        "gradient of 2/5.\n\n"
        "(i) The equation of the line BC is of the form y = mx + c. "
        "Determine the value of c. (2 marks)\n\n"
        "(ii) Determine the equation of the line which passes through the "
        "origin and which is perpendicular to the line BC. (2 marks)",
    ),
    (
        "MATH-qb6(b)v1-stem", "6", "(b)", 48,
        "The functions f and g are defined as\n"
        "f(x) = 4x – 5 and g(x) = (2x – 1)/(x + 3), x ≠ –3.\n\n"
        "(i) Determine gf(3). (2 marks)\n\n"
        "(ii) Derive a simplified expression for g⁻¹(x). (3 marks)",
    ),
    (
        "MATH-qb7(b)v1-stem", "7", "(b)", 53,
        "Matrices P and Q are such that\n"
        "P = (3 2 / 5 4) and Q = (4 0 / 3 –1).\n\n"
        "(i) Find P⁻¹, the inverse of P. (2 marks)\n\n"
        "(ii) Write the following pair of simultaneous equations as a "
        "matrix equation.\n"
        "3x + 2y = 1\n"
        "5x + 4y = 5 (1 mark)\n\n"
        "(iii) Using a matrix method, solve for x and y. (2 marks)",
    ),
]

_IMAGES_ROOT = (
    r"E:\CSEC_AI_STUDY_PARTNER\08_QUESTION_IMAGES\Mathematics"
)

# Session 2 (image support): (question_id, question_num, question_part,
# page, stem_text, image_filename_or_None). image_filename is joined onto
# _IMAGES_ROOT; None means no image (Q1(c)'s "diagram" is plain text once
# actually read).
NEW_ROWS: list[tuple[str, str, str, int, str, str | None]] = [
    (
        "MATH-qb1(c)v1-stem", "1", "(c)", 34,
        "John's electricity bill is based on the number of kWh of "
        "electricity that he consumes for the month. He is charged $5.10 "
        "per kWh of electricity consumed. The two meter readings for the "
        "month of March 2016 are:\n\n"
        "01 March: 03011 kWh\n"
        "31 March: 03307 kWh\n\n"
        "(i) Calculate the TOTAL amount that John paid for his electricity "
        "consumption for the month of March 2016. (2 marks)\n\n"
        "(ii) For the next month, April 2016, John paid $2 351.10 for his "
        "electricity consumption. Determine his meter reading at the end "
        "of April 2016. (2 marks)",
        None,
    ),
    (
        "MATH-qb3(c)v1-stem", "3", "(c)", 39,
        "The diagram below shows a map of an island drawn on a grid where "
        "each small square measures 1 cm by 1 cm. The map is drawn to a "
        "scale of 1:50 000.\n\n"
        "(i) L and M are two tracking stations. State, in cm, the distance "
        "LM on the map. (1 mark)\n\n"
        "(ii) The actual distance between two towns on the island is "
        "475 000 cm. What is this actual distance in km? (1 mark)\n\n"
        "(iii) Calculate the ACTUAL area, in km², of the forest reserve "
        "given that 1 × 10¹⁰ cm² = 1 km². (3 marks)",
        "MATH-qb3_c_v1.png",
    ),
    (
        "MATH-qb4(a)v1-stem", "4", "(a)", 41,
        "The bar graph below shows the quantity of bananas (to the "
        "nearest tonne) produced annually on a farm over a period of 6 "
        "years (2010-2015).\n\n"
        "(i) Determine the range of the number of tonnes of bananas "
        "produced from 2010 to 2015. (1 mark)\n\n"
        "(ii) During which year was there the GREATEST production of "
        "bananas? (1 mark)\n\n"
        "(iii) Calculate the mean number of tonnes of bananas produced "
        "over the six-year period. (2 marks)",
        "MATH-qb4_a_v1.png",
    ),
    (
        "MATH-qb5(b)v1-stem", "5", "(b)", 46,
        "The diagram below shows a right-angled triangle with sides a "
        "units, b units and c units.\n\n"
        "Using the diagram,\n\n"
        "(i) express c in terms of a and b. (1 mark)\n\n"
        "(ii) write, in terms of a, b and c, an expression for "
        "sin θ + cos θ. (2 marks)\n\n"
        "(iii) Using the results from (b)(i) and (ii), show that "
        "(sin θ)² + (cos θ)² = 1. (2 marks)",
        "MATH-qb5_b_v1.png",
    ),
    (
        "MATH-qb6(c)v1-stem", "6", "(c)", 49,
        "The diagram below shows the graph of the quadratic function "
        "y = ax² + bx + c.\n\n"
        "Using the graph,\n\n"
        "(i) state the coordinates of the turning point of the quadratic "
        "function. (1 mark)\n\n"
        "(ii) determine the value of c. (1 mark)\n\n"
        "(iii) write down one of the solutions of the equation "
        "ax² + bx + c = 0. (1 mark)",
        "MATH-qb6_c_v1.png",
    ),
    (
        "MATH-qb7(a)v1-stem", "7", "(a)", 51,
        "The graph below shows 3 points, P, Q and R, relative to the "
        "origin, O.\n\n"
        "(i) Write as a column vector in the form (x, y):\n"
        "a) OP\n(1 mark)\n"
        "b) QR. (1 mark)\n\n"
        "(ii) Determine the magnitude of QR. (2 marks)",
        "MATH-qb7_a_v1.png",
    ),
    (
        "MATH-qb8(a)v1-stem", "8", "(a)", 55,
        "In the diagram below, O is the centre of the circle and the "
        "points A, S, K, F and W lie on the circumference of the circle.\n\n"
        "The line segments SK and AF are parallel, with ∠KSW = 62° and "
        "∠SAF = 54°.\n\n"
        "Calculate, giving reasons for your answer, the measure of\n\n"
        "(i) ∠FAW (2 marks)\n\n"
        "(ii) ∠SKF. (2 marks)",
        "MATH-qb8_a_v1.png",
    ),
    (
        "MATH-qb9(b)v1-stem", "9", "(b)", 59,
        "The diagram below represents the velocity of an object over a "
        "period of 25 seconds.\n\n"
        "(i) Given that the linear motion of the object can be expressed "
        "in the form v = at + u, where a and u are constants, use the "
        "graph to determine the values of a and u. (3 marks)\n\n"
        "(ii) Calculate the TOTAL distance travelled by the object. "
        "(2 marks)",
        "MATH-qb9_b_v1.png",
    ),
]


def build_review_rows() -> list[dict]:
    rows = [
        {
            "question_id": qid,
            "question_num": num,
            "question_part": part,
            "page": page,
            "stem_text": text,
            "image_path": "",
            "verified": 1,
        }
        for qid, num, part, page, text in ROWS
    ]
    rows += [
        {
            "question_id": qid,
            "question_num": num,
            "question_part": part,
            "page": page,
            "stem_text": text,
            "image_path": str(Path(_IMAGES_ROOT) / image_file) if image_file else "",
            "verified": 1,
        }
        for qid, num, part, page, text, image_file in NEW_ROWS
    ]
    return rows


def write_review_csv(rows: list[dict], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    reports_root = os.getenv("REPORTS_ROOT")
    if not reports_root:
        sys.exit("ERROR: REPORTS_ROOT not set in .env")

    if not Path(SOURCE_FILE).exists():
        sys.exit(f"ERROR: source PDF not found: {SOURCE_FILE!r}")

    rows = build_review_rows()
    out_path = Path(reports_root) / "Mathematics_specimen_stems_review.csv"
    write_review_csv(rows, out_path)

    print(f"Wrote {len(rows)} stem rows to {out_path}")
    for r in rows:
        print(f"  {r['question_id']:24s} page {r['page']:>3}  "
              f"({len(r['stem_text'])} chars)")


if __name__ == "__main__":
    main()
