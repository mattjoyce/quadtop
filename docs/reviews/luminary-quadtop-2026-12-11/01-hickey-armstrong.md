# Hickey x Armstrong: quadtop code audit

Lens: `pairs/hickey-armstrong.md`, after-code-audit pass. Artifact: `quadtop/` working tree as of 2026-12-11 (git status was clean, so the blackbox and mass-storage work is already in `bde9fb0`). Tests: `python3 -m unittest tests.test_decode tests.test_ui tests.test_blackbox` passes, 23 tests.

I confirmed four of the runtime findings with a throwaway probe (`/tmp/qtprobe/probe.py`) that drives `model.Poller` with subclasses of `FakeTransport`. No device or serial port was touched. Probe output:

```
A alive: False job: failed mount failed                         # MSC path kills the poller
B alive: True connected: True job: running 'erasing 1s'          # replug mid-erase, job stuck forever
B pending after retry: None erase                                # new jobs refused
C connected: False loaded: 0.0 'FC rejected MSP 12301'          # older firmware never connects
D alive: False connected: True slow advancing: False             # one short payload kills the poller
```

Severity: 🔴 must-fix, 🟠 should-fix, 🟡 consider.

## What already works

The structure is better than most hobby tools. `ui.render` turns a `Snapshot` plus a `View` into a `Canvas` with no curses, which is why the layout tests can exist. The decoders in `decode.py` are pure functions over bytes. The poller is the single writer and publishes frozen dataclasses by plain assignment (`model.py:151`), so the UI never sees a half-updated record. The write allowlist in `msp.py:49-52` and `msp.py:92-94` is a small error kernel that guards every byte and is checked by the fake too (`fake.py:40`). `SerialTransport.__init__` closes the fd on any failure so a replug can't leak the flock (`msp.py:190-194`). Reconnect-by-reopen is real let-it-crash: a garbled stream or a timeout raises, the transport is thrown away, and a fresh `Parser` starts clean (`model.py:136-149`).

The findings below are about the places where that discipline stops.

## Armstrong: behaviour under fault

### 🔴 A1. The poller thread has no supervisor, and anything but OSError or MspError kills it silently

`model.py:141` catches only `(OSError, msp.MspError)`. Every other exception ends `Poller.run`, the daemon thread dies, and nothing notices. `main.py:113-140` never checks `poller.is_alive()`. The UI keeps painting the last snapshot, which still says `connected=True`, so the header shows the old state and the footer drifts to `stale`, or shows `busy` forever if a job was running (`ui.py:138`). The traceback goes to stderr under curses and is lost.

Exceptions that reach this path today:
- `TypeError` from `decode.attitude` on a short or empty payload, `_s16(b, 0) / 10` with `None` (`decode.py:180-181`). Probe D.
- `struct.error` from `decode.raw_imu` on a payload shorter than 18 bytes (`decode.py:192-194`), and from `decode.rc`/`decode.motor` if a reply has an odd length.
- `ValueError` from `decode.dataflash_read` on a compressed reply (`decode.py:231-232`).
- `subprocess.TimeoutExpired` from `udisksctl` (`msc.py:50-51`), which is not an `OSError`.
- `TypeError` from using a closed transport (A2).

For a Store app facing every Betaflight build and board, "one unexpected payload freezes the screen" is the main way it will fail. The fix is a supervisor, not more defensive decoding. Wrap the body of `run()` so that any `Exception` publishes `connected=False`, a short error and a reset `Job`, then reconnects after a back-off. Have the UI treat `not poller.is_alive()` as a fatal state it shows on screen. Decode errors then become "reconnect and retry", which is the behaviour the code already relies on for timeouts.

### 🔴 A2. The mass-storage download always kills the poller afterwards

`model.py:229` calls `t.close()` once the FC accepts the reboot. `_download` then returns or raises into `_run_job`, which returns into `_loop`, and `_loop` carries on polling the same closed transport (`model.py:248-252`). `SerialTransport.request` then calls `os.write(None, ...)` (`msp.py:204` after `msp.py:199-200` set `fd = None`), which raises `TypeError`, which A1 lets through. Probe A shows the thread dead after a failed mount. A successful copy ends the same way, because the path after `_run_job` is identical.

