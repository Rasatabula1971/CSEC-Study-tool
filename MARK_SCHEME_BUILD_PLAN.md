# CSEC AI Study Partner — Mark Scheme Extraction Build Plan

**Goal:** Give Rylee real, official-CXC grading on Paper 2 past-paper questions across all 7 subjects, so when she answers a question she gets pointed feedback on what she missed — not just "answer key not available."

**Source:** The CXC syllabus PDFs themselves embed the official specimen Paper 2 mark scheme (confirmed for Economics, pages 90–128 of `csec-economics-syllabus-revised-2017.pdf`). The format is structured per-part, with explicit mark allocations and Specific Objective (S.O.) references that map directly to existing `objective_id` values in the database.

**Why not CXC Subject Reports:** Reports contain examiner narrative commentary on exemplar responses, but the exemplars themselves are embedded as scanned images PyMuPDF cannot read, and the prose around them describes what good answers did rather than stating the actual mark points. Workable as a fallback but materially lower quality than the syllabus-embedded mark scheme. Deferred to Stage 3, possibly never needed.

---

## Design rules (extend, don't break, CLAUDE.md's existing rules)

- **Rule 1 still holds:** every mark point must resolve to a real `objectives.objective_id`. No exception for syllabus-bundle-derived points.
- **Rule 2 still holds:** the LLM does not decide grading. It can help during *extraction* (turning ambiguous prose into discrete mark points where formatting is unclear), but the grading runtime continues to use the existing schema-constrained boolean point-matching against the stored `mark_points` rows. The new build only adds rows; it does not change how grading runs against them.
- **Subject-matter verification standard (per memory):** Ricky cannot verify whether an extracted mark point is *correct* CXC content. Every extracted mark scheme must be reviewed against the source PDF before being marked `verified = 1` and made available to the quiz, the same discipline used for syllabus locks.

---

## What's already in place vs. what gets added

**Already in the schema:**
- `mark_points` table — `mark_point_id`, `objective_id`, `question_id`, `doc_id`, `point_text`, `marks_value`, `point_order`
- `chunks.question_num` column (often NULL on existing past-paper chunks — see Stage 0 fix)
- Existing grading flow (`grade.py` → schema-constrained boolean per mark point → Python `compute_score()`)

**What this build adds:**
- A parser that reads the embedded mark scheme pages from syllabus PDFs
- A reviewable interim CSV per subject so Ricky can verify before locking
- A lock script that promotes verified mark points into the `mark_points` table
- A quiz-picker query change so past-paper questions with verified mark schemes become gradeable

**What this build does NOT touch:**
- `grade.py` itself (already correct — once `mark_points` rows exist, grading just works)
- The Leitner scheduler (already correct — weakness writes are downstream of grading)
- Any other subject's lessons, retrieval, or visual pages

---

## Pipeline (per subject)

Mirrors the existing 3-gate model (syllabus → ingestion → lessons), so the same sequencing discipline applies:

```
GATE 1: extract        — parse syllabus PDF, produce reviewable CSV
GATE 2: verify         — Ricky reviews CSV against source PDF, corrects errors
GATE 3: lock           — verified CSV writes rows into mark_points; syllabus-bundle source marked as verified for that subject
GATE 4: wire           — quiz picker query updated to include questions backed by verified mark schemes
```

No subject gets quiz grading enabled until all four gates pass for that subject.

---

## Verification protocol — preconditions for advancing between stages

This section exists because the Economics build went through eight rounds of after-the-fact correction — each one finding a real problem the previous stage had declared "complete." The pattern was not random. Every layer verified the layer above it through internal-consistency checks (row counts reconcile, orphan tallies hit zero, tests pass) without ever comparing the data to its literal source. Internal consistency is necessary but does not demonstrate correctness — it demonstrates that whatever errors exist are applied uniformly. The protocol below is what catches the errors themselves, not just their distribution.

Three rules govern stage advancement. Every subject's pipeline must satisfy all three at every stage boundary before the next stage begins. These are preconditions, not best-effort guidelines. A stage that has not satisfied them is not complete, regardless of what its tally says.

**Rule 1 — Schema-level checks and content-level checks are independent and both must pass.**

Internal-consistency checks (row counts, orphan tallies, sum reconciliations, unit tests) confirm that the data is sorted, classified, and counted correctly relative to itself. They do not confirm that the data matches the real source. A separate content check must be performed before each stage is declared complete: a random sample of N rows from the just-completed stage, where N is at least 5 and at least 2% of the affected row set, is displayed side-by-side with the corresponding literal page content of the source PDF. The check is performed by the human reviewer (the builder), not by Claude Code or any LLM, and the comparison is character-for-character against the PDF page, not against a summary or paraphrase of it. Discrepancies — even small ones — are treated as evidence that the rest of the stage's output may share the same defect, and trigger a wider audit before advancing.

Cost: roughly one minute per row. Five rows takes five minutes. The Economics build cost approximately six hours of redo work that would have been prevented by twenty minutes of sampled content checks spread across the preceding stages. The asymmetry is the point.

This rule applies even when the data was generated by a process that has worked correctly on a previous subject. Each subject's source PDFs have different structures, different conventions, and different failure modes; one subject's clean pipeline run is not evidence that the next subject's will produce clean output.

**Rule 2 — No row may exist whose source cannot be cited.**

Every row written to chunks, mark_points, or any table whose contents are served to the student or used in grading must carry a non-null source_page (or equivalent traceability field) referencing a specific page of a specific ingested document. Rows whose source_page is NULL, whose source cannot be located in any ingested document, or whose content was generated by inference, paraphrase, reconstruction, or LLM-assisted plausibility-matching against other rows are forbidden. The lock script, the ingest pipeline, and the quiz picker must each reject such rows at write time and at read time — not warn, reject.

The Economics qb1-qb6 stem fabrication (21 chunks written from inferred question text, with source_page = NULL on every one, live in the quiz picker before being caught) is the specific failure this rule prevents. The check is structural and runs without human intervention; it requires only that the relevant write paths assert the source_page is populated and the relevant read paths skip rows where it is not. Implementation cost is single-digit lines per affected script.

This rule does not preclude the use of LLM extraction during Stage 1's mark-point parsing — that use is constrained, schema-bounded, and produces rows whose source_page is the page the LLM was asked to read. It precludes using an LLM to generate content for a row whose corresponding source page does not contain that content.

**Rule 3 — Block-boundary sanity check is a Stage 1 exit gate, not a discovery made later.**

After every Stage 1 extraction completes, before any Stage 2 review work begins, an automated check runs: for each question_block_id in the produced CSV, report whether all rows with that block_id come from contiguous source pages (gap ≤ 1 page between consecutive page values when sorted). Any block_id whose rows span non-contiguous pages — for example pages 90, 95, 100, 107, 114 all sharing block_id=7 — is reported as a parser overrun candidate and Stage 1 does not exit until each such block is either re-extracted with corrected boundary detection or explicitly accepted as a known multi-document block with documented reason.

The Economics build absorbed three separate documents into block 7 (the 2016 Q6 mark scheme on page 97, exam booklet boilerplate on pages 98-105, the 2005 specimen question paper on pages 107-111, the 2006 Paper 03/2 content on pages 114-116) and the resulting structural mislabeling was not detected until Stage 4 stem ingestion six stages later, by which point ~316 mark_points rows had been written under wrong block identifiers and the fanout/lock/contamination work all had to be re-evaluated against the corrected block structure. The check that would have surfaced this on day one is two queries: GROUP BY question_block_id, then check max(page) - min(page) against COUNT(DISTINCT page) for each group.

This rule extends naturally to subjects whose mark schemes are interleaved with question papers in the same PDF, which is most of them. The contiguous-page heuristic catches the common parser failure mode (running past a document boundary) without requiring the extractor to understand what a document boundary is.

These three rules apply retroactively to subjects already in progress. The Economics build's current state must be audited against Rules 1, 2, and 3 before continuing — the audit is part of the remaining Economics work queue, not a separate task. Subsequent subjects (Mathematics, Principles of Accounts, Integrated Science, Information Technology, English, and any others) must satisfy all three rules at every stage boundary from their first extraction onward. Per-subject status tables in this document should add a column showing each rule's verification status per stage, so the audit state is visible at a glance and cannot be lost between sessions.

---

## Stage 0 — Prerequisite: `question_num` backfill (one-time, all subjects)

**Problem:** `chunks.question_num` is NULL for most past-paper chunks because `ingest.py`'s generic chunker doesn't reliably parse question boundaries. Without `question_num` populated, the quiz picker can't join past-paper questions to mark scheme rows.

**Fix:**

1. Create `tools/backfill_question_num.py`:
   - Iterates `documents` where `content_type = 'past_paper'`
   - Re-opens each PDF with PyMuPDF
   - For each chunk belonging to that doc, finds which page the chunk text appears on, then searches that page for the nearest `Question \d+` header above the chunk start
   - Also extracts the part label `(a)`, `(a)(i)`, `(b)`, etc. when present and stores as a separate `chunks.question_part` column (add this column via a new migration)
   - Updates `chunks.question_num` and `chunks.question_part` in place. Idempotent — re-runs are safe.
   - Outputs a CSV of any chunk where the question/part could not be determined, for manual review.

2. Migration `m020_chunks_question_part.sql`:
   ```sql
   ALTER TABLE chunks ADD COLUMN question_part TEXT;
   ```

3. Test in `tests/test_backfill_question_num.py`:
   - Mocked PyMuPDF returning known page text patterns
   - Asserts a chunk on a page containing "Question 3" is assigned `question_num = '3'`
   - Asserts a chunk near "(b)(ii)" is assigned `question_part = '(b)(ii)'`
   - Asserts an unmatched chunk goes to the review CSV, not silently set to NULL

This stage runs once across all 7 subjects and is shared infrastructure for everything that follows.

---

## Stage 1 — Extract (Economics first, all subjects after)

**Goal:** Read the syllabus PDF's embedded mark scheme pages, produce a reviewable CSV. Write nothing to `mark_points` yet.

### Step 1.1 — Identify mark scheme pages per subject

For each subject, the syllabus PDF embeds its specimen mark scheme on a specific page range. Economics is confirmed at pages 90–128. The other six need confirmation by inspection — they are not guaranteed to follow the exact same layout.

Create `tools/locate_mark_scheme_pages.py`:
- Takes a syllabus PDF path
- Scans page-by-page for the marker `Keys and Mark Scheme` (or close variants: `Mark Scheme`, `Keys / Mark Scheme`)
- Returns the page range from the first marker to the next major section header (e.g. `Recommended Readings`, end of PDF, or an explicit `End of Mark Scheme` marker)
- Prints the detected range and the first 200 chars of each page in the range for visual confirmation
- Outputs to console only — does not write anything yet

Run this script once per subject. Record the confirmed page range for each in `tools/mark_scheme_page_ranges.json`:
```json
{
  "Economics":              {"pdf": "...csec-economics-syllabus-revised-2017.pdf", "pages": [90, 128]},
  "Principles_of_Business": {"pdf": "...",                                          "pages": [null, null]},
  "Mathematics":            {"pdf": "...",                                          "pages": [null, null]},
  ...
}
```

Subjects whose syllabus PDF does NOT embed a mark scheme fall back to Stage 3 (Subject Reports). Record those explicitly with a `"source": "subject_reports_pending"` note.

#### Document structure within the page range

A single detected page range can contain **multiple distinct embedded documents**, not one continuous mark scheme. The structural parser treats "Question N" headers as continuous across page boundaries, so a single inflated `question_block_id` can silently span multiple unrelated source documents within the same page range — and absorb non-mark-scheme content (exam cover instructions, calculator notices, booklet formatting rules) as if it were gradeable mark-scheme text.

For Economics (pages 90–128), the actual internal structure was:

| Pages | Content |
|---|---|
| 90–97 | Specimen 1 mark scheme (Q1–Q6) |
| 98–105 | Paper 03/2 question + answer booklet (unrelated assessment type) |
| 106–116 | Contains genuine mark-scheme content from multiple embedded specimen papers, not questions-only as originally assumed here — manual Stage 2 review verified pages 107–111 alone hold 79 real, verified mark points across multiple repeated Q6 occurrences (Section B essay alternatives) |
| 117–126 | 2005 specimen mark scheme (Q1–Q8) |
| 127–128 | Duplicate of Paper 03/2 mark scheme |

None of these internal boundaries were detected automatically. The parser produced a single continuous extraction with `question_block_id` counting all "Question N" headers in order across all five embedded documents, binding mark points from the 2005 specimen (blocks 8–15) to the same per-question accounting as Specimen 1 (blocks 1–6). This produced `ECON-6.9` with 116 mark points — nearly half the entire Economics extraction — for a single objective.

**Required checklist item for every subject:** after running `locate_mark_scheme_pages.py` and **before** running `extract_mark_scheme.py`:

1. Open the PDF and skim the full detected page range visually.
2. Look for document-boundary markers: paper codes (e.g. `01216032`), differing header/footer conventions, a gap where question numbering restarts from 1, or a change in layout style.
3. For each distinct embedded document found, decide **before extraction** whether it belongs in this subject's mark scheme lock or should be excluded by `excluded_reason`.

Do not wait until Stage 2 review to discover a structural overrun — by then, the extractor has generated rows bound to incorrect `question_block_id` ranges, and the per-row cleanup (setting `excluded_reason` on ~60 rows per embedded document) is significantly more work than a 5-minute pre-extraction skim.

#### `question_block_id` is a parsing artifact, not a content identifier (confirmed on Economics, 2026-07-01)

Even after the block-boundary contiguity check (Rule 3) passes and a subject's blocks look internally consistent, `question_block_id` is still only a counter over "Question N" headers encountered during structural parsing — it is not, by itself, evidence of which real CXC question (or part) a mark-scheme section actually answers. The Economics stem-locking work (`tools/lock_econ_specimen_stems.py`) surfaced a case the earlier block-realignment fix (`tools/fix_econ_q6_block_realignment.py`) had not fully resolved: a chunk had been inserted under the id `ECON-qb6(d)v1-stem` on the assumption (from block-ordering / page-proximity at extraction time) that it belonged to Question 6(d), when cross-checking against the real question-paper text (extracted separately by `tools/ingest_econ_specimen_questions.py`) showed it was actually Question 5(d) content. The id was corrected by rename, not by re-deriving it from the block structure again.

