---
id: 3
status: done
priority: Normal
blocked_by: [1]
assignee: "@claude"
tags: [quadtop, code]
---

# Make quadtop install-location independent

Today it runs from an rsync'd `~/quadtop/` and `bin/install.sh` writes the `.desktop` by hand. A package needs a fixed system path that passes the install policy.

## Steps
- Pick the install prefix allowed by the policy from card 1.
- Add a launcher entry point (absolute executable path, no shell metacharacters) that sets `TERM=st-256color` and runs `python3 -m quadtop`.
- Remove any personal paths or hosts; check runtime file locations (logs, blackbox downloads) go to the user's home or XDG dirs.
- Keep `bin/install.sh` working for dev installs, or replace it with "build the deb and dpkg -i".

## Acceptance criteria
- Tests pass: `python3 -m unittest tests.test_decode tests.test_ui tests.test_blackbox`.
- `grep` finds no `/home/<user>`, personal paths or LAN addresses in shipped files.

## Narrative
- 2026-12-11: Partial progress. `bin/install.sh` now generates the `.desktop` from wherever the checkout lives (`--remove` uninstalls), the hardcoded `bin/quadtop.desktop` is gone, and blackbox logs go to `$QUADTOP_LOG_DIR`, defaulting to `~/blackbox`. Still to do: a fixed package prefix from card 1, and a grep for personal paths in shipped files. quadtop needs no pyserial, only the standard library. (by @claude)
- 2026-12-12: Done. Install prefix from card 1: `/usr/bin/quadtop` plus `/usr/share/quadtop/`. `bin/quadtop` finds the package next to itself in a checkout, else in `/usr/share/quadtop`, so one entry script serves both. TERM switching was already in `main.setup_term`. Runtime files: logs go to `$QUADTOP_LOG_DIR` or `~/blackbox`; nothing else is written. No personal paths or LAN addresses in shipped files (the build script's Maintainer default is the GitHub noreply address). `bin/install.sh` stays for dev installs from a checkout. (by @claude)
