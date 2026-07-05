"""
tools/ingest_english_specimen_questions.py
============================================
PHASE: build

Stage 4 "Wire" step 1 for English -- extracts the REAL, page-cited
question text (what a student actually reads) for all 15 locked English
mark_points question_ids, into a reviewable stem CSV. Mirrors
tools/ingest_math_specimen_questions.py's hand-transcribed pattern
(not a PDF-parsing script like ingest_poa_specimen_questions.py --
English's stem set is small and every prompt was read directly).

Source: NOT the Mark Schemes bundle the mark scheme itself was locked
from -- the SEPARATE "Specimen Papers" bundle:
    "Official CXC English A Specimen Papers from Syllabus Bundle.pdf"
    Paper 02: pages 21-43 (Modules 1-3, Questions 1/2/3/4-or-5/6/7)
    Paper 032: pages 45-55 (Questions 1/2/3)
Confirmed page-by-page before writing this script.

Only the 15 question_ids currently in `mark_points` get a stem here --
the 18 (Paper 02) + 20 (Paper 032) needs_manual_entry rows and 6
excluded_reason rows have no locked mark_points, so wiring a stem for
them would be pointless (nothing to grade against). See
MARK_SCHEME_BUILD_PLAN.md's "English" section for that list.

Two things confirmed by reading the real question paper (not assumed
from the mark scheme):

  1. Question 6's second part is genuinely labelled "(b)" in the real
     exam (mark_points internally calls it "(c)" because the MARK SCHEME
     document mislabels it that way -- see extract_english_paper02.py's
     docstring). The stem below uses the real "(b)" label so a student
     isn't confused by a mismatch with their own exam paper.
  2. Paper 02's short-answer "(b)" parts are printed as single 7-mark
     questions in the real exam (3 content marks + 4 language-quality
     marks combined) -- but only the 3 content marks are currently
     locked in mark_points (the language-quality band is deliberately
     deferred, see the module docstring of extract_english_paper02.py).
     Each such stem says so explicitly, so a student isn't confused when
     the system's "out of N marks" doesn't match the exam paper's
     printed total.

Design decision -- Paper 032 Question 3 (creative writing task): the
REAL exam has ONE undifferentiated prompt ("create an original
response..."), but the mark scheme grades it against 5 independent
criteria (Content/Organisation/Language/Word Choice/Voice), each already
locked as its own mark_points group under its own question_id
(qb032-3(a) through (e)). Rather than leave 4 of the 5 groups
unreachable, the SAME real prompt is wired as the stem for all 5
question_ids, each with a short suffix naming which single criterion
that entry grades -- so a student can practise (and get graded on) any
one dimension of the task independently. This means the quiz picker will
show 5 "Question 3" entries; that is intentional, not a duplication bug.

Writes a REVIEWABLE CSV only -- no chunks, no documents. Locking is a
separate step (tools/lock_english_specimen_stems.py).

Usage:
    python tools/ingest_english_specimen_questions.py
    python tools/ingest_english_specimen_questions.py --dry-run
"""

import argparse
import csv
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

_REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO_ROOT))
load_dotenv(_REPO_ROOT / ".env")

PDF_PATH = (
    r"D:\GPT Folder CSEC\Organized_CSEC_2027\English A\Specimen Papers"
    r"\Official CXC English A Specimen Papers from Syllabus Bundle.pdf"
)

CSV_COLUMNS = ["question_id", "question_num", "question_part", "page", "stem_text", "verified"]

