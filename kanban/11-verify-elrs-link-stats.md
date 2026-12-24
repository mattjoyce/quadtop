---
id: 11
status: todo
priority: Normal
blocked_by: []
assignee: "@claude"
tags: [quadtop, radio, test]
---

# Verify RSSI and link quality from ELRS over MSP

quadtop shows RSSI from `MSP_ANALOG`, but it has only been seen at 0% with no link. With the radio linked we haven't checked what Betaflight reports.

## Steps
- With the transmitter linked, read `MSP_ANALOG` rssi and compare it with the radio's telemetry screen.
- Find whether ELRS link quality (LQ) is available over MSP on 2026.6 (an MSP2 link-stats message, or `rssi_source` set to frame errors) and add it to the Overview and Trends pages if so.
- Close the open question in `docs/design.md`.

## Acceptance criteria
- Overview shows a believable RSSI and LQ with the radio on, and the trend shows a drop when the radio is moved away.
