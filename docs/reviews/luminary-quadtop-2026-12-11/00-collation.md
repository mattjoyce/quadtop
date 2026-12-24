# Luminary panel: quadtop and its Store plan

Reviewed on 2026-12-11: the quadtop code at `5f494f4` (blackbox erase and MSC download landed in `bde9fb0`), `tests/`, `README.md`, and the publishing plan in `kanban/01` to `kanban/09` (plus card 10, which the plan leans on). Four pairs ran independently, each blind to the others:

- **Hickey × Armstrong** (structure × runtime) on the running app, `01-hickey-armstrong.md`
- **Leveson × Hoare** (safety × correctness) on the writes to the flight controller, `02-leveson-hoare.md`
- **Tufte × Majors** (display × inquiry) on the 45x10 console, `03-tufte-majors.md`
- **Brooks × Beck** (triage × step) on the kanban plan, `04-brooks-beck.md`

The question the panel was judging: is this a useful, high-quality app that Betaflight users in general can install from the CardputerZero Store, and does the plan get it there?

No device or serial port was touched. Three lenses confirmed their main runtime findings with fake transports or scratch probes. All 23 tests pass.

## Verdicts

| Pair | Axis | One-line verdict |
|---|---|---|
| **Hickey × Armstrong** | structure × runtime | The poller has no supervisor, so a short payload, a link drop or any MSC download kills or wedges it while the screen still says connected. |
| **Leveson × Hoare** | safety × correctness | Each write's preconditions (disarmed, same quad, firmware that understands the bytes) are assumed by the caller, never established by the function that sends them. |
| **Tufte × Majors** | display × inquiry | The app's main answer, "why won't it arm", is truncated everywhere, and paused, busy or stale data renders as live. |
| **Brooks × Beck** | triage × step | The plan spends nine cards on packaging, the easy part, and none on whether quadtop works on anyone else's quad. |

## The shared meta-finding

**quadtop is built and tested against exactly one quad, and it treats what it saw there as guaranteed.** Every lens reached this from a different side.

- Brooks × Beck: one fixture (`tests/fixtures/air75ii-bench.json`), one vendor alpha firmware, decode tables from master, and no card that tests a second firmware or board.
- Hickey × Armstrong: `_load_static` (`model.py:154-171`) requires every descriptive query, so firmware without `MCU_INFO` or `GYRO_SENSOR_ACTIVE` never connects. Probe C reproduced it.
- Leveson × Hoare: `FC_VARIANT` and `API_VERSION` are allowlisted and never asked for, so the safety argument for the `REBOOT` payload rests on an unchecked assumption that the receiver is a recent Betaflight. Arming-flag names are master's table on every version.
- Tufte × Majors: hard-coded 3.5/3.7 V per cell thresholds (`ui.py:100`) instead of the FC's own battery state, `AUX1` to `AUX4` only (`ui.py:233`), and RSSI shown as a red `0%` when no source is set.

The fix is one idea applied in four places. Ask the FC what it is, make everything it might not support optional, and test against more than one capture.

## Where the pairs converge

### C1 🔴 Older firmware never connects
Found by Hickey × Armstrong (H1, probe C), Leveson × Hoare (H2) and Brooks × Beck (B1, own experiment). `model.py:162-165` calls `MCU_INFO` and `GYRO_SENSOR_ACTIVE` without `_optional`, and a rejection is treated as a link failure, so the app loops on `FC rejected MSP 12301`.
**Fix.** Required static set is `FC_VARIANT`, `API_VERSION`, `BOXNAMES`, `STATUS_EX` and the mode ranges. Everything else goes through `_optional`, and `Static` holds `None` for what the FC won't say. Non-BTFL variants get a plain "unsupported firmware: X" screen.

### C2 🔴 The poller dies or wedges silently
Found by Hickey × Armstrong (A1, A2, A3; probes A, B, D), Leveson × Hoare (L3, H3) and Tufte × Majors (M2, from the display side). `model.py:141` catches only `OSError` and `MspError`. The MSC path closes the transport at `model.py:229` and `_loop` then calls `os.write(None, ...)`, so every MSC download kills the thread. Short `attitude`/`raw_imu` payloads do the same. A link drop mid-job leaves the job `running` forever. The fake rejects `REBOOT` (`fake.py:51`), so no test reaches the MSC branch.
**Fix.** `run()` owns the transport and catches `Exception`. On any exit it publishes `connected=False`, marks an in-flight job failed ("link lost; erase may or may not have started"), clears `pending`, and reconnects with back-off. MSC ends the connection on purpose with a sentinel. The UI shows a dead poller on screen. Add a fake MSC test that runs `_download` to completion and asserts the poller is alive, and a prefix-fuzz test feeding every decoder `b[:k]`.

