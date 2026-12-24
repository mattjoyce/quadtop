---
id: 5
status: done
priority: Normal
blocked_by: [4]
assignee: "@claude"
tags: [quadtop, device, test]
---

# Test install and removal on the device

## Steps
- Remove the hand-installed QuadTop first (`~/quadtop`, its `.desktop`).
- `sudo dpkg -i` the deb, confirm it appears in the carousel (restart launcher if needed).
- Launch it with `tools/cpshot.sh`, with and without the Air75 II plugged in.
- `sudo apt remove quadtop` leaves nothing behind.
- Ideally install it through the Store app from a private registry (`--add-registry`) to test the real path.

## Acceptance criteria
- Screenshots of a clean launch and of the no-drone state.
- Clean removal.

## Narrative
- 2026-12-24: Installed with `dpkg -i`, launched from the carousel with the new icon, read the live quad, showed the no-quad screen, and `apt-get remove` left no files. The Store no longer supports private registries, so the Store path itself is untested until card 7. (by @claude)