The fake makes this invisible. `FakeTransport` answers `REBOOT` with `MspError` (`fake.py:51-52`), so every test and every `--fake` run takes the MSP fallback, and the MSC branch has no test.

The transport's lifetime belongs to the connection loop in `run()`, not to the job. After an MSC job, `_run_job` should end the connection on purpose, for example by raising a dedicated `Reconnect` that `run()` treats as normal, so the next pass of `run()` opens a fresh port once Betaflight comes back.

### 🔴 A3. A link failure during a job leaves the job "running" forever

`model.py:209` says OSError and MspError "propagate: the link is gone, so reconnect". They do, but nothing resets `snapshot.job`. After the reconnect, `start_job` refuses new work because `job.state == "running"` (`model.py:183`), `e` is ignored (`main.py:106`), and the footer shows `busy` instead of `live` or `stale` (`ui.py:138`). Probe B: drop the link during an erase and the job stays `running 'erasing 1s'` with a live connection, and a later download request is dropped. The only recovery is to quit the app.

A replug during a long MSP download is the common real-world trigger. The supervisor in A1 should publish `Job(kind, state="failed", message="link lost")` whenever it tears a connection down with a job in flight. For an erase, the message should say the erase may or may not have started, because the `DATAFLASH_ERASE` request can time out after the FC has acted on it (`blackbox.py:136`).

### 🟠 A4. The MSC path has three unbounded or unsupervised waits on the poller thread

- `msc.find_block_device` polls for 20 s (`msc.py:36-46`), and `c` cancels only the MSP download because only `blackbox.download` reads the cancel event (`blackbox.py:75`). During MSC the user has no cancel.
- `msc.copy_logs` has no cancel and no cleanup. A USB yank mid-copy leaves `dst + ".part"` behind (`msc.py:96`), unlike `blackbox.download`, which removes its `.part` (`blackbox.py:93-98`).
- If `msc.mount` fails (`model.py:232`), the `try/finally` that ejects hasn't started yet (`model.py:233-236`), so the FC stays in mass-storage mode until someone unplugs it. The UI says only "no flight controller on USB" (`model.py:132`), which gives the user no hint that the quad is sitting in MSC.

Also, in `msc.eject` an unmount failure inside the `finally` at `model.py:235-236` replaces the original exception. A copy that failed with `OSError` reaches the user as "udisksctl unmount: ...", which is the wrong cause.

### 🟠 A5. `find_block_device` will mount and power off any USB stick with "flash" in its id

`msc.py:42` accepts a `/dev/disk/by-id/usb-*` link if the name contains `betaflight`, `betafpv` or `flash`. Many thumb drives contain "Flash" in their by-id name (`usb-SanDisk_Cruzer_..._Flash...` style names are common). If one is plugged into the Cardputer's hub, quadtop mounts it, copies any `.TXT` files off it as "logs" (`msc.py:80`), then runs `udisksctl power-off` on it (`msc.py:72`). It also accepts a device that was already present before the reboot. Snapshot the set of block devices before sending `REBOOT`, and accept only one that appears afterwards and matches the Betaflight USB vendor/product, not a substring.

### 🟠 A6. A queued command outlives the connection and the quad it was confirmed against

`Poller.pending` (`model.py:125`) is a plain field written from the UI thread (`model.py:185`) and read on the poller thread (`model.py:246-247`). Nothing clears it on disconnect. `handle_key` accepts `e`, `y`, `e`, `s` on the Logs page even while disconnected (`main.py:70-80`, `main.py:105-107`), even though the confirmation prompt isn't drawn then, because `render` skips page functions when not connected (`ui.py:401-405`). An erase confirmed blind, or confirmed just before a replug, runs as soon as the next quad finishes `_load_static`. That could be a different quad. A second keypress while the poller is blocked inside a slow request can also replace a pending `download` with an `erase` (`model.py:185`).

This is also Hickey's identity point (H3). The fix is to make the request a value, `(kind, port, board uid or craft, flash used at confirm time)`. The poller checks it against the current connection before acting and drops it on disconnect.

### 🟡 A7. The armed check before erase is up to a slow-tick old

