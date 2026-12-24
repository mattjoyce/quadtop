# Luminary panel: quadtop 0.1.0 before the Store

Reviewed on 2026-12-24 at `8e6bc7a`. Three pairs ran independently: Leveson × Hoare (safety × correctness), Hickey × Armstrong (structure × runtime) and Thompson × Feathers (trust × comprehension). This page condenses their reports. Fixes are in 0.1.1.

## The shared finding

The two writes are well guarded. What quadtop told the pilot before a write was not: all three pairs found ways for the erase prompt to imply logs were saved when they weren't, or to name a quad other than the one it would erase.

## Fixed

| Finding | Found by | Fix |
|---|---|---|
| `NOT SAVED` compared only a byte count, across erases and quads | all three | An erase forgets the download, and the record carries the MCU's unique id |
| An erase prompt could outlive its quad, or show a paused one | all three | Prompts unpause, carry a connection number and cancel when it changes |
| Dedup trusted `SHA256SUMS` without the file | L×H, H×A | The saved file must still match its hash; files are synced before the hash is recorded |
| A short mass-storage copy counted as complete | L×H | Sizes are checked against the flash; `btfl_all.bbl` is the fallback |
| Disk errors showed as "link lost" | L×H, H×A | Reported as "can't save: ..." |
| Lost reboot reply taken as a refusal; writes had no deadline; a short flash summary read as empty | L×H | Fixed in `msp.py` and `blackbox.summary` |
| `termios.error` could end the poller; quitting left `.part` files; cancel did nothing on a drive copy; a timeout read as "unsupported" | H×A | Fixed |
| `install.sh` could break a `.deb` install; untracked files could ship; builds weren't reproducible; no key-handling tests; docs overclaimed | T×F | Fixed |

## Left open

- If the flash is erased outside quadtop while quadtop stays open, then refilled to exactly the same size, the prompt still treats it as saved. In practice that means a full flash both times.
- `decode.active_modes`, `decode.text` and `msp.RXFAIL_CONFIG` are unused outside the tests.
- Python 3.9 is the declared floor but the tests ran on 3.10 and later.

## Where the pairs pulled apart

Hoare passes `erase_flash`, whose precondition is proved on the live link. Leveson fails the system around it, because the person typing `yes` was working from a false picture. Release followed Leveson.
