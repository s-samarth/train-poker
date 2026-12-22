# Technical architecture

## Component map

| Piece | File | Job |
|---|---|---|
| QR encoder + invite validation | `train_poker.py` (top section) | `join_url_from_host`, `qr_svg`: offline QR Model 2, version 3-L |
| Poker engine | `train_poker.py` `class Table` | Deck, seats, betting, side pots, settle, timers, reset votes, ledger, snapshots |
| Phone UI | `train_poker.py` `HTML` | Player page served at `/`: join, cards, actions, host controls |
| Center display UI | `train_poker.py` `TABLE_HTML` | Read-only public table served at `/table` |
| Table FX scene | `train_poker.py` `TABLE_FX_JS` + `SOUND_FX_JS` → `/fx/table.js` | Canvas table on the iPad: shuffle, deal, chip physics, muck, pucks, board flips, banners, synthesized sound |
| Phone FX hand | `train_poker.py` `PHONE_FX_JS` + `SOUND_FX_JS` → `/fx/phone.js` | Canvas hand on phones: corner peek, chip rack, flick to throw, knock to check, swipe to fold, haptics |
| HTTP server | `train_poker.py` `Handler`, `LANServer`, `main()` | Routes, locking, rollback, persistence, CLI |
| Android adapter | `app/src/main/python/engine_bridge.py` | Starts/stops the engine inside the app, loads and migrates saved state |
| Android host app | `app/src/main/java/com/trainpoker/host/` | `MainActivity` (screen), `Ui` (widgets, QR image), `HostService` (foreground service), `JoinInvite` (native invite URL), `LanAddresses` (hotspot address) |
| App updater | same folder | `UpdateFlow` (prompts), `UpdateClient` (GitHub Releases), `Release` (version and file choice), `UpdateInstaller` (checks and Android install) |
| Engine copy | `app/src/main/python/train_poker.py` | Byte-identical copy of the root engine, kept in sync by `scripts/sync_engine.py` |

The engine is one standard-library file on purpose; see [DECISIONS.md](DECISIONS.md) D1.

### FX layer (v7)

The animated table and phone hand are plain JavaScript kept as Python string
constants (`SOUND_FX_JS`, `TABLE_FX_JS`, `PHONE_FX_JS`, joined in `FX_SCRIPTS`)
and served as `/fx/table.js` and `/fx/phone.js`. Both pages load them with
`<script src>` *after* their first inline script, and every hook is guarded
(`typeof TPTable!=='undefined'`), so the page still works with the old DOM
animations if a script fails to load. Edit the constants in place; they must
not contain `"""`.

- **Table** (`TPTable.update(snapshot, fresh)`): the iPad keeps polling
  `/table/state`. Each fresh snapshot is diffed against the previous one into a
  queue of storyboard steps (new hand, action events, street change, showdown,
  payout), then a reconcile step snaps chips and cards to the exact snapshot.
  When the queue falls behind it plays faster; a stale, reconnected or
  reduced-motion snapshot is drawn instantly with no replay (AGENTS rule 7).
  Chips use simple rigid-body physics (gravity, bounce, friction, stacking).
- **Phone** (`TPPhone.render(state)`): draws the private hand, rack and felt on
  a canvas and turns gestures into the existing action kinds (`call`, `raise`
  with `amount`, `allin`, `check`, `fold`). The server still validates every
  move; the canvas only proposes amounts from the snapshot's `legal` dict.

## Runtime

Two ways to host, same engine:

- **Android APK.** `MainActivity` starts the foreground `HostService`. It holds a
  partial CPU wake lock, starts embedded Python (Chaquopy) and calls
  `engine_bridge.start(filesDir, 8765)`, which runs a threaded HTTP server and a
  0.5 s timer thread. Android power policies may still kill it.
- **Termux / any Python 3.** `python train_poker.py [--port N] [--fresh]` runs the
  same server; state is saved next to the script.

The host phone and every guest talk plain HTTP on the LAN. There is no internet
backend, CDN, lobby server or WebSocket. Guests install nothing.

There is one internet call in the whole product: the Android app asks GitHub for the
newest release (DECISIONS D21). The game never depends on it.

## App update

`UpdateFlow.check()` runs when the app opens and is not hosting. `UpdateClient.latest()`
reads `releases/latest`; `Release.choose()` returns an update only if the tag is a
higher version, there is an APK for this phone's processor, and `SHA256SUMS` lists it.
After **Update**: download to the app's cache, compare the checksum,
`UpdateInstaller.problem()` compares package, version code and signing certificate,
then a `PackageInstaller` session hands the file to Android, which asks the person and
checks the signature again. App data is untouched.

## Concurrency and consistency

- One reentrant global `LOCK` guards every read and mutation of the single `TABLE`.
- Every POST deep-copies the table, applies the change, and restores the copy if
  anything raises, so a failed action never leaves half-applied state.
- Actions carry the seat token and the table revision (`dirty`). A stale or
  duplicate revision is rejected, which also serialises concurrent clicks. The phone
  then refetches and resends once, only if `situation()` (hand, turn, board, legal
  amounts, own stack) is identical.
- Clients poll: phones every 700 ms, the center display every 500 ms. The timer
  thread handles turn timeouts, reconnect pauses and reset-vote expiry.
- Every state change that bumps `dirty` is saved: JSON to a temp file, `fsync`,
  `chmod 600`, atomic replace. Details in [DATA_MODEL.md](DATA_MODEL.md).
- Action events carry monotonic IDs plus session and hand numbers so clients can
  deduplicate animations. Only the latest event drives an animation, so slow
  polling can skip a cosmetic animation but never a game action.

## Invites and QR

Two independent QR paths, both containing the LAN address and the public table
code, never a player token or recovery key:

- **Native (Android app):** ZXing renders `JoinInvite.joinUrl()`. Accepts only
  RFC 1918 addresses (10/8, 172.16/12, 192.168/16), port fixed at 8765.
- **Web (`/invite`, center display):** `join_url_from_host` builds the URL from
  the request's Host header. Also accepts link-local 169.254/16 and CGNAT
  100.64/10. Served when shared-table mode is on, or to a seated player.
- **Host's own page:** opened at 127.0.0.1, so its Host header is useless to
  friends. `engine_bridge.lan_hosts()` calls `LanAddresses.joined()` in Java at
  request time (the hotspot may be turned on after hosting starts).

## Deployment limits

Local HTTP does not protect against packet sniffing, a hostile host, or a rooted
phone. Treat it as friendly private play and never expose the port to the
internet. The hotspot must allow device-to-device traffic (no client isolation).
The host is a single point of failure, but the saved game resumes. The public
board stays reachable at `/table` even when phones are not in shared mode.
