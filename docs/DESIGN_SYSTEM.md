# UX and design

The screens: the phone page (`/`), the center display (`/table`) and the
Android host screen ([ANDROID.md](ANDROID.md)). Flows that use them are in
[USER_FLOWS.md](USER_FLOWS.md).

## Principle
Look up, not down. The interface should disappear into the social game. Make state recognizable in one glance and actual moves feel physical. No excessive celebrations or distracting chrome.

## Phone (v8): one screen, no scrolling
The job: a friend glances down, knows if it is their turn and what it costs, acts
with one thumb, and looks back up at the table. So each moment of the game is
**one screen that fills the visible phone exactly**. Pattern references:
Jackbox controllers (one task per screen), GGPoker and PokerStars mobile (Fold /
Call / Raise in a fixed bottom row), and a till keypad for amounts.

| Moment | Class on `#game` | What fills the screen |
|---|---|---|
| Your hand | `focus` (+ `myturn`, `stacked`, `nocards`) | Strip, your cards and chips, guide line, action row, peek row |
| Lobby, result, sitting out | `rest` | Strip, one summary (join QR or result and chips), the one next button |
| Everything else | `menu` | An ordinary scrolling page: invite, seat and host controls, preferences, records |

Rules that keep it that way:
- `focus` and `rest` are `position:fixed; inset:0` columns. Only the canvas (or the
  result list) flexes. Every bar has a fixed height and is always reserved, so
  nothing moves under a thumb when the turn changes.
- The **turn strip** is solid gold with dark text on your turn: visible from the
  corner of an eye with the phone flat on the table. It carries whose turn, the
  amount to call and the last action. Sound and Menu sit beside it.
- **Action row**: Fold (two taps) · Check / Call N · Bet / Raise. When it is not your
  turn the same space says what is happening and what it costs so far. When you
  stack chips by hand it becomes **Take back** · **Throw · Raise to 120**, naming what
  the pile would do, or what is missing ("20 more to raise").
- **Peek row**: big gold **Hold to peek** under the thumb, small **Show cards** beside it.
- **Raise sheet**: own number pad (the phone keyboard would cover the game), − / +
  one big blind, Min, ½ pot, Pot, All in. It opens on the legal minimum. The
  confirm button repeats the exact move and turns red for all in. **Stack chips to
  flick** puts that amount on the felt as chips instead.
- One wording for amounts everywhere: "20 to call. Raise to 40 or more."
- Without an iPad a compact band above the cards shows everyone's chips and bets, the
  pot and the board. On a short screen cards and bet circle sit side by side;
  sideways, the canvas is on the left and the buttons on the right.
- Smallest supported visible area: 360x553 and 740x340. `tests/test_phone_fit.cjs`
  fails if anything scrolls, leaves the screen, is cut off or gets too small to tap.

Dark green felt and cream cards with distinct red and black suits. Gold means your
turn, green the ordinary next step, red fold or all in; text always supplements
colour. Cards start face down and cover themselves on release, cancel, blur, hidden
page, fold and new hand.

## Center display
Public board, large pot, distinct seat names and stack, dealer and blind role, turn marker, confirmed action. Optional offline QR via explicit Show invite; central display consumes no player seat. At showdown reveal eligible hole cards sequentially, clearly identify winners and net winnings; represent actual payouts/refunds, don't invent a winner. Center is read-only; all moves stay on phones.

## v7 phone hand (canvas)
Pattern reference: a physical card table, like the card squeeze in live-dealer
baccarat, plus Tinder-style swipe to discard. Cards lie face down on the felt.
- **Peek:** hold a card's corner and drag inward; the corner peels back along
  the fold to show the index. Let go and it drops face down. Haptic tick when
  the index first shows. Show/Hide and Hold to peek stay as alternatives.
- **Bet:** tap rack chips (realistic colours, each with its value) to build a
  stack, tap the stack to take the top chip off, flick it up to throw it. The
  Call and Raise buttons throw the same chips, so both ways feel the same.
- **Check:** double-tap the felt (knock), with a double haptic pulse, or tap Check.
- **Fold:** tap **Fold** twice, or swipe the cards up (arms it) and tap **Fold**.
- A throw that is too small is refused on the phone with the reason; nothing is sent.
- The canvas takes the height the page gives it (`L()` picks the layout) and keeps
  every touch (`touch-action: none`), which is safe because nothing scrolls.
- Haptics: Android browsers only (iPhone Safari has no vibration API). **Buzz on my
  turn** and **Touch haptics** are in the menu, both on by default.

## Android host app
One column, one obvious next step. Before hosting: **1. Turn on your hotspot**,
**2. Host game**. While hosting: **Play on this phone**, then the join QR, already on
screen. A gold **Update to version N** button appears only when there is one.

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
