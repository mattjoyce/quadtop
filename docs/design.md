# quadtop: a btop-style quad monitor for the Cardputer Zero

Status: built and running on the Cardputer, 2026-12-11. Usage is in [`README.md`](../README.md).

## Goal

Read-only live view of a Betaflight quad plugged into the Cardputer's USB port, over MSP. It runs as a `Terminal=true` launcher app (curses, Python 3.13 on device) and works the same over SSH.

## Runtime facts

- The launcher reads `.desktop` files in `/usr/share/APPLaunch/applications/` and supports `Terminal=true`, hosting such apps in its own st-like terminal. `Exec` must be an absolute executable path (or one of bash, python3, vim, nano) with no shell metacharacters. New entries appear only after `systemctl --user restart APPLaunch.service`.
- Native apps use C++ and LVGL drawing to `/dev/fb0`. A framebuffer front end in Python + Pillow is a possible version 2.
- The device has curses and Pillow, but no textual and no LVGL bindings.
- **Measured 2026-12-11 with tools/termprobe.py: the launcher terminal is 45 columns x 10 rows**, 256 colours plus truecolor. Every line counts.
- `Terminal=true` apps get `TERM=vt100`, which has no colour and no cursor control, so curses fails. The emulator is st-like, and the launcher's own CLI runs with `TERM=st-256color`. The app must set `TERM=st-256color` and `COLORTERM=truecolor` before starting curses when it sees vt100.
- Keys arrive as normal curses codes: KEY_UP/DOWN/LEFT/RIGHT (from fn + ; . , /), TAB 9, ESC 27, Enter 10. Digits and letters are direct.

## Data tiers

| Tier | Examples | Rate | Shown as |
|---|---|---|---|
| Static | firmware, board, gyro, craft, PIDs, rates, filters, ports, RX protocol, VTX, aux-to-mode map, battery config | on connect, `r` reloads | scrollable Info page, and labels on live pages |
| Slow | arming state and blocking flags, mode, battery V/A/mAh, RSSI/LQ, CPU load, GNSS fix | 2 to 5 Hz | numbers with colour thresholds |
| Fast | sticks, attitude, motors, gyro | 15 to 20 Hz | bars and gauges |
| Trends | battery sag, LQ, gyro noise RMS, motor balance, loop jitter | derived from slow and fast | sparklines with min, max and current value |

Rules:
- **Live data is paged and never scrolls.** Only static data scrolls.
- **Static data is a lens.** It's loaded first and labels the live values: aux ranges become mode names, the cell count gives per-cell voltage, warning voltages set colours.
- **Trends record all the time**, whatever page is showing, into ring buffers with one shared time base. A page uses one window for all its sparklines, with one column per time bucket. `[` and `]` switch between 10 s, 60 s and 5 min. `p` freezes the display while recording continues.
- **Staleness is visible.** Each tier carries its own timestamp. A tier older than 1 s renders grey. On disconnect, keep the last values marked stale, reconnect automatically, and reload static data.

## Screen

At 45x10 the budget is 1 header line, 8 body lines and 1 footer line. Page tabs don't get a line of their own. The current page number goes in the header, e.g. `2/5`.

```
AIR75 F  DISARM  3.81v  LQ100  ANGLE  1/5   <- header
...8 lines of page body...
!RXLOSS THROTTLE                 fast 0.1s   <- footer
```

- The header shows on every page: craft, firmware, gyro, ARMED or DISARMED, per-cell voltage, mAh, LQ, mode and timer.
- The footer shows on every page: arming blockers and data age.
- Pages, switched with keys `1` to `5`:
  1. Overview: can I fly? Arming blockers, battery, link, mode, mini sticks.
  2. Sticks and modes: is the radio doing what I think? All channels, AUX labelled with modes.
  3. Motion: is it healthy on the bench? Attitude, motors, gyro per axis.
  4. Trends: what's been happening? Battery, LQ, gyro noise and loop time on one time axis.
  5. Info: what is this quad? All static config. Scrolls with up and down.
- Other keys: `p` pause, `w` trend window, `r` reloads static data, `q` quits. CSV logging (`l`) isn't built yet.

## Architecture

```
quadtop/
  msp.py      MSP v1/v2 framing (incl. jumbo) + CRC; READ-ONLY allowlist; flock
  decode.py   pure bytes -> values (status, arming flags, rc, analog, modes)
  model.py    Snapshot dataclasses, History ring buffers, Poller thread
  ui.py       render(snapshot, view) -> Canvas; pure, no curses
  main.py     curses painter, keys, --dump and --fake
  fake.py     simulated FC built from the captured fixture
bin/quadtop   launcher entry (absolute Exec path, no args)
tests/        decode tests on real captured replies, layout tests
```

Snapshot = `static` (identity + config, version, loaded_at) + `slow` (t) + `fast` (t) + `history`.

## Safety

`msp.py` sends allowlisted queries, plus exactly two commands that change the quad, both added 2026-12-11 for blackbox handling and pinned to their payloads: DATAFLASH_ERASE (no payload) and REBOOT into mass storage (modes 2 and 3 only). Both need `allow_write=True`, which only the blackbox code passes. MSP_SET_*, motor test, firmware or bootloader reboot, EEPROM write and CLI stay impossible. The app can't arm the quad or spin a motor, however buggy the UI is.

## Open questions

- Whether ELRS RSSI and LQ show up in MSP_ANALOG on this build. It reads 0 with no radio link, so this needs testing with the transmitter on.
- CSV logging.
