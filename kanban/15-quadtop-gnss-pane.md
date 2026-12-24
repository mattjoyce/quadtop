---
id: 15
status: backlog
priority: Normal
blocked_by: []
tags: [quadtop, gnss, feature]
---

# GNSS pane in quadtop

Show the Cardputer's own position, fix and satellite count, for a home point and range from the pilot.

## Notes
- quadtop would own the EXT5V rail while the pane is enabled, and restore it on exit, the way the stock GPS app does.
- NMEA parsing can stay pure and tested, like `decode.py`.

## Narrative
- 2026-12-11: Split into the quadtop repo. This was blocked by M5 card 14 (fit the GNSS antenna and get a first fix), which stays in the M5 workspace; check it before starting. (by @claude)
