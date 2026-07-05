# CSEC AI Study Partner — Known Content Gaps

This file tracks confirmed mark-scheme content that could not be mapped to any
existing objective_id in the objectives table for a given subject, after a
real search of the syllabus PDF. These rows are deliberately left unmapped
and excluded from mark_points locking (per lock_mark_scheme.py's Gap 2 gate).

**Why this matters:** an unmapped row is not silently dropped — it correctly
blocks itself from ever reaching mark_points, so nothing here creates a
grading risk. What it DOES mean is these specific concepts have no lesson
coverage and no gradeable content in the current system. This file exists so
Rylee (and Ricky) know exactly what's missing, rather than discovering the
gap the hard way when she needs it for an exam.

Update this file whenever an objective-mapping pass leaves rows unmapped
after a real search (not just an unmatched keyword-search attempt).

---

## Principles_of_Business

### Paper 02 (Specimen, pages 108-120)

**Question 3(a)(i) — "Examples of market structures" (4 rows, 3 marks total)**
- Perfect competition
- Monopoly
- Monopolistic competition
- Oligopoly

**Status:** No objective in the current `objectives` table (Principles_of_Business,
116 objectives) covers market structures / types of competition. Section 6
(Marketing, pages 33-36 of the syllabus PDF) was read in full and does not
mention this topic. This content is standard Economics-syllabus material
(market structures is a core Economics unit) and may be tested on the POB
Paper 02 specimen without being an explicit POB Specific Objective — not
uncommon for CXC exam papers to draw slightly beyond a syllabus's own stated
objectives.

**Not yet checked:** whether another POB syllabus section (outside Section 6)
covers this, or whether it should be cross-referenced to an Economics
objective instead, since Economics' own objectives table may cover market
structures directly.

**Action needed:** decide whether to (a) leave as a known gap and inform
Rylee it's not covered by the study system, (b) search remaining POB syllabus
sections for a plausible objective, or (c) add supplementary content outside
the normal objective-mapped pipeline (e.g. a standalone note) if this is
judged exam-relevant enough to need coverage despite the mapping gap.

---

## Integrated_Science

### Paper 02 (2025 Specimen, pages 163-174) — Question 4(a), Syll. Ref "2.1.9"

**Question 4(a)(i)/(a)(ii)/(a)(iii) — heat/temperature/methods of heat transfer
(8 rows, 8 marks total across the three sub-parts)**
- (a)(i): "Heat is a form of energy" / "Temperature measures how hot an
  object is" (2 marks)
- (a)(ii): "Convection" / "Conduction" / "Radiation" (3 marks)
- (a)(iii): the sea-breeze convection explanation (3 marks)

**Status:** the specimen's own "Syll. Ref." column tags all three sub-parts
`2.1.9`. The currently-locked syllabus (2027-effective, `csec-integrated-
science-syllabus_effectiveforexamsfrom2027.pdf`) has only 4 objectives under
module 2 topic 1 (`INTSCI-2.1.1`-`INTSCI-2.1.4`, all energy-conversion/
respiration-adjacent, none about heat transfer) — `2.1.9` does not exist in
the current numbering. This is the same cross-edition-numbering pattern
documented for Economics' Stage 1 (S.O. codes referencing a pre-restructuring
syllabus edition), not a mapping-pass failure: the 2025 specimen was very
likely built against an older draft/edition of the syllabus whose module 2
topic 1 bundled heat transfer alongside energy, before the current edition
split it out.

**Status: RESOLVED (2026-07-03).** `INTSCI-2.5.1` — "Examine the application
of the methods of heat transfer" — was confirmed by Ricky as an exact
topical match for all three sub-parts (heat vs. temperature, convection/
conduction/radiation, the sea-breeze application) and assigned to all 8 rows
in `Integrated_Science_paper_02_mark_scheme_review.csv` (`so_codes=2.1.9`).
`INTSCI-2.5.2`-`2.5.4` (thermostats, thermometers, temperature regulation in
humans) are the other objectives in that same topic 5 cluster, reinforcing
that "methods of heat transfer" content was moved from topic 2.1 to topic
2.5 in a syllabus restructuring between the specimen's edition and the
currently-locked one. 5 of the 8 rows are eligible for Stage 3 lock; the
other 3 (Q4(a)(iii), the sea-breeze explanation) remain `needs_manual_entry=1`
pending a decision on whether its 3-way clause split is faithful to the
source's holistic "3 marks full/2 partial/1 limited" scoring (see the Stage 2
review note in `MARK_SCHEME_BUILD_PLAN.md`'s Integrated_Science section).

