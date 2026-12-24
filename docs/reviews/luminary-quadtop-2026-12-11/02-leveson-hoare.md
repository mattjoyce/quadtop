# Leveson x Hoare: quadtop code audit

Lens: `pairs/leveson-hoare.md`, after-code-audit pass. Artifact: `quadtop/` at HEAD `5f494f4`. The working tree is clean, so the "uncommitted" erase and MSC writes are in fact committed in `bde9fb0`, and that is what I reviewed. Tests: `python3 -m unittest tests.test_decode tests.test_ui tests.test_blackbox` gives 23 tests, all passing. Device and serial ports untouched.

Severity: 🔴 must-fix · 🟠 should-fix · 🟡 consider.

I checked the three behaviour claims below in a scratch interpreter against the real modules, with no device:

- `SerialTransport.request` on a closed transport raises `TypeError`, not `OSError`.
- `decode.raw_imu(b"\0"*10)` raises `struct.error`, `decode.attitude(b"\0\0")` raises `TypeError` and a compressed `dataflash_read` raises `ValueError`.
- `decode.battery_state` reports -1.50 A as 653.86 A.

## The safety constraints, stated

To review the control structure I need the constraints it is meant to enforce. The code never writes them down, so here they are, inferred from the README and docstrings:

- SC1. quadtop never sends a command that changes the quad while it is armed.
- SC2. quadtop never changes a quad other than the one the user confirmed.
- SC3. What the screen shows as current is current, or is visibly marked as not.
- SC4. A write's effect on the quad is the effect the allowlist names, on any firmware quadtop will talk to.

Most findings below are a path that violates one of these.

## Leveson: hazards and unsafe control actions

### 🔴 L1. The armed guard fails open (SC1)

`quadtop/model.py:211-213`:

```python
def _armed(self):
    return bool(self.snapshot.slow.status.get("mode_bits", 0) & 1) and \
        "ARM" in self.snapshot.static.modes
```

When the status is empty, the modes aren't loaded, or the status is stale, this answers "not armed" and the write proceeds. A guard on a hazardous action has to answer "unknown" for those cases and refuse. Three concrete paths reach the write without a fresh status:

1. After a reconnect, `_loop` (`model.py:246-248`) runs a pending job before the first `_poll_slow` (`model.py:251`). `snapshot.slow` is still the value from the previous connection, possibly a different quad (see L2).
2. The status is up to 250 ms old even in the best case (`SLOW_HZ = 4`, `model.py:16`). The erase is then sent one `DATAFLASH_SUMMARY` round trip later (`blackbox.py:133-136`), so the check and the act are separate in time.
3. `blackbox.erase(t, armed, ...)` (`blackbox.py:125`) takes `armed` as a caller-supplied boolean, so the precondition is something the caller asserts and the function cannot verify.

Fix: have `erase()` and `request_msc()` issue their own `STATUS_EX` on the same transport immediately before the write, decode it and refuse unless it parsed, carried mode bits and showed bit 0 clear, with `modes[0] == "ARM"` confirmed. That turns the check into a precondition the function establishes for itself. Betaflight does not check arming on `MSP_DATAFLASH_ERASE` (labnote-2026-12-11.md:153), and a chip erase can stall the flash bus, so this guard is the only control between the user and that hazard.

### 🔴 L2. A queued write outlives its connection and runs against whatever plugs in next (SC2, SC1)

`model.py:181-185` sets `self.pending`, and nothing clears it on disconnect. `run()` (`model.py:128-149`) loops through "no flight controller", reconnects, and `_loop` executes `pending` as its first act.

The scenario needs no component to fail. The user types `e y e s` while the link is down, or just as it drops. Nothing visible happens. They unplug quad A and later plug in quad B, and quadtop erases B's flash on connect, with the stale or empty armed check from L1. The `d` key does the same thing with a reboot into MSC.

Fix: tag a job with the connection it was confirmed against (port plus board UID or craft name plus a connection counter), clear `pending` in `run()` whenever the transport closes, and refuse `start_job` while `not snapshot.connected`. The confirm prompt (`ui.py:378-381`) should also name the craft and board it will erase. Right now it shows only a size, read from a possibly stale `slow.flash`.

### 🔴 L3. The poller thread can die silently and leave the last frame on screen as "connected" (SC3)

`model.py:141` catches only `(OSError, msp.MspError)`. Anything else ends the daemon thread, and `snapshot.connected` stays `True`. Paths I confirmed:

