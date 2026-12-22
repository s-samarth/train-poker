# HTTP API

All routes live in `Handler` in `train_poker.py`. Every response carries
`Cache-Control: no-store`, `X-Content-Type-Options: nosniff`,
`Referrer-Policy: no-referrer` and `X-Frame-Options: DENY`.

## GET routes

| Route | Returns |
|---|---|
| `/` | Phone UI (`HTML`). `?code=ABCD` prefills the table code on the join form |
| `/table` | Center display UI (`TABLE_HTML`), read-only |
| `/state?token=…` | Seat-specific snapshot: own cards, legal actions, public board, logs, ledger. Others' cards are `XX` until a contested showdown. Also marks the token as seen (online) |
| `/table/state` | Sanitised public snapshot: public seats, board, turn, phase, result, action events. No tokens, recovery keys, deck, legal actions or join code. Folded hands stay hidden |
| `/invite` | `{joinUrl, qrUrl}` for the center display's Show invite and the phone lobby (`?token=…`) |
| `/invite.svg` | The join QR as SVG |
| `/fx/table.js`, `/fx/phone.js` | Animation and sound scripts for the center display and phones (`text/javascript`), served from the engine file |

`/invite` and `/invite.svg` answer when shared-table mode is on and someone is
seated, or when `?token=` belongs to a seated player; otherwise 403. The address in
the link is the request's Host header, which must be a private IPv4 on the server's
actual port (else 400). One exception: the host phone plays at `127.0.0.1`, so for a
seated player there the server uses the hotspot address from `LAN_HOSTS()`, which
the Android adapter supplies. The link never contains the token.

## POST routes

Body: JSON object, 1–4096 bytes. Errors return `{"error": "…"}` with 400
(validation) or 500 (storage/server).

| Route | Body | Returns |
|---|---|---|
| `/join` | `name`, `code`, `nonce` (32 hex chars, random per browser) | `{token, state}`. Retrying with the same nonce returns the same seat, so a lost response never creates a duplicate |
| `/recover` | `code`, `recovery` (10-char key) | `{token, state}`; also returns a departed seat to the table |
| `/action` | `token`, `revision` (must equal current `dirty`), `kind`, extra fields | New snapshot for that token |

The first player to join becomes host. While nobody is seated, the table code
is not required.

## Dealer fields

Between hands each player snapshot has `nextDealer` (seat index of the player who
will hold the button if a hand starts now, or `null` before the first hand,
when the button is drawn at random) and `canDeal` (this player may send `start`).
The `/table/state` snapshot does not carry them.

## Action events

Snapshots carry the last 12 `events` (`seq`, `seat`, `name`, `action`, `amount`, `allIn`, …).
Since v7 each event also has `street` (`preflop`, `flop`, `turn`, `river`): the
street the action happened on, so the table can show street changes in order.
Events saved by v6 lack it and read as `''`.

## Action kinds

| `kind` | Extra fields | Who / when |
|---|---|---|
| `fold`, `check`, `call`, `raise`, `allin` | `amount` for raise: the "raise to" total for this street | Player on turn; rejected while the hand is paused |
| `start` | | Host, or after the first hand the player who will hold the dealer button (`canDeal` in their snapshot); deals the next hand |
| `settings` | `settings` object | Host, lobby only |
| `display` | `enabled` | Host; toggles shared-table mode, no game effect |
| `reset`, `vote_reset` | `approve` for votes | Host requests; mid-hand needs unanimous votes in 60 s |
| `transfer` | `seat` | Host hands control to another player |
| `seats` | `order`: list of current seat indexes, a permutation | Host, lobby or between hands; changes the seating order. The dealer button stays with the same player |
| `kick` / `remove`, `unkick` | `seat` | Host, between hands |
| `adjust` | `seat`, `stack`, `reason` | Host, between hands; players must `ack` before the next deal |
| `ack` | | Player acknowledges adjusted balances |
| `leave` | | Player; deferred to a safe point mid-hand |
| `sit` | `seat` (host may sit out a disconnected player) | Between hands |
| `rebuy` | | Player at zero chips, if rebuys are enabled |
| `skip` | | Always rejected: hosts cannot fold other players |

The authoritative list of what each kind validates is in [GAME_RULES.md](GAME_RULES.md)
and the `Table` methods themselves.