**Lesson for every subject, not just Economics:** block-id/page-proximity/ordering assumptions made at parse time are a starting hypothesis, not a verified fact. Before locking, cross-check mark-scheme content against the literal question-paper prompt text for the same question/part — the same discipline the Verification protocol's Rule 1 (content-level sampling against the source PDF) already requires, applied specifically to the block→question mapping itself. Whoever runs Stage 1 extraction on the next subject (Principles_of_Accounts, Mathematics, etc.) should expect this failure mode and budget time for it, not treat a passing block-boundary check as confirmation that block-to-question assignment is correct.

### Step 1.2 — Parse mark scheme structure

Create `tools/extract_mark_scheme.py`:

Input: a syllabus PDF + page range from `mark_scheme_page_ranges.json`
Output: a CSV at `04_REPORTS/{subject}_mark_scheme_review.csv` with these columns:

```
question_num   — "1", "2", "3", "4", "5"
question_part  — "(a)(i)", "(a)(ii)", "(b)", "(c)", "(d)", etc.
so_codes       — "1.6,1.8" (the S.O. references from the question header)
point_text     — the mark-point statement, plain text
marks_value    — integer (1, 2, 3, etc. — parsed from "1 mark", "2 marks", etc.)
point_order    — integer position within (question_num, question_part)
profile        — "KC" | "IA" | "APP" if present, else NULL
source_page    — the PDF page number this point came from
raw_excerpt    — the surrounding 200 chars of source text, for review
verified       — 0 (default; Ricky flips to 1 after manual review)
```

Parsing approach, in this order — try each, fall back to the next if the format diverges:

1. **Structural parse first** (deterministic, no LLM). For the Economics format documented in the diagnostic report:
   - `Question \d+` and `S.O: [\d.,\s]+` headers split the document into per-question sections.
   - `\([a-z]\)(\([ivx]+\))?` patterns identify parts and sub-parts.
   - Lines ending in `\d+ marks?` are mark allocations.
   - Bullet points (`•` or `-` or `\d+\.`) within a part are individual mark points.
   - Numeric answers like `"0 tons of sugar  1 mark"` are single mark points.

2. **LLM-assisted parse fallback** for sections where the structural parser yields fewer than expected mark points (e.g. a question allocating 6 marks but only 1 bullet detected). Use the existing pattern from `backend/db/extract_prose_markpoints.py` — send the section text to `ollama_chat` (or `gemini` if `CLOUD_MODE=1`) with a schema-constrained request to enumerate the mark points. The LLM **assists extraction only** — every output still goes into the CSV for manual review, never directly into `mark_points`.

3. **Flagged-for-review** if neither approach yields mark points equal to the question's total marks. Write a row with `point_text = "[REVIEW NEEDED: section parsed only N of M marks]"` so it surfaces in the CSV rather than silently dropping content.

#### mark_point_id formula — confirmed via Economics

The originally planned formula `{subject_prefix}-{objective_num}-q{question_num}{question_part}-mp{point_order}` produces collisions in two cases discovered during Economics extraction:

**(a) Same question_num reused across multiple embedded documents.** When a page range contains more than one specimen paper (see §1.1 above), "Question 1" appears once per document. Using `question_num` alone, all "Q1(a)(i) mp1" rows across documents share the same key regardless of source document.

**(b) Same part label repeated within one block.** CXC Section B essay questions present several alternatives under one "Question" header (e.g. Q6(a)/(b)/(c) for Alternative I and Q6(a)/(b)/(c) again for Alternative II). The part label `(a)` appears twice in the same block.

**Final confirmed formula:**

```
{subject_prefix}-{objective_num}-qb{question_block_id}{question_part}v{part_occurrence}-mp{point_order}
```

Where:
- `question_block_id` — globally-incrementing counter per "Question N" opener across the entire page range in document order (not reset per document)
- `part_occurrence` — counter scoped to `(question_block_id, question_part)` that increments on each repeat of the same part label within that block

Example: `ECON-1.6-qb1(a)(i)v1-mp2`, `ECON-6.9-qb6(a)v2-mp1`

Verified zero collisions against the real 324-row Economics extraction.

#### point_group_id — fanout deduplication key

A source row whose `mapped_objective_id` contains **multiple comma-separated objectives** (a mark point genuinely testing several objectives, as occurs in Section B essay blocks) must **fan out** into one `mark_points` row per objective. All fanned rows share one `point_group_id` so the grader can identify them as siblings.

`point_group_id` formula — positional fields only, no per-objective prefix or `objective_num`:

```
{subject_prefix}-qb{question_block_id}{question_part}v{part_occurrence}-mp{point_order}
```

This key must be derived deterministically from position alone — never a hash or "first sibling" reference, which does not survive re-locks where the objective list order or count may differ.

**Critical downstream requirement (grade.py):** `fetch_mark_points` must deduplicate by `point_group_id` before computing `total_marks` — one representative row per group feeds `compute_score` — then fan the judged result back out to **all** sibling `objective_id`s in `log_weakness`. Without deduplication, fanout inflates `total_marks` by N× (where N = number of co-tested objectives) on every multi-objective mark point. Confirmed would have produced ~4× inflated totals on every Section B essay question against the real Economics dataset.

The earlier `_first_obj()` approach (keeping only the first-listed objective, silently dropping the rest) is **wrong** — it starves every objective except the first in a multi-objective group of all grading evidence. Verified zero collisions and correct fanout against the real 552-row locked Economics dataset after the fix.

#### Multi-paper subject handling (`--paper` CLI flag) — standard pipeline behavior, not POB-specific

