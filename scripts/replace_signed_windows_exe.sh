#!/bin/bash
# Put each signed Mouser.exe back in its zip (release workflow, Windows runner).
#
# Reads unsigned/<name>/Mouser.exe and signed/<name>/Mouser.exe, and updates
# <name>.zip in the current folder.
set -euo pipefail

for name in Mouser-Windows Mouser-Windows-arm64; do
  signed="signed/$name/Mouser.exe"
  [[ -f "$signed" ]] || { echo "::error::No signed file came back for $name"; exit 1; }

  # The test certificate is not trusted, so check that a signature is there and
  # matches the file, not that Windows trusts it.
  SIGNED_FILE="$signed" pwsh -NoProfile -Command '
    $s = Get-AuthenticodeSignature $env:SIGNED_FILE
    Write-Host ("{0}: {1}, {2}" -f $env:SIGNED_FILE, $s.Status, $s.SignerCertificate.Subject)
    if (-not $s.SignerCertificate -or $s.Status -in "NotSigned", "HashMismatch") { exit 1 }
  ' || { echo "::error::$signed has no valid signature"; exit 1; }

  work="$(mktemp -d)"
  mkdir "$work/Mouser"
  cp "$signed" "$work/Mouser/Mouser.exe"
  zip="$PWD/$name.zip"
  before="$(7z l -ba "$zip" | wc -l)"
  (cd "$work" && 7z u "$(cygpath -w "$zip")" Mouser/Mouser.exe > /dev/null)
  after="$(7z l -ba "$zip" | wc -l)"
  [[ "$before" == "$after" ]] || { echo "::error::$name.zip changed shape"; exit 1; }

  7z e -y "$zip" "-o$work/check" Mouser/Mouser.exe > /dev/null
  cmp "$signed" "$work/check/Mouser.exe"
  rm -rf "$work"
done
