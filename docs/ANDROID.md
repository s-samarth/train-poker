# Train Poker Android host (v8)

**Players:** download the APK from GitHub Releases once; see the [README](../README.md).
Release APKs are built by CI per ABI and signed with the repository's release key
([DEVELOPMENT.md](DEVELOPMENT.md#releasing-v8-onwards)). From version 8 on the app
updates itself in place. Version 7 and older were signed with other keys: uninstall
once first, which clears their saved table.

## In-app updates

| Step | Where | Notes |
|---|---|---|
| Ask GitHub for the newest release | `UpdateClient.latest` | On opening the app, not while hosting; silent when offline. HTTPS, no user data |
| Is it for this phone? | `Release.choose` | Higher version number, matching processor, checksum listed. A release whose files are still building is ignored |
| Prompt | `UpdateFlow` | **Later** is remembered per version; the gold button and **Check for updates** stay |
| Permission | `UpdateFlow.begin` | `REQUEST_INSTALL_PACKAGES`; Android 8+ needs "Allow from this source" once |
| Verify | `UpdateClient.download`, `UpdateInstaller.problem` | SHA-256, package name, version code, same signing certificate |
| Install | `UpdateInstaller.install` | `PackageInstaller` session; Android asks and checks the signature itself |

The address is the `update_api` resource. Only test builds override it
(`-PpokerUpdateApi`), never a release.

This is the Android host source project. The project uses Gradle 8.9, JDK 17, Android SDK platform 35,
build-tools 35.0.0 and Python 3.11. It embeds the V6 engine and all
runtime components. The signed debug APK for private use is in `releases/`.
Android Studio's graphical IDE is not required for this command-line build.

Source map: `MainActivity` (host screen), `Ui` (widgets and QR image),
`LanAddresses` (which address friends can reach), `Update*` and `Release` (above),
`HostService` (foreground service, wake lock, starts/stops the engine),
`JoinInvite` (validates the guest invite URL), `engine_bridge.py` (Python
lifecycle and saved-state migration). See [ARCHITECTURE.md](ARCHITECTURE.md).

## First build (computer with internet)

Install Android Studio, JDK 17 (or use Android Studio's compatible bundled
JDK), Android SDK platform 35 and build-tools 35.0.0, Python 3.11, and Gradle 8.9.
Open this folder as a Gradle project in Android Studio. Ensure the IDE's
Gradle JVM is JDK 17 and select Gradle 8.9. Set TRAIN_POKER_BUILD_PYTHON
to the full path to Python 3.11 if python3.11 is not on the build PATH.
On a Mac/Linux shell with the SDK and tools configured:

    export TRAIN_POKER_BUILD_PYTHON="$(command -v python3.11)"
    gradle --no-daemon :app:assembleDebug
    gradle --no-daemon -PpokerAbis=arm64-v8a :app:assembleRelease   # signed with TP_KEYSTORE_* env, else debug key

You can also use Android Studio's Build > Generate App Bundles or APKs > Generate
APKs menu once Gradle has synced; exact menu labels vary by Android Studio version.

Expected output: app/build/outputs/apk/debug/app-debug.apk

Alternatively, the "Train Poker Android preview" GitHub Actions workflow
assembles an APK on every pull request (or by manual dispatch). Download the
run's artifact and extract app-debug.apk. Its APK uses the runner's debug key, so it cannot
update an existing install of the committed APK. For repeatable updates, use the
same signing key on every build (never publish it).

## Playing

1. Stop the old Termux host first (same port 8765).
2. Install the built V6 APK (ARM64 for the provided small build). Android may ask to allow installs for the
   file manager that opens it. Only sideload your own trusted build.
3. Open Train Poker, turn on the hotspot, tap Host game, then Play on this phone.
   The app serves the browser game on localhost.
4. Friends connect to the hotspot and scan the QR on the host's screen (or in the
   game lobby). It contains the table code, so friends only enter their name. On
   phones which don't expose the hotspot interface to apps, tap
   QR not working? Type the address and enter the Router/Gateway
   IP shown in a connected friend's Wi-Fi details. No guest QR uses localhost.
5. For shared-table play, open the iPad display link ending in /table in the
   iPad's browser. Select shared-table mode in the host's game controls. All
   players operate their private hands and bets on their phones. The shared
   screen displays community cards, public actions and the pot. Use the
   central display's explicit invite option to show a join QR for nearby players.
   The display is read-only; it never receives unrevealed hole cards.
6. The host app uses an ongoing foreground notification and a CPU wake lock
   while hosting. It can still be killed by forced stop or manufacturer power
   policies; keep the host charged, verify the hotspot stays active, and
   reopen the app and tap Host game to resume if it is stopped.
7. Stop hosting from the app or notification. Saved sessions are retained
   in the app's own internal storage. V6 preserves V5 saved game data when
   installed over the same application with the same signing certificate.
   A first APK installation creates a new table rather than importing the
   existing Termux state. It does not delete Termux's saved game.

No Termux, Python installation, data service or internet is needed after
installing a successfully built APK. Only the host needs the APK; iOS and
other Android phones use their normal browsers. The main game is the V6
engine, copied byte-for-byte. QR invitations, public display, hands-only
phone controls in shared-display mode, and animation/audio preferences are
served locally with no third-party web assets. The app supports private IPv4
hotspots; networks with access-point isolation can block device-to-device play.
Joining QR codes contain a non-secret table admission code, not a private player
token or recovery key. Keep the hotspot password private among friends.

## Test status and physical preflight

V6 compiled and passed local integration, game rules and browser-script tests. The V6 native QR helper was separately tested for
round-trip barcode decoding with four example addresses, and rejects invalid,
public or loopback guest IPs and malformed codes. The bridge tests cover
six clients, stop/restart, saved cards and pot, legacy settings migration,
port conflict, and corrupt state preservation.

The previous Android 35 x86_64 AOSP emulator boot attempt exceeded its
deadline in software CPU emulation without KVM. Physical hotspot/IP
discovery, Android/iPhone interoperability, and native runtime behavior
remain device-validation requirements; no claim of physical testing is made.

Run the automated suite as described in [DEVELOPMENT.md](DEVELOPMENT.md).

The included tests/test_android_emulator.py is an Android runtime harness.
WARNING: it installs the debug APK and clears Train Poker's data on the
selected emulator, then drives the native UI and runs six browser clients
and one shared-table viewer over adb forwarding. Only run on a disposable
emulator with no personal data. With exactly one Android emulator connected
to adb, run: python tests/test_android_emulator.py

Physical preflight: compile and install on at least one
arm64 Android phone, confirm the foreground notification and game server,
test six browsers and optional iPad, lock the host screen while playing,
turn mobile data off where supported, rejoin after network changes, stop and
restart to verify state restore, and force-stop/reopen to check recovery.
If another app owns port 8765, stop that app before hosting. Test QR links on
the real hotspot; devices can expose multiple candidate addresses or none.
This project targets Android API 35 with minimum API 24. The app grants
network and wake-lock permissions for hosting and requests notification
permission. No cloud server, payment, login or real-money functionality.
