---
id: 23
status: done
priority: High
blocked_by: [22]
assignee: "@claude"
tags: [quadtop, compatibility, code]
---

# Make quadtop connect to older and non-Betaflight firmware

`_load_static` (`quadtop/model.py:154-171`) requires every query, so firmware that rejects `MCU_INFO` or `GYRO_SENSOR_ACTIVE` loops forever on "FC rejected MSP 12301".

## Steps
- Required set: `FC_VARIANT`, `API_VERSION`, `BOXNAMES`, `STATUS_EX` and mode ranges. Everything else goes through `_optional`, and `Static` holds `None` for what the FC didn't answer. The UI shows `n/a` for those.
- Store variant and API version in `Static`. Non-`BTFL` variants get an "unsupported firmware: X" screen instead of decoded numbers.
- Key arming-flag names by API version, or show `bit N` outside the checked range.
- Gate erase and MSC reboot on `BTFL` at a verified API version, with the reason shown when disabled.

## Acceptance criteria
- All SITL fixtures from card 22 pass: quadtop connects and renders every page.
- A fixture with a non-BTFL variant shows the unsupported screen.

## Narrative
- 2026-12-11: Panel finding C1, raised independently by three lenses. Blocks a Store release. (by @claude)
- 2026-12-11: Done. `_load_static` now asks FC_VARIANT and API_VERSION first; non-BTFL firmware raises `Unsupported`, backs off 5 s and shows "unsupported firmware: X". Required: identity, BOXNAMES, BOXIDS, MODE_RANGES. Everything else goes through `_optional` with a default. The arming-flag enums differ across releases only at bit 3 (BAD_RX_RECOVERY in 4.4, NOT_DISARMED later) and bit 20 (RPMFILTER, then DSHOT_TELEM); new flags are appended before ARM_SWITCH, which the FC's reported count already handles. So `arming_blockers` takes the API version and swaps those two names for API 1.45 and below. Info shows variant, version and API. 30 tests pass, covering all five fixtures and a synthetic INAV one. Not done here: gating erase and MSC on a verified API version, which moved to card 25. (by @claude)