- **The MSC download path closes the transport and then keeps using it.** `model.py:229` calls `t.close()`. After `copy_logs` returns, or after `find_block_device`/`mount` raises `BlackboxError` (caught at `model.py:207`), control goes back to `_loop`, whose next `t.request` calls `os.write(None, ...)` and raises `TypeError`. So every MSC download, success or failure, kills the poller. The fake transport raises `MspError` for `REBOOT` (`fake.py`, `if cmd == msp.REBOOT`), so no test ever reaches this path, and labnote-2026-12-11.md:157 records that MSC is untested on hardware.
- **Short or unexpected replies.** `decode.raw_imu` (`decode.py:192`) raises `struct.error` on a short payload and `decode.attitude` (`decode.py:180`) raises `TypeError`. A compressed `dataflash_read` (`decode.py:231`) raises `ValueError`, which escapes `_run_job` too, since that only catches `BlackboxError` (`model.py:207`).

After any of these the header keeps showing "disarm", the motors, the battery and the sticks from the last good poll. The footer does turn to `stale Ns` (`ui.py:138`), which is the only cue. Fix: make `run()` catch `Exception`, publish `connected=False` with the error, and reconnect. Have the MSC path return a sentinel so `_loop` exits and `run()` reopens the port. Add a fake MSC test that drives `_download` to completion and asserts the poller is still alive afterwards.

### 🟠 L4. `d` reboots the flight controller with one keypress and no confirmation (SC1)

`main.py:388-389`. The README calls the app "read-only" in its first line, but `d` sends `MSP_REBOOT` mode 3 by default (`model.py:223-225`). On the Cardputer keyboard `d` sits directly below `e`. A reboot of an armed quad is a crash. I believe Betaflight only schedules the reboot when it is disarmed, but quadtop shouldn't depend on firmware behaviour that it hasn't checked for this firmware (see H1). With L1 fixed this becomes tolerable. I would still show a one-line "reboots FC into USB drive, ok? y" prompt the first time per session, and say in the README that download reboots the quad.

### 🟠 L5. The monitor goes blind exactly while a write is in progress (SC3)

During a job, `_loop` is inside `_run_job` and no `_poll_slow` or `_poll_fast` runs, for up to 180 s for an erase (`blackbox.py:125`) or for the whole MSC copy. The footer shows `busy` instead of `stale` (`ui.py:138`), and the header keeps showing the frozen armed state. So for the longest interval in which the quad's state matters, the screen reports frozen values without flagging them. Either keep polling `STATUS_EX` inside the erase wait loop (it already polls `DATAFLASH_SUMMARY`) or show `busy, not monitoring` and blank the ARMED/disarm cell.

### 🟠 L6. The MSC drive search can pick, and power off, the wrong USB drive (SC2)

`msc.py:42`:

```python
if "betaflight" in name or "betafpv" in name or "flash" in name:
```

`"flash"` matches common thumb drives (`usb-Generic_Flash_Disk`, `usb-SanDisk_Cruzer_Flash`). The search takes the first sorted match, including drives that were already present before the reboot. quadtop would then copy any `.TXT` files off the user's stick as "blackbox logs" and call `udisksctl power-off` on it (`msc.py:72`). Fix: snapshot `/dev/disk/by-id/usb-*` before sending `REBOOT`, accept only a device that appears afterwards, and match the Betaflight vendor string rather than a generic word. The kanban card 10 hardware test should record the real by-id name.

### 🟡 L7. A failed MSC handoff leaves the quad stranded in mass-storage mode

If `find_block_device` times out after 20 s (`msc.py:36-46`), the FC is still in MSC, so it isn't running the flight stack and its VCP is gone. The job shows "no mass-storage drive appeared", and then (with L3) the UI freezes. The user needs a message that says what state the quad is in: "FC is in USB-drive mode; unplug and replug the quad". Quitting mid-copy (`q`, `main.py:366`) also leaves the drive mounted and the FC in MSC.

### 🟡 L8. Misreadable values

- `decode.battery_state` reads amps as `_u16` (`decode.py:170`), while `analog` reads them as `_s16` (`decode.py:159`). Betaflight sends a signed value for both. A small negative calibration offset shows as 655 A. I reproduced -1.50 A decoding as 653.86 A.
- `ARMING_FLAGS` (`decode.py:11-17`) is master's table applied to every firmware version. Older Betaflight puts different names at some indices, for example `BAD_RX_RECOVERY` and `RPMFILTER`. On a 4.2 to 4.4 quad, a user reading "why won't it arm" gets the wrong name. Key the table by API version, or show `bit N` when the version is outside the range the table was checked against.
- Pause (`p`, and the space bar at `main.py:384`, which is the largest key and the easiest to hit by accident) freezes the header's ARMED/disarm. The only marks are a `P ` in the header corner and the footer's stale age. Paused should replace the armed cell with `PAUSED`.

### 🟡 L9. `find_port` falls back to any `ttyACM0..3` (`msp.py:235`)

For Store users the first ACM device can be a GPS, a modem or an Arduino. quadtop then sets 115200 raw and writes MSP frames to it. The bytes are read-only MSP, but the precondition "this is a Betaflight FC" is never established (H1).

