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
