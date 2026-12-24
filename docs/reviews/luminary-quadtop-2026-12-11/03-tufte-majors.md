# Tufte × Majors review of quadtop

Lens: display × inquiry (`pairs/tufte-majors.md`, after-code-audit pass). Reviewed the working tree at `5f494f4` (clean, no uncommitted diff): `quadtop/ui.py`, `model.py`, `decode.py`, `main.py`, `fake.py`, `README.md`, `tests/test_ui.py`, plus `docs/design.md` for intent.

Method. I rendered every page at 45x10 with `python3 -m quadtop --fake --dump 4`, then forced edge states through `ui.render` on a fake snapshot: six arming blockers, a 4S pack at 3.40 V/cell, data 5 s stale, a USB disconnect after data had arrived, and RSSI 0. Screens quoted below come from those renders. I found no device screenshots (`*.png`) in the repo, so I couldn't judge colour legibility on the real panel. No device or serial port was touched.

Severity: 🔴 must-fix · 🟠 should-fix · 🟡 consider.

## What already works

The Sticks page is the best screen in the app. Each AUX row puts the channel value, a bar and every mode that range drives on one line, and lights the active mode (`ui.py:233-245`). A user can see "AUX2 1500, HORIZON lit" and confirm a switch mapping at a glance. The Trends page is a real small-multiples layout: seven sparklines on one shared time axis (`ui.py:286-295`). The "held, no link" handling on the ARMSW row (`ui.py:189-193`) shows that someone thought about stale radio values. The 2026-12 fix for held AUX values was the right instinct, and I'd spread it further (see M2).

## Majors: can a user ask the question they came with?

### M1 🔴 The arming-blocker list, the app's main answer, is truncated with no marker, and it is truncated everywhere

"Why won't it arm" is the first question any Betaflight user asks. The footer joins the blockers and cuts at `room = c.cols - len(right) - 2` (`ui.py:143-148`), which leaves 39 characters. With six blockers set, the footer reads:

```
!RX_FAILSAFE THROTTLE ANGLE CALIBRATING live
```

`BOOT_GRACE` is gone, and nothing says that something was dropped. The fallback is the Info page's `Block` row, eight scroll steps down, and it truncates too, at `c.cols - 8` (`ui.py:328`):

```
Block  RX_FAILSAFE THROTTLE ANGLE CALIBRATIN
```

So the complete answer to the most important question appears nowhere in the UI. Fix: show `+N` when the footer clips, and give blockers their own wrapped list, either on Overview (see T1, which frees rows for it) or as a key-held detail view. Order them by what the user must fix first rather than by bit number. `decode.arming_blockers` claims "most severe first" in its docstring (`decode.py:135`) but returns bit order.

### M2 🔴 Stale, paused and frozen data render as live

Three paths draw old values at full colour.

- Pause. `run_curses` renders a frozen snapshot with `now=frozen_at` (`main.py:411`), so `age()` is near zero and the footer says `live` in green. The only cue is a `P ` prefix on the page tag (`ui.py:127`). A paused screen claims to be live.
- Busy. During a blackbox download or erase the poll loop is blocked inside `_run_job` (`model.py:246-249`), and the footer's right side reads `busy` before it checks age (`ui.py:138`). An MSC download reboots the FC, so for the whole copy pages 1 to 4 show pre-download sticks, battery and attitude with no age.
- Stale. When the footer does say `stale 5s`, the body is untouched. The 5 s stale render still shows `NEAR` in yellow on the ARMSW row and green battery numbers. A user glancing at the body can't tell.

Majors: if stale and live look identical, the console is lying under exactly the conditions where people are debugging. Fix: when `age >= STALE_S`, when paused, or while a job holds the loop, render every body value in `dim` and put `PAUSED`, `FROZEN` or `stale Ns` in the footer instead of `live`. That is one branch in `render`. Also test it, because `tests/test_ui.py` has no staleness case.

