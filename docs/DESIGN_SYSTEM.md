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

## Motion and audio
Deal cards/backs with short slide; check pulse; call/raise chips travel into pot; fold de-emphasizes cards; explicit all-in splash (~1 second) and action text; community cards stagger in; actual winners receive subtle chip flights. Cosmetic only—never delay server or legality. Avoid replaying historical actions on refresh or reconnect. Respect OS reduced-motion. Sound muted by default, explicitly opt in to quiet synthesized sounds on the central screen (browser must permit audio); individual turn sound suppressed in shared mode, optional vibration where browser supports it. Not all devices support vibration.
