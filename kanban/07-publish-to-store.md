---
id: 7
status: todo
priority: Normal
blocked_by: [6]
assignee: "@matt"
tags: [quadtop, store, publish]
---

# Publish quadtop to the Store

Outward-facing and claims the package name, so Matt does the submit.

## Steps
- Submit through dev.cardputer.cc (GitHub login) or `czdev publish` from a fork of `CardputerZero/packages`.
- Watch the validate run; fix and resubmit with a bumped version if rejected.
- After merge, confirm it shows in `registry.json` and installs from the Store app on the device.

## Acceptance criteria
- quadtop installs from the on-device Store.