### C3 🔴 A confirmed erase can run against the wrong quad, or with an unknown armed state
Found by Leveson × Hoare (L1, L2, H1) and Hickey × Armstrong (A6, A7, H3). `pending` is a bare string (`model.py:125`) that survives disconnects and can be typed blind while disconnected. `_armed()` (`model.py:211-213`) returns "not armed" when status is empty or stale, and after reconnect a pending job runs before the first status poll. `blackbox.erase` takes `armed` as a parameter.
**Fix.** The job request becomes a value carrying the connection id, craft or board UID and flash `used` at confirm time. The poller drops it on disconnect or mismatch. `erase()` and `request_msc()` each query `FC_VARIANT`, `API_VERSION` and `STATUS_EX` themselves on the live transport and refuse unless all parse and show disarmed. Refuse `start_job` while disconnected. The prompt names the craft it will erase.

### C4 🔴 Stale, paused and busy data look live
Found by Tufte × Majors (M2, M3), Leveson × Hoare (L5, L8) and Hickey × Armstrong (H2). Pause renders with `now=frozen_at`, so the footer says `live` (`main.py:411`). During a job the footer says `busy` and no polling happens for up to 180 s (`ui.py:138`). History keeps updating while paused because `buckets` clamps newer points into the last column (`model.py:100-102`).
**Fix.** One branch in `render`: when stale, paused or job-blocked, draw body values dim and put `PAUSED`, `FROZEN` or `stale Ns` in the footer, and blank the armed cell rather than showing an old `disarm`. `History.buckets(start, end)` drops points after `end`. Keep showing the last snapshot dim on disconnect instead of wiping the screen.

### C5 🟠 MSC drive search can mount and power off the user's USB stick
Found by Hickey × Armstrong (A5) and Leveson × Hoare (L6). `msc.py:42` matches any by-id name containing `flash`.
**Fix.** Snapshot `/dev/disk/by-id/usb-*` before `REBOOT`, accept only a new device, and match the Betaflight vendor string. Card 10 should record the real by-id name.

### C6 🟠 Port discovery only fits one vendor
Found by Brooks × Beck (B2) and Leveson × Hoare (L9). `find_port` (`msp.py:226-239`) misses `ttyUSB*` boards (CP210x, CH340) and falls back to any `ttyACM0..3`, then locks it. Launcher users can't pass `--port`.
**Fix.** Scan all `by-id` serial devices, and confirm with an `API_VERSION` probe inside 1 s before taking the lock.

### C7 🟠 The write set is documented wrongly and gated by convention
Found by Leveson × Hoare (H4, H5, L4) and Brooks × Beck (B3). `msp.py:6`, `msp.py:41` and `blackbox.py:8` each describe a write set the code no longer matches, the README's first line says "read-only", and `d` reboots the FC with no confirmation.
**Fix.** Replace `allow_write=True` with two named functions in `msp.py`, `erase_flash` and `reboot_to_msc`, and make `encode` refuse anything outside `READ_ONLY`. Correct the three docstrings and the README. Confirm `d` once per session.

### C8 🟠 The log location and `NOT SAVED` check disagree with reality
Found by Hickey × Armstrong (H4, H8), Leveson × Hoare (H7) and Tufte × Majors (M9). The craft slug is computed three ways (`ui.py:389` falls back to `"quad"`, the others to board name). `NOT SAVED` compares total bytes against flash `used`, which won't match after an MSC copy, so the warning will fire every time and stop meaning anything.
**Fix.** One pure `log_target(static, now, root)` and one `sidecar()`. Compare by content hash, and record flash `used` at connect so the Logs page can show what this session added.

### C9 🟠 The plan has no compatibility work and its first real install comes late
Found by Brooks × Beck (B1, K1, K3), backed by C1 and the meta-finding. A walking-skeleton `.deb` that passes the Store's own `install_path_policy.py` and installs through a private registry would take about a day and answer most of card 1 by trying it. Betaflight SITL at 4.4, 4.5, 2025.12 and 2026.6, plus a `--capture` flag, gives version fixtures without buying quads.
**Fix.** Adopt the revised card list in `04-brooks-beck.md` (cards A to K), with card 10 gating the scope decision.

