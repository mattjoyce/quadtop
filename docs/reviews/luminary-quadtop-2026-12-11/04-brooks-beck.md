# Brooks x Beck: the quadtop Store plan

Lens: `pairs/brooks-beck.md`, design-review pass. Artifact: `kanban/01` to `kanban/09`, read against `quadtop/`, `tests/`, `bin/` and the live `CardputerZero/packages` policy scripts.

Goal as stated: a useful, high-quality app that Betaflight users in general can use, published to the Store.

## Summary

The plan is a clean, linear packaging pipeline (1 > 2 > 3 > 4 > 5 > 6 > 7). It answers "how do we get a .deb accepted?" in detail and never asks "will this work on a quad that isn't Matt's?". That second question is the essential complexity here, and no card owns it. The packaging half is small and well understood, and the Store's policy scripts are public and runnable, yet it is spread over seven sequential cards with the first real install at card 5 and the first real Store install at card 7.

I ran one experiment to check the compatibility worry. With the fake transport and the `MCU_INFO` and `GYRO_SENSOR_ACTIVE` replies removed (what a firmware that lacks those MSP2 commands would do), the poller never connects. After 3 s it reports `connected False`, `err fake has no reply for 12301`, and it retries forever.

## Brooks: is the plan attacking the essence?

### 🔴 B1. No card addresses firmware and FC compatibility, the essential problem

Loci: `kanban/02-decide-name-and-scope.md:16` asks "Which flight controllers are known to work?" as a question to *decide*, not a thing to *find out*. No card from 1 to 9 tests a second firmware or a second board.

The evidence that this is the hard part:

- `quadtop/model.py:157-171` `_load_static` requests `MCU_INFO` (0x300C) and `GYRO_SENSOR_ACTIVE` (0x300D) unguarded. Only `BLACKBOX_CONFIG` goes through `_optional`. Any firmware that rejects either command drops into the reconnect loop at `model.py:139-141` and the user sees an error line and nothing else. I confirmed this with the fake transport (above).
- `quadtop/decode.py:3` says "Layouts follow Betaflight's msp.c (2026.6)". `ARMING_FLAGS` (`decode.py:11-17`) and `GYRO_NAMES` (`decode.py:24-30`) come from master. The Air75 II reports 29 arming flags against master's 30 (`labnote-2026-12-11.md:131`), so even the one tested quad already diverges from the tables.
- Nothing reads `FC_VARIANT`. `msp.py:61` lists it in `READ_ONLY` but `_load_static` never asks. An INAV, EmuFlight or Rotorflight board would be decoded with Betaflight 2026.6 layouts and shown with confident wrong numbers. For a monitor whose header says "ARMED or disarm", wrong-but-confident is worse than "unsupported".
- `tests/fixtures/` holds one file, `air75ii-bench.json`. Every decode and UI test runs against that one capture.
- The one tested firmware is `2026.6.0-alpha` (`labnote-2026-12-11.md:73`), a vendor build of an alpha. Most Betaflight users in the field run 4.4, 4.5 or 2025.12.

This is the "real problem" in the Brooks sense. Packaging is accidental complexity, and the Store has already tooled most of it away (policy scripts, web upload, `czdev`). Seven cards spend effort where the tools already help and none where they can't.

### 🔴 B2. Port discovery assumes one vendor's USB naming

Locus: `quadtop/msp.py:226-239`. `find_port` matches `by-id` names containing `Betaflight` or `BETAFPV`, then falls back to `/dev/ttyACM0` to `ttyACM3`. Boards with a CP210x or CH340 bridge enumerate as `/dev/ttyUSB*` and are never found. The fallback also grabs any CDC-ACM device, which on a Cardputer with other USB gadgets attached could be the wrong one, and quadtop then takes an exclusive `flock` on it. No card mentions this. A `--port` flag exists (`main.py:147`) but a launcher user can't pass arguments (`bin/quadtop:2-3`).

### 🟠 B3. Conceptual integrity: "read-only monitor" versus erase and reboot

Loci: `README.md:3` ("a btop-style, read-only monitor"), `README.md:33-37` (two write commands), `kanban/02:17`, `kanban/10:12`.

The app's one design idea is "look, don't touch". That idea is what makes it safe to hand to strangers, and `msp.py`'s allowlist enforces it well. Erase and MSC reboot are the second system arriving inside the first: features held back by the read-only discipline, now added before the first public release. They have also never run on hardware (`kanban/10:12`). Card 2 asks the right question but is blocked only by card 1 (`kanban/02:5`), while card 10 says its findings "feed card 2" (`kanban/10:25`). The dependency exists in prose and is missing from `blocked_by`, so card 2 can be decided before the evidence exists.

My opinion: v0.1 for the Store should be the read-only monitor, plus download over MSP at most. Erase and MSC reboot ship in a later version after card 10 passes on at least two boards. The README's first line then stays true.

### 🟠 B4. The shipped tree has a hidden dependency on `tests/`

