---
id: 1
status: done
priority: High
blocked_by: []
assignee: "@claude"
tags: [quadtop, store, research]
---

# Study the Store packaging rules

Find out what a package must look like to pass the Store's automated checks before building anything.

## Steps
- Read `install_path_policy.py` and the validate workflows in `CardputerZero/packages` (and `packages-workflows/` in `dev-portal`).
- Read the `app-builder.json` schema and `czdev` in `CardputerZero/AppBuilder`.
- Pick an existing Python or terminal app in `pool/main/` as a reference package and unpack its `.deb`.
- Check how a Store-installed app registers with the launcher (where its `.desktop` lands, whether the launcher restarts).

## Acceptance criteria
- A short note in the lab note covering allowed install paths, required control fields, `.desktop` rules and maintainer-script limits.

## Narrative
- 2026-12-11: Store has 364 packages; `quadtop` is unclaimed. Only related app is `fpv-checklist`. (by @claude)
- 2026-12-12: Done; findings in `docs/store-rules.md`. Layout for quadtop: `/usr/bin/quadtop`, code in `/usr/share/quadtop/`, `usr/share/APPLaunch/applications/quadtop.desktop` (mandatory), icon under `usr/share/APPLaunch/share/images/`. `Architecture: all`, `Depends: python3`, no maintainer scripts. The Maintainer must not be an M5Stack or placeholder address (AppBuilder's own `pack_deb.py` writes one that is rejected). Store metadata: unique title and share code, summary up to 80 chars, 1-2 of 13 categories, exactly 7 boolean permissions (`additional_hardware: true`), 128-512 px square icon, 1-6 screenshots at exactly 320x170, optional `source_repo`. Surprises: current upstream Store removed private registries (commit a1bbc41, 2026-10-22), though the device's older Store binary still has `--add-registry`; a new app's first release needs a human maintainer to merge it after a video on real hardware; upstream says Exec may take arguments and the launcher rescans every 3 s, which contradicts what we measured on the device's (older) launcher. (by @claude)