_CHEAT_PASSAGE = (
    "Read the extract below carefully and answer the questions which follow.\n\n"
    "How Do We Drive Students to Cheat?\n\n"
    "Students who cheat lack something. Usually, they lack a sense of relevance of "
    "what they are learning, or know how, or timely feedback. Recognizing why "
    "students cheat will help teachers make decisions regarding instruction that "
    "will reduce cheating and promote real learning.\n\n"
    "Finding shortcuts is a strategy that helps people negotiate their busy lives. "
    "Children hate wasting time doing things they deem useless. When students do "
    "not see how the content they are learning is connected to their lives, "
    "cheating comes easy. When they perceive tasks as difficult, they look for "
    "shortcuts.\n\n"
    "Additionally, the lack of individual feedback on assignments, combined with "
    "the feeling that one low test score or poorly done writing assignment can be "
    "damaging to their grade point average, can lead students to cheat. One of the "
    "best ways to reduce cheating is to provide timely feedback for students to "
    "use.\n"
    "(Educational Leadership, Vol. 71 No. 6, March 2014, pp. 50-53)"
)

_VOLCANO_PASSAGE = (
    "Read the following extract carefully and then answer the question that "
    "follows.\n\n"
    "The ash falling from the volcano had not stopped and my island, Montserrat, "
    "is covered with it. It is August 1, 1996. My grandmother is leaving for "
    "England and I decide to drive north with my son, Nathan, to take her to the "
    "airport.\n\n"
    "The ash is everywhere and seeps through the windows. The mountain cracks. "
    "Crack, crash! She mocks. Crack, crash! She scolds. Crack, crash! She shrieks. "
    "Darkness envelopes us, like the end of time. I reach for my son. The "
    "darkness is so intense I cannot see my son's eyes or even his teeth. I "
    "remain still and keep my eyes firmly fixed in the black space in front of "
    "me. I fear if I move the mountain will get even angrier. Soon the black "
    "clouds move on and light peeps its way into the darkness. For a second I "
    "wonder if this light will return my island to its old time. But, no, the "
    "mountain pours her dark mud over us, and the darkness returns. It is the "
    "beginning of a new time, a world of endless darkness.\n"
    "(Adapted from Yvonne Weekes, 'Volcano', in Stories from Blue Latitudes, "
    "Seal Press, 2002, pp. 319-322)"
)

_DIGITAL_BOOKS_PASSAGE = (
    "Read the extract below and then answer the questions that follow.\n\n"
    "Digital books and resources are associated with less learning and more "
    "problems than print resources. A study done on tablet vs book reading found "
    "that people read 20-30% slower on tablets, retain 20% less information, and "
    "understand 10% less of what they read compared to people who read the same "
    "information in print. Additionally, staring too long at a screen has been "
    "shown to cause numerous health problems, including blurred vision, "
    "dizziness, dry eyes, headaches, and eye strain, at much higher instances "
    "than reading print does. People who use tablets and mobile devices "
    "excessively also have a higher incidence of more serious health issues such "
    "as fibromyalgia, shoulder and back pain, carpal tunnel syndrome, and muscle "
    "strain. I know that whenever I read from my e-reader for too long, my eyes "
    "begin to feel tired and my neck hurts. We should not add to these problems "
    "by giving people, especially young people, more reasons to look at "
    "screens.\n"
    "(https://www.cliffsnotes.com/study-notes/21914231)"
)

_SINGLE_FATHERS_TEXTS = (
    "Examine the THREE texts carefully and then answer the questions that "
    "follow.\n\n"
    "TEXT 1 -- Online Article, 'The Rise of Single Fathers':\n"
    "A record 8% of households with minor children in the United States are "
    "headed by a single father, up from just over 1% in 1960, according to a Pew "
    "Research Center analysis of Decennial Census and American Community Survey "
    "data. The number of single father households has increased about ninefold "
    "since 1960, from less than 300,000 to more than 2.6 million in 2011. In "
    "comparison, the number of single mother households increased more than "
    "fourfold during that time period, up to 8.6 million in 2011, from 1.9 "
    "million in 1960. There are some notable differences between single mothers "
    "and single fathers: single fathers are more likely to be living with a "
    "cohabiting partner (41% versus 16%), have higher incomes, and are less "
    "likely to be living in poverty than single mothers, though they are "
    "somewhat less educated, older and more likely to be white. The increase in "
    "single father households is likely due to a rise in non-marital births, "
    "persistently high divorce rates, and legal changes giving fathers more "
    "opportunities for custody. The role of fathers has evolved, and the public "
    "now acknowledges their importance as both breadwinners and caregivers.\n"
    "(https://www.pewresearch.org/social-trends/2013/07/02/the-rise-of-single-fathers/)\n\n"
    "TEXT 2 -- Cartoon/Drawing: a single father, dressed in an apron, holding "
    "the hands of his two children, is observed by a married couple who react "
    "with surprise and alarm.\n\n"
    "TEXT 3 -- Poem, 'Confessions of a Son' by Velma Pollard: a son recalls "
    "watching over his mother as a young boy, standing up to his father whom he "
    "saw as a 'tyrant,' and reflects, half a century later, on his unresolved, "
    "conflicted feelings of respect without love toward his father."
)