Locus: `quadtop/fake.py:14` loads `FIXTURE` from `../tests/fixtures/air75ii-bench.json`. Card 3 (`kanban/03:17`) only greps for personal paths, and card 4 (`kanban/04:14`) says "ship the package files" without saying which. If `tests/` is not packaged, `quadtop --fake` (the only way a Store user without a quad, or a reviewer, can see the app) breaks. Move the fixture under `quadtop/` as package data.

### 🟡 B5. Stale and misplaced questions

- `kanban/04:13` asks "pyserial?" but `kanban/03:25` already records "no pyserial, only the standard library". Remove it.
- `kanban/02:18` (does the default user own `/dev/ttyACM0`?) is a fact to measure on a stock image, not a decision. It belongs in the install test.
- `kanban/03:21` and `README.md:45` run three test modules. `CLAUDE.md` still lists two. Small, but it is the kind of drift a release checklist should catch.

### 🟡 B6. Missing: a way for users to report what they see

The goal says "Betaflight users in general". The only feedback channel in the plan is card 8 (a Discord post) after publishing. There is no `source_repo` (the M5 workspace has no remote, and it holds LAN addresses and lab notes, so it can't be published as is), no issue tracker and no way for a user to send back what their FC replied. The Store's `meta.json` has a `source_repo` field (see `pool/main/fpv-checklist/meta.json`). Without a public home for quadtop, compatibility bugs from other quads will never reach you.

## Beck: what is the smallest step that tells us something?

### 🔴 K1. The walking skeleton arrives at card 5, and the real path at card 7

Loci: `kanban/05:17` lists the private-registry install as "Ideally". `kanban/07:17` is the first time the Store app installs quadtop.

The packaging question is cheap to answer end to end today. `install_path_policy.py` and `store_meta_policy.py` are plain Python in `CardputerZero/packages/.github/scripts/` and run locally. The current tree is about 2,000 lines of stdlib Python with one entry point (`bin/quadtop`). A hand-built `.deb` (`usr/share/quadtop/`, `usr/bin/quadtop`, `usr/share/APPLaunch/applications/quadtop.desktop`) that passes both scripts and installs on the device is half a day of work. It would answer most of card 1's research questions by failing or passing, which is faster than reading. Cards 1, 3, 4 and 5 then become refinements of a thing that already works.

Make the private-registry install a required acceptance criterion of that first skeleton, not an "ideally". It is the only test of the actual user path short of claiming the name.

### 🟠 K2. The chain is strictly serial where the work isn't

Loci: `kanban/06:5` (`blocked_by: [5]`), `kanban/03:5` (`blocked_by: [1]`).

- Store metadata (card 6) depends on the schema (card 1), not on a successful install (card 5). Screenshots can come from `quadtop --dump` and `tools/fbshot.py` right now.
- Card 3 is already half done (`kanban/03:25`) without card 1.
- Card 9 (release process, `kanban/09:5`) is blocked by the first publish. Since the Store keeps only the highest version (`kanban/09:12`), there is no rollback, only fix-forward. Write the release script while building the first `.deb` and use it for the first publish, so the first publish tests the process.

### 🟠 K3. Compatibility can get fast feedback without buying quads

Loci: `tests/fixtures/air75ii-bench.json` (single fixture), `quadtop/fake.py:14` (fixture path is fixed), `quadtop/main.py:146-151` (no capture mode).

Betaflight SITL builds for Linux and serves MSP on TCP 5761. A `socat` PTY bridge lets quadtop talk to it unchanged. Building SITL at the 4.4, 4.5, 2025.12 and 2026.6 tags gives four firmware fixtures in an afternoon, each one a failing test before it passes. The order Beck would want:

1. Add a `--capture FILE` flag that writes every `READ_ONLY` static reply to a fixture, the same format as `air75ii-bench.json`. This is a tidy, structural change on its own.
2. Make `FakeTransport` take a fixture path and parametrise `test_ui.test_fake_quad_all_pages` over every file in `tests/fixtures/`.
3. Capture SITL fixtures. Watch the tests go red (they will, per B1). Fix `_load_static` to treat MSP2 identity queries as optional and to check `FC_VARIANT`. Green.

SITL has no gyro and no USB, so it doesn't replace a second real board for port discovery (B2) or MSC (card 10). But it covers the decode layer, which is where most of the version risk sits.

### 🟠 K4. Cards lack executable acceptance criteria where it matters

- `kanban/02:22` "Decisions recorded" is not testable. The testable form is "the `.deb` built from the card 4 script contains (or doesn't contain) the erase key, and a test proves it".
- `kanban/04:19` "passes the policy checks from card 1 when run locally" is good. Name the commands: `install_path_policy.py quadtop quadtop_*.deb out` and an empty `out`.
- `kanban/06:19` "validates against whatever schema card 1 found" should be `store_meta_policy.py meta.json` exits clean.
- `kanban/07:20` "installs from the on-device Store" is the right criterion, but it should be the second time that happens (first time via private registry, K1).

### 🟡 K5. Claiming the name early versus publishing something half-tested

`quadtop` is unclaimed and first publisher wins (`kanban/02:15`). Beck's instinct is to ship a small, honest 0.1 soon: read-only monitor, stated as "tested on Betaflight 2026.6 and SITL 4.4 to 2025.12, Air75 II", with the Store's version bump as the iteration loop. The risk of waiting weeks for a full compatibility matrix is that someone else takes the name. Brooks would push back (see tensions below).

## Proposed card list

Replaces cards 1 to 9. Cards 10 onwards keep their numbers.

| New | Title | Blocked by | Acceptance |
|---|---|---|---|
| A | Walking-skeleton `.deb` from the current tree | none | `build-deb.sh` produces `quadtop_0.0.1_all.deb`; `install_path_policy.py` writes nothing; `dpkg -i` on the device shows QuadTop in the carousel; `cpshot.sh` screenshot with and without the quad; `apt remove` leaves nothing. Absorbs old 1, 3, 4, 5. |
| B | Install the skeleton through the Store app from a private registry | A | Store app on the device lists and installs quadtop 0.0.1 from the private registry. If `--add-registry` doesn't exist, record that and fall back to `czdev` docs. |
| C | `--capture` flag and fixture-driven tests | none | `quadtop --capture f.json` writes all static replies; `FakeTransport(fixture=...)`; UI test parametrised over `tests/fixtures/*.json`; fixture moved to package data so `--fake` works when installed (B4). |
| D | SITL fixtures for 4.4, 4.5, 2025.12, 2026.6 | C | Four new fixtures; tests red first, then green after `_load_static` makes MSP2 identity queries optional (`model.py:164-165`) and reads `FC_VARIANT`, showing "unsupported firmware: X" for non-BTFL. Arming-flag and gyro tables checked per version. |
| E | Port discovery for non-BETAFPV boards | none | `find_port` covers `ttyUSB*` and any `by-id` name; refuses to `flock` a device that doesn't answer `API_VERSION` within 1 s; unit tests on a fake `/dev` tree. A second real FC if one is to hand. |
| F | Card 10 as is (blackbox on hardware) | none | Unchanged. |
| G | Decide v0.1 scope | D, F | The built `.deb`'s behaviour matches the decision, with a test. My recommendation: read-only plus MSP download; erase and MSC in 0.2. Also license, maintainer, version scheme, public source repo. |
| H | Public source repo for quadtop | G | quadtop extracted with history (or fresh) to its own repo, no LAN addresses (`grep` from old card 3), issues enabled, README states tested firmware. |
| I | Store listing | A (schema only) | `store_meta_policy.py` clean; `permissions.additional_hardware: true`; screenshots from `--dump` and `fbshot.py`; "tested on" list from D. Can run in parallel with C to G. |
| J | Publish 0.1 with the release script | B, G, H, I | Store install on the device; release script from A used unchanged, documented in README (absorbs old 9). |
| K | Announce and ask for captures | J | Discord post asks owners of other FCs to send `--capture` output; each one becomes a fixture and a test. Absorbs old 8 and closes the feedback loop from B6. |

Critical path to a real Store-path install: A then B, about a day. Critical path to publish: the slower of D and F, then G, H, J.

## Where the eyes converge

- **The plan is shaped around packaging, which is the easy part.** Brooks calls it accidental complexity already tooled away. Beck calls it something one skeleton could validate in an afternoon. Both say the cards are spending sequence and attention on the wrong thing (B1, K1).
- **The compatibility gap is real and cheap to expose.** The guarded/unguarded split in `_load_static` is a concrete defect, not a hypothetical, and the fake transport already proves it. Fixture-per-firmware tests are both Brooks's "find out what's essential" and Beck's "a failing test before the fix" (B1, K3).
- **Card 10 must gate the scope decision.** Both lenses reject deciding to ship write features before they have run on hardware (B3, K4).

## Where they pull apart

- **When to claim the name.** Beck says publish a small honest 0.1 soon and iterate on fix-forward versions, since only the highest version is kept anyway and feedback from real users is the fastest compatibility test there is. Brooks says a first release that sits in an error loop on most people's quads spends the app's one chance at a first impression, and conceptual integrity ("it works, it doesn't touch anything") is worth a few weeks. The proposed list puts publish after D (SITL coverage), a midpoint: it waits for cheap evidence, not for a hardware matrix. Matt should decide this explicitly. Averaging it away would mean publishing late *and* untested.
- **Whether erase belongs in the app at all.** Beck is relaxed. It's behind an allowlist, a typed `yes` and an armed check, it's tested against the fake FC, and it can ship once card 10 passes. Brooks is less relaxed. It changes what the app *is*, and a "read-only monitor" that erases flash will confuse the users who most need the safety promise. This is a product decision, not a sequencing one.
