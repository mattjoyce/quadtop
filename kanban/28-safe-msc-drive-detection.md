---
id: 28
status: done
priority: Normal
blocked_by: []
assignee: "@claude"
tags: [quadtop, review]
---

# Only mount the flight controller's own drive

Review C5. `msc.py` accepts any by-id name containing "flash", so it can mount, copy from and power off a user's thumb drive.

## Acceptance criteria
- Snapshot `/dev/disk/by-id/usb-*` before REBOOT and accept only a device that appears afterwards and matches the Betaflight vendor string.
- A failed handoff tells the user the FC is in USB-drive mode and to replug it.
- Unit tests over a fake /dev tree.

Source: `docs/reviews/luminary-quadtop-2026-12-11/00-collation.md`.

## Narrative
- 2026-12-11: Done. Betaflight's source shows its emulated flash drive reports SCSI vendor `BETAFLT`, product `Onboard Flash` (that's where the loose "flash" match came from), and SD-card builds report `STM`. So the name alone can't be trusted. `_download` now snapshots `/dev/disk/by-id/usb-*` before the reboot request, and `find_block_device(before)` accepts only a disk that appeared afterwards: a Betaflight-vendor name first, else a single new disk; two unknown new disks are refused as ambiguous. A drive-search timeout says the FC is in USB-drive mode and to replug it. `mount` now sits inside the try that ejects, and `eject` never raises, so an unmount failure can't mask the real error. `_udisks` turns timeouts into BlackboxError. `tests/test_msc.py` covers each case. Still to confirm on hardware (card 10): the real by-id name of the Air75 II's drive. (by @claude)
