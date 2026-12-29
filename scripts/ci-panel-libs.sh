#!/usr/bin/env bash
# Noble's libei 1.2.1 rejects coordinates outside any one of the device regions.
# Extract a matched client/server pair for the multi-region tests only.
set -euo pipefail
root=$(mktemp -d "${RUNNER_TEMP:?}/panel.XXXXXXXX")
cd "$root"
for name in libei1 libeis1; do
    curl -fsSL --retry 3 --max-time 90 --proto '=https' \
        "https://deb.debian.org/debian/pool/main/libe/libei/${name}_1.3.901-1_amd64.deb" -o "$name.deb"
done
sha256sum -c <<'SUMS'
de3e735f2ecf97cdcd51251ec5c1f84d5ff0ce9f8f822dd7b345dc293af446f0  libei1.deb
c7452d2f16802bbb604a68b2c08798f4fe0b926eae7b94f61e11c307cf98371d  libeis1.deb
SUMS
for name in libei1 libeis1; do dpkg-deb -x "$name.deb" .; done
echo "ORBIX_PANEL_LIBS=$root/usr/lib/x86_64-linux-gnu" >> "${GITHUB_ENV:?}"
