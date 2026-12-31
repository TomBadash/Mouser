#!/bin/bash
# Load Mouser's macOS signing certificate into a temporary keychain on a
# GitHub runner, and hand its fingerprint to the next step.
#
# Needs MACOS_SIGNING_PFX (the .pfx file as base64) and
# MACOS_SIGNING_PFX_PASSWORD. Without them the app is signed ad-hoc, as before.
set -euo pipefail

if [[ -z "${MACOS_SIGNING_PFX:-}" ]]; then
  echo "::warning::No macOS signing certificate. The app will be signed ad-hoc."
  exit 0
fi

work_dir="$(mktemp -d)"
trap 'rm -rf "$work_dir"' EXIT
pfx="$work_dir/cert.pfx"
keychain="$RUNNER_TEMP/mouser-signing.keychain-db"
keychain_password="$(uuidgen)"

printf '%s' "$MACOS_SIGNING_PFX" | base64 --decode > "$pfx"

security create-keychain -p "$keychain_password" "$keychain"
security set-keychain-settings -lut 3600 "$keychain"
security unlock-keychain -p "$keychain_password" "$keychain"
security import "$pfx" -k "$keychain" -f pkcs12 \
  -P "$MACOS_SIGNING_PFX_PASSWORD" -T /usr/bin/codesign
security set-key-partition-list -S apple-tool:,apple: \
  -s -k "$keychain_password" "$keychain" > /dev/null
security list-keychains -d user -s "$keychain" login.keychain-db

# The certificate is our own, so macOS does not list it as trusted. codesign
# accepts it by fingerprint all the same.
identity="$(security find-identity -p codesigning "$keychain" \
  | awk '$2 ~ /^[0-9A-F]+$/ && length($2) == 40 { print $2; exit }')"
if [[ -z "$identity" ]]; then
  echo "::error::The macOS signing certificate has no usable code signing key."
  exit 1
fi
echo "MOUSER_SIGN_IDENTITY=$identity" >> "$GITHUB_ENV"
echo "Loaded the macOS signing certificate."
