# UX and design

The screens: the phone page (`/`), the center display (`/table`) and the
Android host screen ([ANDROID.md](ANDROID.md)). Flows that use them are in
[USER_FLOWS.md](USER_FLOWS.md).

## Principle
Look up, not down. The interface should disappear into the social game. Make state recognizable in one glance and actual moves feel physical. No excessive celebrations or distracting chrome.

## Phone
Dark green felt and cream cards with distinct red and black suits. Gold indicates active turn, confirmed all-in and pot/winner. Muted status for fold, disconnected, sitting out; text labels supplement color. Sticky turn label and last action, large chips and tactile controls, exact legal range and increment shortcuts, explicit all-in confirmation. Private cards initially backs; reveal intentionally with stable Show/Hide toggle or press-and-hold button. Cover on release, cancel, pointer capture loss, blur, hidden page, fold or next hand. Toggle is independently accessible to keyboard users. Shared mode has larger private cards and no public table or alternate full-table button. Phone-only compact handheld remains a personal preference. Host-only table mode controls stay accessible; display switching doesn't reset a hand.

## Center display
Public board, large pot, distinct seat names and stack, dealer and blind role, turn marker, confirmed action. Optional offline QR via explicit Show invite; central display consumes no player seat. At showdown reveal eligible hole cards sequentially, clearly identify winners and net winnings; represent actual payouts/refunds, don't invent a winner. Center is read-only; all moves stay on phones.

## v7.1 phone screens
- **Play screen** (you are dealt into the current hand): turn bar, your cards,
  chips and action panel. A bar pinned to the bottom of the screen, under the
  thumb, holds a large gold **Hold to peek** in the middle, **Show cards** on
  the left and **Fold** on the right. Fold needs two taps ("Tap again to fold")
  because it sits next to Peek, and is enabled only on your turn. **Menu** in
  the top row shows the rest of the page for this hand (host display switch,
  history, settings); **Back to game** returns.
- **Results screen** (between hands): winner bar, then the result and the dealer
  prompt, then everything else. The next dealer sees a gold **You're the
  dealer** box with **Deal the cards**, plus the turn sound and a vibration if
  enabled; everyone else sees "Waiting for NAME to deal."
- Phone cards are about 12% smaller than in v7.0 so the play screen fits.
- Center display: seat names and chip amounts are larger (22/20 px plates,
  17 px bet and pot labels); card size unchanged.

## v7 phone hand (canvas)
Pattern reference: a physical card table, like the card squeeze in live-dealer
baccarat, plus Tinder-style swipe to discard. Cards lie face down on the felt.
- **Peek:** hold a card's corner and drag inward; the corner peels back along
  the fold to show the index. Let go and it drops face down. Haptic tick when
  the index first shows. Show/Hide and Hold to peek stay as alternatives.
- **Bet:** tap rack chips (realistic colours, each with its value) to build a
  stack, tap the stack to take the top chip off, or type an amount and tap
  **Pick chips** to have the chips chosen for you. Pills: **Call N**, **Min raise N**,
  **All in N**, **Clear**. Flick the stack up (or tap **Throw**) to throw it.
- **Check:** double-tap the felt (knock), with a double haptic pulse.
- **Fold:** swipe the cards up, then tap **Fold** to confirm (the swipe only
  arms it), or tap **Fold** twice.
- **Scrolling:** a finger on empty felt or the rack gap scrolls the page;
  only touches that start on your cards, a rack chip or your stacked bet are
  kept for gestures (`touch-action: pan-y` plus a `touchstart` hit test).
- **Guide line** above the felt, always in plain numbers: "To call, throw 20. To
  raise, throw more than 20 (at least 40)." A throw that is too small for a
  raise and not a call is refused on the phone with that hint; nothing is sent.
- Haptics: Android browsers only (iPhone Safari has no vibration API); toggle
  **Touch haptics** in Preferences.

## v7 center display (canvas)
A felt seen from above: deck at the dealer's spot, a muck pile opposite, D/SB/BB
pucks in front of seats, five board cards dealt face down and turned over street
by street. Every hand: riffle shuffle, deal one card at a time clockwise from
the dealer's left, blinds thrown in. Chips fly with gravity, bounce and settle in
stacks; folded cards slide into the muck face down. The last action gets a big
centred card with a spotlight, which then shrinks to a strip at the top that
stays until the next action (no timer). All-in shakes the table; the winner's
chips arrive with sparks and a win banner.

## Motion and audio
v7 table effects are deliberately slower and bigger than v6, but still never
hold up the game: phones send actions instantly, and the table plays a backlog
faster or snaps to the current state. Reduced motion draws the current state
with no animation. Sounds are synthesized (WebAudio; chip clacks, card slides,
riffle, knock, all-in, win), off until **Sound: on** is tapped.

v6 behaviour (still used if the FX scripts are unavailable):
Deal cards/backs with short slide; check pulse; call/raise chips travel into pot; fold de-emphasizes cards; explicit all-in splash (~1 second) and action text; community cards stagger in; actual winners receive subtle chip flights. Cosmetic only—never delay server or legality. Avoid replaying historical actions on refresh or reconnect. Respect OS reduced-motion. Sound muted by default, explicitly opt in to quiet synthesized sounds on the central screen (browser must permit audio); individual turn sound suppressed in shared mode, optional vibration where browser supports it. Not all devices support vibration.