`blackbox.erase(t, self._armed(), ...)` (`model.py:204`) reads `mode_bits` from the last slow poll, which can be 250 ms old or older after a reconnect. Erasing is the only destructive act in the app, so re-query `STATUS_EX` inside `erase` right before `DATAFLASH_ERASE` (`blackbox.py:136`). That costs one request.

### 🟡 A8. `os.write` on a non-blocking fd ignores short writes

`msp.py:204` discards the return value of `os.write` on an `O_NONBLOCK` fd (`msp.py:177`). A short write sends half a frame. The FC then parses garbage and the next request is corrupted. On a USB CDC device this is rare, but the request path is the error kernel, so loop until the whole frame is written, or treat a short write as `OSError` and let the reconnect handle it.

### 🟡 A9. Erase waits with `time.sleep` and can't see `stop`

`blackbox.py:138` and `blackbox.py:151` sleep for up to 180 s. Quitting works only because the thread is a daemon. Use `stop.wait(0.5)` so shutdown is deliberate rather than an interpreter kill mid-request.

## Hickey: structure, state and values

### 🔴 H1. The static load complects "must have" with "nice to have", so older firmware never connects

`_load_static` (`model.py:154-171`) runs eleven queries and requires all of them. Only `BLACKBOX_CONFIG` goes through `_optional` (`model.py:167`). `MCU_INFO` and `GYRO_SENSOR_ACTIVE` are MSPv2 commands that older Betaflight releases answer with an error frame. Any rejection raises `MspError`, which fails the whole connection, and the poller retries forever. Probe C: with those two rejected, the app sits at `FC rejected MSP 12301` and never shows a live value.

The live view depends on a handful of facts (box names for modes, ranges for the arm switch). The board, MCU, gyro, build and PID data are descriptive. Making them all-or-nothing braids "can I monitor this quad" with "do I know everything about it". Route every descriptive query through `_optional`, and let `Static` hold `None` for what the FC wouldn't say. This is the single biggest blocker for "Betaflight users in general".

### 🟠 H2. `Snapshot` claims to be a value but carries a mutable place

`Snapshot` is a frozen dataclass (`model.py:65-76`), but `history` is a live `History` object with a lock and deques that the poller keeps appending to (`model.py:79-109`). Every snapshot ever taken points at the same place. Two visible effects:

- Pause is false for anything history-backed. `main.py:120-126` freezes the snapshot and passes `frozen_at` as `now`, but `History.buckets` keeps points newer than `now` and clamps them into the last column with `min(width - 1, ...)` (`model.py:100-102`). While paused, the right-hand column of every sparkline keeps changing, and `history.last()` (`ui.py:270`, `ui.py:293`) shows live values beside frozen ones.
- `ui.render` is documented as pure (`ui.py:1`) but takes a lock and copies up to about 4,500 points per metric on every frame (`model.py:99-100`). That is shared mutable state reached from the render thread.

Two options. Make history a persistent value, for example a tuple of recent points or an immutable chunked list, published with each snapshot. Or keep the ring buffer and have `buckets` take an explicit `[start, end]` and drop points after `end`. The second is the smaller change and fixes pause.

### 🟠 H3. A job request has no identity or time

`pending` is a bare string, `"download"` or `"erase"` (`model.py:125`). The facts the user confirmed against are separate: which quad, and how much flash was in use when `ERASE x MiB? NOT SAVED` was shown (`ui.py:379-380`). The UI then sends only the verb. A6 covers the runtime result. The structural fix is to make the confirmed request an immutable value carrying what the user saw, so the poller can refuse it when the world has moved on.

### 🟠 H4. The log location is defined in three places and they disagree

The craft slug is computed at `blackbox.py:60` and `msc.py:84` with a fallback to `board_name`, and at `ui.py:389` with a fallback to `"quad"`. For a quad with no craft name set, which is the default on many builds, the Logs page shows `SAVE ~/blackbox/quad/` while the files land in `~/blackbox/<board-name>/`. The folder, file stem and sidecar are also built twice (`blackbox.py:59-64` and `msc.py:83-87`), and the sidecar dict is duplicated field by field (`blackbox.py:104-118`, `msc.py:111-126`). One pure function `log_target(static, now, root) -> (folder, stem)` and one `sidecar(static, ...)` would make the UI and both download paths agree by construction.

