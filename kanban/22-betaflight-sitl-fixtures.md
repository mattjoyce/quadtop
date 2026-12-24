---
id: 22
status: done
priority: High
blocked_by: [21]
assignee: "@claude"
tags: [quadtop, compatibility, sitl]
---

# Capture fixtures from Betaflight SITL across versions

Older firmware can't go on the Air75 II (it stays on BetaFPV's build), so use SITL: Betaflight built as a Linux program, serving MSP on TCP 5761. Every release from 4.3 has a SITL target.

## Steps
- Build `make TARGET=SITL` from tags `4.4.3`, `4.5.5`, `2025.12.5` and `2026.6.2` on the PC (not the device). Record the build steps in the lab note.
- Connect quadtop through a `socat` PTY bridge, or add a small TCP transport (`--port tcp:HOST:PORT`) if that's cleaner.
- Run `--capture` against each and commit the fixtures as `tests/fixtures/sitl-<version>.json`.
- Expect 4.4.3 and 4.5.5 to fail: `MSP2_MCU_INFO` and `MSP2_GYRO_SENSOR_ACTIVE` first appear in 2025.12 (checked in Betaflight's `msp_protocol_v2_betaflight.h`). Card 23 fixes that.
- Compare `ARMING_FLAGS` and box names per version against `decode.py`.

## Limits
SITL has no gyro, USB or flash chip. It tests MSP support and decoding, not port discovery or blackbox. Those need a spare FC.

## Acceptance criteria
- Four SITL fixtures in `tests/fixtures/`, and the tests run over them (red is expected until card 23).

## Narrative
- 2026-12-11: Confirmed from Betaflight source that 4.4.3 and 4.5.2 lack MCU_INFO and GYRO_SENSOR_ACTIVE, so quadtop can't connect to any 4.x quad today. (by @claude)
- 2026-12-11: Done. All four tags built with host gcc and no source edits (older Makefiles need `ARM_SDK_DIR` pointed at an empty dir, 2025.12.5 also an empty `CONFIG_DIR`); builds, `run.sh` and notes live in `~/Projects/sitl/`, outside this repo. Each serves MSP on TCP 5761 with no simulator attached. Captured with `quadtop --port tcp:127.0.0.1:5761 --capture`. Rejections: 4.4.3 rejects GYRO_SENSOR_ACTIVE, SENSOR_CONFIG_ACTIVE and MCU_INFO; 4.5.5 rejects GYRO_SENSOR_ACTIVE and MCU_INFO; GET_TEXT(6) is rejected on all four SITL builds. API versions: 1.45, 1.46, 1.47, 1.48. Found and fixed a fake bug on the way: an empty reply (SITL's blank craft name) was treated as a rejection. As predicted, 4.4.3 and 4.5.5 then failed on MSP 12301. Arming-flag enums were diffed across the four trees for card 23. (by @claude)
