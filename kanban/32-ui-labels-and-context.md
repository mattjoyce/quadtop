---
id: 32
status: done
priority: Normal
blocked_by: []
assignee: "@claude"
tags: [quadtop, review]
---

# Fix misleading labels and add missing context on screen

Review Tufte x Majors findings M4 to M7 and T2 to T6.

## Acceptance criteria
- Header says NO USB (or NO FC); radio loss says no RX.
- Overview has an RX row (ok or FAILSAFE); RSSI shows n/a when the FC has no RSSI source; RC-derived values dim in failsafe.
- Sticks page shows every AUX channel that has a configured range, not just AUX1 to AUX4, and marks the range on each bar.
- Header paints the battery field warn or bad.
- Battery warnings use the FC's own battery state instead of fixed per-cell thresholds; capacity shown as used/total.
- Sparklines print min and max; NOISE is renamed to what it measures.

Source: `docs/reviews/luminary-quadtop-2026-12-11/00-collation.md`.

## Narrative
- 2026-12-11: Done. Header says NO USB; radio loss reads "no RX". Overview's RSSI row became RX: FAILSAFE when Betaflight reports RX_FAILSAFE, else ok with RSSI, or "rssi n/a" when RSSI is 0 (no source set) instead of a red 0%. Stick values and bars dim in failsafe because they are rxfail values. Sticks shows every AUX channel with a configured range (up to four rows, then "also AUXn: see Info"), and each AUX bar shades its mode ranges with ░. The header paints the battery field with the FC's own battery state (WARNING, CRITICAL), falling back to per-cell thresholds; BATT shows used/capacity mAh. Trends print each spark's min-max, and NOISE is now MOTN because a 15 Hz gyro sample measures handling, not motor noise. `tests/test_labels.py` covers these. Not done: per-axis motion sparks and colouring bars by threshold (review T4, T8). (by @claude)
