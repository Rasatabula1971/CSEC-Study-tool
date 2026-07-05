"""
tools/extract_english_paper02.py
=================================
PHASE: build

Stage 1 "Extract" for English (English A) Paper 02 -- a bespoke,
hand-curated script, same reasoning as tools/extract_english_paper032.py:
the generic regex-driven parser in extract_mark_scheme.py assumes a
bulleted/tabular mark scheme and does not fit this document at all.

Source: `Official CXC English A Mark Schemes and Keys from Syllabus
Bundle.pdf`, pages 4-22 (Paper 02 MARK SCHEME, Modules 1-3, specimen
2025). See tools/mark_scheme_page_ranges.json's "English" entry and
MARK_SCHEME_BUILD_PLAN.md's "English" section.

CONFIRMED STRUCTURE (via a full page-by-page read of pages 4-22, not
skimmed) -- every module follows the SAME two-question shape:

    Module 1 (Informative Discourse):  Q1 (10 marks) + Q2 (30 marks) = 40
    Module 2 (Literary Discourse):      Q3 (10 marks) + Q4/5 (30 marks) = 40
    Module 3 (Persuasive Discourse):    Q6 (10 marks) + Q7 (30 marks) = 40
    Paper 02 grand total: 120 marks

  - The "10 mark" question (Q1, Q3, Q6) is a short-answer + summary task
    and DOES decompose into atomic, independently-gradeable content, the
    same shape as Paper 032:
      (a) ONE point (identify the writer's purpose / describe the
          setting) -- 3 marks, Profile 2 (Analysing).
      (b) "ANY THREE of the following, 1 mark each" -- 4 candidates,
          capped at 3 marks, Profile 1 (Understanding). (Q6's own text
          mislabels this part "(c)" with no "(b)" appearing anywhere in
          the source -- a genuine CXC production label-numbering slip,
          same class as the labeling inconsistencies already logged for
          other subjects; treated here as Q6's second part regardless of
          its printed letter.)
      (c) "Use of Language" -- a 4-mark quality BAND (Excellent 4/Good
          3/Fair 2/Weak 0-1), Profile 3 (Evaluating and Creating). This
          is NOT atomic -- see below.

  - The "30 mark" question (Q2, Q4/5, Q7) is a full essay-writing task
    (letter of complaint / short story / persuasive essay) marked
    ENTIRELY by named criteria that are themselves holistic quality
    judgments (e.g. "Relevance and clarity of information -- 3 marks",
    or a full 6-band analytic grid for Content/Organization/Language).
    There is NO atomic checklist content here at all -- the bullets
    under each criterion (e.g. "sentences must be complete," "subjects
    and verbs must agree") describe WHAT the criterion means, not
    independently-markable 1-mark items.

WHY THE HOLISTIC CONTENT IS NOT FORCED INTO extract_mark_scheme.py's
GRADING_SCHEMA: that schema is a flat, per-point BOOLEAN ("awarded":
true/false at that point's own weight) -- it has no notion of "the
candidate's language use falls in the Good (3/4) band" or "this essay's
organization deserves 11-13 of 16." Force-fitting a band into a fake
boolean checklist (e.g. inventing 4 separate 1-mark sub-items for a
4-mark language band) would misrepresent how CXC actually scores this
content and silently corrupt the +/-1-mark granularity a real teacher
would use. Per this project's established discipline (flag, never
fabricate -- see the "tiered exclusivity" and Mathematics/POB Paper 032
known-limitation write-ups), every holistic criterion below is written
as ONE row per criterion, `needs_manual_entry=1`, `marks_value` set to
that criterion's own maximum, and `point_text` carrying a faithful but
CONCISE summary of the band scale (top band, bottom band, and the total
number of bands) -- enough for a human grader to use directly, and enough
for a future banded-scoring schema extension to build on, without
inventing false atomic sub-points. None of this content is silently
dropped -- 102 of Paper 02's 120 marks are holistic and are ALL captured
here, just correctly marked as not-yet-auto-gradeable.

Rows extracted:
  Atomic  (auto-gradeable, real mark_points candidates): 18 marks total
    -- Q1(a) 3, Q1(b) any-3-of-4@1 capped 3
    -- Q3(a) 3, Q3(b) any-3-of-4@1 capped 3
    -- Q6(a) 3, Q6(b) any-3-of-4@1 capped 3
  Holistic (needs_manual_entry=1, pending a grading-model decision): 102 marks
    -- Q1/Q3/Q6 "Use of Language" bands, 4 marks each (12 total)
    -- Q2's 9 named criteria (30 marks)
    -- Q4/5's 3 named criteria, each a full 6-band grid (30 marks)
    -- Q7's 3 named criteria, each a full 6-band grid (30 marks)
  Grand total: 18 + 102 = 120, matching the source's own printed
  "Module Total 40 marks" x 3.

Output CSV matches extract_mark_scheme.py's CSV_COLUMNS exactly, so
tools/lock_mark_scheme.py --subject English --paper paper_02 can lock the
ATOMIC rows via the existing Stage 3 pipeline with no changes (the
holistic rows will correctly refuse to lock -- needs_manual_entry=1 keeps
them out of mark_points until/unless a human or a future schema change
resolves them).

Usage:
    python tools/extract_english_paper02.py
    python tools/extract_english_paper02.py --dry-run
"""

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