Some subjects' syllabus PDFs embed more than one distinct paper's mark scheme
(e.g. Principles_of_Business embeds both Paper 02 and Paper 03/2 as separate
sections). `tools/mark_scheme_page_ranges.json` supports two config shapes per
subject: a single top-level `"pages": [start, end]` key for a subject with one
embedded mark-scheme section (Economics' shape), or one or more `"paper_*"`
sub-keys (e.g. `"paper_02"`, `"paper_032"`), each its own `{"pages": [...]}`
dict, for a subject with multiple embedded sections.

Both `tools/extract_mark_scheme.py` and `tools/lock_mark_scheme.py` accept a
`--paper` CLI argument and resolve it via a shared `resolve_paper_pages(entry,
subject, paper)` function (defined once in `extract_mark_scheme.py`, imported
directly by `lock_mark_scheme.py` rather than reimplemented): if the config
entry has a top-level `"pages"` key, `--paper` is ignored and has no effect
(Economics' single-paper case, unchanged); if the entry instead has `"paper_*"`
sub-keys, `--paper` is REQUIRED and must exactly match one of them, and both
scripts derive the output/input CSV filename as
`{subject}_{paper_key}_mark_scheme_review.csv` (vs. the unsuffixed
`{subject}_mark_scheme_review.csv` for single-paper subjects). This is now a
standard, permanent part of the pipeline for any subject whose syllabus PDF
embeds multiple distinct papers — not a one-off added only for POB. The next
subject that turns out to embed more than one paper should use this same
`--paper` convention rather than inventing a new one.

#### --dry-run behaviour requirement

`extract_mark_scheme.py` must accept a `--dry-run` flag that makes **zero live API calls** — including the LLM-fallback path. Under `--dry-run`, any section that would invoke the LLM fallback must instead print `[dry-run: skipping LLM fallback for Q{n}{part}]` and fall straight to a REVIEW NEEDED placeholder row. The first implementation called Gemini live under `--dry-run`; this was a bug.

Additional extraction behaviour requirements:
- Every section processed in live mode prints `Processing Q{n}{part} ({marks} marks)...` **before** any API call, so a long-running extraction is visibly progressing and distinguishable from a hang.
- LLM fallback calls are capped at **1 retry** with a **60-second timeout** enforced by a watchdog thread. On timeout or failure, fall through to a REVIEW NEEDED row; do not retry indefinitely.

### Step 1.3 — Map S.O. codes to objective_id

The mark scheme references S.O. codes like `1.6, 1.8`. The DB has `objective_id` values like `ECON-1.6`. The mapping is straightforward but should be confirmed, not assumed:

- For each S.O. code in the extracted CSV, look up the matching row in `objectives` where `subject_id = 'Economics'` and `objective_num = '1.6'`.
- If found, write the matched `objective_id` to a new CSV column `mapped_objective_id`.
- If multiple S.O. codes are listed for one question, write all of them as a comma-separated list (a question can test multiple objectives — that's normal).
- If no match is found, leave `mapped_objective_id` empty and flag in the review CSV.

**Cross-edition S.O. code references:** a specimen mark scheme may reference S.O. codes from an **older syllabus edition's section numbering**, not the currently-loaded syllabus. For Economics, codes `1.8, 2.17, 4.10, 6.15, 6.16` referenced the pre-2017-restructuring numbering scheme; the 2017 syllabus (8 sections) renumbered these and does not contain those objective numbers at all.

This is **not** a DB gap and must not be "fixed" by inventing new `objective_id` values. Before concluding a code is genuinely unresolvable:
1. Read the syllabus PDF body's specific-objectives listing directly (the section before the embedded mark scheme, not the DB) and confirm the number is absent.
2. Check whether the row's **other** valid S.O. codes (if any) still produce a valid `mapped_objective_id` — the unresolved code is simply dropped, not treated as a blocking error.

When an S.O. code genuinely refers to a retired objective, leave `mapped_objective_id` set from any other valid codes in the same row, note the dropped code in the CSV, and do not block Stage 2 verification on it.

### Row classification scheme

Every row in the review CSV must fall into **exactly one** of four mutually exclusive states. These are collectively exhaustive — any orphan (a row matching none) indicates a data error.

| State | `verified` | `parser_artifact` | `excluded_reason` | `needs_manual_entry` | `mapped_objective_id` |
|---|---|---|---|---|---|
| Ready for lock | `1` | `0` | empty | `0` | set |
| Parser artifact | `0` | `1` | empty | `0` | **must be empty** |
| Excluded | `0` | `0` | set | `0` | **must be empty** |
| Needs manual entry | `0` | `0` | empty | `1` | may be set |

**Ready for lock (`verified=1`):** content-verified rows. Stage 3 will promote these into `mark_points`.

**Parser artifact (`parser_artifact=1`):** structural rubric labels that the parser captured as if they were content — e.g. the word "Total", a bracket placeholder `[1]`, or "each" on its own line. `mapped_objective_id` must always be empty; these rows are excluded from the lock by design, not by content decision.

**Excluded (`excluded_reason` set, non-empty):** rows that are out of scope for this lock pass for a reason other than parser noise. Values used in Economics (each `excluded_reason` is a string stored verbatim — use these exact tokens for consistency):
- `out_of_scope_paper_03_2` — content belongs to a different paper or assessment type entirely
- `duplicate_of_block_8-15` — same source content captured under a different block due to a document-structure overrun (see §1.1)
- `contaminated_exam_instructions` — exam-cover boilerplate (e.g. "Answer ALL the questions", "Silent electronic calculators may be used", "Number each answer in your booklet correctly") absorbed by the parser as if it were mark-scheme content due to a document-structure overrun; confirmed produced **128 contaminated `mark_points` rows** in Economics before being caught by a targeted content audit
- `unanswerable_question_restatement` — text is real mark-scheme-adjacent content from the correct source page but only restates the question without supplying valid answers (e.g. "State a second consequence of inflation"); an LLM examiner cannot grade against it without a reference answer list

`mapped_objective_id` must always be **empty** when `excluded_reason` is set. The two fields are mutually exclusive: a row cannot simultaneously have a scope exclusion and a valid objective mapping.

**Needs manual entry (`needs_manual_entry=1`):** the parser under-captured marks, OR content was bundled into one oversized paragraph covering multiple distinct mark points that should eventually be split into separate gradeable rows. Unlike the other non-ready states, `mapped_objective_id` **may** be populated here — the objective assignment can be correct even when the point text is bundled. This state means "correct content, needs restructuring before grading splits credit correctly," not "wrong or missing content."

**Pre-lock completeness check:** before declaring Stage 2 review complete for any subject, verify:

```
verified=1 count
+ parser_artifact=1 count
+ excluded_reason-set count
+ needs_manual_entry=1 (verified=0) count
= total rows

orphans (rows matching none of the above) = 0
```

If orphans > 0, there are genuinely unreviewed rows that block Stage 3. Resolve them before proceeding.

### Step 1.4 — Reviewable Excel output

Create `tools/export_mark_scheme_review.py`:
- Reads the CSV from Step 1.2
- Exports to `04_REPORTS/{subject}_mark_scheme_review.xlsx`
- Header row bold, top row frozen, conditional formatting:
  - Rows where `verified = 0` highlighted yellow
  - Rows where `mapped_objective_id` is empty highlighted red
  - Rows with `[REVIEW NEEDED:` text in `point_text` highlighted orange
- Same pattern as the existing `export_for_review.py` for syllabus locks

### Step 1.5 — Tests

`tests/test_extract_mark_scheme.py`:
- A small fixture PDF (or mocked PyMuPDF returning canned text matching the Economics format)
- Asserts the structural parser correctly splits Q1 into 5 parts with correct mark allocations
- Asserts S.O. code parsing returns `["1.6", "1.8"]` from the header `S.O: 1.6, 1.8`
- Asserts a mismatched marks total triggers a flagged-for-review row, not a silent drop
- Asserts `mapped_objective_id` correctly resolves `1.6` → `ECON-1.6` given a populated `objectives` table

---

## Confirmed extraction failure modes (found during POB Paper 02)

Principles_of_Business's Paper 02 mark scheme (pages 108–120, no embedded S.O.
codes) surfaced several structural parsing failure modes that Economics' single
continuous specimen did not exercise. Each was fixed in `tools/
extract_mark_scheme.py` during that build; documenting them here so the next
subject's extraction work watches for these rather than rediscovering them from
scratch.

### Bullet-undercount from bundled inline mark tags

A naive one-mark-per-bullet count undercounts whenever CXC bundles multiple
marks onto a single bullet via inline `(1)(1)(1)`-style tags rather than one
mark per line. The parser must sum the inline tag values per bullet, not assume
each bullet line is worth exactly one mark, or it will under-report a part's
allocation and wrongly trigger (or fail to trigger) the LLM fallback based on a
miscounted total.

### "Total N marks" bleeding into the last part's allocation

A question-level `Total N marks` summary line, when it appears at the very end
of a question block with no further part boundary after it, can be absorbed
into the last part's own segment and misread as that part's per-part
allocation — because the last part's span runs to the end of the block with no
next-part boundary to stop it, unlike every earlier part in the same block.
Fixed by explicitly excluding a trailing `Total N marks` line from a segment's
own allocation parsing, distinct from any earlier per-part `(N marks)` line
that legitimately sits inside a part's own text span.

### "Question N cont'd" headers false-splitting a single question

A page-continuation header like "Question 4 cont'd" matches the same
`Question \d+` pattern used to detect genuine new question openers, so without
filtering it increments `question_block_id` and starts a synthetic new block
for content that is really a continuation of the same question. These headers
must be filtered out before block-splitting runs, not treated as ordinary
question boundaries.

### Letter-to-roman part labels separated by a real intro line

The regex bridging a lettered part label `(c)` to its roman-numeral sub-part
`(i)` across a pure-whitespace gap does not fire when a short line of real
text (e.g. an intro phrase naming what follows) sits between them instead of
whitespace. The bridge pattern had to be widened to tolerate one bounded
non-blank intro line between the letter and the roman numeral, without
becoming permissive enough to swallow genuine unrelated content.

### LLM-fallback fabrication when a group is wrongly emptied of real bullets

Found via two distinct root causes in this session — a genuine upstream
content-loss bug that discarded real bullets before the fallback ever ran, and
a separate duplicate-"(N marks)"-restatement bug that created a phantom empty
group with no real bullets to begin with. In both cases the LLM fallback ran
against an artificially-empty group and fabricated plausible-sounding
placeholder content to fill it, because nothing upstream flagged the emptiness
as suspicious. The fix in both cases was a merge/flag-not-silently-trust
mechanism: detect the wrongly-emptied-group shape structurally and either
recover the real content or flag the row for manual review, rather than
treating LLM fallback output as trustworthy by default whenever it returns a
well-formed answer. The general lesson: an LLM fallback should never be the
sole signal that a group had no real content — the upstream shape that caused
the fallback to trigger must itself be verified as a genuine empty-content
case, not assumed.

### Rubric-instruction fragments extracted as if they were content

Fragments like "Identifying X," "Elaborating," or "Stating service" are
rubric/marking-scheme instruction language describing HOW a point earns
credit, not the gradeable content itself, but the structural parser has no way
to distinguish them from genuine short answer bullets by shape alone. A
narrowly-scoped classifier addition flags these as `parser_artifact=1`. The
important caveat: the exact same vocabulary appears as a genuine partial-
credit tier label WITH an attached mark value in legitimate content — e.g.
"Stating service (1 mark)" is real gradeable content, not rubric noise — so
the classifier must key off the absence of a following mark allocation (or
other structural signal), never off the words alone, or it will misclassify
real partial-credit tiers as artifacts.

### Fallback-trigger decision must use post-classification bullet count

Whether the LLM fallback should run for a group was originally decided from
the RAW bullet count found in that group's text. This is wrong when some of
those "bullets" are rubric-instruction fragments (see above) that get
reclassified as `parser_artifact` after counting — a group whose only real
signal is instruction-fragment noise can look, by raw count, like it already
has "enough" bullets to satisfy the group's mark allocation, silently
suppressing the LLM fallback that would have found real prose content
elsewhere in the segment. The fallback-trigger decision must count bullets
AFTER artifact classification, not before, so instruction-fragment-only
groups still correctly trigger the fallback instead of being mistaken for
already-covered.

---

## Award-capping (mark_group_id / group_max_marks)

CXC's mark schemes pervasively use an "any N of M items, X marks total"
convention — list M acceptable items/examples/reasons, award marks for each
one given up to a stated cap, e.g. "any 3 of the following, 1 mark each, max 3
marks" even when 5 items are listed. Confirmed in ~21 of the 22 parts across
POB Paper 02 — this is the norm for this subject's mark scheme, not an edge
case to special-case around.

**Schema addition:** `mark_points.mark_group_id` (TEXT) and
`mark_points.group_max_marks` (INTEGER), added via migration `m021`. Every
mark point that belongs to a capped group carries the same `mark_group_id` and
the same `group_max_marks`; `compute_score()` in `grade.py` sums awarded marks
within a group and caps the group's contribution at `group_max_marks` rather
than awarding every matched point uncapped.

**This is a DISTINCT concept from `mark_points.point_group_id`** (added in
migration `m020`, documented above under "point_group_id — fanout
deduplication key"). `point_group_id` ties together several COPIES of the
SAME mark point across multiple objectives (multi-objective fanout dedup —
`fetch_mark_points` keeps one representative per group for scoring).
`mark_group_id` ties together several DIFFERENT mark points (different
`point_text`, different `mark_point_id`) that share one marks CAP. These two
groupings answer different questions ("which rows are copies of one point?"
vs. "which distinct points share a scoring ceiling?") and must never be
confused or merged into a single column — a row can belong to a
`point_group_id` group, a `mark_group_id` group, both, or neither,
independently.

### Known limitation: tiered exclusivity / partial credit cannot be expressed yet

Some CXC mark schemes award graduated credit for the SAME sub-answer rather
than a flat per-item cap — e.g. "identify: 1 mark; elaborate on that
identification: 2 further marks" — where the elaboration credit is only
available if the identification was also given, and a full vs. partial answer
to the same underlying point earns different totals. The current
`GRADING_SCHEMA` (one boolean `awarded` per mark point, no notion of
dependency or tiering between points) cannot express this shape at all — it
can only ask "was this exact point present, yes or no," not "how far did this
one sub-answer go." Rows matching this shape are flagged
`needs_manual_entry=1` rather than silently mis-scored by forcing them into
the flat boolean model.

This is treated as a known, accepted limitation for now, not a defect to keep
chasing with additional extraction heuristics — fixing it properly would mean
extending `GRADING_SCHEMA` itself (e.g. a per-point tier/dependency
structure) and `compute_score()`'s scoring logic together, which is a
grading-runtime change, not an extraction-pipeline one, and is out of scope
for this build.

---

## Stage 2 — Verify (Ricky, manual)

Open `04_REPORTS/{subject}_mark_scheme_review.xlsx`. For each row:

- Open the source page of the syllabus PDF (CSV provides `source_page`).
- Compare `point_text` against the actual mark scheme on that page.
- Flag any of: misparsed text, wrong S.O. mapping, missed mark points, hallucinated points (especially from the LLM fallback in Step 1.2).
- Correct directly in the Excel sheet.
- Flip `verified` to `1` once a row is correct.
- Lock the subject only when **every row is `verified = 1`**, the same discipline as syllabus locks.

### Reviewer action guide

Each row in the review Excel corresponds to exactly one of the four states (see §1.2 Row classification scheme). Reviewer actions per state:

- **Ready for lock (`verified=1`):** you opened the source PDF at `source_page` and confirmed the `point_text` is a genuine mark-scheme answer point — not a question, rubric header, or exam-cover instruction. Only flip `verified` to `1` after this literal read.
- **Parser artifact (`parser_artifact=1`):** structural noise already flagged by the extractor. No action required unless the label is wrong (re-classify if the text is actually substantive).
- **Excluded (`excluded_reason` set):** confirm the reason is appropriate. Clear `mapped_objective_id` if it was accidentally populated — the two fields are mutually exclusive.
- **Needs manual entry (`needs_manual_entry=1`):** bundled content; leave deferred unless you have time to split and re-enter individual rows.

**CRITICAL LESSON (Economics build):** `verified=1` must mean a human actually read the `point_text` against the literal source PDF page and confirmed it is genuine mark-scheme content — **not** merely "this row's columns are internally consistent with the other three states." A bulk verification pass that sets `verified=1` based on classification logic alone ("has `mapped_objective_id`, not flagged artifact/excluded/manual — so mark verified") can and did let exam-booklet boilerplate through into locked `mark_points` with real `objective_id`s and `marks_value`s. **128 contaminated `mark_points` rows** (exam cover instructions, calculator notices) reached the live grading table this way before a targeted content audit caught them.

Before declaring Stage 2 complete, verify **two separate things**:

1. *(Necessary)* The four-state counts sum to total rows with zero orphans: `verified + parser_artifact + excluded + needs_manual_entry(verified=0) = total`.
2. *(Sufficient)* A sample of `verified=1` rows were actually read against source pages, not just classified. Passing check 1 does not imply check 2.

This stage is identical in spirit to the existing syllabus verification workflow. No new tooling required.

### Recommended: total-marks invariant check

Every question's mark scheme should sum to that question's own stated total
(e.g. "Total 20 marks" per question, when the source states one). This check
is NOT yet automated — during POB Paper 02 Stage 2 review it caught a real
bug that a per-row content review had NOT caught: two `mark_group_id`-shaped
answers under one question part had been incorrectly merged into a single
capped group by an earlier automated fix, which reduced that question's total
from 20 to 16 marks. Each individual row still read as plausible, correct
content in isolation — the defect was only visible by summing the question's
marks and comparing against its own stated total.

Recommend this become a standard, ideally automated, Stage 2 exit gate for
every future subject (sum `marks_value` grouped by question_num, respecting
`mark_group_id` caps, and compare against the question's own stated
"Total N marks" line) rather than a manual ad-hoc check repeated by memory
each time. Not implemented in this build — scoped here as a well-defined
follow-up task for whoever picks up Stage 2 tooling next.

### Track unmapped rows in KNOWN_CONTENT_GAPS.md

`KNOWN_CONTENT_GAPS.md` (repo root) tracks mark-scheme content that could not
be mapped to any existing syllabus `objective_id` after a real search — not a
one-off keyword-search miss, a genuine "this concept has no matching
objective" finding. Stage 2 review should check this file and add to it
whenever an objective-mapping pass leaves rows unmapped, so the gap is
recorded once and doesn't need rediscovering on the next pass or the next
subject.

---

## Stage 3 — Lock

Create `tools/lock_mark_scheme.py`:

- Takes `--subject` CLI arg
- Reads the verified `04_REPORTS/{subject}_mark_scheme_review.xlsx` (re-import from Excel back to CSV/in-memory)
- Asserts every row has `verified = 1` — refuses to proceed otherwise
- Asserts every row has a non-empty `mapped_objective_id` — refuses to proceed otherwise
- Generates a stable `mark_point_id` for each row using the formula:
  `{subject_prefix}-{objective_num}-qb{question_block_id}{question_part}v{part_occurrence}-mp{point_order}`
  (e.g. `ECON-1.6-qb1(b)(i)v1-mp1`, `ECON-6.9-qb6(a)v2-mp1`)

  **Why this formula, not the simpler `q{num}{part}-mp{order}`:** the Economics
  specimen (pages 90–128) embeds two separate specimen papers back-to-back, and
  Section B presents multiple essay alternatives that repeat part labels (a)/(b)/(c)
  inside a single "Question 6" header. Without `question_block_id` (a globally-
  incrementing counter per "Question N" opener in document order) and
  `part_occurrence` (a per-block counter for repeated part labels within the same
  block), the simpler formula produces 16 collision keys — some mark_point_ids
  generated up to 11 times, with INSERT OR REPLACE silently keeping only the last.
  The full formula reduces collisions to zero.
- Inserts rows into `mark_points` with `INSERT OR REPLACE` (idempotent — re-running with corrections updates rather than duplicates)
- Records the lock event in a new `mark_scheme_locks` table (or reuses an existing audit table if one exists):
  ```sql
  CREATE TABLE IF NOT EXISTS mark_scheme_locks (
      subject_id   TEXT PRIMARY KEY REFERENCES subjects(subject_id),
      source_pdf   TEXT NOT NULL,
      page_range   TEXT NOT NULL,
      locked_at    TEXT DEFAULT (datetime('now')),
      row_count    INTEGER NOT NULL
  );
  ```
- Prints a final count of mark points inserted and confirms which `objective_id`s now have grading coverage

### Lock script robustness requirements (learned from Economics)

**(a) Atomic re-lock.** `lock_subject` must **DELETE** all existing `mark_points` for the subject before inserting the fresh batch, with the delete and all inserts inside the **same transaction** (rollback together on failure). `INSERT OR REPLACE` alone is insufficient: if `mark_point_id`'s formula changes between lock runs (it changed three times during Economics development), old-format rows become orphaned stale duplicates that `REPLACE` can never reach on a re-lock, silently inflating counts. Confirmed: an intermediate lock run left **164 stale orphaned rows** after a formula change, invisible until directly queried.

**(b) Migration timing — call `apply_runtime_migrations` both before AND after the lock write.** Any CLI script that opens the DB independently (outside `app.py`'s lifespan) must call `apply_runtime_migrations` at script start to normalise pre-existing rows. But this is insufficient: `lock_subject` performs a full DELETE+reinsert, so the fresh rows are in whatever state `build_question_id` produces — which does **not** include the `-stem` suffix the quiz picker requires. The Layer 2 `-stem` backfill in `apply_runtime_migrations` (`UPDATE mark_points SET question_id = question_id || '-stem' WHERE question_id NOT LIKE '%-stem'`) ran once before the lock, normalised the pre-existing rows, then the DELETE destroyed them and the reinsert created un-normalised rows that were never touched again. Confirmed: **all 552 Economics question_ids lacked `-stem`** on a real lock run until a second `apply_runtime_migrations(db)` call was added immediately after `lock_subject` in `main()`.

General principle: do not re-implement or inline DB connection/migration logic per script — import the canonical `apply_runtime_migrations` from `app.py`, and call it at every point where schema-dependent assumptions could be violated by that script's own writes, not just at script start.

**(c) Scope the DELETE by paper, not just subject (POA, 2026-07-04).** Locking Paper 032 for Principles_of_Accounts silently deleted Paper 02's already-locked 127 mark_points — the DELETE was scoped by subject only, and `mark_scheme_locks`'s `subject_id`-only primary key meant the second lock also overwrote the audit record of the first. Fixed via `mark_points.source_page_range` (stamped per row, scopes the DELETE to just the paper being relocked) and a composite `(subject_id, page_range)` key on `mark_scheme_locks` (migrations m022/m023). Paper 02's 127 rows were restored from the pre-incident `@backup_first` snapshot and re-stamped; independently verified afterward (163 total rows, both papers' locks present, all 20 Paper 02 questions still gradeable). Regression-pinned by `tests/test_lock_mark_scheme.py::test_second_paper_lock_does_not_delete_first_papers_rows`.

---

## Stage 4 — Wire (quiz picker + grading)

Two small changes — the heavy lifting is already done elsewhere.

### Prerequisite: question stem chunks must exist before questions are visible

A locked `mark_points` row is **invisible to the quiz picker** until a matching `-stem` chunk exists in the `chunks` table with `chunk_id = mark_points.question_id`. The picker query joins on this exact equality — locking the mark scheme (Stage 3) does not make questions appear in the quiz UI; stem ingestion is a separate, required step that happens afterwards.

Question **stem text** (the prompt Rylee reads and answers) and mark scheme **answer text** (stored in `mark_points.point_text`) typically live on **different page ranges** within the same source PDF. Confirm both ranges explicitly per subject before starting extraction — do not assume they are adjacent or even in the same file. Confirmed for Economics: stem pages 106–116 (2005 specimen questions only), answer pages 90–97 (Specimen 1) and 117–126 (2005 specimen mark scheme).

Check this explicitly when declaring Stage 4 complete: a subject can have all `mark_points` fully locked and verified while having **zero visible quiz questions** if stems have not been ingested. Do not infer Stage 4 readiness from Stage 3 completion alone.

### Step 4.1 — Quiz picker query

In whichever route serves the quiz paper/year/question dropdown (likely `backend/app.py` near `/api/quiz/questions` or similar — confirm path during build), update the query so a past-paper question appears in the picker if **either** condition is true:

1. A `-stem` chunk exists for it (the existing POB path), **OR**
2. At least one `mark_points` row exists for the `(subject_id, paper, year, question_num, question_part)` combination via the existing FK join.

Both conditions producing a gradeable result means past-paper questions backed by the new specimen mark scheme become selectable for grading without requiring worked-solution PDFs.

### Step 4.2 — Grader: graceful "answer key partial" path

When Rylee submits an answer:
- If `mark_points` exist for the question's `(year, question_num, question_part)`, grade as usual.
- If `mark_points` exist for the `(year, question_num)` but not the specific `question_part`, grade against the question-level points and surface a note: "Graded against the question's overall mark scheme — part-specific guidance not yet available."
- If no `mark_points` at all exist, return the existing `{"error": "no_mark_scheme"}` response. (This path remains for questions outside any locked specimen.)

This means partial coverage degrades gracefully rather than going from "fully gradeable" to "completely unusable."

---

## Stage 5 — Roll out (subjects 2–7)

Run Stages 0–4 for each remaining subject one at a time, same order discipline as the existing rollout playbook. One subject's verification and lock completes before the next starts.

If any subject's syllabus PDF turns out NOT to embed a mark scheme (Step 1.1 finds no `Keys and Mark Scheme` marker), it falls to Stage 6.

---

## Stage 6 — Subject Reports fallback (deferred, only if Stage 5 leaves real gaps)

The first diagnostic report's plan (parse CXC Subject Reports for examiner-commentary-derived mark points) becomes Stage 6, executed **only if**:

- A subject's syllabus PDF has no embedded mark scheme, OR
- The specimen-only coverage from Stage 1 leaves objectives Rylee actually needs to study uncovered

Defer the design until Stage 5's results are in. The Subject Reports' lower quality (narrative prose, image-embedded exemplars, examiner-style variation) means this stage gets built only when its cost is justified by a real gap, not pre-emptively.

---

## Acceptance test (end-to-end, per subject)

The subject is considered ready when:

1. `mark_scheme_locks` has a row for that subject with `row_count > 0`
2. `mark_points` query for that subject returns rows linked to real `objectives.objective_id` values
3. Quiz picker shows at least one past-paper question for that subject (not just POB)
4. Rylee can submit an answer to that question and receive a point-by-point grading response, with the missed-points list referencing specific `mark_point_id` values
5. Submitting an obviously-wrong answer correctly returns a low score with the missed points enumerated
6. Submitting an obviously-correct answer matching the mark scheme returns a high score

The same VAL-05 (Point Grading) test from the original PDR applies — it just gets a second subject covered.

---

## What this build does NOT promise

- **Not full mark-scheme coverage.** Specimen mark scheme covers one year per subject. Past papers from other years rely on Stage 6 (Subject Reports) or remain ungradeable in Stage 1. The empty-state message change ("Specimen-year grading available; other years coming soon") may still be appropriate for some past-paper years.
- **Not zero-error grading.** Verification (Stage 2) is human review of LLM-assisted extraction. Errors will be caught only as well as Ricky reads the CSV against the source PDF. Same caveat as syllabus verification.
- **Not Paper 1 (MCQ) grading.** This build is Paper 2 only. The Kerwin Springer MCQ JSON found in the diagnostic (229 KB, full Paper 1 bank) is a separate, future build — it has its own clean structure and doesn't need this pipeline.

---

## Per-subject extraction results

### Economics

**Source:** `csec-economics-syllabus-revised-2017.pdf`, pages 90–128

**Internal document structure (discovered during Stage 2 review):**

| Pages | Content | Treatment |
|---|---|---|
| 90–97 | Specimen 1 mark scheme (Q1–Q6) | Locked |
| 98–105 | Paper 03/2 question + answer booklet | Excluded (`excluded_reason`) |
| 106–116 | 2005 specimen exam questions only — no answers | No mark points extractable |
| 117–126 | 2005 specimen mark scheme (Q1–Q8) | Locked |
| 127–128 | Duplicate of Paper 03/2 mark scheme | Excluded (`excluded_reason`) |

**Extraction:** 324 raw rows. Collapsed to 321 after splitting 2 bundled rows into single-point rows:
- Q7(b)(i): 6 parser fragments for "globalisation" + "trade liberalisation" definitions → 2 clean rows
- Q8(i): bundled CIF/FOB + nominal/real content → 2 separate rows

**Stage 2 initial state** (after splitting 2 bundled rows but before contamination audit):

| Category | Count |
|---|---|
| `verified=1` | 267 |
| `parser_artifact=1` | 34 |
| `excluded_reason` set | 12 |
| `needs_manual_entry=1` | 8 |
| **Total** | **321** |

**Contamination audit (discovered after initial lock):** the initial bulk-verification pass set `verified=1` on 115 rows in `question_block_id=7` (the large Section B essay block). A targeted content audit against the source PDF revealed that block 7 overlapped the document-structure boundary into pages 98–116 (the 2005 specimen exam-questions-only section and the Paper 03/2 booklet), producing two classes of contamination:

- `contaminated_exam_instructions` — exam-cover boilerplate lines ("Answer ALL the questions", "Silent electronic calculators…", etc.) treated as mark-scheme content
- `unanswerable_question_restatement` — question re-statements with no answer text

32 CSV rows were reclassified to `excluded_reason`, yielding the corrected final state. (The 32 CSV rows fanned out to **128 contaminated `mark_points` rows** in the live DB before the cleanup re-lock.)

**Stage 2 final state** (after contamination cleanup):

| Category | Count |
|---|---|
| `verified=1` (locked into `mark_points`) | 235 |
| `parser_artifact=1` (rubric labels, noise) | 34 |
| `excluded_reason` set (out-of-scope / contaminated) | 44 |
| `needs_manual_entry=1` (bundled, deferred) | 8 |
| **Total** | **321** |

The 8 `needs_manual_entry` rows are correctly-mapped but bundled multi-point answers (WTO roles, Central Bank instruments, PPC diagrams, macro effects, supply shift, development measures, circular flow, injections/withdrawals). Content is correct; splitting into individual gradeable rows is deferred to a future pass.

**Stage 3:** 235 eligible rows locked → **552 `mark_points` rows** (via multi-objective fanout; 235 source rows × average ~2.35 objectives per row), covering **33 distinct objectives**. `mark_scheme_locks` row recorded (`pages=90-128`). All 552 `question_id` values carry the `-stem` suffix (confirmed: `WITHOUT -stem: 0`). This is the current trusted state in the live DB as of 2026-06-30.

The initial lock (before contamination cleanup) wrote 680 mark_points including the 128 contaminated rows; the cleanup re-lock reduced this to 552 genuine rows and zero orphans.

**Stage 4 status (updated 2026-07-03 — the table above/note below predates a
full stem-wiring pass and undercounted both groups; live-DB counts checked
directly rather than assumed):**

| Group | question_ids | Status |
|---|---|---|
| qb1–qb6 (Specimen 1, Q1–Q6) | 24 | ✓ Live in quiz picker (`-stem` chunks exist) |
| qb8–qb15 (2005 specimen, Q1–Q8) | 25 | ✓ Live in quiz picker — wired via `tools/ingest_econ_2005_specimen_questions.py` (pages 107–111) + `tools/lock_econ_2005_specimen_stems.py`, its own `documents` row (`paper='Specimen Paper - 2005'`, distinct from the 2016-specimen row) |
| qb15(i) (Dominica/CIF content) | 0 | REMOVED — confirmed contaminated (sourced from the unrelated Paper 03/2 data-response booklet, source_page 128, not real 2005-specimen Q8 content); deleted from `mark_points` in a follow-up cleanup pass rather than ever wired to a stem |
| qb7 (all variants, Section B essay block) | 21 | Still NOT wired — source pages are genuinely ambiguous/contamination-prone (mixes Paper 03/2 boilerplate pages 100/102/104 with the 2005 specimen's own QUESTION-only pages 107–111, not its mark scheme); needs its own dedicated page-by-page investigation before any stem extraction is attempted, not a quick extension of the qb8–qb15 pattern |
| `needs_manual_entry` rows | 8 | Still deferred to a future split-and-relock pass |

**49 Economics questions are live in the quiz picker** (24 + 25). Both groups
were verified content-correct via a full manual audit (every stem cross-checked
against the literal source PDF text, every mark_points row cross-checked
against its stem) that additionally found and fixed two real, pre-existing
defect classes, neither specific to the pages-107–111 extraction that
prompted the audit:

- **Six stems (`ECON-qb1(b)(i)`, `ECON-qb1(c)(i)`, `ECON-qb2(a)(i)`,
  `ECON-qb2(d)(i)`, `ECON-qb3(a)(i)`, `ECON-qb5(a)(i)`) showed only ONE of
  TWO roman sub-parts the mark_points already graded** —
  e.g. `ECON-qb2(a)(i)` displayed only "(i) Economic system" but its locked
  mark_points also graded "(ii) Capital goods," which the student was never
  shown. Fixed by appending the missing sub-part's real text (verified
  against the source PDF) to each stem — additive text changes only, no
  mark_points touched.
- **Zero of Economics' mark_points had `mark_group_id`/`group_max_marks`
  set** (the grouping mechanism `tools/extract_mark_scheme.py` added for
  Principles_of_Business's "any N of M" pattern — see that subject's section
  below — was never applied retroactively to Economics). This meant ~15
  question_ids' "any N of M candidates" or "complete vs. partial definition"
  mark points had no scoring cap, so a student answering exactly what was
  asked could score well below 100% (denominator included marks for
  candidates they were never required to state), and tiered definitions
  risked double-counting. Fixed by assigning `mark_group_id`/`group_max_marks`
  to 15 question_ids (18 groups, 111 `mark_points` rows) with a hand-checked
  cap per group (dry-run verified: zero question_ids overshoot their stated
  marks after the fix, using the same `point_group_id`-then-`mark_group_id`
  dedup order `fetch_mark_points`/`compute_score` actually use at grading
  time). One row (`ECON-qb2(d)(i)`'s single merged ATC/MC point,
  `marks_value=3` against its own text's claimed "total 4 marks" and the
  real exam's actual 2+4=6) was deliberately left unmodified — the stem was
  completed, but correcting the value would need re-deriving the real
  per-step rubric, not just arithmetic already visible in the row.

`tools/ingest_econ_specimen_questions.py`/`ingest_econ_specimen_stems.py`
(pages 73–84, Specimen 1) and `tools/ingest_econ_2005_specimen_questions.py`/
`lock_econ_2005_specimen_stems.py` (pages 107–111, 2005 specimen) are BOTH
now fully run — there is no pending stem-ingestion step for either group.
Remaining Economics work is exactly the two rows above (qb7, `needs_manual_entry`)
plus whatever the qb15(i) `mark_points` cleanup follow-up task turns up.

### Principles_of_Business

**Source:** `CSEC-Principles-of-Business-Syllabus-.pdf`. Two distinct embedded
papers, handled via the `--paper` convention (see Stage 1, "Multi-paper
subject handling" above):

| Paper | Pages | Format | Status |
|---|---|---|---|
| Paper 02 | 108–120 | `question_lettered_parts` | Extraction, Stage 2 review, and objective mapping complete — see below |
| Paper 032 | 130–137 | `flat_numbered_items` | Not yet started — no extraction run |

#### Paper 02

POB's embedded mark scheme carries no S.O. codes at all (unlike Economics), so
every row's `mapped_objective_id` had to be resolved via the content-based
keyword-matching fallback added to `fill_objective_ids()` this session (reuses
`backend/ingest.py`'s `best_objective()`/`load_objectives()` two-pass keyword
matcher directly, matched against `raw_excerpt` rather than `point_text` —
individual `point_text` values are frequently single answer-bullet words with
too little vocabulary to match confidently) plus manual Stage 2 review for the
remainder.

**Extraction:** 182 rows, covering Questions 1–5.

**Stage 2 review — complete.** All 182 rows `verified=1`. Four-state
classification, zero orphans:

| Category | Count |
|---|---|
| Ready for lock (`verified=1`, no other flags) | 68 |
| `parser_artifact=1` | 10 |
| `excluded_reason` set | 0 |
| `needs_manual_entry=1` | 108 |
| **Total** | **182** |

(4 of the 108 `needs_manual_entry=1` rows also carry `parser_artifact=1` —
rubric-instruction-fragment rows such as "Elaborating," and "Identifying
measure," under block 5 — correctly left unmapped, same as any other artifact
row.)

**Objective mapping:** of the 172 eligible rows (`parser_artifact != 1` and
`excluded_reason` empty — the rows that could ever reach `mark_points`), 168
carry a real `mapped_objective_id`. The remaining 4 sit within the 68-row
"ready for lock" bucket above (Question 3(a)(i): Perfect competition /
Monopoly / Monopolistic competition / Oligopoly — market structures) and are a
genuine content gap, not a mapping-pass shortfall: no objective in POB's
116-objective table covers market structures, confirmed by reading the
relevant syllabus section directly. Logged in `KNOWN_CONTENT_GAPS.md`.

**Stage 3 (lock):** not yet run. An earlier `lock_mark_scheme.py --dry-run`
correctly refused via the Rule-1 unmapped-row gate while mapping coverage was
still incomplete. A fresh dry-run against the now-168/172-mapped CSV has not
been re-verified as of this note (documentation-only session — no scripts
were run to confirm).

**Stage 4 (wire):** not started — blocked behind Stage 3.

### Integrated_Science

**Source:** `csec-integrated-science-syllabus_effectiveforexamsfrom2027.pdf`,
Paper 02 2025 Specimen. `locate_mark_scheme_pages.py`'s naive first-hit scan
(pages 88-111) found SBA investigative-project marking criteria, not a Paper
02 exam mark scheme — the genuine "Key and Mark Scheme" (Q1-6) sits at pages
163-174, with its matching question paper at pages 141-162. Paper 032 (pages
176-190, the alternative-to-SBA practical paper) is out of scope, same
reasoning as IT/POB's Paper 032 exclusion (see `KNOWN_CONTENT_GAPS.md`'s
"Excluded Paper Sections").

**Layout discovery — a new tabular shape, not IT's.** A first Stage 1 pass
(before `"layout"` was set in `mark_scheme_page_ranges.json`) fell through to
the default prose parser and silently dropped real content: several whole
sub-parts never made it into the CSV at all (Q1(a)(iii)/(a)(iv),
Q1(b)(i)/(b)(ii), Q2(a)(i)/(a)(iii)), and `so_codes` was empty on all 100
rows because the parser only recognises `S.O: n.n` headers, while this PDF's
"Syll. Ref." column carries bare dotted-**triple** codes (`1.2.3` =
module.topic.objective, matching this subject's `objective_id` scheme
directly) with no `S.O` label at all. This is the kind of defect the
verification protocol's Rule 1 (content-level sampling against the literal
PDF) exists to catch — confirmed by reading pages 164-174 directly against
the CSV, not assumed.

The table is genuinely different from Information_Technology's tabular
layout (SO precedes the label; Integrated_Science's Syll. Ref code follows
the label instead), and critically, the literal "Question N" header repeats
on **every page** as table furniture (no "cont'd" suffix, unlike POB/IT) —
naively treating every occurrence as a new question would silently reset
which lettered part is open and drop any sub-part that continues onto a
second page with no letter of its own (e.g. Q1(b)(iii) on page 165,
Q6(b)(iii) on page 174).

Fixed by a dedicated `parse_mark_scheme_syllref()` tokenizer/segment-builder
in `tools/extract_mark_scheme.py` (config: `"layout": "syllref_table"`),
sharing point-splitting and row-assembly (`_tab_segments_to_rows`, extracted
from `parse_mark_scheme_tabular` for reuse) but with its own label/SO-code
regexes and a `last_q_num`-gated `part_open` flag that only resets on a
genuinely new question number, never a same-number repeat. Page-number
furniture is dropped positionally (always the first line of a page, when a
bare integer) rather than by an exact-string boilerplate list, since this
format's furniture strings are close enough to real content words
("Marks", "Syll.") that an aggressive blanket boilerplate list risked
swallowing real one-word answers instead.

**Extraction (re-run):** 45 real sub-parts across Q1-6 (Q1:7, Q2:7, Q3:10,
Q4:7, Q5:7, Q6:7) → 122 CSV rows. Every question's summed `marks_value`
(respecting `group_max_marks` caps) matches the PDF's own stated "Total"
line exactly: Q1=20, Q2=15, Q3=20, Q4=15, Q5=20, Q6=15. Zero
`[REVIEW NEEDED:]` rows, zero `excluded_reason` rows, zero `parser_artifact`
rows (this format's rubric instructions are woven into prose rather than
appearing as standalone bullet fragments, so the artifact classifier never
fires here — expected, not a defect). Rule 3 block-boundary check: 0 of 45
groups non-contiguous, 0 mark_point_id collisions.

**Objective mapping:** 114 of 122 rows mapped via the real Syll. Ref
triple-dot codes (not the content-keyword fallback POB needed — this
subject's codes map directly and reliably). The remaining 8 rows
(Q4(a)(i)/(a)(ii)/(a)(iii), Syll. Ref `2.1.9`) are a cross-edition numbering
reference with no match in the currently-locked syllabus — documented in
`KNOWN_CONTENT_GAPS.md` with a strong candidate (`INTSCI-2.5.1`, "methods of
heat transfer") pending Ricky's Stage 2 confirmation. 22 distinct objectives
have candidate coverage.

**Stage 2 (verify) complete (2026-07-04).** Ricky reviewed the 122-row CSV
directly (the Excel export round-tripped a non-BOM'd UTF-8 CSV through
Excel and corrupted the display of special characters — fixed by adding a
UTF-8 BOM and switching every CSV read/write in `extract_mark_scheme.py`/
`lock_mark_scheme.py`/`export_mark_scheme_review.py` to `utf-8-sig`,
backward-compatible with every other subject's non-BOM'd CSV). A structural
pass (grounded in the actual source pages read during extraction) found 103
of the 117 `needs_manual_entry=1` rows were already clean, atomic points
that only got that flag because they came through LLM extraction, not
because they were genuinely bundled — cleared to `needs_manual_entry=0`
after confirmation. The other 14 stayed flagged for real reasons: 9 are
tiered/mutually-exclusive scoring the flat boolean `GRADING_SCHEMA` can't
express yet (e.g. Q1(a)(iv) "all structures accurate, 2 marks" vs. "more
than two inaccurate, 1 mark" are alternatives for ONE criterion, not
additive facts; 6(b)(iii) literally says "candidate may explain ANY ONE of
the following"), 3 are a holistic full/partial/limited explanation
uncertain whether a 3-way clause split is faithful, and 2 look like an
artificial split of one continuous fact. 108 rows total ended up eligible.
The 8 unmapped Q4 rows were resolved: Ricky confirmed `INTSCI-2.5.1` as the
correct cross-edition target (see `KNOWN_CONTENT_GAPS.md`).

**Stage 3 (lock) complete (2026-07-04).** `tools/lock_mark_scheme.py
--subject Integrated_Science --paper paper_02` locked **108 mark_points
across 23 distinct objectives** (`mark_scheme_locks` row recorded,
page_range 163-174). Confirmed additive, not destructive: 1,282 pre-existing
Integrated_Science mark_points from an earlier, unrelated ingestion pass
(`source_type='past_paper'`, chunk-based IDs) were untouched — the lock's
DELETE-then-insert is correctly scoped to just this pipeline's own
`-qb`-pattern rows (verified by row count before/after). `mark_group_id`/
`group_max_marks` (m021) already covered this subject's "any N of M" pattern
(e.g. Q1(a)(ii) Advantages/Disadvantages, Q3(a)(i) solar pros/cons) — no new
schema work was needed.

**Stage 4 (wire) complete (2026-07-04).** `tools/ingest_intsci_specimen_
questions.py` extracted real, page-cited question text from the specimen's
own question paper (pages 142-162 of the same syllabus PDF — page 141
excluded, its own numbered instructions reuse the bare-"N."-line pattern the
question-opener regex looks for). All 42 distinct question_ids matched
except one real source-PDF defect: the mark scheme mislabels a Q4 sub-part
`(iii)` when the actual paper only has `(i)`/`(ii)` — confirmed a genuine
content match under the wrong label (same class as Economics' qb6(d)
mislabel) and resolved via a targeted key override rather than renaming the
already-locked `mark_points` row. `tools/lock_intsci_specimen_stems.py`
inserted **42 stem chunks, 0 with page=NULL**, and the live
`/api/questions/{subject_id}` quiz-picker query was directly re-run to
confirm it now returns **42 gradeable Integrated_Science questions** — not
inferred from the insert count.

**All four gates are now complete for this specimen.** 14 rows remain
deliberately unlocked pending a future decision on the tiered-exclusivity
grading limitation (see Stage 2 note above) — everything else is live.

### Principles_of_Accounts

**Source:** a dedicated bundle PDF (not the syllabus PDF itself — same
pattern as Information_Technology), `Official CXC Principles of Accounts
Mark Schemes and Keys from Syllabus Bundle.pdf`, 19 pages total.

**Internal document structure (confirmed via full page-by-page read before
extraction, per the Stage 1 checklist):**

| Pages | Content | Treatment |
|---|---|---|
| 1 | Overall title page | Out of scope |
| 2 | Paper 01 (MCQ) answer key with Syll. Ref. codes | Out of scope (Paper 1 is a separate future build, not this pipeline) |
| 3 | Paper 02 cover | Out of scope |
| 4-13 | Paper 02 Key and Mark Scheme, Q1-5 (doc code `01239020/KMS/SPEC 2017`) | **Extracted this session** |
| 14 | Paper 032 cover | Out of scope (Paper 032 deferred) |
| 15 | Paper 032 Key, items 1-5 (doc code `01239032/K/SPEC 2017`) | Not yet extracted |
| 16 | **Ambiguous** — doc code matches Paper 02 (`01239020/KMS/SPEC 2017`) but content is bare-numbered items 6-8 continuing Paper 032's item sequence | Excluded from both papers pending Ricky's manual page-image read — see `KNOWN_CONTENT_GAPS.md` |
| 17 | Paper 032 Key, items 9-10 (doc code `01239032/K/SPEC 2017`) | Not yet extracted |
| 18 | Paper 032 Mark Scheme (profile grid) cover | Out of scope |
| 19 | Paper 032 profile-allocation table (K/A/I columns per item, no per-item text) | Not yet extracted |

Unlike Economics/Integrated_Science's single continuous embedded document,
Paper 02's own page range (4-13) is clean and contiguous — the ambiguity is
confined to the single page 16, which sits physically between two Paper 032
pages but carries Paper 02's document code. This is the same class of defect
Rule 3's checklist exists to catch; rather than guess the assignment, page 16
was left out of this session's extraction entirely (see
`KNOWN_CONTENT_GAPS.md`'s "Principles_of_Accounts" section for the full
reasoning and both candidate explanations).

**Extraction:** 127 rows across Questions 1-5, no S.O. codes present (same as
POB — content-based `fill_objective_ids()` fallback used throughout). Zero
`[REVIEW NEEDED]` rows (every part cleared the LLM fallback on the first
pass), zero page gaps, zero `question_block_id` collisions. Per-question
`marks_value` sums (respecting `mark_group_id` caps) verified against the
source PDF's own per-part `(N marks)` annotations: Q1=20, Q2=20, Q3=20,
Q4=20, Q5=20 — all exact, including two compound parts where CXC's own
labeling only shows the first roman numeral or no roman numeral at all for a
continuation ((a)(i) bucket correctly holds both the Net Profit AND Gross
Profit % sub-answers, 4 marks combined; (b) correctly holds both the Balance
Sheet AND the Current Ratio continuation from the next page, 11 marks
combined) — content and totals are correct per part-bucket, the bucket LABEL
just doesn't reflect the full roman-numeral range it covers. This is the
existing `needs_manual_entry` bundling case (see Stage 1 "Row classification
scheme"), not a new defect class; all 127 rows are flagged
`needs_manual_entry=1` for that reason, matching Integrated_Science's initial
state before its Stage 2 review cleared 103 of 117 as "already clean, only
flagged because of the LLM-fallback path."

**Objective mapping:** 112 of 127 rows mapped directly via the keyword
matcher; the remaining 15 (Question 3(d) payment methods, Question 5(e)
co-operative essentials) were assigned candidate mappings (`POA-11.1`,
`POA-9.1`) after a direct read of the objectives table found clear topical
matches the keyword threshold missed — flagged for Ricky's Stage 2
confirmation rather than treated as final, per `KNOWN_CONTENT_GAPS.md`.

**Stage 2 (verify) complete (2026-07-03).** Ricky reviewed all 127 rows
against the source PDF and confirmed them (`verified=1` across the board,
including the two candidate objective mappings above). Every row also
carries a `mark_group_id` cap (the "any N of M items" pattern) — a
structural re-check of all 20 question-parts found none of them exhibit
the tiered/mutually-exclusive scoring shape the flat boolean `GRADING_SCHEMA`
can't express (unlike Integrated_Science's 9 held-back rows), so
`needs_manual_entry` was cleared to 0 on all 127 rows rather than deferring
any of them.

**Stage 3 (lock) complete (2026-07-03).** `tools/lock_mark_scheme.py
--subject Principles_of_Accounts --paper paper_02` locked **127 mark_points
across 19 distinct objectives** (`mark_scheme_locks` row recorded,
page_range "4-13"). 31 pre-existing, unrelated `Principles_of_Accounts`
mark_points (a separate earlier ingestion pass) were confirmed untouched —
the lock's DELETE-then-insert is correctly scoped to just this pipeline's
own `-qb`-pattern rows.

**Stage 4 (wire) complete (2026-07-03).** Real, page-cited question text was
extracted via a NEW script, `tools/ingest_poa_specimen_questions.py` — from
a SEPARATE source document than the mark scheme itself: the "Specimen
Papers" bundle (`Official CXC Principles of Accounts Specimen Papers from
Syllabus Bundle.pdf`, pages 19-35), not the "Mark Schemes" bundle. All 20
locked question_ids resolved to real parsed units on the first pass, but a
genuine extraction defect was found and fixed before locking: Q4 and Q5 each
introduce a NEW scenario mid-question (a company/data table for a later
lettered part, e.g. "Robert More Company Limited..." before Q4(c),
"Jamrock Charity Club..." before Q4(d), "Quick Fix Electronics..." before
Q5(c)) that the parser's segment-boundary logic bled onto the PRECEDING
part's stem instead of the part it actually belongs to (confirmed by
direct comparison against the real PDF: the preceding part's own answer
space ends at its own "(N marks)" line, and the new scenario sits between
that and the next lettered part with no marker of its own). Fixed via a
small, explicit, hand-verified `_SCENARIO_BLEED_FIXES` list (3 entries) —
deliberately NOT a general "cut off trailing text after (N marks)" rule,
since Q2(a)'s legitimate trailing blank cash-book answer template (which
DOES belong with (a) itself) proves that shape alone can't distinguish the
two cases. `tools/lock_poa_specimen_stems.py` (new, mirrors
`lock_pob_specimen_stems.py`) inserted **20 stem chunks, 0 with
page=NULL** — confirmed by an independent DB query joining `mark_points` to
`chunks`, not just the lock script's own printed summary: **20 gradeable
Principles_of_Accounts questions**, 127 mark_points total across them
(4+11+5+8+7+5+11+2+3+6+8+4+7+10+4+6+4+7+6+9 = 127, matching Stage 3 exactly).

**All four gates are now complete for Principles_of_Accounts' Paper 02 2017
Specimen.** Nothing remains deferred for this specimen (unlike Integrated_
Science's 14 held-back rows) — every locked mark point reached `mark_points`
and every question_id has a live, page-cited stem.

**Paper 032 completed 2026-07-04.** The page-16 ambiguity above resolved:
cross-checked word-for-word against the real Paper 032 question paper
(Specimen Papers bundle, pages 42-49) and confirmed page 16 genuinely
belongs to Paper 032 (items 6-8) — a CXC doc-code mislabel, not a Paper 02
continuation. `tools/extract_poa_paper032.py` extracted the Key (pages
15-17, contiguous once the page-16 question was settled, 10 items, 40
marks total — cross-referenced against the real question paper for marks
since the Key itself states none). Items 7, 9, 10 excluded
(`no_matching_objective` — see `KNOWN_CONTENT_GAPS.md`); the other 7 locked
to 36 mark_points. `tools/ingest_poa_paper032_questions.py` +
`tools/lock_poa_paper032_stems.py` (both new) wired real, page-cited stems
(pages 43-48) for all 7 — each self-contained with the shared case-study
context it needs, one wording adjustment (a "see page 7" booklet reference
with no equivalent here, reworded to "the table below," no gradeable
content changed). **All four gates now complete for BOTH Principles_of_
Accounts papers: 27 total gradeable questions (20 + 7), 163 mark_points
(127 + 36).**

Locking Paper 032 also exposed and led to fixing a real cross-paper
data-loss bug in `lock_mark_scheme.py` itself — see Stage 3's "Lock script
robustness requirements (c)" above for the full incident and fix.

### Mathematics

**Source:** a dedicated 36-page bundle PDF (like IT/POA — not embedded in
the syllabus PDF itself), `Official CXC Mathematics Mark Schemes and Keys
from Syllabus Bundle.pdf`.

**Internal document structure (confirmed via full page-by-page read before
extraction, per the Stage 1 checklist):**

| Pages | Content | Treatment |
|---|---|---|
| 1 | Title page | Out of scope |
| 2–3 | Paper 01 (MCQ) answer key | Out of scope (Paper 1 is a separate future build) |
| 4 | Paper 02 cover | Out of scope |
| 5–24 | Paper 02 Key and Mark Scheme, Q1–9 (`01234020/KMS/SPECIMEN 2025`) | **Extracted this session** |
| 25 | Paper 032 cover | Out of scope (deferred) |
| 26–36 | Paper 032 Key and Mark Scheme, Q1–3(e) (SBA-alternative project questions) | Not yet extracted — same treatment as POB's Paper 032 exclusion |

**A third, genuinely new table layout.** Neither Information_Technology's
SO\|Question\|Key\|Mark table nor Integrated_Science's Syll.-Ref table fits
this format (confirmed by direct reading, not assumed). Mathematics' Paper
02 mark scheme presents each question with a `Profiles / Total` header and
`CK / AK / R` columns (Conceptual Knowledge / Algorithmic Knowledge /
Reasoning — CXC's own profile-dimension abbreviations for this subject),
and the actual gradeable criteria are prose footnotes per lettered part
(e.g. `CK1 – CAO`, `AK1 – multiplying BBD equivalent of TT$1 by 6.45`), not
a single "Mark" integer per row.

Two format-specific defects were found and had to be designed around, not
just parsed past:

- **PyMuPDF's own text-stream order is not visual order for this PDF.**
  Confirmed on page 5: `"R1 – in standard form"` (visually BELOW
  `"CK1 – CAO"`) is emitted BEFORE it in `get_text()`'s flat stream, because
  the footnote block is a separate text run flushed out of Y-order. Every
  other layout in this module can safely iterate `get_text()`'s own line
  order; this one cannot. Fixed by grouping PyMuPDF word boxes by their own
  `(block, line)` index (reliable within a line) and then explicitly
  re-sorting the resulting lines by `(page, y)` before tokenising — see
  `_math_group_words_into_lines()` in `tools/extract_mark_scheme.py`.
- **A bare single-letter parenthesised label is genuinely ambiguous**
  (`"(i)"`/`"(v)"` are valid roman-numeral sub-parts AND valid CXC part
  letters). Resolved by requiring a bare-letter line to match the *next
  expected letter in sequence* (`a`, then `b`, then `c`, …) before it is
  accepted as a new part — anything else is treated as a roman sub-part
  marker and does not change the current part. Without this guard, `"(i)"`
  and `"(v)"` were misread as fresh parts, splitting Question 1(b)(i)'s and
  5(b)(ii)'s annotations away from their real parent part.

**Attribution granularity is the lettered part (`"(a)"`), never the roman
sub-part.** Confirmed necessary, not just simpler: some footnote blocks
genuinely span more than one roman sub-part with no reliable way to split
them — Question 9(a)'s footnote block (page 23) is 7 annotations covering
BOTH (a)(i)'s graph-marking criteria and (a)(ii)'s probability calculation,
appearing as one trailing block well after both romans' own content, with
no positional signal available to resolve which annotation belongs to
which roman without guessing. CXC's own mark scheme frequently groups
footnotes this way even for single-roman-per-annotation cases (e.g.
Question 1(c)'s footnote block covers BOTH (c)(i) and (c)(ii) as one list)
— part-level attribution matches the source's own grouping far more often
than it loses roman-level detail, and never risks a wrong fine-grained
guess.

**A real S.O.-code win.** Unlike POB/POA (no S.O. codes at all — content-
keyword fallback required) or Integrated_Science (dotted-triple codes
needing a dedicated table-column parse), Mathematics' mark scheme carries a
plain `"Specific Objectives: 1.1.3., 1.1.9., 1.1.12., 1.2.9., 1.2.10"` line
once per question, and this subject's `objective_id` scheme is *already*
3-part dotted (`MATH-2.3.17` = module.section.objective — confirmed against
the live DB, 159 objectives), so the codes map directly via the existing
`map_so_to_objective()` with zero new mapping logic. `parse_so_codes()`
(built for Economics/POB's 2-part codes) would silently reject 3-part
codes, so a dedicated `_math_parse_so_list()` was added rather than
stretching that one. This is the same coarseness Economics already
accepts — one S.O. line per QUESTION, not per part — not a new precedent.

**A bare or compound annotation is flagged, never guessed.** A footnote
with no `"– description"` (e.g. a lone `"AK1"`) has no describable
`point_text` beyond the profile code itself — per Rule 2, these are written
as `"[REVIEW NEEDED: {profile} mark, no description in source — verify
against page N]"` with `needs_manual_entry=1`, never a fabricated
description. A compound annotation (`"AK1R1"` — one criterion credited
across two profile columns at once) is also flagged for manual entry even
when it does carry a description, since collapsing two profile dimensions
into one row is a judgement call worth a human check.

**Extraction:** 89 rows across Questions 1–9, **90 total marks** (3
sections of exactly 30 each — see below). Rule 3 (block-boundary
contiguity): 0 of 21 `(question_num, question_part)` groups non-contiguous.
Stage-3 `mark_point_id` collision check: 0 collisions under either the
original or the new (`block_id` + `part_occurrence`) formula.
`mapped_objective_id`: 0 unmapped (every row's question-level S.O. codes
resolved to at least one real objective). 5 of 89 rows are
`needs_manual_entry=1` (all in Question 2(a) — bare/compound profile
annotations attached to a "Completion of table" cell with no describable
text of its own; see below).

**Content-level verification (Rule 1) found three real defects by
literally viewing the source pages, not just counting.** Every row for
Questions 1, 2, 4, 5, 6, 7, 8, and 9 (80 of 89 rows, ~90%) was cross-checked
directly against its literal source page image and, where present, that
question's own printed profile-tally row. The first extraction pass had
zero collisions and zero unmapped ids — internally clean — but was still
wrong in three ways only visible on the rendered page:

- **An "OR" alternate-method block can restate, not add to, the marks
  already earned.** Question 6(a)(i), page 15, shows two full derivations
  of the same equation, each carrying its own `AK1`/`CK1` annotation — but
  the page's own printed tally for part (a) as a whole is `CK2 AK2 R0
  Total4`, proving only ONE derivation's marks count. Naive counting
  produced 6 marks for part (a) (extra `AK1 – computation/method/process`
  and a bare `CK1` from the "OR" branch). A general "suppress everything
  after OR" rule was tried and rejected — Question 7(a)(ii) (page 18) also
  has an "OR" block, but its annotations are a single consolidated list
  placed after both methods, and one of those four genuine annotations
  sorts (by the same page-layout noise described below) fractionally
  *before* the "OR" line, so a stateful flag incorrectly dropped one of
  Question 7's real marks. Fixed instead with a small, explicit,
  hand-verified exclusion (`_MATH_OR_DUPLICATE_ANNOTATIONS` in
  `extract_mark_scheme.py`) naming exactly the 2 confirmed duplicate
  Question 6(a) segments — the same narrow-list discipline Principles_of_
  Accounts' `_SCENARIO_BLEED_FIXES` uses, for the same reason (the general
  shape isn't distinguishable from the safe case without guessing).
- **A criterion's description and its profile+count label can be
  fractions of a point apart in y, in either order.** Question 9(a)(i),
  page 23 (the "Cumulative frequency curve" graph-marking criteria), states
  each criterion as its own line ("Labels – both labels correct, 1 mark")
  with the label ("CK1") as a separate text run — sometimes sorting
  *before* its own description, sometimes the description wraps onto a
  second physical line whose tail sorts *after* the label. A plain y-sort
  (even a fixed-size y-bucket, tried and rejected after it landed on a
  coincidental bucket boundary) can't resolve this reliably. Fixed by
  clustering lines into visual rows by the y-gap to the previous line
  (not an absolute-position bucket) and breaking ties within a row by
  x0 (left-to-right reading order), then pairing a bare annotation with
  the accumulated description text since the previous annotation. This
  recovered real, sourced text for 4 of what were originally 9 flagged
  rows (`"both labels correct"`, `"every 3 points plotted correctly"`,
  `"correct scales used"`, `"Smooth curve"`) — none of it fabricated,
  all of it the literal criterion text from the page.
- **A profile code's trailing digit is not always a mark count.**
  Rendering pages 20–21 (Question 8) confirmed its own printed tally
  (`0/2/2/4` for part (a), `1/2/2/5` for part (b), `1/4/4/9` overall) was
  already exactly matched by extraction — ruling out Question 8 as the
  source of a 1-mark gap between this session's `Q7+Q8+Q9=31` and the
  PDF's own printed `"TOTAL SECTION III"` of 30. Re-examining Question
  9(a)(i) (page 23) instead: the criterion `"Plotted points – every 3
  points plotted correctly, 1 mark"` is labelled `AK2`, which the parser
  had read as "2 AK marks" — but the page's own printed tally for the
  whole of part (a) (`CK3 AK2 R2 Total7`) only reconciles if that
  criterion is worth 1 mark, matching its own explicit "1 mark" text.
  `AK2` is CXC's ordinal label ("the 2nd AK mark in this question"), not
  a mark count — and every OTHER multi-digit-subscript annotation in this
  Paper 02 (there are none besides the `AK1R1` compound, always "1") gives
  no general rule to tell the two apart from the subscript alone. Fixed
  by making the criterion line's own explicit "N mark(s)" text
  authoritative over the subscript whenever the description-pairing fix
  above succeeds (prose stating a mark value outranks a compact notation
  whose meaning has just been shown to vary).

All three fixes are documented in `extract_mark_scheme.py`'s
"Profile-annotation layout (Mathematics)" module note. After all three,
every individually re-verified question's own printed tally matches
exactly: Q1=9, Q4=9, Q5=9, Q6=12, Q7=9, Q8=9, Q9=12. All three sections
now sum to exactly 30 each (`Q1+Q2+Q3=30`, `Q4+Q5+Q6=30`, `Q7+Q8+Q9=30`)
— matching both the PDF's own printed `"TOTAL SECTION II"`/
`"TOTAL SECTION III"` lines and the real CSEC Mathematics Paper 02
convention of 3 sections × 30 marks = 90 total, which this extraction now
reproduces exactly (90, not the earlier unreconciled 91).

The 5 remaining flagged rows (Question 2(a), page 7 — "Completion of
table") are genuinely not recoverable from text: the bare `CK1`/`AK1`/`R1`/
`AK1R1` labels sit in fixed table columns next to the table's own `n=8`
and general-`n` rows, and the actual criterion (e.g. "correctly stating
n = 8", "writing the series to 8³", "correct sum, 1296") has to be read
off the table image directly — sourced content a human, not a parser,
should supply. Confirmed the row COUNT here is still correct (the printed
tally for Q2(a) alone is `CK2 AK2 R2 Total6`, exactly matching this
session's 5 flagged rows' marks: 1+1+1+2+1=6) — only the description text
is missing, not the mark itself.

**Stage 2 (verify) complete (2026-07-04).** All 20 pages (5–24) rendered
and read directly against the CSV, question by question — every printed
per-question profile tally matched exactly, including the three section
totals (`TOTAL SECTION I`/`II` printed on pages 10/17; Section III's 30
confirmed by sum after the Stage 1 fixes). The 5 Question 2(a) rows with
no describable text in the source ("Completion of table," page 7) were
resolved by reading the table directly: `correctly stating n = 8`,
`writing the series 1³+2³+...+8³ for n = 8`, `correct sum, 1296, for
n = 8`, `deriving the general formula [n/2(1+n)]² = n²/4(1+n)² for the
sum of the first n cubes`, `writing the general series
1³+2³+3³+4³+5³+...+n³` — `needs_manual_entry` cleared to 0 on all 5 (they
were never bundled content, just missing description text). **89/89 rows
`verified=1`, 0 `needs_manual_entry`, 0 unmapped.**

**Stage 3 (lock) complete (2026-07-04).** `tools/lock_mark_scheme.py
--subject Mathematics --paper paper_02` locked **342 mark_points across
21 distinct `question_id`s** (`mark_scheme_locks` row recorded,
`page_range="4-24"`). Independently verified via direct DB query, not
just the script's own printed count: 342 rows match this lock's `-qb`
`mark_point_id` pattern exactly; a separate, pre-existing 296
Mathematics `mark_points` (from an earlier, unrelated chunk-based
ingestion pass — `mark_point_id` pattern `MATH-{obj}-mark_scheme-{hash}-
...`, no `question_id`) are confirmed untouched, the same
DELETE-scoping discipline every other subject's lock uses.

**Stage 4 (wire) partially complete (2026-07-04) — Mathematics is the
FIRST subject to hit a genuine structural ceiling, not just a content
gap.** Source is Mathematics' own "Specimen Papers" bundle (`Official CXC
Mathematics Specimen Papers from Syllabus Bundle.pdf`, pages 33–60 — a
separate document from the Mark Schemes bundle, same two-bundle pattern as
IT/POA/Econ). Before extracting, every one of the 21 locked `question_id`s
was checked against the real specimen text: **11 depend on a diagram
(bar/coordinate/circle/velocity graph, a Venn diagram whose completion
marks require no stateable value, or an image-only data point) or are a
physical drawing/construction task no typed answer can satisfy —
confirmed no mechanism exists anywhere in this codebase (schema, any
`backend/static/*.html` page, or any `app.py` quiz/practice route) to
attach an image to a quiz question and display it during a session.** The
only image-adjacent feature (`visual_pages`/`/api/visual/{objective_id}`)
is a Gemini-generated Learn-panel teaching visual keyed by `objective_id`,
unrelated to `question_id`/`chunk_id`. Building real diagram support is a
separate feature, deferred rather than fabricated around — see
`KNOWN_CONTENT_GAPS.md`'s "Mathematics" section for the full per-question
breakdown, including two (`qb8(a)`, `qb8(b)`) that an initial pass wrongly
judged text-answerable and a closer re-read of the mark scheme's own
reasoning corrected.

`tools/ingest_math_specimen_questions.py` (new) hand-transcribes the 10
question_ids confirmed fully self-contained in text (the diagram, where
one exists, is a visual aid only — every fact the mark scheme's own
reasoning uses is already stated in the stem) into a reviewable CSV, with
one confirmed CXC production defect corrected rather than left verbatim:
Question 1(a) prints `(3.29)²` in the specimen, but only `(32.9)²`
reconciles with the already-locked mark scheme's own worked answer
(3589.7) — Ricky confirmed using 32.9 so the question is actually
gradeable. `tools/lock_math_specimen_stems.py` (new, mirrors
`lock_poa_specimen_stems.py`) inserted **10 stem chunks, 0 with
page=NULL**, reusing an existing `content_type='specimen'` document row
for this same PDF (143 unrelated chunks from an earlier generic ingestion
pass, confirmed untouched). The real `/api/questions/{subject_id}` query
was run directly (not just the lock script's own printed summary):
**10 gradeable Mathematics questions** confirmed live.

**Session 2 (2026-07-04) — image support built, scoped to Mathematics
only.** New `question_images` table (migration m024, keyed on `chunk_id`),
`GET /api/question-image/{chunk_id}` (serves via `FileResponse`, same
pattern as `visual_pages`), `image_url` added to both quiz-picker
endpoints, and a conditional `<img>` in `quiz.html`. Rechecking the 11
deferred question_ids against real rendered images (not just text) found
the fix only cleanly unlocks **7** of them (Q3(c), Q4(a), Q5(b), Q6(c),
Q7(a), Q8(a), Q9(b) — full-page renders saved under
`{SSD_ROOT}/08_QUESTION_IMAGES/Mathematics/`); the other 4 need something
beyond an image or nothing at all: `qb5(a)` is a pure compass construction
(no typed answer ever satisfies it), `qb8(b)` and `qb9(a)` each bundle a
physical drawing/annotation mark into the same locked question_id as their
text-answerable marks (re-splitting the mark scheme itself would be
needed, not more extraction), and `qb1(c)`'s "diagram" turned out to be
plain digital-readout digits once actually rendered and read — transcribed
as text, no image needed at all. **18 gradeable Mathematics questions**
now live (up from 10), verified via the real `/api/questions` query AND
in a live browser session (Q7(a) shows its diagram; Q1(c) correctly shows
none).

Two things found and fixed along the way, both documented in full in
`KNOWN_CONTENT_GAPS.md`'s "Mathematics" section: **a third confirmed CXC
production defect** (Q7(a)'s point P sits at (4,-1) in the diagram, but
the locked mark scheme says `OP=(3,-1)` — shown as printed, per Ricky's
call, since the grading model never sees the stem or the mark scheme's
value anyway, only the student's answer and each mark point's bare text);
and **a real, non-cosmetic bug**, not just an incomplete field: the reused
specimen `documents` row had `paper=NULL`/`year=NULL`, which silently
broke the quiz page's Paper dropdown entirely (`GET /api/filters` requires
`paper IS NOT NULL`) even though all 18 questions were correctly locked —
fixed by backfilling the row and making `_ensure_specimen_doc_id()`
self-healing so it can't regress.

**Follow-up fix (2026-07-04) — images cropped to the diagram, not the
full page.** The 7 images above were originally saved as full-page
2.5x renders; live browser testing showed this required excessive
scrolling in the quiz card to reach the actual diagram, past a header,
question-stem text (already duplicated in `stem_text`), and the
CXC booklet's "DO NOT WRITE IN THIS AREA" margin/barcode furniture.
Re-rendered all 7 with a manually-determined per-page `clip=fitz.Rect(...)`
(visually verified against each source page before finalizing — no
automated bounding-box detection: a first attempt using
`page.get_drawings()` unioned to a rect nearly spanning the whole page,
since CXC's decorative page-border brackets and barcode box are
themselves vector drawings, indistinguishable from the real diagram by
bounding box alone) at 3x scale, showing only the diagram itself.
Overwrote the same 7 files in place at
`{SSD_ROOT}/08_QUESTION_IMAGES/Mathematics/` — no DB change, `chunk_id`
and `image_path` unchanged. Verified live: `/api/question-image/MATH-qb7(a)v1-stem`
now serves the cropped 840×1020 image (was a much larger full-page
render), `<img>` renders correctly with no container clipping
(`.question-card`'s `overflow:hidden` has no `max-height`, so it never
truncates — it only rounds corners).

**Paper 032 (pages 25–36) tried, then deferred (2026-07-04).** Attempted
against the same `math_profile` layout Paper 02 uses. Found and fixed two
real, general parser bugs along the way (kept — verified not to regress
Paper 02's 89 rows / 90 marks): (1) Paper 032's first sub-part sometimes
combines the letter+roman on one line (`"(a) (i)"`) rather than Paper
02's always-separate convention, which silently produced ZERO segments
for Questions 2 and 3 entirely; (2) an annotation's dash-description can
word-wrap across further lines confined to a narrow right-margin table
column, interleaved with unrelated content at other x-positions — fixed
with an x0-gated (`x0 > 300`) lookahead, gated after an unconditional
version falsely merged an unrelated bullet fragment into Question 1(a)'s
annotation (both sat within 1.2pt of each other in the ordinary left
margin, where x0 alone can't distinguish a wrapped annotation from
adjacent unrelated prose). Even with both fixes, extraction only
reconciled **30 of Paper 032's true ~60 marks** (Q1: 16/20, Q2: 5/20,
Q3: 9/20) — the remaining gaps are format variants absent from every
Paper 02 question: bare mark statements with no CK/AK/R code at all,
multi-paragraph cloze/fill-in-the-blank exercises with answers
interleaved inline, and a pie-chart/bar-graph criteria format. Given
Paper 032 is CXC's alternative-to-SBA paper — grading one exemplar
solution to an open-ended student research project, not a fixed question
every student answers identically — and the escalating, genuinely novel
parsing work each further format variant would need, Ricky confirmed
stopping here rather than continuing to build bespoke parsing for it,
the same treatment Principles_of_Business's Paper 032 already received.
See `KNOWN_CONTENT_GAPS.md`'s "Mathematics" section for the full
per-format breakdown.

### English

**Source:** a dedicated 38-page bundle PDF (like IT/POA/Mathematics — not
embedded in the syllabus PDF itself), `Official CXC English A Mark Schemes
and Keys from Syllabus Bundle.pdf`, at
`D:\GPT Folder CSEC\Organized_CSEC_2027\English A\Mark Schemes\`.

**Internal document structure (confirmed via direct page read, 2026-07-04):**

| Pages | Content | Treatment |
|---|---|---|
| 1 | Title page | Out of scope |
| 2 | Paper 01 (MCQ) answer key, 60 items (Question/Key/Syllabus Objective/Module/Skill) | Out of scope (Paper 1 is a separate future build, same as every other subject) |
| 3 | Paper 02 cover | Out of scope |
| 4–22 | Paper 02 MARK SCHEME, Modules 1–3 (`01218020/KMS/SPEC`) | Not yet extracted |
| 23 | Paper 032 cover | Out of scope |
| 24–38 | Paper 032 KEY & MARK SCHEME, Q1–3 (`01218032/KMS/SPEC 2025`, alternative-to-SBA) | Not yet extracted |

**This is Step 1.1 only (page location) — Stage 1 extraction has NOT
started.** Flagging now rather than after starting extraction, because a
direct read of both papers found a genuinely different scoring shape from
every subject built so far, one that may not fit the pipeline's existing
`GRADING_SCHEMA` (flat, per-point boolean `awarded`) at all:

- Both papers score against three named Profiles — **Profile 1 =
  Understanding, Profile 2 = Analysing, Profile 3 = Evaluating and
  Creating** — using **holistic band descriptors with point RANGES per
  quality tier**, not discrete bulleted mark points. Example, Paper 02
  Question 1(b) rubric (page 4): *"Poor ability to organize arguments
  0-1... Poor ability to use language accurately"* scored across a
  continuous range, and the Module 1 essay rubric (page 22) awards
  `0-2`/`0-1`-style band scores against prose descriptors ("consistent
  point of view, awareness of audience, supporting details") rather than
  a checklist of independent yes/no points.
- This is a different problem from the "tiered exclusivity" rows already
  logged as a known limitation under the Award-capping section above — that
  was a handful of rows per subject with mutually-exclusive options within
  an otherwise normal bulleted mark scheme. Here, the band/range structure
  looks like it spans most or all of Paper 02 (an essay-response paper by
  design), so it isn't a few rows to flag `needs_manual_entry` — the
  underlying scoring model itself may need extending (e.g. a banded-score
  point type) before real rows can be extracted at all.
- Paper 032 looks more tractable on a first read: Question 1(a) uses more
  conventional discrete-ish language ("Award 2 marks for a full response…
  Award 1 mark for a partial response") that's closer to POA's/POB's
  existing pattern. Not yet confirmed across all of Paper 032's parts.

**Recommendation before continuing:** decide, with Ricky, whether to (a)
design a banded/holistic scoring extension to `GRADING_SCHEMA` before
attempting English Paper 02, (b) extract only Paper 032 first (its
partial-credit language is closer to what the pipeline already handles),
or (c) treat Paper 02 as a documented structural limitation for now (same
treatment as Mathematics' Paper 032 SBA-alternative exclusion) and log it
in `KNOWN_CONTENT_GAPS.md` rather than force-fitting it into the existing
per-point boolean model.

**Paper 032 Stage 1 (extract) complete (2026-07-04) — option (b) taken.**
Ricky chose to extract Paper 032 first. A dry-run of the generic
`extract_mark_scheme.py --subject English --paper paper_032` parser
confirmed it does NOT fit this document either (produced nonsense part
labels like `Q1g8(a)g2`, `Q3g2(i)(ii)g1`) — no S.O. codes, multi-page
dual-column "GROUPS & FEATURES / TECHNIQUES" tables, and rubric prose
rather than flat bulleted mark lists. Built a bespoke, hand-curated
script instead, `tools/extract_english_paper032.py` (same precedent as
`tools/extract_poa_paper032.py`), transcribing all 75 rows directly from
a full page-by-page read of pages 24–38:

- **Question 1** (15 marks): (a) 3 required items, 2 marks each (main
  issue per text — Profile 1); (b) any 1 of 3 candidates, 3 marks each,
  capped at 3 (medium-suitability explanation per text — Profile 3);
  (c) any 2 of 12 candidates, 3 marks each, capped at 6 (technique +
  effectiveness per text, 12 technique-blocks spanning pages 26–31 —
  Profile 2).
- **Question 2** (15 marks): (a) any 3 of 6 candidates, 1 mark each,
  capped at 3 (oral-presentation guidelines — Profile 1); (b) any 3 of
  13 candidates, 1 mark each, capped at 3 (main-idea topics — Profile 2);
  (c) — see the confirmed defect below.
- **Question 3** (30 marks, a Personal Response writing-task rubric):
  (a)/(b)/(c) each 3 required items, 2 marks each (content, organisation,
  language — Profiles 1/2/3); (d) any 3 of 5 candidates, 2 marks each,
  capped at 6 (word choice — Profile 3); (e) any 3 of 4 candidates, 2
  marks each, capped at 6 (voice/style — Profile 3, by elimination since
  this part prints no explicit profile label but the Profile Marks
  Summary table's Q3 row only reconciles with (c)+(d)+(e) all Profile 3).

**Confirmed CXC production defect — Question 2(c).** The printed inline
`"3 + 3 = (6 marks)"` does not reconcile with Question 2's own `"Total 15
marks"` line, nor with the document's "Profile Marks Summary" table, nor
with that table's grand `Total` row (`[60, 15, 21, 24]`) — all three
independently require 2(c) = **9** marks (6 for "group/individual
features," any 6 of 12 candidates; 3 for "techniques," any 3 of 8
candidates), not 6. Same class of defect as Economics' `qb6(d)`,
Integrated_Science's Q4, Principles_of_Accounts' page 16, and
Mathematics' `(3.29)²` typo. The reconciled value (9) is used; all 20 of
Question 2(c)'s rows carry `needs_manual_entry=1` so Stage 2 explicitly
re-confirms this specific reconciliation. Full writeup in
`KNOWN_CONTENT_GAPS.md`'s "English" section.

**Verification before handoff:** every question's rows sum to its own
printed total (Q1=15, Q2=15, Q3=30, grand total=60) — confirmed
programmatically, zero silent mismatches. `tools/lock_mark_scheme.py`'s
own Stage 3 checks were run against the CSV ahead of time (not yet
locked — Stage 2 is Ricky's manual pass): 0 `point_group_id` collisions,
0 rows with a null `source_page`, 0 rows with both `parser_artifact=1`
and an `excluded_reason` set. Objective mapping is thin on the
content-based fallback (16 of 75 rows) — expected, not a defect; see
`KNOWN_CONTENT_GAPS.md`. CSV at
`04_REPORTS/English_paper_032_mark_scheme_review.csv`, 75 rows, awaiting
Ricky's Stage 2 verify.

**Paper 032 Stage 2 (verify) complete (2026-07-04).** The content-based
keyword fallback's low mapping rate (16/75) turned out to be a
structural mismatch, not a corpus gap: English's syllabus objectives are
generic SKILL statements ("trace the development of main and subordinate
ideas") that share essentially no vocabulary with concrete exam content
about a specific topic (single fathers, screen time), so keyword overlap
fails regardless of how the candidate pool is scoped — confirmed by
testing a tightly-scoped search (same skill-profile section only) which
still returned zero shared keywords against several rows. Remapped all
75 rows by direct content judgment instead: 49/75 now map to a real
objective_id; the 20 Question 2(c) rows are unaffected (still
`needs_manual_entry=1`, unrelated to this pass). Every `point_text` was
spot-re-checked against the source PDF pages before setting `verified=1`
on the 49 (now 55 minus the 6 below) eligible rows.

**Genuine content gap found — Question 2(a) (6 rows, 3 marks, "any 3 of
6" oral-presentation guidelines).** Vocal behaviours, avoiding a
monotone, physical behaviours, gestures/posture/facial expressions, eye
contact, and time management are all ORAL DELIVERY technique — a skill
genuinely absent from English's 76 objectives (which cover reading
comprehension and written/literary composition, not spoken presentation
delivery). Checked directly against the full objectives list; no
plausible match exists — same standard as the POB market-structures and
POA items-7/9/10 precedents. Flagged
`excluded_reason='no_matching_objective'` on all 6 rows so Stage 3 can
lock the rest of the paper without Rule 1 blocking it; this 3-mark
component stays permanently ungraded unless a future syllabus revision
adds a relevant objective. Full writeup in `KNOWN_CONTENT_GAPS.md`.

**Final Stage 2 state:** 49 rows eligible and `verified=1` (ready to
lock), 6 excluded (the gap above), 20 deferred (`needs_manual_entry=1`,
Question 2(c)). All Stage 3 pre-lock checks pass: 0 blocking rows, 0
null source pages, 0 unmapped-eligible rows, 0 collisions. Stage 3 (lock)
has NOT been run — that is a separate, deliberate step.

**Paper 02 Stage 1 (extract) complete (2026-07-04).** Read pages 4–22 in
full, confirming the structure the earlier flag anticipated: all three
modules follow the identical two-question shape —

| Module | Short-answer Q (10 marks) | Essay Q (30 marks) | Module total |
|---|---|---|---|
| 1 (Informative) | Q1 | Q2 (letter of complaint) | 40 |
| 2 (Literary) | Q3 | Q4/5 (short story — shared rubric, candidate's choice of prompt) | 40 |
| 3 (Persuasive) | Q6 | Q7 (persuasive essay) | 40 |

Grand total: 120 marks. Built via a new bespoke script,
`tools/extract_english_paper02.py` (the generic parser was not even
tried — Paper 032's dry-run already proved it doesn't fit this
subject's mark scheme at all).

- **Each 10-mark question decomposes cleanly**, the same shape as Paper
  032: (a) one required point, 3 marks, Profile 2 (identify the writer's
  purpose / describe the setting); (b) any 3 of 4 candidates, 1 mark
  each, capped at 3, Profile 1 (summary points); (c) a 4-mark "Use of
  Language" quality band (Excellent/Good/Fair/Weak) — NOT atomic, see
  below. 18 marks total across Q1/Q3/Q6 are genuinely auto-gradeable —
  extracted as real mark_point candidates, same quality bar as Paper 032.
  (Question 6's second part is printed as "(c)" in the source with no
  "(b)" appearing anywhere — a label-numbering slip, same class as other
  subjects' confirmed production defects — treated as Q6's second part
  regardless of its printed letter.)
- **Each 30-mark essay question is genuinely, entirely holistic** — no
  atomic checklist content exists in it at all. Q2 (letter of complaint)
  is marked against 9 named criteria that are themselves quality
  judgments (e.g. "Relevance and clarity of information — 3 marks," not
  a checklist of 3 one-mark facts). Q4/5 (short story) and Q7 (persuasive
  essay) are marked by full 6-band analytic rubric grids across three
  dimensions (Content/Argument, Organization, Language), each band a
  multi-sentence quality descriptor with a mark RANGE (e.g. "14-16:
  excellent... seamless integration" down to "0: implausible, little to
  no relevance"). This confirms the concern raised when Paper 032 was
  extracted: the flat boolean `GRADING_SCHEMA` cannot express "this
  response falls in the Good/11-13 band" — there is no partial-credit
  axis for a single criterion, only awarded/not-awarded at a fixed
  weight. **Rather than fabricate false atomic sub-points** (which would
  misrepresent how CXC actually scores this content), every holistic
  criterion is captured as ONE row, `needs_manual_entry=1`, `marks_value`
  = that criterion's maximum, and `point_text` a faithful (but
  necessarily condensed — the full rubric text runs to several thousand
  words) summary of the band scale's top and bottom ends. Nothing is
  silently dropped: all 102 of the 120 total marks are represented in the
  CSV, just correctly excluded from auto-grading until a banded-scoring
  schema extension is designed (or a human teacher grades it directly
  from the row's summary + the source page cited in `source_page`).
- **Verification:** every question's rows sum to its own printed total
  (Q1=10, Q2=30, Q3=10, Q4/5=30, Q6=10, Q7=30 → 120), confirmed
  programmatically. Stage 3 checks run ahead of time (not yet locked):
  0 `point_group_id` collisions, 0 null `source_page`, 0 overlapping
  artifact/excluded classification. 15 rows eligible (the atomic
  content), 18 rows `needs_manual_entry=1` (the holistic content — by
  design, not a defect). CSV at
  `04_REPORTS/English_paper_02_mark_scheme_review.csv`, 33 rows, awaiting
  Ricky's Stage 2 verify (the 15 atomic rows can lock into mark_points
  once verified; the 18 holistic rows remain blocked pending a decision
  on how — or whether — to grade essay-writing tasks in this system).

**Paper 02 Stage 2 (verify) complete (2026-07-04).** Objective mapping
for all 33 rows assigned by hand rather than keyword search, using the
document's own explicit MODULE 1/2/3 headers plus each row's Profile
label (Understanding/Analysing/Evaluating and Creating) — a direct,
deterministic route to the right `ENG-{module}.{section}.` prefix, since
English's `objective_id` scheme is organised by exactly this Module ×
Profile structure. Within each derived section, the specific objective
was picked by content match (e.g. Q1(b)'s "points for summary" →
`ENG-1.1.6` "Extract specific information from what is read, heard or
viewed"; Q7's Evaluating-and-Creating criterion → `ENG-3.3.4` "Present a
logical argument using suitable techniques," a near-exact wording match).
**33/33 rows mapped (100%)** — no gaps found for Paper 02, unlike Paper
032. Every atomic row's `point_text` was spot-re-checked against a fresh
re-read of the source pages before setting `verified=1` on all 15
eligible rows. All Stage 3 pre-lock checks pass: 0 blocking rows, 0 null
source pages, 0 unmapped-eligible rows, 0 collisions — the 15 atomic
rows are ready to lock; the 18 holistic rows stay correctly deferred.

**Stage 3 (lock) complete for BOTH papers (2026-07-04).**
`tools/lock_mark_scheme.py --subject English --paper paper_032` locked
**49 mark_points** (`mark_scheme_locks` row, `page_range="24-38"`);
`--paper paper_02` locked **15 mark_points** (`page_range="4-22"`), run
immediately after to confirm the composite `(subject_id, page_range)`
key fix (from the Principles_of_Accounts cross-paper incident) holds for
a second multi-paper subject. Independently verified via direct DB
query: **64 total `ENG-*-qb*` mark_points** (49 + 15), grouped by
`source_page_range` into exactly the two expected buckets with zero
overlap — locking Paper 02 did not touch Paper 032's rows. The 38
`needs_manual_entry` rows (18 + 20) and 6 `excluded_reason` rows
correctly stayed out of `mark_points`, matching each CSV's skip counts
exactly. Test suite: 749 passed, 1 skipped.

**English mark scheme build is now live for both papers' atomic content**
(64 gradeable mark points).

**Cross-paper `question_id` collision found and fixed (2026-07-04),
before Stage 4 could proceed.** `lock_mark_scheme.py`'s `build_question_id`
derives `question_id` purely from `question_block_id`/`question_part`/
`part_occurrence`, with no paper marker at all — every prior multi-paper
subject (POB, IT, IntSci, POA, Mathematics) happened to avoid collision
only because their two papers never reused the same question numbers.
English's Paper 02 and Paper 032 both use question numbers 1/2/3, so 4
`question_id`s (`ENG-qb1(a)v1-stem`, `1(b)`, `3(a)`, `3(b)`) were
SHARED between two completely unrelated questions — confirmed live via a
direct query: `ENG-qb1(a)v1-stem` held 4 rows / 9 marks, mixing Paper
032's "state the main issue in each text" (3 rows, 6 marks) with Paper
02's "state the writer's purpose" (1 row, 3 marks). Left unfixed, the
quiz picker would have presented one nonsensical merged "question." Fixed
at the DATA level rather than the shared `lock_mark_scheme.py` formula
(zero blast radius to any other already-wired subject, all of which
depend on the existing unqualified format): `extract_english_paper02.py`
and `extract_english_paper032.py` now write `question_block_id` as
`"02-{q_num}"` / `"032-{q_num}"` instead of the bare question number.
(Confirmed `mark_group_id`'s raw, still-unqualified format is NOT a
similar risk — `grade.py`'s `fetch_mark_points()` always scopes strictly
by `question_id` first, so two different questions' mark_group_id values
are never fetched together regardless.) Both CSVs patched to match and
both papers re-locked; independently re-verified: **15 distinct,
non-colliding `question_id`s** (6 from Paper 02, 9 from Paper 032), 64
mark_points total, unchanged.

**Stage 4 (wire) complete (2026-07-04).** Real, page-cited question text
— what a student actually reads, not the mark scheme's answer-guidance
text — extracted from the SEPARATE "Specimen Papers" bundle (`Official
CXC English A Specimen Papers from Syllabus Bundle.pdf`, pages 21-43
Paper 02 / 45-55 Paper 032) via `tools/ingest_english_specimen_questions.py`,
hand-transcribed directly (same precedent as the Mathematics specimen
script — only 15 rows, no PDF regex parsing needed). Two things confirmed
by reading the real paper rather than inferring from the mark scheme:

- Question 6's second part is genuinely labelled **"(b)"** in the real
  exam paper, even though `mark_points` calls it "(c)" internally (the
  MARK SCHEME document itself mislabels it that way — see
  `extract_english_paper02.py`'s docstring). The wired stem uses the
  real "(b)" so a student isn't confused against their own exam paper.
- Paper 02's short-answer "(b)" parts are printed as single **7-mark**
  questions in the real exam (3 content marks + 4 language-quality marks
  combined into one prompt), but only the 3 content marks are currently
  locked. Each such stem says so explicitly ("3 marks graded here — the
  real exam also assesses language quality separately for 4 more marks,
  not yet gradeable by this system") rather than silently showing a
  mismatched total.

**Design decision — Paper 032's Question 3.** The real exam has ONE
undifferentiated creative-writing prompt ("create an original
response..."), but the mark scheme grades it against 5 independent
criteria (Content/Organisation/Language/Word Choice/Voice), each already
locked as its own `mark_points` group under its own `question_id`. Rather
than leave 4 of the 5 groups unreachable, the SAME real prompt is wired
as the stem for all 5 `question_id`s, each with a short suffix naming
which single criterion that entry grades — so the quiz picker
intentionally shows 5 "Question 3" entries; this is a deliberate design
choice to keep all 30 locked marks reachable, not a duplication bug.

`tools/lock_english_specimen_stems.py` (mirrors
`tools/lock_poa_specimen_stems.py`) inserted **15 stem chunks, 0 with
page=NULL**. Found and fixed one more cosmetic gap in passing: a
PRE-EXISTING `content_type='specimen'` documents row for English (from
an earlier `ingest_v2` pass, with 83 other chunks already bound to it)
had `paper`/`year` both NULL — backfilled to `'Specimen Papers (02 +
032)'`/2025 (same class of gap as Mathematics' Paper 02 note above).
Independently verified via the EXACT SQL the live `/api/questions`
endpoint runs (not just the lock script's own internal check): **15
gradeable English questions** now live in the quiz picker. Full test
suite: 749 passed, 1 skipped.

**English now has real, wired, gradeable quiz questions for the first
time.** The 102 holistic essay-rubric marks (Q2, Q4/5, Q7) remain
deferred pending a design decision on banded scoring; Question 2(c)'s
reconciled-but-unresolved rows remain deferred pending Ricky's
confirmation of that reconciliation. No stems were wired for either —
there is nothing locked in `mark_points` to grade them against.

---

## Build tracker

To be added to CLAUDE.md as a new section, separate from the Build Stage Tracker and Bootstrap Layer Tracker:

```
## Mark Scheme Layer Tracker

| # | Task | Status |
|---|---|---|
| MS-0 | Stage 0 — question_num backfill (all subjects) | ⬜ Not started |
| MS-1 | Stage 1 — Economics extract + review CSV | ✅ Complete |
| MS-2 | Stage 2 — Economics manual verify | ✅ Complete |
| MS-3 | Stage 3 — Economics lock + mark_points insert | ✅ Complete |
| MS-4 | Stage 4 — quiz picker + grader wire-up (Economics first) | ⚠️ Partial |
| MS-5 | Stage 5 — rollout to remaining 6 subjects | ⬜ Not started |
| MS-6 | Stage 6 — Subject Reports fallback (deferred) | ⬜ Not started |

**MS-0 flag:** checked whether the Stage 0 backfill actually ran for Economics —
`tools/backfill_question_num.py` does not exist anywhere in the repo, and no
`tests/test_backfill_question_num.py` exists either, so the dedicated Stage 0
script was never built or run. Some `chunks.question_num` values are populated
for Economics past-paper chunks regardless (70/191 non-NULL), but that appears
to come from another ingestion path, not a confirmed Stage 0 pass. Left as Not
started rather than marked complete on assumption.

**MS-3 note:** 316 rows reviewed, 224 eligible, 529 mark_points locked.

**MS-4 note:** Rule 2 NULL-page guard live in quiz picker and lock script.
However all 21 live Economics -stem chunks still have page=NULL, so 0 questions
currently surface in the quiz picker. Stem page backfill still required before
Economics grading is actually usable.

**POB Paper 02 note:** Extraction complete (182 rows). Stage 2 review complete
— 182/182 `verified=1`, zero classification orphans (68 ready-for-lock / 10
artifact / 0 excluded / 108 manual-entry, 4 of which also carry artifact=1).
Objective mapping: 168 of 172 eligible rows mapped (content-based fallback +
manual review); the remaining 4 are a genuine content gap (Question 3(a)(i),
market structures — see `KNOWN_CONTENT_GAPS.md`), not an unresolved mapping
defect. Lock (Stage 3) NOT yet run — a dry-run has not been re-verified since
mapping coverage reached 168/172. Paper 032 (pages 130–137) not yet started.
```
