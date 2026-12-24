---
id: 2
status: done
priority: High
blocked_by: [1]
assignee: "@matt"
tags: [quadtop, store, decision]
---

# Decide package name and scope

Settle what we are publishing before packaging it.

## Questions
- Package name `quadtop` (free as of 2026-12-11; first publisher owns it).
- Pitch it as a Betaflight MSP monitor generally, or BetaFPV Air75 II specifically? Which flight controllers are known to work?
- Blackbox erase and reboot-into-mass-storage are the only writes. Ship them, gate them behind a confirm, or leave them out of the Store build?
- Serial access: does the default user own `/dev/ttyACM0` (dialout group) on a stock image?
- License, maintainer identity (GitHub noreply address), version scheme.

## Acceptance criteria
- Decisions recorded on this card and in CLAUDE.md where they become facts.

## Narrative
- 2026-12-24: Matt decided: package `quadtop`, share code `QTOP`, MIT licence, GitHub noreply maintainer address, public source with a fresh history, and both writes ship once erase had passed on hardware. (by @claude)
