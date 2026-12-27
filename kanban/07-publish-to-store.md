---
id: 7
status: doing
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

## Narrative
- 2026-12-24: Submitting 0.1.1 by pull request to `CardputerZero/packages`. Matt posts the device video; a maintainer merges first releases by hand. (by @claude)
- 2026-12-24: PR https://github.com/CardputerZero/packages/pull/1931 now carries 0.1.2 and passes validation. Matt posted the device video. Waiting on a maintainer to merge; then check `registry.json` and install from the Store app. (by @claude)
- 2026-12-27: Merged by a maintainer on 2026-12-26 14:20 UTC, and 0.1.2 is in the public package index with the same SHA-256 as our build. Still to do: install it from the Store app on the device. (by @claude)
