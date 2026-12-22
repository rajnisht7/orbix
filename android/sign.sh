#!/usr/bin/env bash
set -euo pipefail
: "${ORBIX_KEYSTORE:?Missing release keystore path}" "${ORBIX_ALIAS:?Missing alias}"
: "${ORBIX_STORE_PASSWORD:?Missing store password}" "${ORBIX_KEY_PASSWORD:?Missing key password}"
: "${ORBIX_CERT_SHA256:?Missing expected signing certificate SHA-256}"
tools=${BUILD_TOOLS:-${ANDROID_HOME:?}/build-tools/35.0.0}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
"$tools/apksigner" sign --ks "$ORBIX_KEYSTORE" --ks-key-alias "$ORBIX_ALIAS" \
    --ks-pass env:ORBIX_STORE_PASSWORD --key-pass env:ORBIX_KEY_PASSWORD \
    --out "$tmp/signed.apk" "$1"
info=$("$tools/apksigner" verify --verbose --print-certs "$tmp/signed.apk")
actual=$(awk '/^Signer #1 certificate SHA-256 digest: / {print $NF}' <<<"$info")
expected=${ORBIX_CERT_SHA256//:/}
if [[ ! $actual =~ ^[0-9a-f]{64}$ || $actual != "${expected,,}" ]] || grep -qi 'CN=.*Debug' <<<"$info"; then
    echo "Unexpected signing certificate or debug key" >&2
    exit 1
fi
"$tools/zipalign" -c -p 4 "$tmp/signed.apk"
echo "Verified signing certificate $actual"
mv "$tmp/signed.apk" "$2"
