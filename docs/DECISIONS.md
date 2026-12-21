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