## Genuine tensions (owner decides)

### T1 Is quadtop read-only?
- **Brooks and Leveson:** ship v0.1 as the read-only monitor, plus MSP download at most. "It doesn't touch your quad" is the app's whole idea and what makes it safe to hand to strangers. Erase and MSC reboot have never run on hardware (card 10).
- **Beck and Hoare:** the writes are behind an allowlist, a typed `yes` and an armed check. Once C3 and C7 make each write a small, self-checking function, they are safe to ship, and blackbox management is a real reason to carry the Cardputer to the field.
- **What each buys.** Read-only buys a true first line in the README and a smaller safety case. Writes buy usefulness and a reason to pick quadtop over a laptop. A middle route is to ship writes only on `BTFL` at a verified API version, with the reason shown when disabled.

### T2 When to claim the `quadtop` name
- **Beck:** publish a small, honest 0.1 soon, stating what it was tested on. Only the highest version is kept anyway, so you fix forward, and real users are the fastest compatibility test.
- **Brooks:** a first release that sits in an error loop on most quads wastes the one first impression. Wait until C1 is fixed and SITL fixtures pass.
- These don't average out. Publishing before C1 is the one outcome both reject.

### T3 How dense should the screen be?
- **Tufte:** every one of the ten rows carries data at a glance. Cut the repeats on Overview (voltage, mode, kHz).
- **Majors:** add Raw and Events pages that aren't glanceable, plus a JSONL session log, so users can ask questions the layout didn't anticipate.
- Both lenses' own resolution is pages 1 to 4 for glancing and Raw and Events behind keys. It costs two more pages. Card 13 (CSV logging) overlaps with Majors' session log and should pick one format.

### T4 Make decoders total, or let them crash under a supervisor?
- **Hickey and Hoare:** decoders return `None` fields for short payloads, which turns the docstring at `decode.py:3` into a checked property.
- **Armstrong and Leveson:** leave them strict and make a crash cheap.
- Both reviewers who weighed this say: add the supervisor first (C2), because it covers faults nobody predicted, then make decoders total for shapes real firmware sends.

## Single-lens signals

- **Hickey × Armstrong.** Short writes are ignored on a non-blocking fd (`msp.py:204`). Erase uses `time.sleep` and can't see `stop` (`blackbox.py:138`). There are two definitions of "armed" (`model.py:211`, `ui.py:104`).
- **Leveson × Hoare.** Battery current is decoded unsigned in `battery_state` (`decode.py:170`), so -1.5 A shows as 653.86 A. On a corrupted length byte the parser drops the following good frames (`msp.py:156`). The 180 s erase timeout can be shorter than a 16 MB NOR chip erase. 13 tracked `.pyc` files would ship in the package.
- **Tufte × Majors.** "NO LINK" means USB in the header and radio on the body. "NOISE" is a 15 Hz motion measure, not gyro noise. Sparklines autoscale with no printed min and max. Battery state, capacity, I2C errors, sensors and rate profile are all decoded and never shown. The header drops the battery colour (`ui.py:123`). AUX bars should show the configured range so a switch stopping short of the ARM window is visible.
- **Brooks × Beck.** `fake.py:14` loads its fixture from `tests/`, so `--fake` breaks once the code is packaged. There's no public source repo or issue tracker for bug reports from other quads. Card 2's `blocked_by` is missing card 10.

## Build verdict

**Hold for publish. Ship-with-fixes for continued personal use.**

These items gate a Store release:

1. C1: older firmware connects, and non-Betaflight firmware says so.
2. C2: the poller has a supervisor, and the MSC path doesn't kill it.
3. C3: writes establish their own preconditions and can't hit a different quad. If T1 goes read-only, removing the writes from the v0.1 build closes C3 and C7 instead.
4. C4: stale, paused and busy states are visible.
5. M1 from Tufte × Majors: the full arming-blocker list is visible somewhere.
6. At least one firmware fixture besides the Air75 II (SITL is enough), with tests run against it.

C5 to C8 should land before publish too, but none of them is serious enough to block it on its own. The packaging cards are fine as they stand once they're reordered around a walking skeleton.
