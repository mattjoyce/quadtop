---
id: 29
status: done
priority: Normal
blocked_by: []
assignee: "@claude"
tags: [quadtop, review]
---

# Find flight controllers on other USB chips

Review C6. `find_port` matches only Betaflight or BETAFPV by-id names, misses ttyUSB (CP210x, CH340) boards, and falls back to any ttyACM0..3, which it then locks.

## Acceptance criteria
- Scan every /dev/serial/by-id entry and ttyACM/ttyUSB, and confirm with an API_VERSION probe within 1 s before keeping the flock.
- A non-FC device is skipped, not locked.
- Unit tests over a fake /dev tree.

Source: `docs/reviews/luminary-quadtop-2026-12-11/00-collation.md`.

## Narrative
- 2026-12-11: Done. `candidate_ports` lists by-id devices (Betaflight or BETAFPV names first, then any other) and then bare ttyACM and ttyUSB without a by-id link. `find_port` opens each, asks API_VERSION with a 1 s timeout and keeps the first that answers; ports held by another quadtop are skipped. `tests/test_ports.py` covers ordering, a CP2102 FC behind a non-FC device, nothing answering, and a busy port. Cost: with no FC plugged in, each non-FC serial device adds up to 1 s per reconnect attempt. Still to check on hardware: the Air75 II is found as before (deploy pending). (by @claude)
