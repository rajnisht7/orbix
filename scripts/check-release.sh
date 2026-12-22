#!/usr/bin/env bash
# Test signing with a temporary key.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
version=$(python3 scripts/version.py)
python3 scripts/version.py "v$version"
if python3 scripts/version.py "v$version-invalid" 2>/dev/null; then
    echo "Mismatched tag was accepted" >&2
    exit 1
fi
export ORBIX_KEYSTORE="$tmp/test.p12" ORBIX_ALIAS=fixture
ORBIX_STORE_PASSWORD=$(openssl rand -hex 20)
export ORBIX_STORE_PASSWORD ORBIX_KEY_PASSWORD="$ORBIX_STORE_PASSWORD"
keytool -genkeypair -storetype PKCS12 -keystore "$ORBIX_KEYSTORE" -alias "$ORBIX_ALIAS" \
    -storepass:env ORBIX_STORE_PASSWORD -keyalg RSA -keysize 2048 -validity 2 -dname 'CN=CI Fixture'
ORBIX_CERT_SHA256=$(keytool -exportcert -keystore "$ORBIX_KEYSTORE" -alias "$ORBIX_ALIAS" \
    -storepass:env ORBIX_STORE_PASSWORD | sha256sum | cut -d' ' -f1)
export ORBIX_CERT_SHA256
apk=android/build/Orbix-unsigned.apk
bash android/sign.sh "$apk" "$tmp/test.apk"
if ORBIX_CERT_SHA256=incorrect bash android/sign.sh "$apk" "$tmp/invalid.apk" 2>/dev/null; then
    echo "Mismatched certificate was accepted" >&2
    exit 1
fi
if ORBIX_ALIAS='' bash android/sign.sh "$apk" "$tmp/invalid.apk" 2>/dev/null; then
    echo "Missing signing configuration was accepted" >&2
    exit 1
fi
test ! -e "$tmp/invalid.apk"
