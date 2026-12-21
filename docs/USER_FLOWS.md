# User flows

Who: 2–6 friends travelling together, one Android host phone, optional iPad.
The pattern is a Jackbox-style party game: one device hosts, everyone else
joins from a browser with a short room code, and an optional shared screen
shows the public table. The difference is that nothing goes over the internet.

## 1. Host sets up (Android app)

1. Before travel: install the APK on the host phone.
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
2. On your turn: Fold / Check or Call / Raise (exact legal range and shortcuts)
   / All in (with confirmation).
3. Peek with **Hold to peek** or **Show cards / Hide cards**. Cards re-cover on
   fold, new hand, leaving the tab or locking the phone.
4. Showdown: eligible hands are revealed, winners and net winnings shown.

## 5. Shared table (optional iPad)

1. iPad joins the hotspot and opens `http://HOST_IP:8765/table`. It takes no seat.
2. Host taps **Enable shared table mode** in the **Table display** panel. Phones
   drop the board and seats and show only the private hand and actions.
3. **Show invite** on the iPad displays the join QR for latecomers.
4. If the iPad dies, the host taps **Switch to phone-only mode**, even mid-hand.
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
- Host: kick and restore seats, transfer host, adjust chips with a reason
  (everyone acknowledges before the next deal), rebuy at zero if enabled.
- **Reset session** archives standings and restores equal stacks. Mid-hand it needs
  every seated player's approval within 60 s, and the hand's chips are refunded.
