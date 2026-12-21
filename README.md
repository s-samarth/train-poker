# Train Poker v7

A small offline, local multiplayer Texas Hold'em game for 2–6 friends travelling together. One Android phone hosts a private game over Wi-Fi or a hotspot, while iPhone/Android players use their web browsers. An optional iPad or other screen becomes the shared public poker table. Virtual chips only; no accounts, real-money payments, internet server, or external asset downloads.

## Install and play

1. On the host Android phone, open this repository's **Releases** page on GitHub and download `TrainPoker-v7.x.x-arm64-v8a.apk` (about 20 MB; very old phones: `armeabi-v7a`). That download is the only time anyone needs internet. Only the host installs anything; Android 7+ (API 24).
2. Open the APK and allow installs from the browser or file manager if Android asks. Coming from v6? Uninstall the old Train Poker first: v7 is signed with a different key, so Android refuses to install over it, and uninstalling clears v6's saved table. Stop any Termux server first.
3. Enable host's hotspot. Open Train Poker, tap **Host game**, then **Play on this phone** to join first and become game host.
4. Friends connect to the hotspot, scan the host's join QR or open the LAN link. Enter a name. If the app cannot detect the hotspot IP, ask one friend to open Wi-Fi details and use Router/Gateway IPv4 in **Use router address manually**. Never use localhost on another phone.
5. Choose Standard or Casual rules under Table settings before dealing. Timer is off by default. Deal when at least two connected players are ready.
6. Optional: host enables **Shared table mode** in Table display. On iPad, open the LAN game address ending in /table. The iPad becomes the table: shuffle and deal, pucks, face-down board turned street by street, chips that fly and stack, folds in the muck. Each phone holds the private hand: peek by the corner, tap or type chips, flick to bet, double-tap to check, swipe up then tap Fold to fold, with haptics on Android. A player can tick **Show the table on my phone** (off by default). Host can switch back during play if the center device disappears.
7. A physical preflight is strongly recommended: disable mobile data while holding hotspot on, play a hand, refresh a phone, and stop/reopen the game. Avoid locked-down Wi-Fi with client isolation. Play while connected to a trusted private hotspot.

## Build from source

- JDK 17, Gradle 8.9, Android SDK 35/platform tools/build-tools 35.0.0, Python 3.11.
- From the repository root: `python scripts/sync_engine.py --check`, then `gradle --no-daemon -PpokerAbis=arm64-v8a :app:assembleDebug`. Set `TRAIN_POKER_BUILD_PYTHON` if `python3.11` is not on PATH.
- Output: `app/build/outputs/apk/debug/app-debug.apk`. Dependencies download on the first build only. Android Studio with Gradle 8.9 also works.
- Standalone Termux alternative: `python train_poker.py`. Use the host's actual LAN IPv4 plus port 8765. See [docs/TERMUX_SETUP.txt](docs/TERMUX_SETUP.txt).
- GitHub Actions builds a preview APK on every pull request, and release APKs for every `v*` tag (see [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md#releasing-v7-onwards)). A debug APK rebuilt with a different signing key cannot update the existing installation in place; never commit signing keys.
- Full details: [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

## Repository layout

- `train_poker.py`: canonical Python engine, HTTP server, QR encoder, player and shared table HTML/CSS/JS; standard library only.
- `app/`: Android service, LAN address/QR/share UI, embedded Python adapter, identical engine copy, Gradle configuration, manifest and icon.
- `scripts/sync_engine.py`: verify or refresh the Android engine copy.
- `tests/`: engine, HTTP, browser-script, QR round-trip, Android bridge, and optional emulator harness.
- `docs/`: product, user flows, rules, architecture, API, data model, decisions, build log, test report. Start at [docs/README.md](docs/README.md).
- `releases/`: the old v6 ARM64 APK and checksum, kept for history. v7 onwards ships on GitHub Releases, built by `.github/workflows/release.yml`.
- `AGENTS.md`: rules for AI-assisted changes and which doc to read before touching each area.

## Verification

```sh
python scripts/sync_engine.py --check
PYTHONPATH=. python tests/test_train_poker.py
node tests/test_browser_flow.cjs
PYTHONPATH=app/src/main/python python tests/test_android_bridge.py
PYTHONPATH=. python tests/test_v6_qr.py
```

QR decoding requires the ZXing 3.5.3 JAR and JDK; set ZXING_JAR if Gradle's cache is elsewhere. The live-device emulator harness is destructive to the selected emulator's Train Poker app data; only run on a disposable emulator. [docs/TEST_REPORT.md](docs/TEST_REPORT.md) separates automated verification from real phone testing. v6 and v7 have not been tested on a physical Android phone, iPhone or iPad.

## Security and fair play

Trusted local network only. Game server uses HTTP; a network observer or malicious host can intercept/inspect state. Do not use public Wi-Fi or real money. The table display never gets unrevealed hole cards or seat recovery keys; player identity is bound to random token. The shared mode controls normal player UI, not access to public community cards via the read-only table URL. Public QR invitations intentionally expose only the lobby code, not player credentials. Keep hotspot password private. See [docs/GAME_RULES.md](docs/GAME_RULES.md) and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
