# User flows

Who: 2–6 friends travelling together, one Android host phone, optional iPad.
The pattern is a Jackbox-style party game: one device hosts, everyone else
joins from a browser with a short room code, and an optional shared screen
shows the public table. The difference is that nothing goes over the internet.

## 1. Host sets up (Android app)

1. Before travel: download the APK from the repository's GitHub Releases page
   on the host phone and install it. Only this and updates need internet.
2. Open Train Poker. Tap **1. Turn on your hotspot**, come back, tap **2. Host game**.
3. The join QR appears by itself. Tap **Play on this phone**, enter a name and
   join first: the first player is the host. The in-game lobby shows the QR too.
4. QR opens nothing on a friend's phone? Tap **QR not opening? Try address 2 of N** if
   offered, else **QR not working? Type the address** and enter the Router/Gateway
   number from a connected friend's Wi-Fi details.

Termux hosts follow [TERMUX_SETUP.txt](TERMUX_SETUP.txt) instead (no QR for the
host; the shared table page still has one).

## 1b. Host updates the app

1. With internet on, open Train Poker. If a newer version exists it asks:
   **Update** or **Later**. Offline it says nothing.
2. **Update** downloads about 20 MB, checks the file, and Android asks to confirm.
   The first time, Android also asks to allow installs from Train Poker.
3. The app is replaced in place. The saved game stays.
4. **Later** never asks again for that version, but the gold **Update to version N**
   button stays, and **Check for updates** always works. No updates while hosting.

Coming from version 7 or older: uninstall once and install version 8 by hand
(those builds were signed with throwaway keys).

## 2. Guest joins

1. Connect to the host's hotspot.
2. Scan the QR (or open the shared link). The table code is prefilled.
3. Enter a name, join. Any seated player can show the QR again from **Menu**.

Success: joined in under a minute, no app install, no account.

## 3. Lobby

1. Everyone sees who is at the table. The host also sees the QR, whether an
   **iPad is in the middle**, and the **smallest raise** (Standard, or Call + 1).
2. Stakes, timer, rebuys and late joins are in **Menu → Stakes and table settings**.
   Settings lock after the first hand until **Reset session**.
3. Host taps **Start game** once at least two players have chips.

## 4. Play a hand

The phone shows one screen with nothing to scroll ([DESIGN_SYSTEM.md](DESIGN_SYSTEM.md)).

1. The strip turns gold and the phone buzzes: "YOUR TURN · 20 to call".
2. Look at your cards: hold **Hold to peek**, or pull a card's corner.
3. Act: **Fold** (twice), **Check** or **Call 20**, or **Raise** and pick a number. Or do it
   by hand: tap chips and flick them up, double-tap the felt to check.
4. Not your turn: the same space says who is deciding and what it costs so far. You
   can stack chips ahead of time. After folding it tells you to look up.
5. **Menu** has everything else; the phone's Back gesture closes it.
6. When the hand ends the phone shows who won, everyone's chips and what the hand
   did to yours. The next dealer sees **You're the dealer** and **Deal the cards**;
   the host can also deal.

If someone joins or reconnects just as you tap, the phone resends your tap by
itself when nothing about your decision changed; otherwise it says so.

## 5. Shared table (optional iPad)

1. iPad joins the hotspot and opens `http://HOST_IP:8765/table`. It takes no seat.
2. Host sets **iPad in the middle: Yes** in the lobby (or **Menu → Enable shared table mode**). Phones
   drop the board and seats and show only the private hand and actions. A
   player who wants the board on their own phone ticks **Show the table on my
   phone** (off by default, only for that phone).
3. The iPad shows the dealing, chips, folds and board turning over; tap
   **Sound: on** there for table sounds.
4. **Show invite** on the iPad displays the join QR for latecomers.
5. If the iPad dies, the host taps **Menu → Switch to phone-only mode**, even mid-hand.
   Nothing in the hand changes.

## 6. Reconnect

- Same browser: reopen the address; the seat is remembered.
- New browser: **Get my old seat back** with the table code and the private
  recovery key from **Menu → Invite friends**.
- Away up to 60 s keeps the seat in the hand. If many players drop, the hand
  pauses; after 3 minutes it is voided and all bets refunded.
- Host app killed: reopen and tap **Host game**. The saved game resumes.

## 7. Between hands and resets

- Leave table / Sit out / return, with balances kept.
- Host, in **Menu**: change the seating order (↑/↓, between hands; the
  dealer button stays with its player), kick and restore seats, transfer host, adjust chips with a reason
  (everyone acknowledges before the next deal), rebuy at zero if enabled.
- **Reset session** archives standings and restores equal stacks. Mid-hand it needs
  every seated player's approval within 60 s, and the hand's chips are refunded.