# ── One row per locked question_id (verified against mark_points, 2026-07-04) ─
ROWS = [
    # Paper 02
    {
        "question_id": "ENG-qb02-1(a)v1-stem", "question_num": "1", "question_part": "(a)",
        "page": 21,
        "stem_text": _CHEAT_PASSAGE + "\n\n(a) State the writer's purpose of the extract. (3 marks)",
    },
    {
        "question_id": "ENG-qb02-1(b)v1-stem", "question_num": "1", "question_part": "(b)",
        "page": 22,
        "stem_text": (
            "(Continuing the extract above, 'How Do We Drive Students to "
            "Cheat?')\n\n"
            "(b) In no more than 50 words, use THREE points to summarize the "
            "writer's purpose. You must use your own words as far as "
            "possible. (3 marks graded here -- the real exam also assesses "
            "language quality separately for 4 more marks, not yet gradeable "
            "by this system.)"
        ),
    },
    {
        "question_id": "ENG-qb02-3(a)v1-stem", "question_num": "3", "question_part": "(a)",
        "page": 27,
        "stem_text": _VOLCANO_PASSAGE + "\n\n(a) Describe the setting of the extract. (3 marks)",
    },
    {
        "question_id": "ENG-qb02-3(b)v1-stem", "question_num": "3", "question_part": "(b)",
        "page": 28,
        "stem_text": (
            "(Continuing the extract above, adapted from Yvonne Weekes' "
            "'Volcano')\n\n"
            "(b) In no more than 50 words, use THREE points to summarize the "
            "experiences of the narrator in the extract. You must use your "
            "own words as far as possible. (3 marks graded here -- the real "
            "exam also assesses language quality separately for 4 more "
            "marks, not yet gradeable by this system.)"
        ),
    },
    {
        "question_id": "ENG-qb02-6(a)v1-stem", "question_num": "6", "question_part": "(a)",
        "page": 36,
        "stem_text": _DIGITAL_BOOKS_PASSAGE + "\n\n(a) State the writer's purpose of the extract. (3 marks)",
    },
    {
        # Real exam labels this "(b)" -- mark_points internally calls it "(c)"
        # because the MARK SCHEME document mislabels it that way (see
        # extract_english_paper02.py's docstring). Using the real label here.
        "question_id": "ENG-qb02-6(c)v1-stem", "question_num": "6", "question_part": "(b)",
        "page": 37,
        "stem_text": (
            "(Continuing the extract above, on digital books and screen "
            "time)\n\n"
            "(b) In no more than 50 words, use THREE points to summarize "
            "the purpose of the extract. You must use your own words as "
            "far as possible. (3 marks graded here -- the real exam also "
            "assesses language quality separately for 4 more marks, not "
            "yet gradeable by this system.)"
        ),
    },
    # Paper 032
    {
        "question_id": "ENG-qb032-1(a)v1-stem", "question_num": "1", "question_part": "(a)",
        "page": 48,
        "stem_text": (
            _SINGLE_FATHERS_TEXTS + "\n\n"
            "(a) Outline the main idea or issue presented in EACH of the "
            "THREE texts. (6 marks)"
        ),
    },
    {
        "question_id": "ENG-qb032-1(b)v1-stem", "question_num": "1", "question_part": "(b)",
        "page": 48,
        "stem_text": (
            "(Referring to the three texts above -- online article, "
            "cartoon/drawing, and poem)\n\n"
            "(b) Choose ONE of the three texts and assess the "
            "appropriateness of the text you have chosen for the purpose "
            "of communicating the idea or issue. You must use examples to "
            "support your point. (3 marks)"
        ),
    },
    {
        "question_id": "ENG-qb032-1(c)v1-stem", "question_num": "1", "question_part": "(c)",
        "page": 49,
        "stem_text": (
            "(Referring to the three texts above -- online article, "
            "cartoon/drawing, and poem)\n\n"
            "(c) For any TWO of the texts, choose ONE language technique "
            "used in EACH and explain its effectiveness. (6 marks)"
        ),
    },
    {
        "question_id": "ENG-qb032-2(b)v1-stem", "question_num": "2", "question_part": "(b)",
        "page": 51,
        "stem_text": (
            "You have been asked to make an oral presentation on the main "
            "idea or issue highlighted in the three texts (online article, "
            "cartoon/drawing, and poem, about single fathers).\n\n"
            "(b) List THREE points you would discuss in the oral "
            "presentation. (3 marks)"
        ),
    },
]

