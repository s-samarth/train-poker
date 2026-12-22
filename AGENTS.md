# Train Poker: rules for AI-assisted changes

Offline Texas Hold'em for 2–6 friends on one hotspot. One Android phone hosts
(APK or Termux), everyone else plays in a browser, an optional iPad shows the
public table. Virtual chips only.

## Read BEFORE changing anything

Match your change to a row and read that doc first, even for "small" edits.

| You are about to touch… | Read first |
|---|---|
| Any game rule, betting, pots, payouts, timers, reset votes | [docs/GAME_RULES.md](docs/GAME_RULES.md) + [docs/DECISIONS.md](docs/DECISIONS.md) |
| `train_poker.py` engine (`Table`, hand ranking, settle) | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) + [docs/DATA_MODEL.md](docs/DATA_MODEL.md) |
| `train_poker.py` HTTP handler, endpoints, `/invite`, QR encoder | [docs/API.md](docs/API.md) |
| `train_poker.py` `HTML` / `TABLE_HTML` / `*_FX_JS` (phone, table, effects) | [docs/DESIGN_SYSTEM.md](docs/DESIGN_SYSTEM.md) + [docs/USER_FLOWS.md](docs/USER_FLOWS.md) |
| Saved state, migration, `engine_bridge.py` | [docs/DATA_MODEL.md](docs/DATA_MODEL.md) |
| `app/**` (Android host, Java, Gradle, manifest) | [docs/ANDROID.md](docs/ANDROID.md) |
| `tests/**`, `scripts/**`, `.github/workflows/**`, `releases/**` | [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) |
| App updates, release signing | [docs/ANDROID.md](docs/ANDROID.md) + [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) |
| Hotspot, IP discovery, invite links | [docs/OFFLINE_NETWORKING.md](docs/OFFLINE_NETWORKING.md) |
| Scope, new features, anything user-facing | [docs/PRODUCT.md](docs/PRODUCT.md) + [docs/USER_FLOWS.md](docs/USER_FLOWS.md) |

Full index: [docs/README.md](docs/README.md). When a change teaches you a new
failure mode, add it to [docs/BUILD_LOG.md](docs/BUILD_LOG.md).

## Hard rules

1. **Scope.** Keep the offline-first, 2–6 friends, virtual-chip-only experience.
   No network/CDN dependencies, payments, online accounts, ads or feature creep.
   The single exception is the Android app's update check (DECISIONS D21): optional,
   silent offline, never while hosting, sends nothing about the player.
2. **Game logic is frozen.** Server is authoritative: validation, revision checks,
   turn legality, min raises, side pots, split pots, chip conservation, reset
   votes, reconnect grace, persistence. Do not alter rules without product
   approval and a regression test.
3. **One engine, two copies.** The root `train_poker.py` is authoritative. After
   any change run `python scripts/sync_engine.py`, then `--check`. Never edit
   `app/src/main/python/train_poker.py` by hand.
4. **Single-file engine is deliberate.** Termux players copy one file, so the
   engine stays one standard-library-only file. It is exempt from the 200-line
   rule (see DECISIONS.md D1). All other source files stay under 200 lines.
5. **Saved games are sacred.** The Android adapter and the CLI must keep old
   state, fill only missing fields, and never wipe a corrupt state file.
6. **Privacy.** Shared-table mode hides public seats and board on phones by
   default, through host-owned settings. The only exception is a player's own
   **Show the table on my phone** opt-in, off by default and stored in that
   browser alone (DECISIONS D14). Private cards start
   covered, auto-cover on blur/background/fold/new hand, keep the toggle and
   hold-to-peek. Never publish unrevealed hole cards, seat tokens or recovery keys.
7. **Motion.** Actions are sent instantly. Phone animations stay short; the
   center display's v7 effects may be slower and dramatic but never block the
   game, and must speed up or snap when behind (DECISIONS D13). Respect
   reduced motion; audio muted by default. Never animate stale or reconnected
   snapshots as new events.
8. **No scrolling while playing.** The hand, lobby and result screens fill the visible
   phone exactly. New controls go in the menu or replace something; run
   `tests/test_phone_fit.cjs` after any phone UI change (DECISIONS D19).
9. **Honest testing.** Run the suite below and verify APK build, signature and
   ABI for app changes. Never claim physical-device testing that did not happen.
10. **No secrets.** No signing keys, personal state, build caches or SDK archives
   in commits. This repository is public.

## Quick commands

```sh
PYTHONPATH=. python tests/test_train_poker.py          # 19 engine + HTTP tests
node tests/test_browser_flow.cjs                       # 6 phones + table display
node tests/test_phone_fit.cjs                          # real browser: nothing scrolls (Playwright)
PYTHONPATH=app/src/main/python python tests/test_android_bridge.py
ZXING_JAR=/path/core-3.5.3.jar PYTHONPATH=. python tests/test_v6_qr.py
python scripts/sync_engine.py --check                  # engine copies identical
python train_poker.py --port 8765                      # run the host locally
gradle --no-daemon -PpokerAbis=arm64-v8a :app:assembleDebug
```

Commit style: conventional commits (`feat:`, `fix:`, `docs:`, `ci:`…).

## Update the docs with the code

A change isn't done until the doc in the routing table above reflects it,
[docs/USER_FLOWS.md](docs/USER_FLOWS.md) covers anything a player would
notice, and [docs/TEST_REPORT.md](docs/TEST_REPORT.md) states what was and
was not verified.