_REPO_ROOT = Path(__file__).resolve().parents[1]
_TOOLS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(_REPO_ROOT))
sys.path.insert(0, str(_TOOLS_DIR))
load_dotenv(_REPO_ROOT / ".env")

from extract_mark_scheme import fill_objective_ids, write_csv, open_db, CSV_COLUMNS  # noqa: E402

SUBJECT_ID = "English"
PDF_PATH = (
    r"D:\GPT Folder CSEC\Organized_CSEC_2027\English A\Mark Schemes"
    r"\Official CXC English A Mark Schemes and Keys from Syllabus Bundle.pdf"
)

# Identical wording appears three times in the source (pages 4, 8, 15) for
# Q1/Q3/Q6's "Use of Language" band -- captured once and reused.
_LANGUAGE_BAND_TEXT = (
    "Use of Language (grammar and mechanics, expression, linkages between "
    "sentences), scored on a 4-band quality scale: Excellent (4 marks) -- "
    "superiority in the use of language, few minor lapses that do not "
    "detract from quality; Good (3 marks) -- competent, minor lapses that "
    "do not significantly detract; Fair (2 marks) -- limited, noticeable "
    "lapses that detract from quality; Weak (0-1 mark) -- extremely "
    "limited, many lapses that affect quality."
)

QUESTIONS = {
    "1": {
        "total_marks": 10,
        "parts": {
            "(a)": {
                "mode": "all_required",
                "profile": "Profile 2 - Analysing",
                "page": 4,
                "items": [
                    ("The writer's purpose is to identify the reasons "
                     "students cheat so that teachers can use the "
                     "information to tailor their instruction to promote "
                     "learning and reduce cheating.", 3),
                ],
            },
            "(b)": {
                "mode": "any_n_of_m",
                "profile": "Profile 1 - Understanding",
                "group_max_marks": 3,
                "candidates": [
                    ("Lack of relevance of what they are learning can "
                     "cause students to cheat.", 1, 4),
                    ("When students see no connection between the content "
                     "they learn and their lives, they cheat.", 1, 4),
                    ("Lack of timely feedback on assignments is another "
                     "reason people cheat.", 1, 4),
                    ("Poor performance on examinations may lead to a low "
                     "GPA (Grade Point Average), which causes cheating.",
                     1, 4),
                ],
            },
            "(c)": {
                "mode": "all_required",
                "profile": "Profile 3 - Evaluating and Creating",
                "page": 4,
                "needs_manual_entry": True,
                "items": [(_LANGUAGE_BAND_TEXT, 4)],
            },
        },
    },
    "2": {
        "total_marks": 30,
        "parts": {
            "(holistic)": {
                "mode": "all_required",
                "profile": "",
                "page": 6,
                "needs_manual_entry": True,
                "items": [
                    ("[Understanding] Relevance and clarity of "
                     "information in the letter of complaint.", 3),
                    ("[Understanding] Accuracy, completeness and "
                     "appropriateness of the information presented.", 4),
                    ("[Analysing] Format and conventions of a letter of "
                     "complaint.", 3),
                    ("[Analysing] Sense of audience -- appropriate appeals "
                     "are in place.", 2),
                    ("[Analysing] Sequencing -- presentation of "
                     "information guided by subtopics.", 2),
                    ("[Evaluating and Creating] Conciseness -- avoids "
                     "repetition and long-windedness.", 3),
                    ("[Evaluating and Creating] Coherence -- relationships "
                     "and connections between ideas are clear.", 2),
                    ("[Evaluating and Creating] Correct use of structure "
                     "and language: sentences complete, clear and "
                     "meaningful; effective transitions between sentences "
                     "and paragraphs; subject-verb agreement; "
                     "pronoun-antecedent agreement; consistent tense. "
                     "(NB: if the candidate has lifted heavily from the "
                     "original, the maximum mark possible under Language "
                     "is 5.)", 8),
                    ("[Evaluating and Creating] Accuracy of mechanics -- "
                     "correct spelling and punctuation (capitals, full "
                     "stops, commas, question marks, apostrophes, "
                     "semicolons, hyphens).", 3),
                ],
            },
        },
    },
    "3": {
        "total_marks": 10,
        "parts": {
            "(a)": {
                "mode": "all_required",
                "profile": "Profile 2 - Analysing",
                "page": 8,
                "items": [
                    ("The setting is the island of Montserrat on August "
                     "1, 1996, during a volcanic eruption. The "
                     "environment has turned dark due to ash falling "
                     "heavily, and the mountain is cracking.", 3),
                ],
            },
            "(b)": {
                "mode": "any_n_of_m",
                "profile": "Profile 1 - Understanding",
                "group_max_marks": 3,
                "candidates": [
                    ("The narrator is driving her grandmother to the "
                     "airport, with her son, during a volcanic eruption.",
                     1, 9),
                    ("Ash is falling constantly and gets into the car, "
                     "and the mountain makes a cracking sound.", 1, 9),
                    ("The place goes completely dark, and the narrator "
                     "is terrified.", 1, 9),
                    ("The darkness ends briefly but returns, and the "
                     "narrator is concerned about the future of the "
                     "island.", 1, 9),
                ],
            },
            "(c)": {
                "mode": "all_required",
                "profile": "Profile 3 - Evaluating and Creating",
                "page": 8,
                "needs_manual_entry": True,
                "items": [(_LANGUAGE_BAND_TEXT, 4)],
            },
        },
    },
    "4": {
        # Shared rubric for Question 4 OR Question 5 (alternative essay
        # prompts, same mark scheme -- source heading literally reads
        # "Questions 4 and 5"). Represented once under question_num="4";
        # applies equally to whichever of the two the candidate answered.
        "total_marks": 30,
        "parts": {
            "(holistic)": {
                "mode": "all_required",
                "profile": "",
                "page": 10,
                "needs_manual_entry": True,
                "items": [
                    ("[Evaluating and Creating, full marks 16] Content "
                     "and Relevance of Story: story line/plot, "
                     "characterization, and effective use of language to "
                     "create story elements, scored on a 6-band scale "
                     "from Excellent (14-16: very creative, effective "
                     "response with seamless integration of the "
                     "stimulus) down to 0 (interpretation implausible, "
                     "little to no relevance to the stimulus).", 16),
                    ("[Analysing, full marks 7] Organization: logical and "
                     "effective sequencing of events/details leading to a "
                     "logical conclusion, scored on a 6-band scale from "
                     "Excellent (6-7: excellent organization, very "
                     "coherent presentation, excellent sequencing) down "
                     "to Poor (0-2: poor ability to organize events and "
                     "details).", 7),
                    ("[Understanding, full marks 7] Language Usage, "
                     "Grammar and Mechanics: correct sentence structure, "
                     "subject-verb agreement, tense consistency, "
                     "spelling, punctuation, paragraphing, and clear "
                     "understanding of narrative elements (setting, "
                     "characters, plot, conflict, dialogue, point of "
                     "view), scored on a 6-band scale from Excellent "
                     "(6-7) down to Poor (0-1). NB: a response satisfying "
                     "no criteria in the Content dimension scores zero "
                     "overall; a response under 200 words/one page cannot "
                     "score above 10/16 in Content (range 3).", 7),
                ],
            },
        },
    },
    "6": {
        "total_marks": 10,
        "parts": {
            "(a)": {
                "mode": "all_required",
                "profile": "Profile 2 - Analysing",
                "page": 15,
                "items": [
                    ("The writer's purpose is to convince the audience "
                     "that digital books and resources are less "
                     "effective for learning and cause health problems, "
                     "and that people (especially children) should have "
                     "less screen time -- supported by comparing "
                     "understanding in print versus digital reading, "
                     "examples of health issues from prolonged screen "
                     "time, and personal experience.", 3),
                ],
            },
            # Source labels this part "(c)" -- there is no "(b)" anywhere
            # in Question 6's text (a genuine CXC label-numbering slip,
            # same class as other subjects' confirmed production
            # defects). Treated as Q6's second part regardless.
            "(b)": {
                "question_part": "(c)",
                "mode": "any_n_of_m",
                "profile": "Profile 1 - Understanding",
                "group_max_marks": 3,
                "candidates": [
                    ("Digital books and resources are less effective for "
                     "learning and cause health issues compared to "
                     "print ones.", 1, 16),
                    ("People who use devices are slower at reading, and "
                     "retain and understand less.", 1, 16),
                    ("Prolonged screen time results in many health "
                     "issues, which even the writer has experienced.",
                     1, 16),
                    ("There should be reduced opportunities to interact "
                     "with screens, especially for children.", 1, 16),
                ],
            },
            "(d)": {
                "question_part": "(language-band)",
                "mode": "all_required",
                "profile": "Profile 3 - Evaluating and Creating",
                "page": 15,
                "needs_manual_entry": True,
                "items": [(_LANGUAGE_BAND_TEXT, 4)],
            },
        },
    },
    "7": {
        "total_marks": 30,
        "parts": {
            "(holistic)": {
                "mode": "all_required",
                "profile": "",
                "page": 17,
                "needs_manual_entry": True,
                "items": [
                    ("[Evaluating and Creating, full marks 16] Argument: "
                     "a clearly stated, consistent position; the "
                     "writer's purpose linked to audience needs; "
                     "supporting details that expand, explain or "
                     "illustrate the argument; may anticipate opposing "
                     "arguments without contradicting their own position; "
                     "scored on a 6-band scale from Excellent (14-16: "
                     "position clearly stated, excellent ideas with "
                     "supporting details, very convincing and logical "
                     "argument with appeals to emotion/authority) down to "
                     "0 (no position stated, off-topic, or unclear "
                     "position; lacks any sense of logic).", 16),
                    ("[Analysing, full marks 7] Organization: at least "
                     "five paragraphs (introduction, body, conclusion); "
                     "supporting details in a logical sequence "
                     "maintaining the focus of the argument; conclusions "
                     "arising naturally and logically from the arguments "
                     "presented; scored on a 6-band scale from Excellent "
                     "(6-7: excellent organization of ideas, excellent "
                     "use of transitions, effective introduction and "
                     "conclusion) down to Poor (0-2: poor ability to "
                     "organize arguments).", 7),
                    ("[Understanding, full marks 7] Language Usage, "
                     "Grammar and Mechanics: correct sentence structure, "
                     "subject-verb agreement, tense consistency, "
                     "spelling, punctuation, paragraphing, register and "
                     "tone appropriate to the chosen audience, and "
                     "awareness of persuasive devices/techniques; scored "
                     "on a 6-band scale from Excellent (6-7) down to Poor "
                     "(0-1). NB: a response satisfying no criteria in the "
                     "Argument dimension scores zero overall; a response "
                     "under 150 words/one page cannot score above 10/16 "
                     "in Argument (range 3).", 7),
                ],
            },
        },
    },
}


