---
id: 33
status: done
priority: Normal
blocked_by: []
assignee: "@claude"
tags: [packaging, store, design]
---

# Design the app icon: top-down drone in orange, black and blue

When someone scrolls the Cardputer launcher or the Store, I want QuadTop's icon to read as a quad at a glance, so they can find it and know what it does.

The launcher currently shows the generic terminal icon, because the rsync install doesn't set one, and `packaging/make_icon.py` draws a placeholder.

## Acceptance criteria

- A top-down quadcopter symbol: four rotors on an X frame around a body, simple enough to read at launcher size.
- Palette limited to orange, black and blue, readable on the launcher's black background.
- Two sizes from one source:
  - the launcher icon (100x100, matching the other launcher icons)
  - the Store icon (square PNG, 128 to 512 px, per `docs/store-rules.md`)
- Built reproducibly in the repo: extend `packaging/make_icon.py` (standard library only), or commit an SVG plus the rendered PNGs.
- `build-deb.sh` and `bin/install.sh` both install it, and a launcher screenshot shows it in the carousel.
- No third-party logos or Betaflight branding.

## Narrative
- 2026-12-12: Matt asked for an orange, black and blue top-down drone icon. Noticed during the card 10 run that the launcher shows the default terminal icon for QuadTop. (by @claude)
- 2026-12-24: `packaging/make_icon.py` draws orange front and blue rear rotors on black at any size. Checked in the launcher carousel. `bin/install.sh` installs it too. (by @claude)
- 2026-12-24: Redrawn at Matt's request for 0.1.2: orange ducts, yellow three-blade props and a yellow-to-orange dome with a camera at the front, on black. (by @claude)
