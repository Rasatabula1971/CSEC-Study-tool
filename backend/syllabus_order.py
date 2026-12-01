# PHASE: runtime
"""
backend/syllabus_order.py
=========================
Numeric ordering for syllabus numbers.

`syllabus_sections.section_num` and `objectives.objective_num` are TEXT columns,
so SQL `ORDER BY` sorts them as strings: '1', '10', '11', '2' (and '2.10' before
'2.9'). `CAST(section_num AS INTEGER)` is not a fix either -- it reads only the
part before the first dot, so Mathematics / Integrated_Science / English sections
'1.1', '1.2', ... all cast to 1 and their objectives interleave.

`dotted_sort_key` is the one place that gets this right. Fetch rows, then sort in
Python with it. Pure stdlib, no DB access, no cloud imports.
"""


def dotted_sort_key(value) -> tuple:
    """Numeric sort key for dotted syllabus numbers: '2.9' < '2.10', '9' < '10'.

    Each dot-separated part becomes (0, int) when numeric, else (1, str), so a
    stray non-numeric part ('2a') sorts after the numeric ones instead of
    raising. None / '' count as non-numeric, so an unnumbered row sorts last
    rather than ahead of section 1.
    """
    parts = str(value or "").strip().split(".")
    return tuple((0, int(p)) if p.isdigit() else (1, p) for p in parts)
