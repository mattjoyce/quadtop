---
id: 4
status: done
priority: Normal
blocked_by: [2, 3]
assignee: "@claude"
tags: [quadtop, packaging]
---

# Build the quadtop .deb

## Steps
- `Architecture: all`, `Depends: python3` plus whatever else it imports (pyserial?).
- Ship the package files, `.desktop` (`Terminal=true`), and an icon.
- A reproducible build script in the repo (`quadtop/packaging/build-deb.sh` or the Template/AppBuilder flow if it fits).
- Lint with `dpkg-deb --info`, `dpkg-deb -c`, and lintian if available.

## Acceptance criteria
- One command produces `quadtop_<ver>_all.deb` that passes the policy checks from card 1 when run locally.

## Narrative
- 2026-12-12: Build works ahead of card 2, so card 2's decisions can be judged against a real package. `packaging/build-deb.sh` builds a 33 KB `quadtop_0.1.0_all.deb`: `Depends: python3 (>= 3.9), udisks2`, no pyserial (stdlib only), no maintainer scripts, modes 755/644, root ownership, a generated 100x100 PNG icon, README under `/usr/share/doc`. The Store's `install_path_policy.py` passes it clean, and the extracted tree runs `--fake` with a SITL fixture. Waiting on card 2 for: package name (quadtop is free), Maintainer identity (defaulting to the GitHub noreply address), licence, and whether the writes ship in v0.1. Not done: lintian (not installed), and an install on the device, which is card 5. (by @claude)
- 2026-12-24: MIT `copyright` file added. Staging moved to a temp directory, because a checkout on a mount that ignores chmod packaged every file as 755. (by @claude)
