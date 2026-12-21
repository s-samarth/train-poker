# Data model

All game state is one `Table` object (`train_poker.py`). Persistence is simply
`json.dumps(TABLE.__dict__)`, so every attribute below is also a key in the
state file.

## State file

| Host | Location |
|---|---|
| Termux / CLI | Next to `train_poker.py`: `train_poker_state.json`, or `train_poker_state_<port>.json` for a non-default port |
| Android app | App-private storage (`getFilesDir()`), same file names |

Writes go to `<name>.tmp`, are `fsync`ed, set to mode 600, then atomically
replace the real file. The file holds seat tokens and recovery keys, so it is
gitignored and must never be committed or shared.

## Table fields

| Group | Fields |
|---|---|
| Identity | `code` (4 hex chars, public), `host` (host's seat token), `session` |
| Settings | `settings`: `start`, `sb`, `bb`, `increase` (0/10/20 hands), `timer` (0/30/60/120 s), `rebuy`, `mode` (`standard`/`casual`), `latejoin`, `sharedTable` |
| Hand | `phase` (`lobby`, `preflop`, `flop`, `turn`, `river`, `done`), `handnum`, `dealer`, `turn`, `board`, `deck`, `current`, `minraise`, `sb`, `bb`, `bb_token`, `finalpot`, `result`, `voided` |
| Timing | `deadline`, `turn_since`, `paused_at`, `reset_vote` (`{yes, expires}`) |
| Seats | `players` (seated), `departed` (left or kicked, balance parked), `retired` |
| Ledger | `history` (last 50 hands), `previous` (archived sessions), `adjustments` (last 100), `balance_epoch` |
| Events | `dirty` (revision counter), `event_seq`, `action_events` (last 12; since v7 each has `street`, missing on older saves and read as `''`), `logs` (last 12) |

## Player fields

| Field | Meaning |
|---|---|
| `token` | Secret seat credential (`token_urlsafe(24)`), kept in the browser |
| `nonce` | Per-browser join key so a retried join returns the same seat |
| `recovery` | 10-char secret key to reclaim the seat from another browser |
| `name` | Up to 20 chars, unique (case-insensitive) within the session |
| `stack`, `bought` | Chips now; total bought in (`None` = untracked legacy) |
| `cards`, `folded`, `bet`, `total`, `acted`, `action` | Current-hand state |
| `sitting`, `missed`, `leaving` | Sitting out; owes a live big blind on return; deferred departure |
| `admin_delta`, `ack` | Host chip adjustment; balance epoch the player has acknowledged |

## Migration on load

Both `main()` (CLI) and `engine_bridge.start()` (Android) load old state the
same way, so a V5 save keeps working:

1. Load the JSON into a fresh `Table`. If the JSON is corrupt, startup fails and
   the file is left untouched. It is never wiped automatically.
2. Fill missing player fields with defaults (`recovery`, `sitting`, `missed`,
   `leaving`, `admin_delta`, `ack`, `bought`).
3. Merge settings over `DEFAULTS` so new options appear without touching balances.
4. Clear any pause or reset vote, restart the current turn's clock, and mark all
   players as just-offline so reconnect grace applies.
5. Save once, which also proves the folder is writable.

`python train_poker.py --fresh` ignores the saved file and starts a new table.
