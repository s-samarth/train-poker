# Decisions

Key decisions with the alternatives rejected. D1–D11 were made before this
repository existed; their reasons are reconstructed from the V6 docs and code,
not from a contemporaneous record. Add new decisions at the bottom.

### D1. One standard-library Python file for the engine, server and UI
- **Chosen:** `train_poker.py` holds the QR encoder, engine, HTTP server and both
  HTML pages. No pip packages.
- **Why:** Termux hosts install by copying one file into Downloads; the Android
  app embeds the same file byte-for-byte.
- **Rejected:** a package split into modules (breaks the one-file Termux install
  and the byte-identical Android copy); third-party web frameworks (needs pip on a
  phone, offline).
- **Cost:** a 1,200-line file, exempt from the 200-line rule.

### D2. HTTP polling, not WebSockets
- **Chosen:** phones poll every 700 ms, the center display every 500 ms.
- **Rejected:** WebSockets/SSE: the standard library has no WebSocket server,
  and polling survives flaky hotspot reconnects without session logic.

### D3. Host phone is the server; guests use a browser
- **Rejected:** a native app for every player (iPhones would need App Store
  distribution); a cloud server (no internet on trains); Bluetooth (iOS Safari has
  no Web Bluetooth, and it was listed as a non-goal).

### D4. Server-authoritative state with revision numbers and rollback
- **Chosen:** every action carries the table revision; stale ones are rejected;
  failed mutations restore a deep copy.
- **Rejected:** client-side game logic or optimistic updates: a slow phone could
  double-act or desync chips.

### D5. Embed Python in the Android app (Chaquopy)
- **Rejected:** rewriting the engine in Java/Kotlin, which would mean two
  engines to keep rule-identical; Termux only (too many setup steps for most hosts).

### D6. QR invites carry only the public table code
- **Rejected:** putting a seat token in the QR: anyone who sees the screen could
  take the seat. Seat recovery uses a separate private key.

### D7. Shared-table mode is a host-owned presentation setting
- **Chosen:** the host flips all phones at once; it never changes the hand.
- **Rejected:** a per-phone preference: one player could keep the full board
  while others rely on the iPad, and the experience would be inconsistent.

### D8. Private cards covered by default
- **Rejected:** always-visible cards: on a train, neighbours see screens.

### D9. Debug-signed APK for private sideloading
- **Rejected:** Play Store release (out of scope for a friends-only tool); a
  release key in the repo (a secret). Consequence: a build signed with a
  different debug key cannot update an existing install in place.

### D10. Never wipe a corrupt state file
- **Rejected:** auto-reset on load failure: it would silently erase balances.
  Startup fails with a message instead, and the user decides.

### D11. Turn timer off by default
- **Rejected:** a default timer: friends at a table talk between moves, and a
  timeout fold feels hostile. Disconnects are handled by reconnect grace instead.

### D12. Ship the APK inside the repository (2026-12-21)
- **Chosen:** keep `releases/Train_Poker_v6_ARM64.apk` (about 20 MB) plus
  `SHA256SUMS` in git, as delivered.
- **Rejected for now:** a GitHub Release asset only. That keeps the git history
  small, and is the better home once there is more than one release.

### D13. v7 table and phone effects as served scripts (2026-12-21)
- **Chosen:** canvas effects (iPad table scene, phone hand with gestures,
  synthesized sound) kept inside the engine file as string constants and served
  at `/fx/*.js`. The game rules and server validation are unchanged; the canvas
  only turns gestures into the existing action kinds.
- **Rejected:** a JS framework or bundler (breaks the one-file engine and
  offline rule); image or audio assets (size, and every asset is one more file
  for Termux hosts); putting the effects in the first inline script (the
  browser-flow test runs only that script in a fake DOM, so a canvas error
  there would break the tested game flow).
- Table animations are slower and bigger by request, but never hold up a move:
  phones send actions instantly, and the iPad speeds up or snaps when behind.

### D14. Table on phones is a per-phone opt-in (2026-12-21)
- **Chosen:** in shared-table mode each player may tick **Show the table on my
  phone** (off by default, stored in that browser only). Requested by the user:
  some friends want to see the board on their own screen.
- **Rejected:** a host-wide switch (forces it on everyone), or leaving it
  impossible (the v6 rule). The default keeps v6 behaviour.

### D15. Seat order changed only between hands, dealer stays put (2026-12-21)
- **Chosen:** host-only `seats` action, lobby or `done` only, with the dealer
  button kept on the same player. Regression test
  `test_host_seat_reorder_between_hands`.
