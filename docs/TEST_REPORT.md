# V6 validation report
- PASS 17 Python engine and live HTTP regression tests; includes 1,500 randomized chip-conservation hands and both rule modes, side pots, ties, timer, reset, ledger, concurrent revisions, reconnection, permissions, shared-table flag/mid-hand invariants, invite host validation and all-in actions.
- PASS Node browser-script integration: six simulated isolated player DOMs and one public display with real HTTP requests, full hands, mode change, chip controls, leave/return, kick/restore, host transfer, reset, refresh, privacy, private peek/auto-cover, QR prefill, shared-mode DOM suppression and fallback, action announcements.
- PASS 2 QR tests, including 210 rasterized local join QR cases decoded using ZXing; native JoinInvite tested separately with four round trips and invalid IP/code rejection.
- PASS 4 Android bridge tests (live HTTP, six-player lifecycle, stop/restart, V5 migration, port conflict, corrupt state).
- PASS Android Gradle 8.9 build (ARM64), signed APK, 16 KiB zip alignment check; v6.0, versionCode 2, minSdk 24, target 35, app ID com.trainpoker.host. V5/V6 debug signing certificate SHA-256 d01a40da56ba853f17b9293eefe613ec2f7ac5dc13cb4e30efbc357805500a6d.
- NOT VERIFIED on physical Android, iPhone or iPad. Existing API35 software emulator did not boot within deadline; no KVM. Browser DOM simulation does not prove native browser rendering, touch behavior, sound support or actual hotspot connectivity. Test on the group's real devices before full sign-off.

## Device checklist
Install APK over V5, confirm preserved data. Host hotspot and join six browsers; add iPad. Deal; verify turn and actions, hold/cover and toggle, shared screen only public board, all-in and side-pot payouts, QR, optional audio, disconnect/rejoin, screen rotation, host lock/background, turn timer off/on, mode fallback, admin reset, service restart, data off while hotspot remains on. Use virtual chips only.

## Re-verification at repository import (2026-12-21)

Run in a Linux cloud container (Python 3.13, Node 22, OpenJDK), not on a phone.

- PASS 17 engine + HTTP tests; PASS browser-script flow; PASS 4 Android bridge tests.
- PASS 2 QR tests with the ZXing decode active (ZXing core 3.5.3 from Maven Central, SHA-1 verified).
- PASS `tests/VerifyJoinQr.java`: four native invite round trips, invalid IPs and codes rejected.
- PASS engine copies identical; `releases/SHA256SUMS` matches the APK; APK contains only `lib/arm64-v8a`.
- PASS APK v2 signing certificate SHA-256 is `d01a40da…500a6d`, matching the V5/V6 certificate above (read from the APK Signing Block; full `apksigner verify` not run).
- NOT RUN: Gradle/APK build (no Android SDK in the container), emulator harness, physical devices.

## v7 verification (2026-12-21)

Run in a Linux cloud container (Python 3.13, Node 22, headless Chromium via Playwright).

- PASS 18 engine + HTTP tests (new: host seat reorder between hands, dealer kept,
  chips conserved, rejected mid-hand and for non-hosts; events carry `street`).
- PASS browser-script flow, now also: `/fx/table.js` and `/fx/phone.js` served as
  JavaScript and compile; per-phone table opt-in shows the board on that phone
  only; call/raise guidance text in the action panel.
- PASS 4 Android bridge tests; engine copies identical.
- PASS (manual, headless Chromium, 6 phones at 390x844 + iPad at 1180x820, local
  server): lobby, shuffle, deal, blinds, Call pill + flick throw, too-small raise
  refused with the hint, raise, flop/turn/river flips, double-tap knock check,
  swipe fold to muck, showdown and payout banner, 6-seat layout, corner peek.
  No page errors. Mouse and touch events were synthesized; this is not a real
  touchscreen.
- NOT VERIFIED: haptics (no vibration hardware), sound output (no audio
  device), real touch feel, frame rate on a real iPad or
  low-end phone, Safari/WebKit rendering.
- The release APKs are built by CI (`release.yml`); their build result, ABI and
  signature are in the release's workflow run and `SIGNATURE.txt`. No Gradle
  build in this container (no Android SDK).
- NOT VERIFIED on physical Android, iPhone or iPad.

## v7.1 verification (2026-12-21)

- PASS 19 engine + HTTP tests (new: next dealer may deal; others and in-hand
  starts rejected; dealer index follows the button; chips conserved).
- PASS browser-script flow, now also: play screen on every dealt phone, Menu
  and Back to game, two-tap Fold beside the cards (first tap sends nothing),
  results screen after the hand, dealer prompt for the right player only.
- PASS bridge tests; engine copies identical.
- PASS (manual, headless Chromium, 6 phones 390x844 + iPad 1180x820): shared
  mode play screen, armed Fold then fold, a full hand, results screen with the
  dealer box, and the dealer's own **Deal the cards** starting hand 2 with the
  button on that player. No page errors.
- NOT VERIFIED: vibration on the dealer prompt, real devices.

## v7.2 verification (2026-12-21)

- PASS all suites (19 engine, browser flow, bridge, engine sync).
- PASS (headless Chromium, emulated Pixel 7, CDP touch events): page scrolls
  from empty felt, the rack area and the turn bar; touches on cards and on a
  stacked bet do not scroll; swiping the cards up arms Fold without folding;
  tapping Fold then folds. No page errors. Not verified on a real phone.

## v8.0 verification (2026-12-22)

Run in a Linux cloud container (headless Chromium, Android 11 emulator without
hardware acceleration) and in GitHub Actions. No physical device.

- PASS the poker engine (`class Table`) is identical to v7.2 when compared as parsed code.
- PASS 19 engine + HTTP tests, 4 bridge tests, 2 QR tests, engine copies identical,
  `VerifyJoinQr`, `VerifyUpdate` (version order, file choice, checksum rule, hotspot address).
- PASS browser-script flow, now also: menu, number pad, throw wording, invite for seated
  players only, a stale tap resent safely and refused when the table really changed.
- PASS `test_phone_fit.cjs`: lobby, hand, raise sheet, stacked chips, flop and result fit
  375x553, 360x620, 390x664, 412x730, 430x760 and 740x340, with and without an iPad.
- PASS `setup_signing.sh` against a stand-in for GitHub: Java and `apksigner` accept the
  key, a second run keeps it, a missing backup is not replaced.
- PASS in-app update on an Android 11 emulator (`test_android_update.py`): silent while a
  release has no files, damaged file refused, wrong signing key refused with the reason,
  **Later**, then 7.9.0 to 8.0.0 in place with the saved table kept. Hosting, table code
  and QR address worked in the same run. The `update` CI job repeats both on Android 14.
- PASS six simulated phones and a table display play a full game against the installed app
  over adb (`test_android_emulator.py`), with stop, restart, screen off and force-stop
  keeping the same table. First real run: earlier versions of this harness tested a server
  on the computer instead (BUILD_LOG FM#19).
- PASS a tap right after a flick: 0 of 46 lost (15 of 17 before the fix, BUILD_LOG FM#18).
- NOT VERIFIED: a physical Android phone, iPhone or iPad; the update from the real GitHub
  release with the real key (first possible with the release after v8.0.0); phone makers'
  own install screens; hotspot address choice on real hotspots.
