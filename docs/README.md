# Documentation index

Public documentation for Train Poker. Strategy, personas and plans belong in a
separate private repo cloned into a gitignored `private/` folder; links to it
are marked *(private)*. That repo does not exist yet.

## Product (what it is and how people use it)

| Doc | What |
|---|---|
| [PRODUCT.md](PRODUCT.md) | Problem, requirements, non-goals, release acceptance |
| [USER_FLOWS.md](USER_FLOWS.md) | Host, guest, shared-table, reconnect and reset flows, step by step |
| [DESIGN_SYSTEM.md](DESIGN_SYSTEM.md) | Screens (phone, center display), visual language, motion and audio |
| [GAME_RULES.md](GAME_RULES.md) | Hold'em rules as implemented, table settings, host powers, edge cases |

## Guides (installing and playing)

| Doc | What |
|---|---|
| [../README.md](../README.md) | Install the APK and play; build from source |
| [OFFLINE_NETWORKING.md](OFFLINE_NETWORKING.md) | Hotspot setup and troubleshooting when phones can't connect |
| [TERMUX_SETUP.txt](TERMUX_SETUP.txt) | Plain-text handout for hosting without the APK (Termux) |

## Engineering (how it's built)

| Doc | What |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | Components, file map, runtime, concurrency, security limits |
| [API.md](API.md) | HTTP endpoints, action kinds, snapshots, invite/QR |
| [DATA_MODEL.md](DATA_MODEL.md) | `Table` and player fields, state file, migration on load |
| [ANDROID.md](ANDROID.md) | Android host app: build, behaviour, physical preflight |
| [DEVELOPMENT.md](DEVELOPMENT.md) | Tests, engine sync, CI, building and releasing the APK |

## The why

| Doc | What |
|---|---|
| [DECISIONS.md](DECISIONS.md) | Key decisions with the alternatives rejected |
| [BUILD_LOG.md](BUILD_LOG.md) | Build history and every known failure mode |
| [TEST_REPORT.md](TEST_REPORT.md) | v6 and v7 validation reports and device checklist |

**Reading order:** new player → [README](../README.md) → [USER_FLOWS](USER_FLOWS.md).
New contributor → [AGENTS.md](../AGENTS.md) → [ARCHITECTURE](ARCHITECTURE.md) →
[DECISIONS](DECISIONS.md) → [DEVELOPMENT](DEVELOPMENT.md).
