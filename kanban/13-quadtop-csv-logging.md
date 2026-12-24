---
id: 13
status: backlog
priority: Normal
blocked_by: []
tags: [quadtop, feature]
---

# CSV telemetry logging in quadtop

The design names an `l` key that toggles CSV logging of the live tiers. Not built.

## Notes
- Log the slow tier (battery, RSSI, arming flags, CPU) and optionally the fast tier, with monotonic and wall-clock time.
- Write beside the blackbox logs under `$QUADTOP_LOG_DIR`. Show a REC marker in the header.
- Mind SD wear and the 352 MB of RAM: stream to the file, don't buffer.
