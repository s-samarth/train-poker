#!/usr/bin/env bash
# One-time setup of the app's signing key. Run it once, on your own computer:
#
#   bash scripts/setup_signing.sh
#
# Android installs an update over an old app only if both were signed with the same key. This makes that
# key, stores it in GitHub's encrypted secrets so releases are signed automatically, and leaves you one
# backup file. Players never see or need any of it. The key is never printed or put in the repository.
set -euo pipefail
REPO="${TRAIN_POKER_REPO:-s-samarth/train-poker}"
OUT="${TRAIN_POKER_KEY_DIR:-$HOME/train-poker-signing-key}"
ALIAS=trainpoker

say() { printf '%s\n' "$*"; }
need() { command -v "$1" >/dev/null || { say "Please install $1 first: $2"; exit 1; }; }
need openssl "https://www.openssl.org"
need gh "https://cli.github.com (then run: gh auth login)"
gh auth status >/dev/null 2>&1 || { say "Sign in to GitHub first: gh auth login"; exit 1; }

if [ -e "$OUT/trainpoker.p12" ]; then
  # Never replace an existing key: every installed app would stop updating.
  say "Using the key you already have in $OUT."
elif gh secret list --repo "$REPO" | grep -q '^TP_KEYSTORE_B64'; then
  say "GitHub already has a signing key for $REPO, but $OUT/trainpoker.p12 is not on this computer."
  say "Nothing changed. Releases keep working. Put your backup in $OUT if you want this script to use it."
  exit 0
else
  umask 077; mkdir -p "$OUT"; work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
  openssl rand -hex 24 > "$OUT/password.txt"
  # The certificate must outlive the app: 30 years.
  openssl req -x509 -newkey rsa:3072 -sha256 -days 10950 -nodes -subj "/CN=Train Poker" \
    -keyout "$work/key.pem" -out "$work/cert.pem" 2>/dev/null
  # These ciphers are readable by every OpenSSL, LibreSSL (macOS) and Java 17.
  openssl pkcs12 -export -name "$ALIAS" -inkey "$work/key.pem" -in "$work/cert.pem" \
    -keypbe PBE-SHA1-3DES -certpbe PBE-SHA1-3DES -macalg sha1 \
    -passout "file:$OUT/password.txt" -out "$OUT/trainpoker.p12"
  say "Made a new signing key in $OUT."
fi

base64 < "$OUT/trainpoker.p12" | tr -d '\n' | gh secret set TP_KEYSTORE_B64 --repo "$REPO"
tr -d '\n' < "$OUT/password.txt" | gh secret set TP_KEYSTORE_PASSWORD --repo "$REPO"

say ""
say "Done. Every release from now on is signed with this key."
say "BACK UP THIS FOLDER (iCloud, Google Drive or a password manager): $OUT"
say "If it is lost and the GitHub secret is deleted, everyone has to uninstall and reinstall once."
