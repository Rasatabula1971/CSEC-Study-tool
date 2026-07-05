"""
tools/extract_english_paper032.py
==================================
PHASE: build

Stage 1 "Extract" for English (English A) Paper 032 (the "Alternative to
SBA" paper) -- a bespoke, hand-curated script, not a `--paper` addition to
`extract_mark_scheme.py`'s config-driven dispatch, for the same reason
tools/extract_poa_paper032.py is bespoke: the generic regex-driven parser
was tried first (`extract_mark_scheme.py --subject English --paper
paper_032 --dry-run`) and produced garbage part-labels (e.g. "Q1g8(a)g2",
"Q3g2(i)(ii)g1") because this document's shape doesn't fit that tool's
assumptions -- no S.O. codes, multi-page dual-column "GROUPS & FEATURES /
TECHNIQUES" tables, and rubric prose rather than flat bulleted mark lists.

Source: `Official CXC English A Mark Schemes and Keys from Syllabus
Bundle.pdf`, pages 24-38 (Paper 032 KEY & MARK SCHEME, Q1-3, specimen
2025) -- see tools/mark_scheme_page_ranges.json's "English" entry and
MARK_SCHEME_BUILD_PLAN.md's "English" section for the full page-structure
writeup, including why Paper 02 (pages 4-22) was NOT attempted here (its
holistic essay-rubric format is a genuinely different, harder problem --
see that section).

Every row below was hand-transcribed directly from a full read of all 15
pages (confirmed via a raw PyMuPDF text dump, not skimmed), then checked
against THREE independent totals the document itself prints: each
question's own "Total N marks" line, the "Profile Marks Summary" table at
the end (pages 24, 31, 35, 38), and the grand "Total 30 marks" for
Question 3 / doc-wide 60. All three reconcile for every part EXCEPT
Question 2(c) -- see MARK_SCHEME_BUILD_PLAN_DEFECT note below.

CONFIRMED DEFECT -- Question 2(c) marks total (2026-07-04):
  The body text prints "3 + 3 = (6 marks)" for part (c) with no profile
  label. But: Question 2's own printed "Total 15 marks" only reconciles
  as 2(a)=3 + 2(b)=3 + 2(c)=9 (not 6) -- and the Profile Marks Summary
  table independently confirms this: row "2c" lists Profile 2 = 06 AND
  Profile 3 = 03 (9 marks, not 6). This is independently corroborated a
  THIRD way: the table's grand "Total" row is [60, 15, 21, 24] -- i.e.
  doc-wide 60 marks split into Profile-1=15 / Profile-2=21 / Profile-3=24.
  Profile 2's total (21) only reconciles as 1c(6) + 2b(3) + 2c(6) + Q3(6)
  = 21, and Profile 3's total (24) only reconciles as 1b(3) + 2c(3) +
  Q3(18) = 24 -- both REQUIRE 2(c) = 9, matching the row-level reading.
  Three independent reconciliations agreeing on 9 against one outlier
  inline "(6 marks)" is the same class of confirmed CXC production defect
  already logged for Economics (qb6(d)), Integrated_Science (Q4),
  Principles_of_Accounts (page 16) and Mathematics (Q1(a)'s "3.29)²" typo)
  -- see KNOWN_CONTENT_GAPS.md's "English" section. The reconciled value
  (9 marks: 6 for "group/individual features", 3 for "techniques") is used
  here; all six Question 2(c) rows carry needs_manual_entry=1 so Ricky's
  Stage 2 pass explicitly re-confirms this specific reconciliation rather
  than inheriting it silently.

Output CSV matches extract_mark_scheme.py's CSV_COLUMNS exactly, so
tools/lock_mark_scheme.py --subject English --paper paper_032 can lock it
via the existing Stage 3 pipeline with no changes.

Usage:
    python tools/extract_english_paper032.py
    python tools/extract_english_paper032.py --dry-run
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

# ── Per-question, per-part source data ───────────────────────────────────────
# mode "all_required": every item is independently required; marks_value is
#   that item's own weight, no cap needed (item count == number required).
# mode "any_n_of_m": CXC's "Any N of the following" convention -- every
#   candidate becomes its own row sharing one mark_group_id, capped at
#   group_max_marks (see MARK_SCHEME_BUILD_PLAN.md's Award-capping section).
#   "candidates" is a list of (point_text, marks_value, source_page) so a
#   group whose candidates span several pages (e.g. Q1(c)'s 12 techniques
#   across pages 26-31) still cites each row's own real page (Rule 2).
QUESTIONS = {
    "1": {
        "total_marks": 15,
        "parts": {
            "(a)": {
                "mode": "all_required",
                "profile": "Profile 1 - Understanding",
                "page": 24,
                "items": [
                    ("States the main issue in Text 1 (online report): the "
                     "significant rise (about ninefold since 1960) in "
                     "single-father households, the factors driving this "
                     "growth, the common characteristics of single fathers, "
                     "and the key differences from single-mother "
                     "households.", 2),
                    ("States the main issue in Text 2 (cartoon/drawing): a "
                     "single father assuming a dual parenting role that "
                     "defies traditional gender stereotypes, and the "
                     "criticism, surprise and judgement he faces from "
                     "others.", 2),
                    ("States the main issue in Text 3 (the poem "
                     "“Confessions of a Son” by Velma Pollard): a "
                     "son's defence of his mother against his father, and "
                     "the increasingly estranged father-son relationship "
                     "that persists into adulthood.", 2),
                ],
            },
            "(b)": {
                "mode": "any_n_of_m",
                "profile": "Profile 3 - Evaluation",
                "group_max_marks": 3,
                "candidates": [
                    ("Explains why the online report (Text 1) is a "
                     "suitable medium: it is concise, authoritative, "
                     "informative and well-researched; it reaches an "
                     "educated, culturally diverse global audience; it "
                     "uses formal, impersonal language that establishes "
                     "professional distance.", 3, 25),
                    ("Explains why the cartoon/drawing (Text 2) is a "
                     "suitable medium: it highlights the father's dual "
                     "role through facial expression and physical "
                     "appearance; it visually challenges traditional "
                     "gender stereotypes.", 3, 25),
                    ("Explains why the poem (Text 3) is a suitable medium: "
                     "it conveys the father-son conflict through clear, "
                     "evocative language; its irregular stanza form and "
                     "absence of rhyme intensify the emotional effect on "
                     "the reader/listener.", 3, 25),
                ],
            },
            "(c)": {
                "mode": "any_n_of_m",
                "profile": "Profile 2 - Analysing",
                "group_max_marks": 6,
                "candidates": [
                    ("Names and explains the effectiveness of the use of "
                     "surveys in Text 1: citing a named research source "
                     "(Pew Research) establishes credibility and gives the "
                     "argument significance, impact and context.", 3, 26),
                    ("Names and explains the effectiveness of the use of "
                     "comparison in Text 1: comparing single-father rates "
                     "across decades and against single-mother households "
                     "helps readers understand the pros and cons of each "
                     "category of single parent.", 3, 27),
                    ("Names and explains the effectiveness of the use of "
                     "contrast in Text 1: contrasting single fathers and "
                     "single mothers reinforces subtle differences between "
                     "them and helps readers remember the writer's "
                     "arguments.", 3, 28),
                    ("Names and explains the effectiveness of the use of "
                     "statistics/factual information in Text 1: linking "
                     "statistics to the analysis brings the data to life, "
                     "making it real, relevant and meaningful to the "
                     "audience.", 3, 28),
                    ("Names and explains the effectiveness of physical "
                     "appearance/irony/symbols in Text 2: the father's "
                     "hairy, masculine appearance alongside a feminine "
                     "apron reinforces that he is defying stereotypical "
                     "gender roles.", 3, 29),
                    ("Names and explains the effectiveness of humour in "
                     "Text 2: the interplay of the verbal and visual, "
                     "relying on irony, produces humour that directs the "
                     "viewer to the intended message.", 3, 29),
                    ("Names and explains the effectiveness of contrast in "
                     "Text 2: contrasting the married man's and his wife's "
                     "reactions to the single father highlights "
                     "differences in gender-role expectations and "
                     "reinforces the cartoon's central ideas.", 3, 29),
                    ("Names and explains the effectiveness of imagery in "
                     "Text 3: powerful visual and olfactory imagery of "
                     "domination and conflict rouses strong emotion "
                     "(pity for the mother, dislike for the father) and "
                     "paints vivid pictures for the listener.", 3, 30),
                    ("Names and explains the effectiveness of irony in "
                     "Text 3: the small boy standing up to his father as a "
                     "“tyrant” sparks strong emotion and deepens "
                     "the meaning of the poem.", 3, 30),
                    ("Names and explains the effectiveness of metaphor in "
                     "Text 3: comparing the father to a “tyrant” "
                     "associates him with violence and domination, "
                     "deepening the listener's dislike of him.", 3, 31),
                    ("Names and explains the effectiveness of alliteration "
                     "in Text 3 (e.g. “culture curbed concern”): "
                     "the repeated initial consonant sounds create rhythm "
                     "and a lulling, lyrical effect.", 3, 31),
                    ("Names and explains the effectiveness of paradox in "
                     "Text 3 (e.g. “affection without question... "
                     "with unlove”): bringing together seemingly "
                     "contradictory elements reveals a deeper truth and "
                     "prompts readers to think about multiple layers of "
                     "meaning.", 3, 31),
                ],
            },
        },
    },
    "2": {
        "total_marks": 15,
        "parts": {
            "(a)": {
                "mode": "any_n_of_m",
                "profile": "Profile 1 - Understanding",
                "group_max_marks": 3,
                "candidates": [
                    ("Vocal Behaviours: projecting confidence through "
                     "appropriate volume, modulating tone/inflection, "
                     "pacing, clear enunciation and effective use of "
                     "pauses/silence.", 1, 32),
                    ("Avoiding a monotone delivery, which may bore the "
                     "audience.", 1, 32),
                    ("Physical Behaviours: dressing appropriately to convey "
                     "professionalism, boost confidence and earn audience "
                     "respect.", 1, 32),
                    ("Using positive physical behaviours (gestures, "
                     "posture, facial expressions) to communicate "
                     "confidence, skill and preparation.", 1, 32),
                    ("Eye contact: connecting with the audience to create "
                     "a feeling of intimacy and inclusion.", 1, 32),
                    ("Time management: staying within the allocated time "
                     "while giving due attention to introduction, body and "
                     "conclusion.", 1, 32),
                ],
            },
            "(b)": {
                "mode": "any_n_of_m",
                "profile": "Profile 2 - Analysing",
                "group_max_marks": 3,
                "candidates": [
                    ("The Evolving Role of Fathers", 1, 33),
                    ("Strategies to Cope as a Single Dad", 1, 33),
                    ("Factors Influencing the Rise of Single Fathers", 1, 33),
                    ("Single Father Households versus Single Mother "
                     "Households", 1, 33),
                    ("Notable Differences between Single Fathers & Single "
                     "Mothers", 1, 33),
                    ("Causes and Effects of the Single-Parent Household on "
                     "Children", 1, 33),
                    ("Society's Perception of the 'Single Father'", 1, 33),
                    ("Defying Stereotypical Gender Roles and Expectations",
                     1, 33),
                    ("Parenting Strategies, Man to Man: The Married Man vs. "
                     "The Single Man", 1, 33),
                    ("Complexities of the Father-Son Relationship", 1, 33),
                    ("What Does the Male Child Owe His Parents?", 1, 33),
                    ("The Role of the Son in the Parental Relationship",
                     1, 33),
                    ("Protecting My Mother From My Father: A Son's Duty",
                     1, 33),
                ],
            },
            # See the module docstring's CONFIRMED DEFECT note: the printed
            # inline "3 + 3 = (6 marks)" does not reconcile with Question 2's
            # own "Total 15 marks" line or the Profile Marks Summary table;
            # both independently require 2(c) = 9 marks (6 + 3). Reconciled
            # value used below; every row flagged needs_manual_entry=1.
            "(c)_features": {
                "mode": "any_n_of_m",
                "profile": "Profile 2 - Analysing [reconciled, see module docstring]",
                "group_max_marks": 6,
                "question_part": "(c)",
                "needs_manual_entry": True,
                "candidates": [
                    ("Educators: interested in educating men about their "
                     "rights and responsibilities as fathers.", 1, 34),
                    ("Educators: interested in equipping single fathers "
                     "with skills for involvement in their children's "
                     "social and educational development.", 1, 34),
                    ("Educators: desirous of educating the public about "
                     "men's rights and the rise of the single father.",
                     1, 34),
                    ("Educators: interested in assessing the impact of "
                     "the changing role of men.", 1, 34),
                    ("Men's Rights Activists/NGOs: interested in "
                     "co-ordinating effective parenting workshops and "
                     "programmes.", 1, 35),
                    ("Men's Rights Activists/NGOs: interested in creating "
                     "awareness of men's rights, gender equality, or "
                     "discriminatory cultural practices.", 1, 35),
                    ("Men's Rights Activists/NGOs: interested in "
                     "organising demonstrations to highlight "
                     "discrimination against men.", 1, 35),
                    ("Men's Rights Activists/NGOs: interested in offering "
                     "support to and empowering men through social "
                     "networks.", 1, 35),
                    ("Professional Associations/Religious Organisations: "
                     "interested in defending men's rights in family law, "
                     "marriage, divorce and child custody.", 1, 35),
                    ("Professional Associations/Religious Organisations: "
                     "interested in influencing men to speak out against "
                     "discrimination and injustice.", 1, 35),
                    ("Professional Associations/Religious Organisations: "
                     "interested in empowering men to embrace fatherhood "
                     "and overturn the 'deadbeat dad' stereotype.", 1, 35),
                    ("Professional Associations/Religious Organisations: "
                     "interested in counselling fathers suddenly plunged "
                     "into the single-father role.", 1, 35),
                ],
            },
            "(c)_techniques": {
                "mode": "any_n_of_m",
                "profile": "Profile 3 - Evaluating and Creating [reconciled, see module docstring]",
                "group_max_marks": 3,
                "question_part": "(c)",
                "needs_manual_entry": True,
                "candidates": [
                    ("Use of films, documentaries, videos/movie clippings.",
                     1, 34),
                    ("Use of surveys/questionnaires.", 1, 34),
                    ("Use of a health-promotion campaign to create "
                     "awareness.", 1, 34),
                    ("Use of music to express feelings/emotions "
                     "highlighting the impact of changing roles of men.",
                     1, 34),
                    ("Use of posters, brochures, flyers, handouts with "
                     "information and contact details for help centres.",
                     1, 34),
                    ("Use of an open microphone allowing audience "
                     "feedback/participation.", 1, 34),
                    ("Use of technological devices to explain the issue "
                     "(digital/overhead projector, DVD/CD-ROM on a TV "
                     "monitor).", 1, 34),
                    ("Use of visual aids (PowerPoint, flipcharts, large "
                     "notepads, posters, handouts, whiteboard/chalkboard).",
                     1, 34),
                ],
            },
        },
    },
    "3": {
        "total_marks": 30,
        "parts": {
            "(a)": {
                "mode": "all_required",
                "profile": "Profile 1 - Understanding",
                "page": 36,
                "items": [
                    ("Content: the relevance of the topic and material is "
                     "unquestionable.", 2),
                    ("Content: the focus of the response is clear and "
                     "connected to the subtopic.", 2),
                    ("Content: appropriate and adequate detail is used to "
                     "create an authentic picture, developed as the genre "
                     "requires (clear motivation in narrative/drama, "
                     "sensory/poetic language in poetry, clear character "
                     "and setting throughout).", 2),
                ],
            },
            "(b)": {
                "mode": "all_required",
                "profile": "Profile 2 - Analysing",
                "page": 36,
                "items": [
                    ("Organisation: events/actions are logically and "
                     "effectively sequenced.", 2),
                    ("Organisation: there is a clear sense of introduction "
                     "and conclusion in all genres.", 2),
                    ("Organisation: there is coherence, achieved through "
                     "transitions/connections between ideas and "
                     "paragraphs (and, for discussion/argument/exposition, "
                     "good paragraphing).", 2),
                ],
            },
            "(c)": {
                "mode": "all_required",
                "profile": "Profile 3 - Evaluation and Creating",
                "page": 37,
                "items": [
                    ("Use of language is well developed as the genre "
                     "requires: literary devices in poetry/song (sensory "
                     "appeal, personification, metaphor, rhyme, "
                     "alliteration); setting, dialogue and stage "
                     "directions in drama; appropriate vocabulary, tone, "
                     "syntax and punctuation in prose.", 2),
                    ("Character is indicated (more than by name) through "
                     "dialogue and character traits.", 2),
                    ("Sentence structures are varied (simple, complex and "
                     "compound).", 2),
                ],
            },
            "(d)": {
                "mode": "any_n_of_m",
                "profile": "Profile 3 - Evaluation and Creating",
                "group_max_marks": 6,
                "candidates": [
                    ("Word choice reflects the candidate's own opinion "
                     "and avoids plagiarism.", 2, 37),
                    ("Word choice is natural, not stilted, verbose or "
                     "pompous.", 2, 37),
                    ("Strong verbs, precise nouns, and appropriate "
                     "adjectives and adverbs are used to enhance meaning.",
                     2, 37),
                    ("Vocabulary shows awareness of the topic-appropriate "
                     "register (e.g. relevant jargon).", 2, 37),
                    ("Vocabulary and language show reflection and "
                     "thoughtful insight.", 2, 37),
                ],
            },
            "(e)": {
                "mode": "any_n_of_m",
                # Not explicitly printed on this part -- by elimination
                # from the Profile Marks Summary table (Question 3 row:
                # Profile 1=6, Profile 2=6, Profile 3=18 = (c)+(d)+(e), so
                # (e) must be Profile 3, consistent with (c) and (d)).
                "profile": "Profile 3 - Evaluation and Creating [by elimination, not printed]",
                "group_max_marks": 6,
                "candidates": [
                    ("The writing reflects a consistent personal voice.",
                     2, 38),
                    ("The response is an original reaction and does not "
                     "plagiarise other works.", 2, 38),
                    ("The writing shows awareness of, and effort to "
                     "address, the intended audience.", 2, 38),
                    ("Style enhances the message through structure and "
                     "techniques appropriate to the genre; the writing is "
                     "impactful and leaves an impression.", 2, 38),
                ],
            },
        },
    },
}


def build_rows() -> list[dict]:
    rows: list[dict] = []

    for q_num, q_data in QUESTIONS.items():
        running_total = 0
        # Keyed by (question_part, part_occurrence) -- NOT by the dict's
        # part_key -- so that two dict entries mapping to the same real
        # question_part (Question 2(c)'s "(c)_features" / "(c)_techniques"
        # split, see the module docstring's CONFIRMED DEFECT note) get
        # CONTINUING point_order values instead of each restarting at 1.
        # Two source rows sharing (question_block_id, question_part,
        # part_occurrence, point_order) would collide in lock_mark_scheme.py's
        # build_point_group_id -- this is what prevents that.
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
                        "question_block_id": f"032-{q_num}", "question_part": question_part,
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
                        "question_block_id": f"032-{q_num}", "question_part": question_part,
                        "part_occurrence": occ, "so_codes": "", "point_text": text,
                        "marks_value": str(marks), "mark_group_id": group_id,
                        "group_max_marks": str(part["group_max_marks"]),
                        "point_order": str(order_counters[order_key]),
                        "profile": part["profile"],
                        "source_page": str(page),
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
        description="Hand-curated Stage 1 extraction for English Paper 032 "
                     "(pages 24-38 of the Mark Schemes bundle) into a "
                     "reviewable CSV."
    )
    ap.add_argument("--dry-run", action="store_true",
                     help="Build rows and print summary but do not write CSV")
    args = ap.parse_args()

    print(f"PDF   : {PDF_PATH}")
    print("Pages : 24-38 (Q1-3)")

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
    total_marks_capped = sum(
        int(r["group_max_marks"]) if r["mark_group_id"] else int(r["marks_value"])
        for r in {r["mark_group_id"] or id(r): r for r in rows}.values()
    )

    print(f"\nTotal rows produced        : {total_rows}")
    print(f"Mapped objective_id        : {mapped} / {total_rows}")
    print(f"needs_manual_entry (Q2c)   : {manual}")
    print(f"Reconciled grand total     : {total_marks_capped} (expected 60)")

    if args.dry_run:
        print("\n[dry-run] CSV not written.")
        return

    reports_root = os.getenv("REPORTS_ROOT")
    if not reports_root:
        sys.exit("ERROR: REPORTS_ROOT not set in .env")

    output_path = Path(reports_root) / "English_paper_032_mark_scheme_review.csv"
    write_csv(rows, output_path)
    print(f"\nCSV written: {output_path}")


if __name__ == "__main__":
    main()