# Question 3's real prompt is ONE undifferentiated creative-writing task,
# graded against 5 independent criteria already locked as 5 separate
# question_ids -- see the module docstring's "Design decision."
_Q3_PROMPT = (
    "Create an original response based on ONE of the ideas or issues listed "
    "in Question 1(a) (the single-fathers texts). You can use drama, poetry, "
    "prose fiction, song or any other suitable form.\n\n"
    "Your response will be assessed for the following: relevance of content; "
    "organization of ideas; effective use of language; vivid word choice; "
    "unique voice/style. (Total 30 marks across all five criteria)"
)
_Q3_CRITERIA = {
    "(a)": "This entry grades the CONTENT criterion only (6 marks).",
    "(b)": "This entry grades the ORGANISATION criterion only (6 marks).",
    "(c)": "This entry grades the LANGUAGE criterion only (6 marks).",
    "(d)": "This entry grades the WORD CHOICE criterion only (6 marks).",
    "(e)": "This entry grades the VOICE/STYLE criterion only (6 marks).",
}
for _part, _note in _Q3_CRITERIA.items():
    ROWS.append({
        "question_id": f"ENG-qb032-3{_part}v1-stem", "question_num": "3", "question_part": _part,
        "page": 53,
        "stem_text": f"{_Q3_PROMPT}\n\n{_note}",
    })


def build_rows() -> list[dict]:
    rows = []
    for r in ROWS:
        rows.append({
            "question_id": r["question_id"],
            "question_num": r["question_num"],
            "question_part": r["question_part"],
            "page": str(r["page"]),
            "stem_text": r["stem_text"],
            "verified": "0",
        })
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Hand-transcribed real question text for English's 15 "
                     "locked mark_points question_ids, from the Specimen "
                     "Papers bundle (pages 21-43 Paper 02, 45-55 Paper 032)."
    )
    ap.add_argument("--dry-run", action="store_true",
                     help="Build rows and print summary but do not write CSV")
    args = ap.parse_args()

    print(f"PDF   : {PDF_PATH}")
    print("Pages : 21-43 (Paper 02), 45-55 (Paper 032)")

    rows = build_rows()
    print(f"\nBuilt {len(rows)} stem rows for {len(rows)} locked question_ids.")

    if args.dry_run:
        for r in rows:
            print(f"  {r['question_id']}  page={r['page']}  | {r['stem_text'][:60]!r}")
        print("\n[dry-run] CSV not written.")
        return

    reports_root = os.getenv("REPORTS_ROOT")
    if not reports_root:
        sys.exit("ERROR: REPORTS_ROOT not set in .env")

    output_path = Path(reports_root) / "English_specimen_stems_review.csv"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        w.writeheader()
        w.writerows(rows)
    print(f"\nCSV written: {output_path}")


if __name__ == "__main__":
    main()
