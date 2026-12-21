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
| `PYTHONPATH=. python tests/test_train_poker.py` | 18 engine + live HTTP tests, including 1,500 randomized chip-conservation hands | Python 3 |
| `node tests/test_browser_flow.cjs` | Real phone/table JavaScript in 6 simulated phones + 1 display over HTTP | Node 18+, `python` on PATH |
| `PYTHONPATH=app/src/main/python python tests/test_android_bridge.py` | Android adapter: lifecycle, restart, V5 migration, port conflict, corrupt state | Python 3 |
| `PYTHONPATH=. python tests/test_v6_qr.py` | Invite validation; 210 QR rasterisations decoded with ZXing | JDK + `ZXING_JAR` (decode skips without it) |
| `python scripts/sync_engine.py --check` | Engine copies are byte-identical | |
| `tests/VerifyJoinQr.java` | Native `JoinInvite` URLs, QR round-trip, invalid IP/code rejection | JDK + ZXing jar |
| `python tests/test_android_emulator.py` | Native app + six browsers against the real APK | adb + one **disposable** emulator (it clears app data) |

Getting the ZXing jar without Gradle (check the SHA-1 against Maven Central's `.sha1` file):

```sh
curl -LO https://repo1.maven.org/maven2/com/google/zxing/core/3.5.3/core-3.5.3.jar
export ZXING_JAR=$PWD/core-3.5.3.jar
javac -d /tmp/jq -cp $ZXING_JAR app/src/main/java/com/trainpoker/host/JoinInvite.java tests/VerifyJoinQr.java
java -cp /tmp/jq:$ZXING_JAR com.trainpoker.host.VerifyJoinQr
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
tests, engine tests, browser flow, Gradle debug build, QR decode, then uploads
the APK as an artifact. A CI-built APK is signed with the runner's debug key, so
it cannot update an install of the committed release APK (BUILD_LOG FM#5).

## Releasing (v7 onwards)

1. Bump `versionCode` and `versionName` in `app/build.gradle`; merge to `main`.
2. Tag `main` and push the tag: `git tag v7.0.1 && git push origin v7.0.1`
   (or publish a release in the GitHub UI, or run the workflow by hand).
3. `.github/workflows/release.yml` ("Train Poker release APK") runs the tests,
   builds `assembleRelease` once per ABI (`arm64-v8a`, `armeabi-v7a`), verifies
   signature and ABI, and attaches `TrainPoker-<tag>-<abi>.apk`, `SHA256SUMS`
   and `SIGNATURE.txt` to the release, with install notes.
4. Update [TEST_REPORT.md](TEST_REPORT.md) with what was and wasn't verified.

**Signing.** Add four repository secrets once (Settings → Secrets and variables
→ Actions) so every release uses the same key and updates install in place:

```sh
keytool -genkeypair -v -keystore trainpoker.jks -alias trainpoker \
  -keyalg RSA -keysize 4096 -validity 10000
base64 -w0 trainpoker.jks   # macOS: base64 -i trainpoker.jks
```

`TP_KEYSTORE_B64` (that base64 text), `TP_KEYSTORE_PASSWORD`, `TP_KEY_ALIAS`
(`trainpoker`), `TP_KEY_PASSWORD`. Keep `trainpoker.jks` backed up outside the
repo: losing it means every player must uninstall to update. Without the
secrets the workflow signs with a throwaway key and says so in the notes.

The v6 APK in `releases/` is kept for history (DECISIONS D12, D16).
