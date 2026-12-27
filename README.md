# quadtop

A btop-style monitor for a Betaflight quad plugged into the Cardputer Zero's USB port. It only reads from the quad, apart from two blackbox actions you confirm first: erasing the flash and rebooting into USB mass storage. It runs from the launcher as **QuadTop** and fits the launcher terminal (45x10). Design: [`docs/design.md`](docs/design.md).

https://github.com/user-attachments/assets/c65dcfbe-961c-46af-91df-d56d306855a8

| | |
|---|---|
| ![Overview](packaging/store/screenshots/screenshot-0.png) | ![Sticks](packaging/store/screenshots/screenshot-1.png) |
| ![Motion](packaging/store/screenshots/screenshot-2.png) | ![Trends](packaging/store/screenshots/screenshot-3.png) |
| ![Info](packaging/store/screenshots/screenshot-4.png) | ![Logs](packaging/store/screenshots/screenshot-5.png) |

An Air75 II on USB power, with no battery and the radio off.

## Pages

| Key | Page | Answers |
|---|---|---|
| `1` | Overview | Can I fly? Battery, RSSI, mode, arm switch distance from its range, sticks, loop and CPU, attitude, motors |
| `2` | Sticks | Is the radio doing what I think? Sticks plus AUX1-4, with the modes each AUX range triggers lit when active |
| `3` | Motion | Is it healthy on the bench? Roll and pitch bars, heading, motors, gyro and a gyro-motion sparkline |
| `4` | Trends | What has been happening? VBAT, RSSI, amps, noise, loop and CPU on one time axis |
| `5` | Info | What is this quad? Firmware, build, board, MCU, gyro, PIDs and aux ranges. Scrolls with `j`/`k` or the arrows |
| `6` | Logs | Blackbox flash use, download and erase |

The header shows craft, ARMED or disarm, battery and active mode on every page. The footer shows arming blockers (prefixed `!`) and `live` or `stale Ns`.

Other keys:
- `left`/`right` or `tab` cycle the pages.
- `w` cycles the trend window between 10 s, 60 s and 300 s.
- `p` pauses the display. Recording carries on.
- `r` reloads the config.
- `q`, or Esc twice, quits.

## Blackbox logs (page 6)

- `d` downloads the logs. Betaflight recommends USB mass storage, so quadtop first reboots the FC into mass-storage mode, mounts the drive (or uses an automounter's mount), copies each flight's `btfl_nnn.bbl` it hasn't saved before and unmounts it. Betaflight stays a USB drive until the quad is unplugged, so **unplug and replug the quad afterwards**; quadtop reconnects by itself. If mass storage isn't available it falls back to reading the flash over MSP into one `.bbl`, which needs no replug. `--no-msc` forces the MSP path, and `c` cancels an MSP download.
- Files go to `$QUADTOP_LOG_DIR`, defaulting to `~/blackbox`, as `<craft>/<YYYY-MM-DD>/`, with a `SHA256SUMS` line per file and a JSON sidecar recording the firmware, build, board, gyro and PIDs. Blackbox Explorer opens the `.bbl` and `.BFL` files directly.
- Only onboard flash is supported. Quads that log to an SD card can't download or erase from here.
- `e` erases the whole flash. You then type `yes` letter by letter, and any other key cancels. The prompt says `NOT SAVED` unless this session downloaded everything now on this quad's flash. quadtop refuses to erase while armed, because Betaflight itself doesn't check.

## Safety

`msp.py` sends queries from `READ_ONLY`, plus exactly two commands that change the quad, each pinned to specific payloads in `WRITE_ALLOWED`:
- `DATAFLASH_ERASE`, with no payload.
- `REBOOT`, in mass-storage modes 2 and 3 only. Firmware reboot, bootloader and DFU are refused.

Both live in `quadtop/msp.py` and nowhere else, and a test checks that. Before either is sent, quadtop asks the flight controller directly whether it's Betaflight at a verified MSP API (4.4 or later) and whether it's disarmed right now, and refuses otherwise. It doesn't trust the last screen update, which can be stale or from a different quad. A request is tied to the connection it was made on, so unplugging and plugging in another quad drops it. Everything else raises `NotAllowed` before a byte is written, so quadtop can't arm the quad, spin a motor, change settings or flash firmware. A mass-storage download asks every time, because it reboots the FC into a USB drive. It also takes an exclusive `flock` on the serial port, so a second copy can't interleave its requests.

## Running

```sh
bin/quadtop                          # curses UI (the launcher runs this)
bin/quadtop --fake                   # simulated quad from the Air75 II fixture
bin/quadtop --fake sitl-4.5.5        # ...or from any fixture in quadtop/fixtures/
bin/quadtop --dump 3                 # poll 3 s, print every page as text, exit
bin/quadtop --capture my-quad.json   # record your FC's replies as a fixture, exit
bin/quadtop --port tcp:127.0.0.1:5761   # talk to Betaflight SITL instead of USB
python3 -m unittest discover tests
```

A fixture is one JSON file of raw MSP replies from one firmware. Commands the FC rejected are recorded as `null`, and `--fake` rejects them the same way. Every fixture in `quadtop/fixtures/` is run through the tests, so a capture from a new board or firmware version becomes a test case with no code change. If quadtop misbehaves on your quad, a `--capture` file is the most useful thing to send with a bug report. It holds what the FC reports about itself (craft name, board, firmware, PIDs, mode ranges).

## Installing on a Cardputer Zero

QuadTop needs Python 3, which the stock image has. To install the package, download the `.deb` from this repo's releases page and run:

```sh
sudo apt install ./quadtop_0.1.2_all.deb
```

If QuadTop doesn't show up in the launcher, run `systemctl --user restart APPLaunch.service`.

`sudo apt remove quadtop` takes it out again. To run from a checkout instead:

```sh
git clone https://github.com/mattjoyce/quadtop ~/quadtop-src      # or copy bin/, quadtop/ and packaging/ over
cd ~/quadtop-src && bin/install.sh       # adds QuadTop to the launcher (asks for sudo)
```

`bin/install.sh --remove` takes it out again. Plug the quad into the Cardputer's USB-A port and open QuadTop from the launcher.

## Device quirks it handles

- Launcher terminal apps start with `TERM=vt100`. quadtop switches to `st-256color` for colour and cursor control.
- The launcher's emulator mishandles curses erase sequences. Blank cells are painted as no-break spaces, otherwise stale text and missing backgrounds appear.
- The bottom-right cell is never painted.
- `[` and `]` sit on the sym layer of the keyboard, so `w` cycles the window instead.
- Long MSP replies such as BOXNAMES use v1 jumbo frames.

## Licence

MIT, see `LICENSE`.
