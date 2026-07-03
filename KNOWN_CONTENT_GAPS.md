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

### POB specimen mark scheme — 108 deferred rows (`needs_manual_entry=1`)

File: `Principles_of_Business_paper_02_mark_scheme_review.csv`

These rows were verified against the source PDF during the original Stage 2
review (`verified=1`, all 182 rows) but classified `needs_manual_entry=1`
because their content is bundled — multiple distinct mark points combined
into one oversized answer that needs to be split into separate gradeable
rows before it can be locked. This is a different defect from
Information_Technology's deferred rows (which were LLM over-extraction
beyond a stated mark cap, now resolved) — POB's issue is restructuring, not
over-extraction.

This session, the DELETE-scope bug in `lock_mark_scheme.py` (scoped by
subject rather than by pipeline) was fixed — it would otherwise have
destroyed the 2447 existing worked-solution mark points from
`ingest_solutions.py` on POB's first lock. POB's 64 clean, non-bundled rows
were locked successfully after the fix. The 108 bundled rows were not
revisited and remain `needs_manual_entry=1`, unlocked.

Separately, 4 rows (market structures — Perfect competition/Monopoly/
Monopolistic competition/Oligopoly) are `excluded_reason` rows, already
documented above and already resolved this session — not part of this gap.

**Resolution path:** split each bundled answer into its individual mark
points (splitting task, not a cap-scoping fix), then promote and re-lock.
