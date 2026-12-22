# Train Poker v8

A small offline, local multiplayer Texas Hold'em game for 2–6 friends travelling together. One Android phone hosts a private game over its hotspot; everyone else plays in their phone's browser. An optional iPad becomes the shared poker table. Virtual chips only; no accounts, real-money payments or internet server.

## Install and play

1. On the host Android phone (Android 7+), open this repository's **Releases** page and download `TrainPoker-v8.x.x-arm64-v8a.apk` (about 20 MB; very old phones: `armeabi-v7a`). Open it and allow installs from your browser if asked. Have version 7 or older? Uninstall it first, just this once.
2. Open Train Poker: **1. Turn on your hotspot**, **2. Host game**, then **Play on this phone** and enter your name.
3. Friends join the hotspot and scan the QR on the host's screen. Name, done. No app, no account.
4. iPad on the table? Open the same address with `/table` added, and set **iPad in the middle: Yes** in the lobby. Phones then show only your own cards and chips.
5. Host taps **Start game**. On your turn the top bar turns gold and says what it costs to call. Hold **Hold to peek** to see your cards, then Fold, Call or Raise, or tap chips and flick them up.

**Updates:** open the app with internet on. If there is a newer version it offers to install it over the old one; your saved game stays.

QR not opening? See [docs/OFFLINE_NETWORKING.md](docs/OFFLINE_NETWORKING.md). Try one hand at home with mobile data off before a trip.

## Build from source

- JDK 17, Gradle 8.9, Android SDK 35/platform tools/build-tools 35.0.0, Python 3.11.
- From the repository root: `python scripts/sync_engine.py --check`, then `gradle --no-daemon -PpokerAbis=arm64-v8a :app:assembleDebug`. Set `TRAIN_POKER_BUILD_PYTHON` if `python3.11` is not on PATH.
- Output: `app/build/outputs/apk/debug/app-debug.apk`. Dependencies download on the first build only. Android Studio with Gradle 8.9 also works.
- Standalone Termux alternative: `python train_poker.py`. Use the host's actual LAN IPv4 plus port 8765. See [docs/TERMUX_SETUP.txt](docs/TERMUX_SETUP.txt).
- GitHub Actions builds a preview APK on every pull request, and release APKs for every `v*` tag (see [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md#releasing-v8-onwards)). A debug APK rebuilt with a different signing key cannot update the existing installation in place; never commit signing keys.
- Full details: [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

## Repository layout

- `train_poker.py`: canonical Python engine, HTTP server, QR encoder, player and shared table HTML/CSS/JS; standard library only.
- `app/`: Android service, LAN address/QR/share UI, embedded Python adapter, identical engine copy, Gradle configuration, manifest and icon.
- `scripts/`: `sync_engine.py` (verify or refresh the Android engine copy), `setup_signing.sh` (one-time release key).
- `tests/`: engine, HTTP, browser-script, no-scroll phone screens, QR round-trip, Android bridge, in-app update and emulator harness.
- `docs/`: product, user flows, rules, architecture, API, data model, decisions, build log, test report. Start at [docs/README.md](docs/README.md).
- `releases/`: the old v6 ARM64 APK and checksum, kept for history. v7 onwards ships on GitHub Releases, built by `.github/workflows/release.yml`.
- `AGENTS.md`: rules for AI-assisted changes and which doc to read before touching each area.

## Verification

```sh
python scripts/sync_engine.py --check
PYTHONPATH=. python tests/test_train_poker.py
node tests/test_browser_flow.cjs
node tests/test_phone_fit.cjs   # needs Playwright
PYTHONPATH=app/src/main/python python tests/test_android_bridge.py
PYTHONPATH=. python tests/test_v6_qr.py
```

QR decoding requires the ZXing 3.5.3 JAR and JDK; set ZXING_JAR if Gradle's cache is elsewhere. The live-device emulator harness is destructive to the selected emulator's Train Poker app data; only run on a disposable emulator. [docs/TEST_REPORT.md](docs/TEST_REPORT.md) separates automated verification from real phone testing. No version has a recorded test on a physical Android phone, iPhone or iPad.

## Security and fair play

Trusted local network only. Game server uses HTTP; a network observer or malicious host can intercept/inspect state. Do not use public Wi-Fi or real money. The table display never gets unrevealed hole cards or seat recovery keys; player identity is bound to random token. The shared mode controls normal player UI, not access to public community cards via the read-only table URL. Public QR invitations intentionally expose only the lobby code, not player credentials. Keep hotspot password private. See [docs/GAME_RULES.md](docs/GAME_RULES.md) and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
