---
id: 24
status: done
priority: High
blocked_by: []
assignee: "@claude"
tags: [quadtop, review]
---

# Supervise the poller so it can't die or wedge silently

Review C2. `model.py` catches only OSError and MspError, the MSC path closes the transport and then keeps using it, and a link drop mid-job leaves the job running forever.

## Acceptance criteria
- `run()` catches any Exception, publishes connected=False with the error, fails any in-flight job ("link lost", and for erase "may or may not have started"), clears `pending`, and reconnects with back-off.
- The MSC path ends the connection on purpose instead of polling a closed transport.
- The UI shows a dead poller thread on screen.
- Tests: a fake MSC download runs to completion and the poller is still alive; a short ATTITUDE payload doesn't kill it; a drop mid-erase marks the job failed and new jobs are accepted after reconnect.

Source: `docs/reviews/luminary-quadtop-2026-12-11/00-collation.md`.

## Narrative
- 2026-12-11: Done. `run()` now catches any Exception per connection, and `_end_connection` fails an in-flight job ("link lost", plus "erase may or may not have started" for erase), clears `pending` and closes the transport. The MSC path marks the transport closed and `_run_job` raises `Reconnect` afterwards, so the poller reopens the port once Betaflight is back instead of calling `os.write(None)`. The curses loop shows "internal error: restart quadtop" if the thread ever dies anyway. `tests/test_supervisor.py` covers an MSC download that completes and reconnects, a short ATTITUDE reply, and a link drop mid-erase; all three fail against the previous model.py. Not done: cancel during the MSC wait and copy, and eject errors masking the original error (review A4); left for card 28. (by @claude)
