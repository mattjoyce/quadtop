---
id: 31
status: done
priority: Normal
blocked_by: []
assignee: "@claude"
tags: [quadtop, review]
---

# Fix decoder and parser correctness issues

Review single-lens signals from Leveson x Hoare and Hickey x Armstrong.

## Acceptance criteria
- `battery_state` reads amps signed, so -1.5 A doesn't show as 653.86 A.
- `attitude`, `raw_imu` and `board_info` tolerate short payloads, as decode.py's docstring claims. A prefix test feeds every decoder every prefix of its fixture with no exception.
- The parser resyncs by one byte after a bad checksum instead of dropping the claimed frame.
- One `armed()` predicate, deriving the bit from the ARM box index.
- Erase waits use `stop.wait`, and its timeout covers a 16 MB NOR erase.

Source: `docs/reviews/luminary-quadtop-2026-12-11/00-collation.md`.

## Narrative
- 2026-12-11: Done. `battery_state` reads amps signed. `attitude` returns {} for a short reply and `raw_imu` zero-fills, so decode.py's "tolerates short payloads" claim is now checked by `tests/test_robustness.py`, which feeds every decoder every prefix of every reply in every fixture. The parser resyncs one byte on after a bad checksum and skips v2 lengths over 8 KiB; both tests fail on the old parser. `decode.armed(modes, bits)` is the single armed predicate and uses ARM's box index. Erase polls with an injected `wait` (the poller passes `stop.wait`) and its timeout is 400 s. The supervisor test now uses an unexpected ValueError, since a short ATTITUDE no longer raises. (by @claude)
