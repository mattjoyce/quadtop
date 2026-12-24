---
id: 30
status: done
priority: Normal
blocked_by: []
assignee: "@claude"
tags: [quadtop, review]
---

# Compute the log location once and compare by hash

Review C8. The craft slug is computed three ways (ui.py falls back to "quad"), and NOT SAVED compares byte totals that won't match after an MSC copy.

## Acceptance criteria
- One pure `log_target(static, now, root)` and one `sidecar()` used by the UI, MSP download and MSC copy.
- MSC copies skip files whose SHA-256 is already in SHA256SUMS.
- NOT SAVED is decided by hashes or by flash used since the last download, and a test covers the MSC case.
- The Logs page shows flash used this session.

Source: `docs/reviews/luminary-quadtop-2026-12-11/00-collation.md`.

## Narrative
- 2026-12-11: Done. `blackbox.craft_slug`, `log_target` and `sidecar` are the one definition of where logs go and what's saved beside them, used by the MSP download, the MSC copy and the Logs page. With no craft name all three now use the board name (the UI used to say `quad`). The sidecar also records variant and API. MSC copies skip any file whose SHA-256 is already in one of this quad's SHA256SUMS and report "N new, M already saved". Every download records `flash_used`, and NOT SAVED compares that with the flash now, so it no longer fires after every MSC copy. `Static.flash_at_connect` lets the Logs page show `+X MiB new` since the quad connected. On the way, the supervisor caught a NameError in my first edit and showed it as "link lost"; noted that a job failed by a bug says "link lost", which hides the cause. `tests/test_logs.py` covers the folder name, dedupe and NOT SAVED. (by @claude)