### 🟠 H5. `_download` braids policy, transport lifetime and the filesystem

`model.py:215-239` decides the method, reboots the FC, closes the poller's transport, waits for a block device, mounts, copies, ejects and falls back, all in one function on the poller thread. Each step has different failure semantics: refusal, timeout, user cancel, device gone. Braiding them is why A2 and A4 exist. Split it into a policy step that returns a plan value (`msc` or `msp`), a mass-storage worker that owns only the drive and assumes the serial link is gone, and the connection loop that owns the transport. The MSC worker could then be tested with fakes for `udisksctl` and a temp directory standing in for the mount point.

### 🟡 H6. Two definitions of "armed"

`model._armed` (`model.py:211-213`) and `ui.armed` (`ui.py:104-105`) both test `mode_bits & 1` and assume ARM is box index 0. That's true in Betaflight today, but they are two copies of a safety predicate, and the one that gates erase returns `bool` while the one that paints the header returns an `int`. Put one `armed(static, status)` in `decode` or `model` and derive the bit from `modes.index("ARM")`.

### 🟡 H7. `render` mutates its input

`page_info` clamps `v.scroll` in place (`ui.py:325`). It's harmless now, but it breaks the "Snapshot + View -> Canvas" contract stated at `ui.py:1`. Clamp in `handle_key` or return a new `View`. `log_dir_display` also reads the environment at render time (`ui.py:386-391`), so the page is not a function of its arguments.

### 🟡 H8. MSC downloads copy everything every time under new names

`copy_logs` prefixes every file with the current timestamp (`msc.py:93`), so downloading twice without erasing stores every `LOGnnnnn.BFL` twice under different names, and the `NOT SAVED` check compares only total bytes (`ui.py:379`). The content hash is the log's real identity. It's already computed, so skip files whose SHA-256 is already in `SHA256SUMS` and compare by hash instead of by size.

## Where the two eyes converge

These are the highest-confidence findings, because both lenses reach them from opposite directions.

- **The poller is a process with no supervisor and too much state.** Armstrong sees a thread that dies silently and a job flag that is never reset (A1, A3). Hickey sees the transport's lifetime, the job's lifetime and the connection's lifetime braided into one `_loop` (H5). The same restructure fixes both. `run()` supervises a connection, and when a connection ends for any reason it publishes a clean `Snapshot` with `connected=False` and any job marked failed.
- **The MSC branch closes a resource it doesn't own** (A2, H5). That is a lifetime braid that turns into a crash. The probe confirms it, and the fake hides it.
- **The erase request should be a value checked at the last moment** (A6, A7, H3). Armstrong wants the destructive act re-checked against live state. Hickey wants the intent to carry its identity and time. Both lead to "confirm a value, verify it before sending".
- **Optional facts must not gate the connection** (H1). Armstrong would call the static load the wrong error kernel, because it is too big and fails as a whole. Hickey would call it complecting. Probe C shows the result.

## Where they pull apart

- **Decoder hardening.** Hickey would make the decoders total: return `None` fields for short payloads the way `status_ex` already does, so a value always comes out. Armstrong would leave `attitude` and `raw_imu` strict and make the crash cheap with a supervisor and reconnect. My view: do both, in that order. Add the supervisor first, because it covers faults nobody predicted. Then make the decoders total only for payload shapes that real firmware variants are known to send, since a reconnect loop every 250 ms on an old FC is a poor experience. Don't go further than that, or the decoders fill up with guards for cases that never happen.
- **History as a value.** Hickey's full answer is a persistent structure in every snapshot. On a Pi CM0 at 15 Hz with seven metrics, copying is real cost, and Armstrong's isolation is already met by the lock. The bounded `buckets(start, end)` fix gets correct pause semantics without the allocation. I'd take that and leave the ring buffer.
- **Where MSC lives.** Armstrong would push mass storage into its own process or thread with its own supervisor, so that a hung `udisksctl` can't stall telemetry. Hickey would settle for decomplecting it inside the same thread. During MSC there is no telemetry to stall, because the FC is offline, so a separate worker buys little. Keep it on the poller thread and give it a clear owner and its own cancel.