## Hoare: contracts, invariants and untrusted input

### 🔴 H1. The allowlist constrains bytes, while the safety claim is about effects, and the firmware is never identified (SC4)

`msp.py:49-52` pins `REBOOT` to payload `0x02` or `0x03`, and the tests (`tests/test_blackbox.py:19-24`) prove that. That is a real invariant over what leaves the host. What it rests on is the precondition "the receiver interprets byte 0x03 as Betaflight MSC_UTC", and nothing establishes it:

- `FC_VARIANT` and `API_VERSION` are in `READ_ONLY` (`msp.py:61`) and are never requested (`grep` finds no use outside `msp.py`).
- Firmware that ignores the `MSP_REBOOT` payload does a plain reboot, regardless of the byte. That includes INAV as I understand its handler, and Betaflight releases from before reboot modes existed. Firmware that doesn't recognise mode 3 answers with an error, which is safe.
- `request_msc` accepts a reply shorter than 2 bytes as success (`msc.py:32`), so a firmware that only echoes the mode, or replies empty, is taken as "entering MSC". quadtop then closes the port and waits for a drive that never comes (and hits L3).

So the README sentence "Firmware reboot, bootloader and DFU are refused" holds for bytes and not for effects. Fix: in `_load_static`, read `FC_VARIANT` and `API_VERSION` and store them in `Static`. Make both writes require `variant == "BTFL"` and an API version at or above the one that introduced MSC_UTC. Pin that number from Betaflight's git history, because I haven't verified it. Below that version, disable `d`'s MSC path and `e`, and say so on the Logs page.

### 🔴 H2. Static load requires MSP2 commands that older firmware rejects, so the app never connects (goal: works for Betaflight users in general)

`model.py:162-163` calls `GYRO_SENSOR_ACTIVE` and `MCU_INFO` directly. Only `BLACKBOX_CONFIG` goes through `_optional` (`model.py:167`). Betaflight answers an unknown command with an error frame, which raises `MspError`, which `run()` treats as a link failure. The result is a reconnect every second forever, with "FC rejected MSP 12301" in the footer. Those two MSP2 commands are recent. If they are missing from 4.3 or 4.4 firmware, which I believe is the case, every quad on those versions shows nothing. Wrap every non-essential static query in `_optional`, and treat `NAME` the same way, since Betaflight has marked it deprecated in favour of `MSP2_GET_TEXT`, which is allowlisted but unused. The required set should be exactly what the safety checks need: `FC_VARIANT`, `API_VERSION`, `BOXNAMES`, `STATUS_EX`.

### 🟠 H3. The decoders claim to tolerate short payloads, and three don't

`decode.py:3-4` says "Every decoder tolerates a short payload from older firmware by reading only what is present." The postcondition fails for:

- `raw_imu` (`decode.py:192`), whose `struct.unpack_from("<9h", b)` raises on a short payload.
- `attitude` (`decode.py:180`), where `_s16(...) / 10` raises `TypeError` when `_s16` returns `None`.
- `board_info` (`decode.py:58`), which reads `b[:4]` unchecked. That is harmless, but the docstring promises more.

This is the case for proof over tests. The claim is universal over byte strings, so the test should be universal too. A table-driven test that feeds every decoder every prefix of its fixture, `b[:k]` for `k` from 0 to `len`, and asserts no exception would turn the docstring into a checked property in about ten lines.

### 🟠 H4. The allowlist's second gate is a boolean that any caller can pass

`encode(cmd, payload, allow_write=False)` (`msp.py:86-94`). The documented invariant "only the blackbox code passes allow_write=True" (README line 37) is a convention that only `grep` enforces today: `blackbox.py:136` and `msc.py:31`. It is also already false as written, since `msc.py` isn't the blackbox module. Two cheaper, stronger forms:

- Replace the flag with two named functions in `msp.py`, `erase_flash(t)` and `reboot_to_msc(t)`, that build their frames internally, and make `encode` refuse everything outside `READ_ONLY`. The write set then lives in one file you can read in ten lines.
- Or add a test that parses the package's AST and asserts `allow_write=True` occurs at exactly those two call sites.

### 🟠 H5. Docstrings contradict the code they guard

- `msp.py:6` says the app "cannot ... reboot", but `REBOOT` is allowlisted 43 lines below.
- `msp.py:41-42` says "The one command that changes the quad. Only blackbox.erase() sends it" and sits directly above two such commands.
- `blackbox.py:8-9` says `erase()` "is the only code path that sends a command which changes the quad", while `msc.request_msc` sends another.

For a safety argument the comments are the specification. Three wrong statements about the write set in the files that implement it is how the next change slips through review.

### 🟠 H6. Reply matching by command id alone, and a parser that drops good frames after a bad one

