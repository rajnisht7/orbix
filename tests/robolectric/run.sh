#!/usr/bin/env bash
set -euo pipefail
unset WAYLAND_DISPLAY
export XDG_SESSION_TYPE=x11
cd "$(dirname "$0")/../.."
# Use Robolectric 4.14.1, JUnit 4.13.2 and their runtime jars, including extracted AAR classes.
deps=${ROBOLECTRIC_JARS:?Set ROBOLECTRIC_JARS to the offline jar directory}
test -f "$deps/android-all-15-robolectric-12650502.jar"
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
core=android/build/core.jar
if [[ ! -f $core ]]; then
    bash android/build.sh debug
fi
javac --release 8 -encoding UTF-8 -cp "$core:$ANDROID_HOME/platforms/android-35/android.jar" -d "$out" android/*.java
cp="$out:$core"
for jar in "$deps"/*.jar; do cp="$cp:$jar"; done
javac --release 17 -encoding UTF-8 -cp "$cp" -d "$out" tests/robolectric/*.java tests/android/*.java
export PYTHONPATH="$PWD/linux${PYTHONPATH:+:$PYTHONPATH}"
xvfb-run -a python3 tests/android/exchange.py java -ea -Drobolectric.offline=true -Drobolectric.usePreinstrumentedJars=false \
    -Drobolectric.dependency.dir="$deps" -cp "$cp" org.junit.runner.JUnitCore dev.deskpilot.remote.BridgeTest dev.deskpilot.remote.ComputerConsentTest dev.deskpilot.remote.OrbixScreenTest dev.deskpilot.remote.DisplayTest dev.deskpilot.remote.SpeakerTest dev.deskpilot.remote.CursorTest
