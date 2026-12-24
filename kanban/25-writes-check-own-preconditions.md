---
id: 25
status: done
priority: High
blocked_by: []
assignee: "@claude"
tags: [quadtop, review]
---

# Make each write establish its own preconditions

Review C3 and C7. `pending` is a bare string that survives disconnects, `_armed()` fails open, and `blackbox.erase` takes `armed` from the caller. The write set is gated by an `allow_write` flag and documented wrongly in three docstrings.

## Acceptance criteria
- `msp.py` exposes `erase_flash(t)` and `reboot_to_msc(t)`; `encode` refuses everything outside READ_ONLY.
- Each write queries FC_VARIANT, API_VERSION and STATUS_EX on the live transport and refuses unless BTFL, a verified API version, and disarmed.
- A job request is a value carrying the connection id and craft; it is dropped on disconnect or mismatch. `start_job` refuses while disconnected. The erase prompt names the craft.
- `d` asks for confirmation once per session.
- Docstrings in msp.py and blackbox.py and the README describe the real write set.
- If card 2 decides v0.1 is read-only, this card instead removes both writes from the build.

Source: `docs/reviews/luminary-quadtop-2026-12-11/00-collation.md`.

## Narrative
- 2026-12-11: Done, independent of card 2's read-only decision (if v0.1 goes read-only, delete `erase_flash` and `reboot_to_msc` and their callers). `msp.encode` now refuses every write. The only writes are `msp.erase_flash(t)` and `msp.reboot_to_msc(t)`, each calling `write_preflight(t)` on the live link first: FC_VARIANT must be BTFL, API at least 1.45 (Betaflight 4.4, the oldest SITL fixture), ARM must be a known mode, and STATUS_EX must show it disarmed now. A test fails if `_write=True` or `_encode_write` appears outside msp.py (and the fake). `request_msc` now requires the FC to echo the MSC mode, so firmware that ignores the payload isn't mistaken for MSC. Job requests are `(kind, connection number)`; `start_job` refuses while disconnected or unloaded, and the loop drops a request from an earlier connection. The erase prompt names the craft. The first download of a session asks first because it reboots the FC. Docstrings and the README describe the real write set. Not verified: that API 1.45 really handles MSC_UTC; SITL has no flash, so card 10 on hardware is still the real test. (by @claude)