### M3 🟠 A USB disconnect wipes the screen and throws away the context

On disconnect `render` replaces the whole body with "waiting for flight controller" (`ui.py:401-405`). The disconnected Trends page:

```
AIR75 F  NO LINK                         4/6

  waiting for flight controller
  plug the quad into USB

[Errno 5] Input/output error
```

The `History` is still in memory, and the last snapshot is still there. The moment the quad browns out or the cable drops is when the user most wants to see what the voltage and current were doing in the last ten seconds. Keep rendering the last snapshot in `dim`, keep Trends live from history, and add a "lost Ns ago" note. `msp`'s raw error belongs in a detail line, not as the only text in the footer.

### M4 🟠 "NO LINK" means USB in one place and radio in another

The header prints `NO LINK` when the USB serial link is down (`ui.py:117`). The ARMSW row prints `held, no link` when `RX_FAILSAFE` is set (`ui.py:193`), which is the radio link. Two different failures share one label on the same screen, and they need different fixes (replug the cable, or power the transmitter). Use `NO USB` (or `NO FC`) in the header and `no RX` on the body rows.

### M5 🟠 There is no direct answer to "is the radio link right?"

Overview's link row is RSSI as a percentage (`ui.py:178-183`). The design called for LQ in the header (`docs/design.md:38,43`), and the open item at `:75` says nobody has yet checked whether RSSI or LQ comes through MSP on ELRS. Three problems follow.

- With no RSSI source configured, the row shows `RSSI 0%` in red (rendered above). That looks the same as a dead link.
- When `RX_FAILSAFE` is set, the Overview STICK bars and Sticks-page ROLL to THROT values keep drawing the held values at full colour. Only the AUX values are dimmed (`ui.py:237`).
- The only explicit radio-failsafe signal is a blocker token in the footer.

Fix: add a single RX row on Overview reading `RX ok` or `RX FAILSAFE`, derived from `no_link()`, with RSSI or LQ beside it. Dim every RC-derived value when failsafe is set. Show `RSSI n/a` instead of `0%` when the FC has no RSSI source.

### M6 🟠 AUX5 and above don't exist on the Sticks page

`page_sticks` loops `range(4)` (`ui.py:233`). ELRS wide-switch setups regularly put modes on AUX5 to AUX8. A range on AUX5 is listed only on Info, and `arm_switch` happily reports `AUX5` on Overview while the Sticks page has no AUX5 row to check against. Either show only the AUX channels that have a configured range (most quads have three or four, so it usually still fits), or page through them. Mode names past column 45 also clip silently at `ui.py:245`. Three modes on one AUX overflow the line.

### M7 🟠 The FC's own judgements are decoded and then thrown away

`decode.py` returns the following, and `ui.py` uses none of it:

- `battery_state()["state"]`, Betaflight's OK, WARNING, CRITICAL or NOT_PRESENT (`decode.py:171`). The UI recomputes warnings from hard-coded 3.5 and 3.7 V/cell thresholds (`ui.py:100`), which ignore the user's `vbat_warning_cell_voltage` and are wrong for LiHV and Li-ion packs.
- `capacity_mah` (`decode.py:166`). Overview shows `11mAh` used with no denominator.
- `status_ex` fields `i2c_errors`, `sensors`, `reboot_required`, `pid_profile` and `rate_profile` (`decode.py:110-131`). A missing ACC explains why ANGLE mode won't engage. A non-zero and rising I2C error count is exactly the unknown-unknown a bench tool should catch. "Which rate profile am I on" is a common pre-flight question.

This is Majors' cardinality ceiling in miniature. The data crossed the wire and was dropped at render time. The cheapest route to "ask a new question" here is a generic Raw page that walks the `status`, `analog`, `battery` and `flash` dicts and prints every key and value, scrollable like Info. New decoder fields then show up with no UI code.

### M8 🟠 History keeps seven scalars, in RAM only, so most questions about the past can't be asked

