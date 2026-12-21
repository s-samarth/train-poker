# User flows

Who: 2–6 friends travelling together, one Android host phone, optional iPad.
The pattern is a Jackbox-style party game: one device hosts, everyone else
joins from a browser with a short room code, and an optional shared screen
shows the public table. The difference is that nothing goes over the internet.

## 1. Host sets up (Android app)

1. Before travel: download the APK from the repository's GitHub Releases page
   on the host phone and install it (the only step that needs internet).
2. On the train: turn on the hotspot (**Open hotspot settings** in the app).
3. Tap **Host game**. The foreground notification appears; status reads
   *Hosting • Table code ABCD*.
4. Tap **Play on this phone**. The browser opens the game with the code filled
   in. Enter a name and join first: the first player is the host.
5. Under the address list, tap **Show join QR** or **Share address** for the
   hotspot IP. No address listed? Tap **Use router address manually** and type the
   Router/Gateway IP from a friend's Wi-Fi details.

Termux hosts follow [TERMUX_SETUP.txt](TERMUX_SETUP.txt) instead.

## 2. Guest joins

1. Connect to the host's hotspot.
2. Scan the QR (or open the shared link). The table code is prefilled.
3. Enter a name, join. Cards start face down.

Success: joined in under a minute, no app install, no account.

## 3. Configure and deal

1. Host opens **Table settings** in the lobby: Standard or Casual raises, starting
   stack, blinds, blind increases, timer (off by default), rebuys, late joins.
2. Settings lock after the first hand until **Reset session**.
3. Host taps **Start game** (later **Deal next hand**) once at least two connected
   players have chips.

## 4. Play a hand

1. The sticky turn banner shows whose turn it is and the last action.
2. On your turn the panel says what you must throw: "To call, throw 20. To
   raise, throw more than 20 (at least 40)."
3. Act on the felt (v7): tap chips or type an amount and tap **Pick chips**,
   then flick the stack up (or tap **Throw**); double-tap the felt to knock (check); swipe
   your cards up and tap **Fold** to fold. Swipe on the felt to scroll. Tap the stack to take a chip back. The buttons (Fold /
   Check or Call / Raise / All in) still work below.
4. Peek by holding a card's corner and dragging it back (haptic tick on
   Android), or with **Hold to peek** / **Show cards / Hide cards**. Cards re-cover on
   fold, new hand, leaving the tab or locking the phone.
5. Showdown: eligible hands are revealed, winners and net winnings shown.
6. During the hand your phone shows only your cards, chips and actions
   (**Menu** for anything else). When it ends the phone switches to the
   results screen. The player whose turn it is to deal sees **You're the
   dealer** and taps **Deal the cards**; the host can also deal.

## 5. Shared table (optional iPad)

1. iPad joins the hotspot and opens `http://HOST_IP:8765/table`. It takes no seat.
2. Host taps **Enable shared table mode** in the **Table display** panel. Phones
   drop the board and seats and show only the private hand and actions. A
   player who wants the board on their own phone ticks **Show the table on my
   phone** (off by default, only for that phone).
3. The iPad shows the dealing, chips, folds and board turning over; tap
   **Sound: on** there for table sounds.
4. **Show invite** on the iPad displays the join QR for latecomers.
5. If the iPad dies, the host taps **Switch to phone-only mode**, even mid-hand.
   Nothing in the hand changes.

## 6. Reconnect

- Same browser: reopen the address; the seat is remembered.
- New browser: **Recover an existing seat** with the table code and the private
  recovery key from **Invite friends · table details**.
- Away up to 60 s keeps the seat in the hand. If many players drop, the hand
  pauses; after 3 minutes it is voided and all bets refunded.
- Host app killed: reopen and tap **Host game**. The saved game resumes.

## 7. Between hands and resets

- Leave table / Sit out / return, with balances kept.
- Host: change the seating order (**Seating order** ↑/↓, between hands; the
  dealer button stays with its player), kick and restore seats, transfer host, adjust chips with a reason
  (everyone acknowledges before the next deal), rebuy at zero if enabled.
- **Reset session** archives standings and restores equal stacks. Mid-hand it needs
  every seated player's approval within 60 s, and the hand's chips are refunded.
