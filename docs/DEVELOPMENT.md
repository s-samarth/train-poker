# Development

## Making a change

1. Read the doc for the area in the [AGENTS.md](../AGENTS.md) routing table.
2. Edit the root `train_poker.py` (never the Android copy), then run
   `python scripts/sync_engine.py` to copy it into `app/src/main/python/`.
3. Run the test suite below. Add a regression test for any behaviour change.
4. Update the affected docs, and [BUILD_LOG.md](BUILD_LOG.md) if you hit a new failure mode.
5. Open a PR; CI runs the same checks and builds a preview APK.

## Tests

| Command | Covers | Needs |
|---|---|---|
| `PYTHONPATH=. python tests/test_train_poker.py` | 19 engine + live HTTP tests, including 1,500 randomized chip-conservation hands | Python 3 |
| `node tests/test_browser_flow.cjs` | Real phone/table JavaScript in 6 simulated phones + 1 display over HTTP | Node 18+, `python` on PATH |
| `node tests/test_phone_fit.cjs` | Real browser at six phone sizes, with and without an iPad: nothing scrolls, is off screen, cut off or too small during a whole hand. `SHOTS=dir` saves screenshots | Playwright (`npm i playwright-core` outside the repo plus `NODE_PATH`), `CHROME=/path` |
| `PYTHONPATH=app/src/main/python python tests/test_android_bridge.py` | Android adapter: lifecycle, restart, V5 migration, port conflict, corrupt state | Python 3 |
| `PYTHONPATH=. python tests/test_v6_qr.py` | Invite validation; 210 QR rasterisations decoded with ZXing | JDK + `ZXING_JAR` (decode skips without it) |
| `python scripts/sync_engine.py --check` | Engine copies are byte-identical | |
| `tests/VerifyJoinQr.java` | Native `JoinInvite` URLs, QR round-trip, invalid IP/code rejection | JDK + ZXing jar |
| `tests/VerifyUpdate.java` | Version order, file choice, checksum rule, hotspot address choice | JDK |
| `python tests/test_android_update.py` | The in-app update on real Android: quiet without files, damaged and wrong-key files refused, Later, update in place, saved game kept | adb + one **disposable** emulator, two builds (below) |
| `python tests/test_android_emulator.py` | Native app + six browsers against the real APK | adb + one **disposable** emulator (it clears app data) |

Getting the ZXing jar without Gradle (check the SHA-1 against Maven Central's `.sha1` file):

```sh
curl -LO https://repo1.maven.org/maven2/com/google/zxing/core/3.5.3/core-3.5.3.jar
export ZXING_JAR=$PWD/core-3.5.3.jar
javac -d /tmp/jq -cp $ZXING_JAR app/src/main/java/com/trainpoker/host/JoinInvite.java tests/VerifyJoinQr.java
java -cp /tmp/jq:$ZXING_JAR com.trainpoker.host.VerifyJoinQr
```

The updater test needs an "old" and a "new" app that ask a local server instead of GitHub:

```sh
B="gradle --no-daemon -PpokerAbis=x86_64 -PpokerUpdateApi=http://10.0.2.2:9000/latest"
$B -PpokerVersionCode=5 -PpokerVersionName=7.9.0 :app:assembleDebug && cp app/build/outputs/apk/debug/app-debug.apk /tmp/old.apk
$B :app:assembleDebug && cp app/build/outputs/apk/debug/app-debug.apk /tmp/new.apk
OLD_APK=/tmp/old.apk NEW_APK=/tmp/new.apk python tests/test_android_update.py   # SLOW=3 without KVM
javac -d /tmp/vu app/src/main/java/com/trainpoker/host/{Release,LanAddresses}.java tests/VerifyUpdate.java && java -cp /tmp/vu com.trainpoker.host.VerifyUpdate
```

## Building the APK

Requirements: JDK 17, Gradle 8.9, Android SDK platform 35 and build-tools
35.0.0, Python 3.11 (Chaquopy build Python; set `TRAIN_POKER_BUILD_PYTHON` if
`python3.11` isn't on PATH).

```sh
python scripts/sync_engine.py --check
gradle --no-daemon -PpokerAbis=arm64-v8a :app:assembleDebug   # small ARM64-only build
gradle --no-daemon :app:assembleDebug                          # arm64-v8a, armeabi-v7a, x86_64
```

Output: `app/build/outputs/apk/debug/app-debug.apk`. Version lives in
`app/build.gradle` (`versionCode`, `versionName`).

## CI

`.github/workflows/build-android.yml` ("Train Poker Android preview") runs on
pull requests, pushes to `main` and manual dispatch: engine sync check, bridge
tests, engine tests, browser flow, update decisions, the no-scroll check in Chrome,
Gradle debug build, QR decode, then uploads the APK as an artifact. A second job boots an
Android 14 emulator, runs the in-app update test and then a six-phone game against the app. A CI-built APK is signed with the runner's debug key, so
it cannot update an install of the committed release APK (BUILD_LOG FM#5).

## Releasing (v8 onwards)

1. Bump **both** `pokerVersionCode` and `pokerVersionName` defaults in
   `app/build.gradle` (8.0.0 / 6 → 8.0.1 / 7); merge to `main`.
2. Publish a GitHub release from `main` with the tag `v` + that version (`v8.0.1`).
   Or push the tag, or run the workflow by hand.
3. `.github/workflows/release.yml` ("Train Poker release APK") stops if the signing
   key is missing or the tag and `versionName` differ. Then it runs the tests, builds
   one APK per ABI, verifies signature and ABI, and attaches
   `TrainPoker-<tag>-<abi>.apk`, `SHA256SUMS` and `SIGNATURE.txt`.
4. Phones with version 8 or newer offer the update the next time the app is opened
   with internet. They need the file names and `SHA256SUMS` exactly as above.
5. Update [TEST_REPORT.md](TEST_REPORT.md) with what was and wasn't verified.

### Signing key (once)

Android installs an update over an app only if both carry the same signature. On your
own computer, with [GitHub CLI](https://cli.github.com) signed in:

```sh
bash scripts/setup_signing.sh
```

It makes the key in `~/train-poker-signing-key`, saves it as the encrypted repository
secrets `TP_KEYSTORE_B64` and `TP_KEYSTORE_PASSWORD`, and never replaces an existing
key. Back that folder up. GitHub signs every release from then on; players never see a
key. If both the folder and the secret are lost, everyone uninstalls once more.
(`TP_KEY_ALIAS` and `TP_KEY_PASSWORD` are optional, for a key made another way.)

The v6 APK in `releases/` is kept for history (DECISIONS D12, D16).
