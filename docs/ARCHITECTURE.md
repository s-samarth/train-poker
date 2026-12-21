# Technical architecture
## Runtime
Android MainActivity launches a foreground HostService; embedded Chaquopy Python starts a threaded HTTP server via engine_bridge. It holds CPU wake lock while hosting; Android power policies may still stop it. The Android host and all clients use local HTTP. No Internet backend, CDN, lobby server, WebSocket dependency or installation needed on guests. Standalone Python uses the same server.

The engine owns deck, dealer, phase, turn, wagers, stack, min increment, result, logs, settings and seat tokens. A reentrant global lock protects reads/mutations. Actions carry token and revision; stale/duplicate requests are rejected; mutation rollback restores prior state on errors. Server snapshots on polling (phones 700 ms, shared table 500 ms) provide synchronized state. Ticker handles timeout and reconnect pause. Persistence writes JSON with temporary file + atomic replace, with state outside APK in app-private storage. Legacy settings merge defaults without destroying existing balances.

## HTTP contract
- GET / — embedded phone UI; optional ?code=ABCD prefills join. GET /table — shared read-only UI.
- POST /join — name, table code and local random nonce; returns token and own snapshot. POST /recover — code and secret recovery key.
- GET /state?token=... — seat-specific state including own cards, legal actions, public board, audit history. Others are XX until a legitimate contested showdown.
- GET /table/state — sanitized public state, public seats, board, current turn, phase, result, confirmed events. Does not return tokens, secret recovery, deck, legal actions or join code. Folded hands stay hidden.
- POST /action — token, revision, kind and relevant parameters. Server authorizes game/host effects. display sets host-owned sharedTable flag (no effect on betting).
- GET /invite and /invite.svg — local join link/QR only when host enabled shared mode and a player is seated. Validates private IPv4 and correct port; explicit invitation code is public on trusted LAN in this mode. Native QR works independently and contains code.
- All responses no-store. QR generator is offline Model 2 version 3-L; Android native uses ZXing. State event IDs monotonic, session/hand used for animation dedup; latest event only so slow polling may miss intermediate cosmetic animations, never game actions.

## Deployment and limitations
Local HTTP does not protect against malicious clients with packet sniffing, hostile host inspection or rooting. Treat as friendly private play. Do not expose port to internet. Wi-Fi hotspot must permit LAN traffic; OS-specific behavior varies, especially background service/power saving. Host app is single point of failure but persisted game can resume. Phones do not require installation. Public board remains intentionally accessible via /table even when not rendered in shared mode on phone.
