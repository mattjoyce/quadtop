---
id: 21
status: done
priority: High
blocked_by: []
assignee: "@claude"
tags: [quadtop, compatibility, test]
---

# Add --capture and fixture-driven tests to quadtop

Today every test runs against one recording, `tests/fixtures/air75ii-bench.json`, and `fake.py:14` hard-codes its path. Make recordings cheap to add so each firmware version becomes a test.

## Steps
- `quadtop --capture FILE` writes every `READ_ONLY` static reply (and one round of slow and fast polls) to a fixture in the same format as `air75ii-bench.json`. Rejected commands are recorded as rejections, not skipped.
- `FakeTransport(fixture=...)` takes a path, and answers a recorded rejection with an MSP error frame.
- Parametrise the UI and decode tests over every `tests/fixtures/*.json`.
- Move the default fixture to package data so `--fake` works when installed without `tests/`.

## Acceptance criteria
- Tests pass over the existing fixture, and adding a JSON file adds test cases with no code change.

## Narrative
- 2026-12-11: From the luminary review (`reviews/luminary-quadtop-2026-12-11/`, C1 and C9, Brooks x Beck K3). Prerequisite for card 22. (by @claude)
- 2026-12-11: Done. `quadtop/capture.py` replaces `tools/msp_capture.py` and is reached with `quadtop --capture FILE`; it also records `blackbox_config`, `dataflash_summary` and `rx_config`, plus an `errors` map. Fixtures moved to `quadtop/fixtures/` (package data). `--fake [FIXTURE]` picks one, and a null reply is rejected the way the FC did. Added `--port tcp:HOST:PORT` (`msp.TcpTransport`, `msp.open_transport`) for SITL, and made frame writes loop on short writes (review A8). `test_every_fixture_connects_and_fits` runs per fixture as a subTest, and `tests/test_transport.py` covers TCP and capture against a local responder. 26 tests pass; run them with `python3 -m unittest discover tests`. (by @claude)
