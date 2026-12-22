# Product requirements
## Problem and success
Friends on a train want a frictionless social card game that survives mobile data outages. The goal is real-table social energy, not a gambling platform or feature-heavy casino. Success: friends can join in under a minute after receiving the LAN address; always know whose turn and what just happened; expose private cards only intentionally; recover from interruptions without changing valid chip balances.

## Requirements
- Two to six seated players; Android hosts, browsers run on Android/iOS/iPad. Offline after installation; same LAN mandatory.
- Full Texas Hold'em deck, community cards and blinds, random deal, betting, showdown and automatic fair payouts. Only virtual chips.
- Standard minimum-raise rule and Casual any-positive-raise rule. Host configured starting stack, blinds, optional increases, rebuys, late joining, optional action timer (off by default).
- Playing a hand never needs scrolling: one screen per moment on every phone from 360x553 up. Without an iPad a compact band shows seats, pot and board. Host-controlled Shared table mode removes board and seats on phones. Read-only center screen handles public state and animations; no seat needed. Host can switch back during a hand without changing poker state.
- Private hold-to-peek and show/hide; automatic cover on hand change, fold, blur or background. Large, legal, unambiguous action controls and amounts.
- Show current turn and last confirmed action. Brief deal, check, chip, fold, all-in, community-card and showdown animations; actual winners highlighted; optional localized sounds/vibration. Respect reduced motion.
- Native QR and central invite QR include real LAN IPv4, port and lobby code, never credentials. Manual fallback for hotspot discovery.
- v7: physical feel. Phones: corner peek, chip rack with typed amounts, flick to bet, knock to check, swipe to fold, haptics, plain call/raise guidance. Center screen: shuffle and deal, pucks, face-down board turned street by street, muck, chip physics, large last-action notice, synthesized sound. Optional per-phone table view, off by default.
- Host can deal, reset, reorder seats between hands, adjust chips with public acknowledgement, manage seats, transfer control. Preserve audit log. Mid-hand reset unanimous only; no forced kick/fold during a hand.
- Save and restore after app restart; reconnect using same seat token or recovery key. Pause/void fairly when too many disconnected.
- App updates (v8): with internet, the Android app offers a newer version and installs it over the old one, keeping the saved game. Never during a game, never required, silent offline.
## Non-goals
No real-money play, tournaments with prizes, cloud sync, bots, AI opponents, leaderboards beyond local ledger, Bluetooth, remote play, persistent internet accounts, or chat.
## Release acceptance
All engine and integration regressions pass, QR decoded, Android APK reproducible from source; physical six-person hotspot test required for full field sign-off.

## Related
How players move through the product: [USER_FLOWS.md](USER_FLOWS.md). Screens and
motion: [DESIGN_SYSTEM.md](DESIGN_SYSTEM.md). Rules: [GAME_RULES.md](GAME_RULES.md).
Why it is built this way: [DECISIONS.md](DECISIONS.md).
