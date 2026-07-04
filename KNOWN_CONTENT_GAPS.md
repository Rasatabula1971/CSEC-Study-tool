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