`History.METRICS` is fixed at seven series (`model.py:82`). Blocker transitions, mode changes, RC channels and per-axis gyro are never recorded, so "did RX_FAILSAFE flicker while I walked away?" or "when did ANGLE mode drop?" can't be answered even within the five-minute buffer. All of it vanishes on quit. `--dump` prints pages, not data.

Majors' unit is the wide event. Append one JSON line per slow poll (the full `Slow` plus `Fast` dicts) to a session file beside the blackbox logs, and keep an in-app event list of blocker and mode transitions with timestamps (`12:03:41 +RX_FAILSAFE`). A 45x8 event list would be the most useful screen for intermittent faults, and the writes are cheap at 4 Hz.

### M9 🟡 "Did blackbox record?" needs a delta, not a level

The Logs page shows flash used (`0.29/8.00 MiB 4%`, `ui.py:347`), and a user has to remember the number from before the flight. Record `used` at connect and show `+0.12 MiB this session`, or the number of logs. Separately, the `NOT SAVED` check compares `last["bytes"]` to flash `used` (`ui.py:379`). After an MSC download `bytes` is the sum of copied file sizes (`msc.py:107-115`), which may not equal the raw flash `used`. If those differ the prompt always warns, and the warning stops meaning anything. Worth one test on hardware.

## Tufte: what does a glance tell you per square inch?

### T1 🟠 Overview spends rows repeating the header and itself

On page 1 the header already reads `AIR75 F  disarm 4.14v/c HORIZON`. Row 1 then repeats `4.14v/c`, row 3 repeats `HORIZON`, and when armed the footer repeats `ARMED` (`ui.py:140-141`). Row 6 prints the same quantity twice: `316us 3.2kHz`. On a ten-row screen, a repeated row costs 12% of the body. Drop the MODE row unless more than one mode is active (the header holds the first one), drop the kHz figure, and spend the freed rows on the full blocker list (M1) and the RX row (M5).

### T2 🟠 The header throws away the battery colour

`header()` computes the battery style and discards it: `bt, _ = battery_text(s)` (`ui.py:123`). On the Sticks page with a 4S pack at 3.40 V/cell, the header shows `3.40v/c` in the same cyan as the craft name. The low-battery warning is visible only on Overview. The header is the one place every page shares, so it's where a red cell belongs. Paint that field with `bad` or `warn` on the header background, as `ARMED` already does with `hdrbad`.

### T3 🟠 Autoscaled sparklines with no scale have an unbounded lie factor

On Trends, `VBAT`, `LOOP` and `NOISE` pass `lo=None` and `hi=None` (or only a floor) to `spark()` (`ui.py:276-280`), so the range is min to max of whatever sits in the window (`ui.py:52-53`). A 0.01 V wobble fills all eight levels, the same as a 1 V sag. Only the current value is printed (`ui.py:293-294`). The design doc promised "sparklines with min, max and current value" (`docs/design.md:25`), and the implementation dropped min and max. Tufte's sparkline always carries its range. Print `min-max` beside each row, or give VBAT a fixed per-cell floor (3.3 to 4.35 V) so a flat line reads as stable. The RSSI spark has the opposite problem: it's pinned to 0-100 (`ui.py:183`), so the 85 to 100% band that matters is two glyph heights.

### T4 🟠 "NOISE" isn't gyro noise, so the label overstates what the data can show

`gyro_noise` is the standard deviation of the gyro vector magnitude over 15 samples polled at 15 Hz (`model.py:279-283`). Motor and frame noise lives at hundreds of Hz, and MSP_RAW_IMU at 15 Hz aliases it, so this number mostly measures the user moving the quad. Taking the magnitude first also drops which axis is noisy. The label `NOISE` without a unit (`ui.py:269`, `ui.py:279`) invites a judgement the data can't support. Rename it to `MOTION` or `GYRO RMS °/s`, keep per-axis RMS as three small-multiple sparks (x, y, z), and point people at blackbox for real noise analysis. The Logs page is right there.