**Extraction note:** a first extraction pass (before this session) used the
default prose parser and silently dropped several real sub-parts entirely
(Q1(a)(iii)/(a)(iv), Q1(b)(i)/(b)(ii), Q2(a)(i)/(a)(iii)) because this PDF's
table layout ("Syll. Ref." column, code-after-label, "Question N" repeating
as page furniture rather than "cont'd"-suffixed) doesn't match the prose
parser's assumptions. A dedicated `parse_mark_scheme_syllref()` tabular
parser was added to `tools/extract_mark_scheme.py` (config:
`"layout": "syllref_table"`) and the CSV was fully re-extracted: all 45 real
sub-parts across Q1-6 now present, every question's marks total verified
against the PDF's own stated "Total" line (Q1=20, Q2=15, Q3=20, Q4=15, Q5=20,
Q6=15 — all match), zero `[REVIEW NEEDED]` rows, zero orphans. Only the 8 rows
above are unmapped.

---

## Principles_of_Accounts

### Paper 02 (Specimen, pages 4-13 of the Mark Schemes bundle) — two candidate mappings pending Ricky's confirmation

**Question 3(d) — "Two types of payment for goods purchased" (6 rows, 2 marks
capped)** — Standing order / PayPal / Cash / Cheques / Direct debit / EFTPOS.

**Question 5(e) — "List 3 essentials of a Co-operative" (9 rows, 1 mark
each)** — members-also-customers, elected board, tax exemption, member
ownership, etc.

**Status:** the content-based keyword matcher (`fill_objective_ids()`'s
two-pass fallback — this mark scheme has no S.O. codes, same as POB) left
both parts unmapped on the automated pass. A direct read of the objectives
table found strong topical candidates that the matcher's keyword-overlap
threshold missed on this short vocabulary:

- Question 3(d) → `POA-11.1` ("list methods of payment")
- Question 5(e) → `POA-9.1` ("identify the essential features of limited
  liability companies, co-operatives and non-profit organisations")

Both were assigned in the CSV as candidate mappings (this was Claude Code's
read, not a subject-matter-verified assignment — per the build plan's
verification protocol, Ricky should confirm both against the syllabus text
during Stage 2 review, same discipline as Integrated_Science's `INTSCI-2.5.1`
resolution above). If confirmed, no further action; if wrong, correct
`mapped_objective_id` directly in the CSV/Excel before Stage 3 lock.

### Page 16 ambiguity — RESOLVED (2026-07-04)

The 19-page Mark Schemes bundle (`Official CXC Principles of Accounts Mark
Schemes and Keys from Syllabus Bundle.pdf`) had one page whose paper
assignment couldn't be determined from text alone. Page 16's header/doc-code
reads `01239020/KMS/SPEC 2017` — Paper 02's own code, matching pages 4-13 —
but its content is bare-numbered items `6.`/`7.`/`8.` (a full Cash Book table,
a one-line expense example, a Trading and P&L account).

**Resolved by cross-checking against the real Paper 032 question paper**
(`Official CXC Principles of Accounts Specimen Papers from Syllabus
Bundle.pdf`, pages 42-49 — the actual case-study exam paper, not the blank
answer-booklet Paper 02 section checked previously). Page 16's content
matches Paper 032's real Questions 6, 7, 8 exactly: the Cash Book figures
match the real transaction list word-for-word (Jan 6 purchases $3,750/$1,900,
Jan 9 sale $360, Jan 14 loan $5,000, etc.), the expense example list (Water/
advertising/taxes) matches the real Q7's expense-naming prompt, and the
Trading & P&L Account's expense figures (Electricity $1,240, Cooking gas
$1,180, Wages $2,720, Transportation $175, Telephone $45) match the real Q8
scenario's stated expenses exactly. Confirmed: page 16's `01239020` doc-code
is a genuine CXC production mislabel (same class of defect as the Economics
`qb6(d)` and Integrated_Science Q4 mislabels) — it belongs to Paper 032, not
Paper 02. Paper 032's Key is pages **15-17, contiguous**, items 1-10, and its
marks sum to exactly 40 (1+2+1+6+1+10+2+13+2+2), matching the real question
paper's own "Total 40 marks" line.

