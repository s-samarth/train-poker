# Game rules and edge cases

These describe what the engine does today. Changing any of them needs product
approval and a regression test (AGENTS.md rule 2).

## The deal

Texas Hold'em with one shuffled 52-card deck (`random.SystemRandom`). Two
private cards per player, five community cards, a burn card before the flop,
turn and river. Best five of seven wins by standard hand ranks.

- Initial dealer is random; the button then rotates.
- Heads-up, the button posts the small blind; otherwise the blinds rotate.
- A returning seat that missed hands posts a live big blind, credited toward its call.

## Betting

- No-limit, capped by each player's own stack. Chip arithmetic is integers only.
- Stack zero means all-in; a non-folded all-in player keeps a claim on every pot
  layer they contributed to.
- **Standard mode:** minimum opening bet is the big blind; a full raise must be at
  least the last full increment; a short all-in does not reopen betting.
- **Casual mode:** any raise of at least one chip over the current bet is allowed
  and reopens action.
- When no more betting is possible, the remaining board is run out and the hand settles.

## Settlement

- Uncalled excess chips are returned.
- Side-pot layers exclude folded players from winning.
- Ties split; an odd remainder goes clockwise from the dealer.
- All-in "call" and "raise" are announced as all-in when they exhaust the stack.

## Table settings

Changed only in the lobby before the first hand, by the host. Reset unlocks
them; after manual chip adjustments a reset is required first.

| Setting | Allowed values |
|---|---|
| Starting stack | 100–100,000 |
| Blinds | 1 ≤ small < big ≤ starting stack |
| Blind increases | Off, or double every 10 or 20 hands (capped at 4,096×) |
| Turn timer | Off (default), 30, 60 or 120 s. Timeout checks if free, otherwise folds |
| Rebuys | On/off; only at zero chips, credits the starting stack, logged |
| Late joins | Off by default; when on, new players may join between hands |
| Mode | Standard or Casual |

## Seats

- Up to 6 seated players; up to 24 registrations per session.
- Names: up to 20 characters, unique ignoring case, no control characters.
- Leaving mid-hand is queued: the player folds on their turn if they can; all-in
  players keep their claim. Between hands, leaving keeps stack and seat token.
- Dealing: the host deals the first hand (the button is drawn at random). After
  that the player who will hold the button may deal the next hand; their phone
  says "You're the dealer". The host can still deal, so a dealer whose phone is
  asleep never stalls the table.
- Host can kick only between hands, allow a kicked player back, transfer host to
  a connected player, and adjust chips between hands with a public reason.
  Every participating player must acknowledge the new balances before the next deal.
- Host can change the seating order in the lobby or between hands (**Seating
  order** ↑/↓). The dealer button stays with the same player, and the next deal
  moves it clockwise in the new order. Not allowed during a hand.
- There is no manual "skip": hosts cannot fold other players.

## Reset

Host can reset after a hand: standings are archived and everyone gets equal
stacks. Mid-hand, a reset needs unanimous approval from all seated players
within 60 seconds; the hand is voided and committed chips refunded. A declined
or expired vote leaves the game running.

## Disconnects

- Revision checks reject duplicate and stale moves, including concurrent clicks.
- A disconnected player gets up to 60 seconds of grace (the turn timer may be shorter).
- If enough players drop, turn timers pause; after 3 minutes paused, the hand is
  voided and all bets refunded.
- Reconnect in the same browser, or anywhere with the recovery key. A restarted
  host reloads the saved state.

## Fairness and privacy

- The public display and animations never decide legality or payouts.
- The shared screen shows only public cards until a contested showdown. Folded
  hands are never revealed to others.
- Shared-table mode is a presentation setting that can change any time; it does
  not change the engine rules.
- The host's device can be inspected or tampered with by its owner, so this is not
  designed for strangers or real money.
