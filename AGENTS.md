# Contributor instructions
- Keep the offline-first, 2–6 friends, virtual-chip-only experience. Do not add network/CDN dependencies, payments, online accounts, ads, or arbitrary feature creep.
- The root train_poker.py is authoritative. After changes run python scripts/sync_engine.py, then --check. Android Python adapter must retain old state and not wipe corrupt files automatically.
- Force shared-table mode on the player UI through host-owned settings; never show public seats or board in that mode. Keep private cards covered by default, auto-cover on blur/background/fold/new hand, explicit toggle and hold-to-peek; never publish unrevealed hole cards or private seat credentials.
- Server is authoritative: validation, revision checks, turn legality, min raises, side pots, split pots, chip conservation, reset votes, reconnect grace, state persistence. Do not alter rules without product approval and regression tests.
- Keep actions fast, animations short and nonblocking. Respect reduced motion and optional muted-by-default audio. Never animate stale/reconnected snapshots as new events.
- Test changes with Python engine/API, Node six-client browser scripts, QR decode and Android bridge; verify APK build/signature/ABI. Do not claim physical-device testing if not actually done.
- Do not include secrets, signing keys, personal state, build tool caches, or SDK archives in commits.