### Paper 032 (items 1-10, pages 15-17) — three items unmapped

**Item 7 — "Name TWO other items of expense" (4 candidate rows, 2 marks
capped)** — Water / Advertising / Taxes / Any other suitable business
expense.

**Item 9 — "State TWO ways to avoid vegetable spoilage" (4 candidate rows, 2
marks capped)** — Buy small quantities / Better storage / Change the
supplier / Change the variety of vegetables.

**Item 10 — "List TWO ways to increase sales" (4 candidate rows, 2 marks
capped)** — Promotions / Advertising / Reduction in price / Change of menu.

**Status:** the content-based keyword matcher left all three unmapped — the
candidate answers are single words/short phrases with too little vocabulary
to match confidently. Unlike Paper 02's two candidate-mapping cases above,
a direct read of the `Principles_of_Accounts` objectives table (106
objectives) found **no plausible match** for items 9 and 10 — searches for
"spoilage," "stock," "market," "promot," and "advertis" all returned zero
objectives. This content (avoiding food spoilage, increasing sales through
promotions) reads as general small-business-operations/marketing material —
arguably closer to Principles_of_Business's syllabus than core Accounting —
rather than an accounting-specific concept. Item 7 is closer to genuine
accounting territory (expense classification for final accounts) but no
objective was found with a strong enough textual match either; `POA-6.11`
("determine the amount of expenses or revenues to be transferred to the
Income Statement") is the nearest topical neighbour but is about amounts,
not identifying additional expense types.

**Resolved (2026-07-04):** left as a known gap, same as the POB market-
structures precedent. All 12 rows across items 7, 9, and 10 were flagged
`excluded_reason='no_matching_objective'` and excluded at Stage 3 lock —
the other 7 items (36 mark_points) locked and are live in the quiz picker.
These three items remain permanently ungraded unless a future syllabus
edition or objective-mapping pass finds a real match.

---

## Economics

*(No gaps recorded yet — Economics' mark scheme audit predates this
tracking file. If any of the 21 fabricated-stem corrections or the Q6
block-realignment work turned up genuinely unmappable content, it should
be backfilled here from that session's history. Otherwise, this section
should be populated as new gaps are found going forward.)*

---

## Mathematics

### Paper 02 (2025 Specimen) Stage 4, session 1 — text-only questions wired

Source: `Official CXC Mathematics Specimen Papers from Syllabus Bundle.pdf`
(pages 33–60, Paper 02). All 21 locked `question_id`s were checked against
this specimen's real question text before stem-wiring. At the time, no
mechanism existed anywhere in this codebase to attach a diagram/image to a
quiz question and display it during a session (checked `schema.sql`, every
`backend/static/*.html` page, and every `app.py` quiz/practice route — the
only image-adjacent feature, `visual_pages`/`/api/visual/{objective_id}`,
is a Gemini-generated Learn-panel teaching visual keyed by `objective_id`,
unrelated to `question_id`/`chunk_id`). 10 question_ids fully self-
contained in text were wired: Q1(a), Q1(b), Q2(a), Q2(b), Q3(a), Q3(b) [the
Venn-diagram numbers, and the "15-x"/"12-x" subset expressions the mark
scheme credits, both follow purely from the stated set sizes — no diagram
lookup needed], Q4(b), Q6(a), Q6(b), Q7(b). The remaining 11 were deferred
pending image support.

### Paper 02 Stage 4, session 2 (2026-07-04) — image support built, 8 more wired

Built `question_images` (migration m024, keyed on `chunk_id`), `GET
/api/question-image/{chunk_id}` (serves the file via `FileResponse`, same
pattern as `visual_pages`), `image_url` added to both `/api/questions` and
`/api/questions/{subject_id}`, and a conditional `<img class="question-
diagram">` in `quiz.html`. Scoped to Mathematics only, not a general
overhaul. Verified end-to-end in a live browser session, not just via the
API: selected Q7(a) and Q1(c) in the actual quiz picker and confirmed the
rendered card shows the diagram image for the former and correctly shows
NO `<img>` element for the latter.

Rechecking the 11 deferred question_ids against real images (not just
text) found the "add an image" fix only cleanly unlocks **7** of them —
the other 4 need something more, or nothing at all:

- **8 wired with a real image**: Q3(c), Q4(a), Q5(b), Q6(c), Q7(a), Q8(a),
  Q9(b) — full-page renders (2.5x) saved under
  `{SSD_ROOT}/08_QUESTION_IMAGES/Mathematics/`. Plus **Q1(c)**, which
  turned out not to need an image at all: rendering the page revealed its
  "diagram" is plain digital-readout digits ("01 March | 03011 | kWh"),
  fully transcribable as text once actually looked at rather than assumed
  to be a real graphic.
- **Still deferred, needs more than an image**: `MATH-qb5(a)v1` (a
  compass-and-straightedge construction — no typed answer can ever
  satisfy it, image or not), `MATH-qb8(b)v1` and `MATH-qb9(a)v1` (each
  bundles a physical drawing/annotation mark into the SAME locked
  question_id as its text-answerable marks — e.g. Q8(b)'s "AK1 – angle
  correctly placed" for indicating a bearing on the diagram — so even
  with the image shown, a perfect written answer to the gradeable parts
  still caps below 100%; fixing this needs re-splitting the mark scheme
  itself at the sub-part level, not more extraction work).

**Real production defect #3, found while sourcing the Q7(a) image (not
before):** the diagram places point P exactly on the gridline (4, -1)
(confirmed via a tight zoomed render against the plotted line segments),
but the already-locked mark scheme's own answer states `OP = (3, -1)`. Q
and R both check out exactly against the mark scheme — only P is off.
Ricky confirmed: show the diagram as printed rather than omit or alter it.
This is NOT treated as newly risky for automated grading: `grade.py`'s
`_build_user_message` shows the grading model only the student's answer
and each mark point's bare `point_text` (e.g. `"CAO"`) — never the
question stem, the diagram, or the mark scheme's stated value — so
CAO-style grading is already coherence-based rather than exact-match for
every subject's every question, not something this specific mismatch
makes newly unreliable. Logged here for a future manual review pass, not
acted on further.

