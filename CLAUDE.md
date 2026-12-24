# quadtop

A btop-style Betaflight monitor for the M5 Cardputer Zero. Usage is in `README.md` and the design in `docs/design.md`. This repo is public, so keep personal paths, hostnames and LAN addresses out of it. Device and lab facts live in the private M5 workspace that contains this checkout.

## Layout

- `quadtop/` is the package. `bin/quadtop` is the launcher entry and `bin/install.sh` adds it to the launcher on the device.
- `tests/` holds the unit tests. Recorded MSP replies (fixtures) live in `quadtop/fixtures/` as package data, so `--fake` works when installed. `quadtop --capture FILE` records one, and every fixture there is run through the tests.
- `--port tcp:HOST:PORT` talks to Betaflight SITL. Builds and a launcher script live outside this repo.
- `packaging/build-deb.sh` builds `dist/quadtop_<version>_all.deb` (version in `quadtop/__init__.py`): `/usr/bin/quadtop`, code in `/usr/share/quadtop/`, launcher entry and icon under `/usr/share/APPLaunch/`. Store rules and the local policy-check commands are in `docs/store-rules.md`.
- `packaging/store/` holds the Store listing (`meta.json` and screenshots).
- `kanban/` holds the cards for this app (the kanban-ai format). `docs/reviews/` holds review write-ups.

## Facts

- Run the tests with `python3 -m unittest discover tests`. Standard library only, no pyserial.
- The launcher terminal is 45x10 with `TERM=vt100`. quadtop switches to `st-256color` for colour and cursor control.
- The launcher's `Exec` must be an absolute executable path with no arguments, and it reads new entries only after `systemctl --user restart APPLaunch.service`.
- MSP is read-only by allowlist in `quadtop/msp.py`. The only writes are blackbox erase and reboot into mass storage. Never add arming, motor, config-save or firmware commands.
- The FC goes silent for several seconds during a flash erase (6 s on the Air75 II), so a missing reply to the erase command does not mean the link is gone.
- It takes an exclusive `flock` on the serial port.
- Deploy to a device by installing the `.deb`, or by copying `bin/`, `quadtop/` and `packaging/` there (rsync, excluding `__pycache__`), then running `bin/install.sh` on the device.
- Tested firmware: SITL fixtures for Betaflight 4.4.3, 4.5.5, 2025.12.5 and 2026.6.2, plus the Air75 II (2026.6.0-alpha). `MSP2_MCU_INFO` and `MSP2_GYRO_SENSOR_ACTIVE` exist only from 2025.12, so they are optional. Arming-flag names differ for API 1.45 and below at bits 3 and 20. Non-BTFL firmware is refused with a message.

## Conventions

- The branch is `main`. Commit work without asking.
