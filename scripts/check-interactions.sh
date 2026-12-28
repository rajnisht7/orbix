#!/usr/bin/env bash
set -euo pipefail
unset WAYLAND_DISPLAY
export XDG_SESSION_TYPE=x11
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD/linux${PYTHONPATH:+:$PYTHONPATH}"
export PROBE_CP="android/build/check:android/build/core.jar:android/build/json.jar:$ANDROID_HOME/platforms/android-35/android.jar"
if [[ ! -f android/build/check/dev/deskpilot/remote/PageMediaProbe.class ]]; then
    echo "Run scripts/check.sh first to compile the Android probes." >&2
    exit 1
fi
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
if [[ -z ${ROBOLECTRIC_JARS:-} ]]; then
    export ROBOLECTRIC_JARS="$work/jars"
    python3 tests/robolectric/dependencies.py "$ROBOLECTRIC_JARS"
fi
bash tests/robolectric/run.sh

# Use a disposable profile and display for both browser tests.
browser=${ORBIX_TEST_BROWSER:-$(command -v google-chrome || command -v chromium || true)}
if [[ ! -x "$browser" || ! -f "$browser" ]]; then
    echo "Set ORBIX_TEST_BROWSER to a Chrome or Chromium executable." >&2
    exit 1
fi
ln -s "$(realpath -s "$browser")" "$work/chromium"
export PATH="$work:$PATH"
export HOME="$work/home"
mkdir "$HOME"
for test in tab_vision_live media_live; do
    timeout --kill-after=10s 300s xvfb-run -a python3 "tests/$test.py"
done
