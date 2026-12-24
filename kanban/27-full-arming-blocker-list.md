---
id: 27
status: done
priority: High
blocked_by: []
assignee: "@claude"
tags: [quadtop, review]
---

# Show the full arming-blocker list

Review M1. The footer cuts the blockers at 39 characters with no marker, and the Info page's Block row truncates too, so the full answer to "why won't it arm" appears nowhere.

## Acceptance criteria
- The footer shows +N when it clips.
- Overview (with the duplicate MODE row and kHz figure removed, review T1) or a dedicated view shows every blocker, wrapped.
- Blockers are ordered by what to fix first, matching the docstring in decode.py, or the docstring is corrected.
- A test with six blockers shows all six somewhere.

Source: `docs/reviews/luminary-quadtop-2026-12-11/00-collation.md`.

## Narrative
- 2026-12-11: Done. Overview's MODE row (a repeat of the header) became WHY, which lists the blockers or says "ready when the ARM switch is on"; the loop row dropped its duplicate kHz figure. The footer and WHY row end in `+N` when they clip. Info wraps the full list across rows, so every blocker is readable by scrolling. Kept bit order and corrected the decode.py docstring rather than inventing a severity order. `tests/test_blockers.py` checks a six-blocker case. Open question for later: the footer repeats WHY on Overview; it could show something else there. (by @claude)