def build_rows() -> list[dict]:
    rows: list[dict] = []

    for q_num, q_data in QUESTIONS.items():
        running_total = 0
        order_counters: dict[tuple, int] = {}

        for part_key, part in q_data["parts"].items():
            question_part = part.get("question_part", part_key)
            needs_manual = "1" if part.get("needs_manual_entry") else "0"
            occ = "1"
            order_key = (question_part, occ)

            if part["mode"] == "all_required":
                for text, marks in part["items"]:
                    order_counters[order_key] = order_counters.get(order_key, 0) + 1
                    running_total += marks
                    rows.append({
                        "question_num": q_num, "question_group": "1",
                        "question_block_id": f"02-{q_num}", "question_part": question_part,
                        "part_occurrence": occ, "so_codes": "", "point_text": text,
                        "marks_value": str(marks), "mark_group_id": "",
                        "group_max_marks": "", "point_order": str(order_counters[order_key]),
                        "profile": part["profile"], "source_page": str(part["page"]),
                        "raw_excerpt": f"Question {q_num}{question_part} {text}"[:200],
                        "mapped_objective_id": "", "verified": "0",
                        "parser_artifact": "0", "excluded_reason": "",
                        "needs_manual_entry": needs_manual,
                    })

            elif part["mode"] == "any_n_of_m":
                group_id = f"{q_num}{part_key}-g1"
                running_total += part["group_max_marks"]
                for text, marks, page in part["candidates"]:
                    order_counters[order_key] = order_counters.get(order_key, 0) + 1
                    rows.append({
                        "question_num": q_num, "question_group": "1",
                        "question_block_id": f"02-{q_num}", "question_part": question_part,
                        "part_occurrence": occ, "so_codes": "", "point_text": text,
                        "marks_value": str(marks), "mark_group_id": group_id,
                        "group_max_marks": str(part["group_max_marks"]),
                        "point_order": str(order_counters[order_key]),
                        "profile": part["profile"], "source_page": str(page),
                        "raw_excerpt": f"Question {q_num}{question_part} {text}"[:200],
                        "mapped_objective_id": "", "verified": "0",
                        "parser_artifact": "0", "excluded_reason": "",
                        "needs_manual_entry": needs_manual,
                    })

            else:
                raise ValueError(f"unknown mode {part['mode']!r} for Q{q_num}{part_key}")

        if running_total != q_data["total_marks"]:
            print(f"WARNING: Question {q_num} rows sum to {running_total}, "
                  f"expected {q_data['total_marks']}.")

    return rows


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Hand-curated Stage 1 extraction for English Paper 02 "
                     "(pages 4-22 of the Mark Schemes bundle) into a "
                     "reviewable CSV. Atomic content is extracted as "
                     "auto-gradeable rows; the holistic essay-rubric "
                     "content (102 of 120 marks) is captured but flagged "
                     "needs_manual_entry=1 -- see the module docstring."
    )
    ap.add_argument("--dry-run", action="store_true",
                     help="Build rows and print summary but do not write CSV")
    args = ap.parse_args()

    print(f"PDF   : {PDF_PATH}")
    print("Pages : 4-22 (Q1-Q7, Modules 1-3)")

    rows = build_rows()

    try:
        db = open_db()
        fill_objective_ids(rows, db, SUBJECT_ID)
        db.close()
    except SystemExit:
        print("WARNING: could not open DB -- mapped_objective_id will be empty.")

    total_rows = len(rows)
    mapped = sum(1 for r in rows if r["mapped_objective_id"].strip())
    manual = sum(1 for r in rows if r["needs_manual_entry"] == "1")
    atomic_marks = sum(
        int(r["group_max_marks"]) if r["mark_group_id"] else int(r["marks_value"])
        for r in {r["mark_group_id"] or id(r): r for r in rows
                  if r["needs_manual_entry"] != "1"}.values()
    )
    holistic_marks = sum(
        int(r["marks_value"]) for r in rows if r["needs_manual_entry"] == "1"
    )

    print(f"\nTotal rows produced        : {total_rows}")
    print(f"Mapped objective_id        : {mapped} / {total_rows}")
    print(f"needs_manual_entry (rows)  : {manual}")
    print(f"Atomic (auto-gradeable) marks : {atomic_marks}")
    print(f"Holistic (manual) marks       : {holistic_marks}")
    print(f"Grand total                   : {atomic_marks + holistic_marks} (expected 120)")

    if args.dry_run:
        print("\n[dry-run] CSV not written.")
        return

    reports_root = os.getenv("REPORTS_ROOT")
    if not reports_root:
        sys.exit("ERROR: REPORTS_ROOT not set in .env")

    output_path = Path(reports_root) / "English_paper_02_mark_scheme_review.csv"
    write_csv(rows, output_path)
    print(f"\nCSV written: {output_path}")


if __name__ == "__main__":
    main()
