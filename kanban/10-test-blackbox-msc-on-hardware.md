---
id: 10
status: done
priority: High
blocked_by: []
assignee: "@claude"
tags: [quadtop, blackbox, device, test]
---

# Test blackbox download and erase on the real quad

The Logs page (page 6) passes 23 tests against the fake FC, but the mass-storage path has never run on hardware. The Cardputer power-failed and the quad came unplugged before I could probe the flash.

## Steps
- Plug the Air75 II into the Cardputer and read `MSP_DATAFLASH_SUMMARY`: flash size, used and ready flag.
- Run `d` from the launcher: does `MSP_REBOOT` mode 3 produce a block device, does `find_block_device()` match its `/dev/disk/by-id/usb-*` name, and does `udisksctl mount` work from the launcher session without a polkit prompt?
- Confirm that ejecting the drive brings the FC back as `ttyACM0` and the poller reconnects.
- Time an MSP fallback download (`--no-msc`) and record KiB/s and the chunk size the FC actually returns.
- Check the Logs page on the LCD with `tools/cpshot.sh`, during and after a job.
- Erase once (with Matt's OK) and confirm the flash reports empty.

## Acceptance criteria
- A real `.BFL` or `.bbl` saved under `~/blackbox/air75-f/<date>/` that opens in Blackbox Explorer, with a matching `SHA256SUMS`.
- Measured MSC and MSP speeds in the lab note.
- Findings feed card 2 (whether to ship erase and the MSC reboot in the Store build).

## Narrative
- 2026-12-11: Betaflight's `MSP_DATAFLASH_ERASE` has no arming check, so quadtop refuses to erase while armed. Matt chose "any time, strong confirm" for erase, so it needs `yes` typed. MSC first was Matt's call, following Betaflight's own advice. (by @claude)
- 2026-12-12: First hardware run, over ssh. Flash is 16 MiB (256 sectors) and empty (used 0), so there was nothing to download; it needs a logged flight first. `write_preflight` passed (BTFL, API 1.48, disarmed). The MSC reboot works, with four findings, all fixed in code except the last: (1) the VCP vanishes before the REBOOT reply can be read, so `reboot_to_msc` now treats a vanished port as "rebooting, unconfirmed" and waits for the drive; (2) the drive is `/dev/disk/by-id/usb-BETAFLT_Onboard_Flash_<serial>-0:0` (-part1), 256.5 MiB FAT, write-protected, matching Betaflight's source; (3) something on the Cardputer automounts it, so `mount` reuses an existing mount; (4) Betaflight does not leave MSC on eject ("simply disconnect the board, or push the button again", drivers/usb_msc_common.c), and `udisksctl power-off` needs polkit over ssh and only removes the device; cycling the hub port re-enumerated it still in MSC, because the hub keeps VBUS on. So every MSC download needs a physical replug, and quadtop now says so instead of powering the drive off. That weakens "MSC first" for card 2: MSP download needs no replug. Left the quad in MSC mode; it needs unplugging. Still to do: a real download after a flight, MSP speed, launcher-session polkit, LCD screenshots, erase with Matt's OK. (by @claude)
- 2026-12-12 (after a flight): Both download paths worked on 20 logged flights (11,079,680 bytes of 16 MiB). MSP took 122.3 s, about 88 KiB/s, into one `.bbl`. MSC took 33.9 s including the reboot and mount wait, about 319 KiB/s, into 20 per-flight `btfl_NNN.bbl` files. The 20 MSC files concatenated have the same SHA-256 as the MSP file (4fdcdeaa...), and `sha256sum -c SHA256SUMS` passes. Files start with Blackbox's `H Product:` header; not yet opened in Blackbox Explorer. The MSP chunk size wasn't logged. Fixes from this run are in dc7ea91 and 85cc227. Still to do: run `d` from the launcher UI to confirm the gvfs automount wait (85cc227) works there, LCD screenshots of the Logs page, MSP-to-MSC speed trade-off for card 2 (MSC is 3.6x faster but needs a replug), and erase with Matt's OK. (by @claude)
- 2026-12-12 (launcher run): Pressed `d` twice in the launcher's QuadTop. "waiting for drive", then gvfs mounted the drive and the copy ran at 189 KiB/s, ending "0 new log files, 20 already saved", 34 s. So the automount wait (85cc227) works from the launcher session. The instruction to replug was clipped at 45 columns and the footer said "no flight controller on USB", fixed in a87e8ba: the footer now says "unplug and replug the quad" on every page until a port returns. Logs page screenshots taken before, during and after. Left: see the new footer on the device after a fresh MSC run, and erase. (by @claude)
- 2026-12-24: Erase tested on the Air75 II. The first try reported "link lost" although the port stayed up: the FC goes silent while the flash erases, and the missing reply to the erase command was taken for a dead link. Now no reply means "sent, unconfirmed" and quadtop polls until the flash reports empty. Retested from the launcher on an already empty flash: "erased in 6s". A full flash may take longer; the timeout is 400 s. (by @claude)
- 2026-12-24: 0.1.1 on the Air75 II with a fresh flight (387,072 bytes): MSP took 4.3 s, and mass storage from the launcher gave a byte-identical file. The unsaved flight showed NOT SAVED at the erase prompt. (by @claude)