**Real, non-hypothetical bug found and fixed while wiring the images:**
Mathematics' specimen `documents` row (reused from an earlier, unrelated
generic ingestion pass) had `paper=NULL`/`year=NULL`. Unlike the same gap
on Principles_of_Accounts (cosmetic there — nothing depended on it), here
it silently broke the quiz page entirely: `GET /api/filters` requires
`d.paper IS NOT NULL`, so the Paper dropdown never populated and no
Mathematics question was reachable through the UI, even though all 18
were correctly locked and independently queryable via SQL. Fixed by
backfilling `paper='Specimen Paper 02'`, `year=2025` on the existing row,
and by making `tools/lock_math_specimen_stems.py`'s
`_ensure_specimen_doc_id()` self-healing (backfills on every run if either
field is still NULL) so this can't silently regress or recur unnoticed.

### Paper 02 (2025 Specimen) — three confirmed CXC production defects

Found by direct comparison against the rendered specimen page images
during Stage 4, not extraction artifacts. (Defect #3, the Q7(a) point-P
mismatch, is written up in full in the "session 2" section above — listed
here for a single index of all three.)

- **Question 1(a)** prints `(3.29)² – 5.5` in the question paper, but the
  already-locked mark scheme's own worked answer (3589.7 = 3.5897×10³)
  only works with `(32.9)²` — confirmed by computing both (3.29² gives
  ≈17.7, nothing like the mark scheme's answer). A genuine digit
  transposition in the source PDF, same class of defect as Economics'
  `qb6(d)` mislabel and Integrated_Science's Q4 mislabel. Ricky confirmed:
  use 32.9 (matching the mark scheme) in the wired stem, so the question
  is actually gradeable.
- **Question 3**'s own printed caption says "Total 9 marks," but summing
  its own listed part-marks gives 12 (1+1+1+2+2+1+1+3), exactly matching
  the mark scheme's own printed grand total for Q3 (`3,6,3,12` on page
  10). The caption itself is stale/wrong in the source PDF — does not
  affect any gradeable content (it's not something a student answers),
  so noted here for completeness only, not acted on further.
- **Question 7(a)** prints point P exactly on the gridline (4, -1), but
  the mark scheme's own answer states `OP = (3, -1)`. See "session 2"
  above for the full writeup and the grading-impact analysis.

### Paper 032 (SBA-alternative, pages 25–36 of the Mark Schemes bundle) — deferred

Tried against the same `math_profile` layout Paper 02 uses (2026-07-04)
and got partway there. Two real, general parser bugs were found and fixed
along the way (kept — verified not to affect Paper 02's already-locked
89 rows / 90 marks):

- Paper 032's first sub-part sometimes combines the letter and its roman
  numeral on ONE line (`"(a) (i)"`) rather than Paper 02's convention of
  always splitting them onto separate lines — this silently produced ZERO
  segments for Questions 2 and 3 (their part-tracking state, `cur_part`,
  never left `None` after the "Question N" reset, since `"(a) (i)"`
  didn't match the exact bare-letter shape the parser required).
- An annotation's dash-description can itself word-wrap across further
  physical lines confined to a narrow right-margin table column
  (confirmed on Question 2(b)(ii), page 30: `"AK1 – both"` / `"tallies"`
  / `"correct"` are three physical lines of ONE annotation, interleaved
  in extraction order with unrelated table-header text at other
  x-positions). Fixed with an x0-proximity lookahead, gated to `x0 > 300`
  after an unconditional version produced a false merge: Question 1(a)'s
  `"CK1 – title given somewhat clear and suitable"` (x0=133.7) sits only
  1.2pt from an unrelated bullet fragment two answer-components later
  (x0=134.9) — ordinary left-margin footnote lists and ordinary
  left-margin prose share the same x-range, so x0 alone can't
  distinguish them there; the one confirmed wrapping case is specifically
  a narrow right-hand table column.

Even with both fixes, extraction only reconciled **30 of Paper 032's true
~60 marks** (Question 1: 16/20, Question 2: 5/20, Question 3: 9/20,
cross-checked against each question's own printed grand total). The
remaining gaps are format variants that appear nowhere in Paper 02 and
would each need their own bespoke handling:

- Bare mark statements with **no CK/AK/R profile code at all** — e.g.
  Question 1(e)'s `"Reasonable recommendation made including the points
  outlined above – 2 marks"`.
- Multi-paragraph cloze/fill-in-the-blank exercises with the answer
  values interleaved inline mid-paragraph (Question 2(d)'s temperature
  data-interpretation exercise).
- A pie-chart/bar-graph criteria format not seen in any Paper 02 question
  (Questions 2(c), 3(c), 3(e)).

**Deferred, not pursued further.** Paper 032 is CXC's alternative-to-SBA
paper — the mark scheme grades ONE exemplar solution to an open-ended
student research project (a chosen title, a chosen data-collection
method, then analysis of self-collected data), not a fixed question every
student answers identically, unlike Paper 02. Given the escalating,
genuinely novel parsing work each additional format variant would need,
Ricky confirmed stopping here rather than continuing — the same
treatment Principles_of_Business's Paper 032 already received (left
entirely unextracted). `tools/mark_scheme_page_ranges.json`'s Mathematics
entry deliberately leaves `paper_032` without a `"layout"` key so it
doesn't look complete to a future session revisiting this.

---

## English

### Paper 032 (pages 24-38 of the Mark Schemes bundle) — Stage 2 complete; one genuine content gap found

**Stage 2 (verify) complete (2026-07-04).** Objective mapping redone by
hand (the content-based keyword fallback only cleared 16/75 — English's
syllabus objectives are generic skill statements, e.g. "trace the
development of main and subordinate ideas," that share essentially no
vocabulary with concrete exam content about a specific topic like single
fathers or volcanic eruptions, so pure keyword overlap is structurally
weak for this subject regardless of scoping). 49/75 rows now mapped by
content judgment; 20 remain `needs_manual_entry=1` (the Question 2(c)
reconciliation, unaffected by this pass).

**Genuine content gap found — Question 2(a), oral-presentation
guidelines (6 rows, "any 3 of 6," 3 marks).** All six candidate
guidelines (vocal behaviours, avoiding monotone, physical behaviours/
dressing, gestures/posture/facial expressions, eye contact, time
management) describe ORAL DELIVERY technique — a skill genuinely absent
from English's syllabus objectives, which cover reading comprehension
and written/literary composition but have no objective about spoken
presentation delivery. Searched all 76 objectives directly; none is a
plausible match (same standard as the POB market-structures and POA
items-7/9/10 precedents). Flagged `excluded_reason='no_matching_objective'`
on all 6 rows so Stage 3 locking can proceed for the rest of the paper
without being blocked by Rule 1 — this 3-mark component of Question 2
remains permanently ungraded by this system unless a future syllabus
edition adds a relevant objective. (Question 2(c)'s features/techniques
rows describe similar oral/presentation-delivery content but are already
excluded from locking via `needs_manual_entry=1`, so no additional action
was needed there.)

All Stage 3 pre-lock checks now pass: 0 blocking rows, 0 null source
pages, 0 unmapped-eligible rows, 0 `point_group_id` collisions. 49
eligible rows verified and ready to lock; 6 excluded (this gap); 20
deferred (Question 2(c)).

**Stage 3 (lock) complete (2026-07-04).** `tools/lock_mark_scheme.py
--subject English --paper paper_032` locked **49 mark_points**. The 6
excluded rows (this gap) and 20 deferred rows (Question 2(c)) correctly
stayed out of `mark_points`.

Extracted via a hand-curated script, `tools/extract_english_paper032.py`
(not the generic `extract_mark_scheme.py` dispatcher — a dry-run against
it first produced nonsense part-labels, e.g. `Q1g8(a)g2`, confirming this
document's rubric-prose/dual-column shape doesn't fit that tool's
assumptions; see `MARK_SCHEME_BUILD_PLAN.md`'s "English" section for the
full writeup, including why Paper 02, pages 4-22, was NOT attempted —
its holistic band-descriptor essay rubric is a different, harder problem).

- **Question 2(c) marks total.** The body text prints `"3 + 3 = (6
  marks)"` for part (c) with no profile label attached. But Question 2's
  own printed `"Total 15 marks"` line only reconciles as
  2(a)=3 + 2(b)=3 + 2(c)=9 (not 6) — and the document's own "Profile Marks
  Summary" table (page 38) independently confirms this: row `2c` lists
  Profile 2 = `06` AND Profile 3 = `03`, i.e. 9 marks, not 6. A THIRD,
  fully independent check agrees: the table's grand `Total` row is
  `[60, 15, 21, 24]` (doc-wide 60 marks, split Profile-1=15 /
  Profile-2=21 / Profile-3=24) — Profile 2's total (21) only reconciles as
  1c(6) + 2b(3) + 2c(6) + Q3(6), and Profile 3's total (24) only
  reconciles as 1b(3) + 2c(3) + Q3(18); both require 2(c) = 9. Three
  independent reconciliations agreeing on 9 against one outlier inline
  "(6 marks)" is the same class of confirmed CXC production defect
  already logged for Economics (`qb6(d)`), Integrated_Science (Q4),
  Principles_of_Accounts (page 16) and Mathematics (Q1(a)'s `(3.29)²`
  typo). **Used here: 9 marks, split 6 (Profile 2 — "group/individual
  features," any 6 of 12 candidate bullets) + 3 (Profile 3 —
  "techniques," any 3 of 8 candidate bullets).** All 20 of Question 2(c)'s
  rows are flagged `needs_manual_entry=1` specifically so Ricky's Stage 2
  pass re-confirms this reconciliation rather than inheriting it silently.
- **Objective mapping is thin.** English has no S.O. codes in this mark
  scheme (same as POB/POA/Mathematics), so mapping falls back to the
  content-based keyword matcher — it only cleared 16 of 75 rows on the
  first pass. This is expected, not a defect: English's syllabus
  objectives are organised by Module + skill-profile (Understanding/
  Analysing/Evaluating and Creating), and this paper's own three named
  Profiles map naturally to that skill-profile axis but not to any single
  topic/module — the remaining 59 rows need Ricky's manual assignment in
  Stage 2, the same as several other subjects' initial passes.
- **Total marks reconcile exactly** with the reconciled 2(c) value: Q1=15,
  Q2=15, Q3=30, doc-wide 60 — matching the source's own printed totals at
  every checkpoint.

### Paper 02 (pages 4-22 of the Mark Schemes bundle) — 102 of 120 marks are structurally not auto-gradeable yet

Extracted via `tools/extract_english_paper02.py`. All three modules
follow the same shape: a 10-mark short-answer question (Q1/Q3/Q6) that
decomposes cleanly into atomic content, plus a 30-mark essay-writing
question (Q2, Q4/5, Q7) marked entirely by holistic, banded rubric
criteria.

- **18 marks (Q1/Q3/Q6's content-recall parts) are genuinely
  auto-gradeable** and extracted as real mark_point candidates — same
  quality bar as Paper 032.
- **102 marks (all of Q2, Q4/5, Q7, plus the "Use of Language" band in
  each of Q1/Q3/Q6) are NOT atomic and are NOT force-fit into the
  boolean `GRADING_SCHEMA`.** These are holistic quality judgments —
  e.g. Q4/5's "Content and Relevance of Story" criterion is scored on a
  6-band scale from 0 to 16 with a multi-sentence quality descriptor per
  band, not a checklist of independent facts. Inventing fake atomic
  sub-points to force a boolean fit would misrepresent how CXC actually
  scores essay writing. Every one of these criteria is captured as one
  row, `needs_manual_entry=1`, with `marks_value` set to its maximum and
  `point_text` summarizing the band scale — nothing is silently dropped,
  but none of it can reach `mark_points` (and therefore automated
  grading) until either a banded-scoring schema extension is designed,
  or these questions are graded by a human teacher directly from the
  row's content.
- This is a genuinely different limitation from the "tiered exclusivity"
  rows logged elsewhere (a handful of mutually-exclusive rows within an
  otherwise-normal bulleted scheme) — here the ENTIRE essay-writing
  question is holistic, by design, because CXC grades English
  composition on quality bands, not itemized facts. No CXC production
  defect was found in Paper 02 (unlike Paper 032's Question 2(c)) — every
  question's rows sum to its own printed "Module Total 40 marks" exactly
  (Q1=10, Q2=30, Q3=10, Q4/5=30, Q6=10, Q7=30 → 120).
- Question 6's second part is printed as "(c)" in the source with no
  "(b)" appearing anywhere in that question — cosmetic only (doesn't
  affect marks or mapping), same class of production label-numbering
  slip as other subjects' confirmed defects, noted for completeness.

**Stage 2 (verify) and Stage 3 (lock) complete (2026-07-04).** All 33
rows mapped by hand using the document's own Module + Profile structure
(100% mapped, no gaps for this paper). `tools/lock_mark_scheme.py
--subject English --paper paper_02` locked **15 mark_points** — the 18
holistic rows correctly stayed out of `mark_points` (deferred, not
excluded — they remain visible in the review CSV for a future
banded-scoring decision).

---

## Other subjects

Not yet reached. Add a new `##` section per subject as their mark scheme
pipelines progress to the objective-mapping stage.

---

## Mark Scheme Pipeline Notes

### POB specimen mark scheme — RESOLVED (was: 108 deferred rows)

File: `Principles_of_Business_paper_02_mark_scheme_review.csv`

**Status: fully resolved.** All 182 rows now fall into one of the four
canonical classification states, zero rows remain `needs_manual_entry=1`,
and **168 specimen mark points are locked** (alongside the 2447 pre-existing
worked-solution mark points from `ingest_solutions.py`, which the DELETE-
scope fix below protected — total POB `mark_points` = 2615).

The original "108 bundled rows, needs splitting" characterization (recorded
here earlier this session) turned out to be **wrong for most of the set**
once each row's actual content was audited against its `group_max_marks`
cap rather than assumed from the generic `needs_manual_entry` definition.
The real breakdown:

- **93 rows** were genuinely fine as-is — the CXC "any N of M items, X marks
  total" pattern (list several valid answer candidates, `group_max_marks`
  caps the awarded total at grading runtime regardless of how many rows
  match). No splitting needed; promoted and locked directly.
- **11 rows** (`5(a)(i)-g1`'s 6 content rows + `5(a)(ii)`'s 5 rows) had a
  genuine content-fidelity defect: `point_text` was truncated mid-sentence
  (e.g. `"Setting up schools to provide specialized training, for"`) —
  confirmed via `repr()`, not a display artifact. Fixed by re-transcribing
  the complete text from the source PDF, then promoted and locked.
- **4 rows** (`5(a)(i)-g1`, point_order 16–19) were rubric-instruction
  fragments mis-captured as content — verbatim matches to the extraction
  module's own documented failure-mode examples ("Describing two measures,
  each", "Identifying measure,", "Elaborating,", plus an arithmetic-echo
  residue "(2 x 2) = ()"). Reclassified `excluded_reason=
  'rubric_instruction_fragment'` (not `parser_artifact=1` — the codebase
  enforces those two fields as mutually exclusive on one row).
- **1 structural bug found and fixed along the way:** a pre-existing group,
  `4(c)(i)-g4`, restarted its `point_order` counter at 1 instead of
  continuing the same part's running sequence (1–9 across `g1`/`g2`/`g3`),
  producing a `mark_point_id` collision the moment both groups became
  eligible simultaneously. Renumbered to continue the sequence (10–15),
  per the extraction module's own documented continuous-counter invariant.
  This was latent in the CSV before this session and had simply never
  surfaced, since the two colliding groups had never both been eligible at
  the same time until now.

Also fixed this session: the DELETE-scope bug in `lock_mark_scheme.py`
(scoped by subject rather than by pipeline) — it would otherwise have
destroyed the 2447 existing worked-solution mark points on POB's first lock.
Now scoped to `doc_id IS NULL`, which only ever matches rows this pipeline
itself wrote.

Final classification counts: 168 locked (`verified=1`, no other flags),
6 `parser_artifact=1` (pre-existing, unrelated to this pass), 8
`excluded_reason` set (4 market structures, documented above + 4 rubric-
instruction-fragment, this pass), 0 `needs_manual_entry=1`.

---

## Excluded Paper Sections

### Information_Technology — Paper 032 (Practical) excluded

Pages 10–16 of the IT mark scheme PDF contain the Paper 032 specimen mark
scheme. This paper requires students to complete computer-based tasks
(typing, database construction, logo placement, pseudocode writing) graded
by task-completion rubrics rather than knowledge point matching. The
system's grading contract (boolean per mark point, text answer vs stored
mark_point row) cannot evaluate file submissions or visual task completion.

Paper 032 is permanently excluded from the mark scheme pipeline.

The algorithm/pseudocode questions on pages 14–16 overlap with IT-7.x
objectives already covered by Paper 02's 89 locked mark points (confirmed:
`IT-7.2` and `IT-7.6` are both among the 17 objectives with locked Paper 02
mark points) — no coverage gap results from this exclusion. Paper 032's
other sections (Q1 word processing, Q2 spreadsheet, Q3 database, Q4
web/hyperlinks) also correspond to objectives already represented in Paper
02's locked set (`IT-5.4`/`IT-5.6` spreadsheet, `IT-6.3`/`IT-6.4` database,
`IT-4.11` hyperlinks) — the topical ground is covered even though Paper
032's practical, file-based assessment mode itself cannot be replicated by
this system.

`mark_scheme_page_ranges.json` retains the page range entry for reference
only.
