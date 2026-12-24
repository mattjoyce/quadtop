---
id: 26
status: done
priority: High
blocked_by: []
assignee: "@claude"
tags: [quadtop, review]
---

# Show stale, paused and busy data as not live

Review C4. Pause renders with now=frozen_at so the footer says live, a job shows busy with no age, and a stale body still draws at full colour. History keeps updating while paused.

## Acceptance criteria
- When stale, paused or job-blocked, body values render dim, the footer says PAUSED, FROZEN or stale Ns, and the armed cell is blanked rather than showing an old state.
- `History.buckets` takes an end time and drops later points.
- On disconnect the last snapshot stays visible, dimmed, with "lost Ns ago".
- Tests cover each state.

Source: `docs/reviews/luminary-quadtop-2026-12-11/00-collation.md`.

## Narrative
- 2026-12-11: Done. `ui.data_state` names the trust level (live, paused, busy, stale, lost). Anything but live dims the whole body; Logs stays bright during a job because it shows the job. The footer reads PAUSED, `busy Ns`, `stale Ns` or `lost Ns: <error>`, and the header shows `arm ?` instead of an old ARMED or disarm when data is stale or a job holds the poller. A disconnect keeps the last page on screen, dimmed, instead of wiping to "waiting". `History.buckets` and `History.last` stop at the view time, so pause really freezes the trends. Covered by `tests/test_freshness.py`. (by @claude)
