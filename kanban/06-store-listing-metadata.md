---
id: 6
status: done
priority: Normal
blocked_by: [5]
assignee: "@claude"
tags: [quadtop, store]
---

# Write the Store listing

## Steps
- `app-builder.json` with the `store` section: name, short and long description, category, icon.
- Screenshots from `tools/fbshot.py` (320x170), live data from the quad.
- State the hardware needed and what the app writes (blackbox erase, MSC reboot) plainly.
- Update `README.md` with Store install instructions.

## Acceptance criteria
- Metadata validates locally against whatever schema card 1 found.

## Narrative
- 2026-12-24: Listing is in `packaging/store/`: `meta.json` and five 320x170 screenshots. The 256 px icon comes from `packaging/make_icon.py`. (by @claude)
- 2026-12-24: Screenshots retaken from 0.1.1, one per page. (by @claude)