- `msp.py:210` accepts any reply whose `rcmd == cmd`. A late `DATAFLASH_SUMMARY` reply that arrives after its request timed out is read as the answer to the next request. The erase loop deliberately swallows `MspError` and retries (`blackbox.py:143-146`), which makes this likely there. In that loop a stale reply can only report "not yet empty", which is the safe direction. The same pattern in a future write would not be. Since MSP has no sequence numbers, drain the parser (`self.parser.frames.clear()`, then read and discard pending bytes) before each write and before each post-write verification read.
- On a checksum failure the parser deletes the whole claimed frame (`msp.py:156`, `msp.py:165`) instead of one byte. A corrupted length byte therefore eats the frames after it. I fed `$M>\x05\x65` followed by a valid frame and got `[]`. A v2 header with `n=65535` stalls the parser until the timeout. Reconnect recovers in both cases, but resync-by-one-byte is the standard fix and costs nothing.

### 🟡 H7. Download postconditions

- `blackbox.download` checks `got_addr == addr` and non-empty data (`blackbox.py:80-83`), which is good. It doesn't re-read `DATAFLASH_SUMMARY` at the end to confirm `used` didn't change during the read. If the quad was armed and logging (the armed check is in the caller, `model.py:217`, not in `download`), the file is a torn snapshot. Move the armed check into `download` (see L1) and assert `used` is unchanged afterwards.
- `copy_logs` writes `"bytes": total` (`msc.py:115`), but `ui.py:379` compares `last["bytes"]` with `flash.used` to decide whether to show `NOT SAVED`. MSC file sizes on Betaflight's emulated FAT won't equal `used`, so the erase prompt will show `NOT SAVED` after every successful MSC download. That teaches the user to ignore it.
- Untrusted names are handled well. `slug()` (`blackbox.py:35-37`) prevents path traversal from the craft name, and `copy_logs` only takes extension-filtered `listdir` names.

### 🟡 H8. Small contract gaps

- Erase's 180 s timeout (`blackbox.py:125`) is below the worst-case chip-erase time of some 16 MB NOR parts, so it can report failure while the erase is still running.
- `_download` refuses SD-card blackbox (`model.py:220`) even though MSC works for SD cards, which matters for "other flight controllers".
- 13 `__pycache__/*.pyc` files are tracked in git (`git ls-files | grep -c pycache` returns 13). They will ship in a package.

## Where the two eyes converge

- **L1, L2 and H1 describe the same defect.** Each write's precondition (disarmed, same quad, Betaflight that understands the payload) is asserted by the caller or assumed, not established by the function that sends the bytes. Leveson sees an unsafe control action reached with every component working. Hoare sees a triple `{armed=False} erase {flash empty}` whose `P` is a parameter, not a checked fact. The single fix satisfies both: each write function issues its own `FC_VARIANT`/`API_VERSION`/`STATUS_EX` on the live transport, refuses unless all three parse and pass, and takes no `armed` argument.
- **L3 and H3 are the same failure seen from two sides.** An unchecked decoder or a closed-handle call, which is Hoare's broken postcondition, becomes a monitor showing dead data as live, which is Leveson's controller acting on a stale model. Catch-all reconnect in `run()` plus the prefix-fuzz test closes both.
- **H5 matters to Leveson as well.** The safety requirements live in docstrings that are already wrong. Tenet 2 says accidents come from flawed requirements, and these are the requirements.

## Where they pull apart

- **How far to trust the allowlist.** Hoare is satisfied by H4: a two-function write surface, provable by reading one file, is "obviously no deficiencies". Leveson says that proof covers the host, not the system. The hazard lies in what the FC does with the bytes, in which quad is on the cable, and in whether someone is holding it. Leveson would accept a less elegant design with more runtime interlocks: a re-read status before every write, keeping the monitor alive during jobs (L5) and a confirmation for `d` (L4). These interlocks add exactly the complexity Hoare's third tenet warns against. My call: take both. Keep the write surface tiny and provable, and put the interlocks inside those two functions, so the extra complexity stays in one place.
- **Fail-closed and usefulness for Store users.** Leveson's fail-closed rule (H1: no writes unless `BTFL` at a known API version) will disable erase and MSC download for some users whose firmware would have handled them. Hoare is comfortable with that, since nothing is promised outside the stated precondition. The Store goal pushes the other way. I'd fail closed and show the reason on the Logs page ("erase disabled: firmware INAV 7 not verified"). A disabled feature with a stated reason is still useful. A feature that guesses at firmware behaviour, on a device with props, is not.
- **The decoders.** Hoare wants every decoder proven total over all byte strings. Leveson is content with any decoder failure turning visibly into `NO LINK`. L3's catch-all gives Leveson's property cheaply today. H3's property test gives Hoare's. Both are small, so do both. If only one ships, ship L3's catch-all, because it covers decoders nobody has written yet.