### T5 🟡 Centred stick bars exaggerate small deflections

`hbar(centred=True)` always fills the centre cell plus the position cell (`ui.py:73-77`). On the 7-cell Overview bars, a 72 µs deflection draws two cells and full stick draws four, so a tenth of the travel looks like half. Render deflection from the centre edge, with the centre marker `│` always present and the fill excluding it, or use half-block glyphs for finer steps.

### T6 🟡 AUX bars show the value but not the range it's compared against

The 10-cell AUX bars on Sticks (`ui.py:238`) and the ARMSW text on Overview make the user do arithmetic (`1663` versus `arms 1700-2100`). Mark the configured range on the bar itself, for example with `▕` and `▏` at `lo` and `hi`, or `░` across it, so "the switch stops just short of the ARM window" is visible without reading numbers. That is the classic misconfigured-endpoint bug, and it's a graphical question.

### T7 🟡 Row and column waste on Motion, Trends and Logs

- Motion row 6 is empty (`ui.py:262-265` draws only four motors). Use it for per-axis noise (T4), or for M5 to M8 on an octo, which the code currently hides.
- Trends row 8 is help text (`window 60s   w change   p pause`, `ui.py:295`). Put `60s` in the header tag (`4/6 60s`) and give the row back to an eighth series, or to a time axis showing `-60s` and `now`.
- Logs rows 5 to 7 are blank until a job runs.
- The page tag `1/6` (`ui.py:127`) carries no page name. With six pages and no tab bar, a three-letter name (`OVR`, `STK`, `MOT`) costs four columns and saves people paging to find out where they are.

### T8 🟡 Colour has no consistent meaning

`ok` green means "good" on battery and RSSI, but on ARMSW it means "switch off" (`ui.py:199`), and the red `bad` there means "switch in arm range", which is intended on the bench. `accent` cyan fills every bar and spark whatever its state, so colour can't flag a bar that crossed a threshold. Reserve red for states the user must act on, and let bars take `warn` or `bad` when their value does. I couldn't check `dim` (colour 8 on the default background) on the physical LCD. Someone should capture it with `tools/fbshot.py` before release.

## Where the two eyes converge

- The blocker list (M1, T1). Tufte sees the Overview rows wasted on repeats, and Majors sees the most important answer clipped. Removing the duplicates gives the blockers room. This is the highest-confidence fix.
- Staleness (M2, M3, T8). Both want the time state encoded in ink: dim for old, explicit "paused" or "lost Ns ago". Majors wants it so the data can be trusted, and Tufte wants it so colour carries meaning.
- Labels that overclaim (T3, T4, M4). An unscaled sparkline, "NOISE" and the two "NO LINK"s all break graphical integrity, and all of them send a user to the wrong question.
- Range on the bar (T6, M6). Drawing the configured range on each AUX bar is Tufte's "show the data in context" and answers Majors' "is the switch mapped right" without a new page.

## Where they pull apart

- Density against detail on demand. Tufte wants every row of the 45x10 screen to carry data at a glance. Majors wants a Raw page and an event list (M7, M8) that are deliberately not glanceable. Both are right. Keep pages 1 to 4 as the glance surfaces and add the Raw and Events pages behind keys. Don't put raw fields onto Overview.
- Fixed scales against autoscale. Tufte's integrity argument favours fixed, labelled ranges (lie factor 1). Majors wants to spot the small anomaly, and an autoscaled spark is what makes a 0.05 V sag or a 20 µs loop jitter visible. The compromise is autoscale plus printed min and max (T3), and it should be decided per metric, not with one rule.
- Write-time aggregation. History stores bucket-ready scalars because that is what the sparklines need (`model.py:82`). Majors would store wide raw rows and aggregate at read time. At 4 Hz on a Pi Zero both are affordable, so the choice is about which questions the app can still answer later. I'd keep the in-RAM scalars for drawing and add the JSONL session log for inquiry.