- **Rejected:** drag-to-reorder mid-hand (would move blinds and turn order
  under a live pot). ↑/↓ buttons instead of drag: easier to hit on a phone and
  testable without touch emulation.

### D16. APK published as a GitHub Release asset (2026-12-21)
- **Chosen:** `.github/workflows/release.yml` builds signed release APKs for
  `arm64-v8a` and `armeabi-v7a` and attaches them, with `SHA256SUMS` and the
  signing certificate, to the GitHub Release for a `v*` tag. Supersedes D12 for
  new versions; the v6 APK stays in `releases/` for history.
- Signing key comes from repository secrets (`TP_KEYSTORE_B64`, …). Without
  them CI signs with a throwaway key and the release notes say so: such an APK
  cannot be updated in place by a later build.
- **Rejected:** a universal APK (all ABIs, about twice the download on a
  limited connection); committing a keystore (public repo).

### D17. The next dealer may deal (2026-12-21)
- **Chosen:** after the first hand, the player who will hold the button can
  start the hand, as at a real table; the host keeps the power too. Requested by
  the user. Regression test `test_next_dealer_may_deal`.
- **Rejected:** dealer-only (a sleeping phone would stall the game); host-only
  (the v6 rule: one person ends up dealing every hand).

### D18. Phones switch between a play screen and a results screen (2026-12-21)
- **Chosen:** while you are dealt in, the phone shows only the turn bar, your
  cards, chips and actions, with Hold to peek / Show / Fold pinned at thumb height. **Menu**
  opens everything else for that hand. When the hand ends the phone snaps to the
  results screen: winner, result, the dealer prompt, then settings and history.
- **Rejected:** one long page (the user found it hard to manage and it broke the
  feeling of holding cards); separate URLs (a reload would lose peek state and
  needs no extra route).

### D19. A hand is one screen; the page never scrolls while playing (2026-12-22)
- **Chosen:** play, lobby and result screens are fixed to the visible phone and the card
  canvas flexes to fit. One action row, one peek row. Rare controls live in **Menu**.
  Measured before: a hand needed 964 to 1,365 px on phones showing 553 to 730 px. The
  user called it horrible to scroll while a room is playing. Supersedes the layout
  parts of D18; the play / results split stays. A CI test enforces it.
- **Removed:** the duplicate chip pills, the typed amount bar, the second action panel and
  Handheld view (the compact band replaces both table views).
- **Rejected:** smaller controls on a scrolling page (still loses the turn off screen);
  removing the canvas (the user likes the chips and cards); tabs (hides the one
  thing you need behind a tap).
- **Unchanged:** every game rule, the two raise modes and their default.

### D20. The phone resends a tap once if the table moved under it (2026-12-22)
- **Chosen:** the server still rejects an old revision. The phone then refetches and
  sends again only if hand, turn, board, legal amounts and own stack are identical;
  otherwise it says the table changed.
- **Rejected:** loosening the server's revision check (frozen game logic, and it is what
  prevents double bets); always retrying (could call an amount you never saw).

### D21. The Android app updates itself from GitHub Releases (2026-12-22)
- **Chosen:** requested by the user, so nobody uninstalls again. One optional internet
  call, the only exception to the offline rule. Android's own installer does the work
  and verifies the signature; the app adds a checksum and clear messages.
- **Rejected:** Play Store (account, fee, review, for a handful of friends); updating only the
  game file without the APK (would run unsigned downloaded code); forced updates
  (could break a trip); silent install (Android's question is the right safeguard).

### D22. Releases must be signed with the stable key (2026-12-22)
- **Chosen:** `scripts/setup_signing.sh` makes the key once and stores it in GitHub
  secrets. The release workflow fails without it, or if tag and version differ.
  Supersedes D16's fallback to a throwaway key.
- **Rejected:** a public debug key in the repo (anyone could build an "update" that
  installs over ours); asking players to handle keys (they never need to).

### D23. The join QR is shown, not hidden behind a button (2026-12-22)
- **Chosen:** the app shows the QR for the best address as soon as hosting starts, and the
  host's in-game lobby shows it too. Interfaces are excluded by name (mobile data,
  VPN) instead of allowed by name, since makers name the hotspot differently.
- **Rejected:** guessing an address when none is found (a QR that opens nothing is worse
  than the hint to turn the hotspot on).
