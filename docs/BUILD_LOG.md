# Build log

Build history and every known **failure mode** (FM), so the same bug never
bites twice. Newest entries at the bottom. FM#1–9 are the failure modes the
V6 docs and tests guard against; they were written up before this repository
existed, so exact dates and versions are unknown.

## Before the repository: V2–V6

What the docs record: V2 and V3 ran as a Termux script and were played on the
group's real phones. V5 shipped an Android APK (V6 installs over it and keeps
its data). V2 saves lack buy-in tracking, so those buy-ins show as untracked.
V6 is the version imported here; it has not been tested on a physical device.

### FM#1: Guests can't use `localhost` / `127.0.0.1`
`127.0.0.1` on a guest phone points at the guest itself. **Fix:** invites use the
hotspot IPv4; the native and web invite builders both reject loopback.

### FM#2: The app can't see the hotspot interface
Some Android builds hide the hotspot interface from apps, so no address is
listed. **Fix:** **Use router address manually**: a connected friend reads
Router/Gateway from their Wi-Fi details.

### FM#3: Port 8765 already taken by an old Termux server
The APK fails to host while Termux still runs the V5 script. **Fix:** the error
message says to stop Termux; the bridge test covers the occupied port.

### FM#4: Client isolation on Wi-Fi networks
Hotel/public Wi-Fi can block device-to-device traffic, so guests can't reach the
host. **Fix:** none in code; use the host's own hotspot (OFFLINE_NETWORKING.md).

### FM#5: Debug key mismatch blocks in-place update
An APK rebuilt with another debug key (for example from CI) cannot install over
the existing app, and uninstalling loses saved games. **Fix:** keep using the same
signing certificate (SHA-256 in TEST_REPORT.md); never commit the key.

### FM#6: Replaying old animations on refresh or reconnect
A reconnecting phone would see past actions as new and animate them. **Guard:**
action events carry monotonic IDs plus session/hand; clients skip what they've seen.

### FM#7: Corrupt state file
**Fix:** startup fails loudly and the file is kept for manual recovery
(DECISIONS.md D10). The bridge test covers it.

### FM#8: Android emulator won't boot without KVM
The API 35 x86_64 emulator timed out under software CPU emulation, so
`tests/test_android_emulator.py` did not complete in V6 validation. **Status:** open; needs
a machine with KVM or a physical phone.

### FM#9: QR round-trip test skips silently
`tests/test_v6_qr.py` skips its ZXing decode if `core-3.5.3.jar` isn't in the
Gradle cache. **Fix:** set `ZXING_JAR` (DEVELOPMENT.md). CI runs it after the Gradle
build, when the jar is cached.

## 2026-12-21: repository import

- Imported `Train_Poker_v6_Repository.zip` unchanged as the first commit. No game
  logic changed.
- Reran every automated test on Python 3.13 / Node 22 / JDK: all pass. ZXing jar
  fetched from Maven Central (SHA-1 matched) to run the QR decode and
  `VerifyJoinQr`. APK checksum matches `SHA256SUMS`; contains only `arm64-v8a`;
  its v2 signing certificate matches the documented V5/V6 certificate.
- Docs restructured (index, user flows, API, data model, decisions, this log);
  AGENTS.md gained a routing table; CI now also runs on pull requests.
- Not run here: Gradle/APK build (no Android SDK in the session), emulator
  harness, any physical device.

## 2026-12-21: v7 effects, seat order, GitHub release

- Added the canvas table (iPad) and canvas hand (phones), synthesized sound,
  haptics, per-phone table opt-in, host seat reordering, `street` on action
  events, and a release workflow that attaches APKs to GitHub Releases.
- Engine rules unchanged apart from the new host-only `seats` action (with a
  regression test). 18 engine tests, browser flow and bridge tests pass.

### FM#10: drag gestures measured against a moving canvas
Swipe-to-fold never fired: the canvas moved on the page during the drag (the
panel above it re-rendered), so deltas measured in canvas coordinates came out
at about -31 px for a -176 px swipe. **Fix:** measure drags in client
(viewport) coordinates; use canvas coordinates only for hit-testing.

### FM#11: the browser-flow test runs only the first inline script
`tests/test_browser_flow.cjs` evaluates the first inline `<script>` in a fake
DOM. Code added there must survive without canvas, audio or `matchMedia`.
**Fix:** effects live in `/fx/*.js`, loaded after the inline script, and every
call into them is guarded with `typeof TPTable/TPPhone/TPSound`. The test
fetches and compiles both scripts so a syntax error still fails CI.

### FM#12: a new signing key cannot update an install
Android refuses an APK signed with a different key than the installed one, so
v7 (CI key) cannot replace v6 (a local debug key that is not in the repo).
**Fix:** players uninstall v6 once; release signing now comes from repository
secrets so later releases update in place (DEVELOPMENT.md, Releasing).

## 2026-12-21: v7.1 play/results screens and dealer deals

- Phone play screen and results screen, Fold and peek controls above the
  cards, next dealer may deal (D17, D18), larger names on the iPad.

### FM#13: the browser-test fake DOM ignored CSS classes
Its `classList` methods were no-ops, so a test could not see which screen was
showing. **Fix:** the fake `classList` now records classes (`contains` works).
Code under test must not rely on it for layout; it only proves the class flips.

### FM#14: a full-screen gesture canvas blocks page scrolling
The phone canvas had `touch-action: none`, so a swipe anywhere on it (most of
the play screen) could not scroll the page, and a scroll that started on the
cards was read as swipe-to-fold. **Fix:** `touch-action: pan-y`, and a
non-passive `touchstart` that cancels scrolling only on cards, rack chips and
the stacked bet; the card swipe now only arms Fold. Headless Chromium ignores
`Input.synthesizeScrollGesture`; test scrolling with `Input.dispatchTouchEvent`.

## 2026-12-22: v8 one-screen phone, in-app updates

- Phone page rebuilt around fixed screens (D19), updater (D21), stable signing (D22),
  QR on screen (D23).

### FM#15: taps thrown away as "Table updated"
Phones poll every 0.7 s. If anyone joined or reconnected in that window, the host
rejected the next tap as out of date and the player had to notice and tap again. Found as
a flaky test of **Start game**. **Fix:** one safe resend (D20).

### FM#16: a failing browser test left its server running
`Promise.all` returned on the first failure, the process ended, and the other game's
server stayed on its fixed port, so the next run joined a half-played table. **Fix:**
`Promise.allSettled` and a free port per run.

### FM#17: a throwaway-signed release would strand the updater
A release without signing secrets used to succeed with a random key. Phones would then
offer an update that Android always refuses. **Fix:** the release workflow stops first
(D22), and the app explains a key mismatch instead of failing silently.
FM#14's scroll workaround is gone: nothing scrolls, so the canvas keeps every touch.

### FM#18: the tap after a flick did nothing
Right after a swipe Chrome believes the page is still gliding, so it uses the next tap to
stop the glide and sends no `click`: finger down and up arrive, the button does nothing. In
a stress run 15 of 17 taps right after a flick were lost. It looked like a flaky test at
first. **Fix:** on the play screen `touchmove` is cancelled, so no glide ever starts (0 of
46 lost). **Lesson:** log what the page received before calling a UI test flaky.

### FM#19: the emulator harness never played against the app
`test_android_emulator.py` passes a port to the browser flow, which ignored it and tested
its own server on the computer. So the harness, delivered with v6, could not have passed
its next check. **Fix:** the flow honours `TRAIN_POKER_TEST_PORT`, and the harness checks
that six players exist in the app afterwards.
