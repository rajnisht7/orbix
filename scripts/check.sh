#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD/linux${PYTHONPATH:+:$PYTHONPATH}"
python3 -m unittest discover -s tests
python3 tests/automation_matrix.py
python3 tests/live_matrix.py
python3 tests/window_recovery.py
python3 tests/window_permissions.py
python3 tests/window_scaling.py
python3 tests/window_video_matrix.py
python3 tests/window_bandwidth.py
dbus-run-session -- python3 tests/notification_bus.py
node tests/plasma_reply.mjs
node tests/kwin_audio.mjs
python3 tests/latency.py
bash android/build.sh debug
out=android/build/check
rm -rf "$out"
mkdir -p "$out"
jar=android/build/json.jar
if [[ ! -f $jar ]]; then
    curl -fsSL --retry 3 https://repo.maven.apache.org/maven2/org/json/json/20240303/json-20240303.jar -o "$jar"
fi
echo "3cf6cd6892e32e2b4c1c39e0f52f5248a2f5b37646fdfbb79a66b46b618414ed  $jar" | sha256sum -c -
export PROBE_CP="$out:android/build/core.jar:$jar:$ANDROID_HOME/platforms/android-35/android.jar"
javac --release 17 -encoding UTF-8 -cp "$PROBE_CP" -d "$out" android/*.java tests/*.java
for test in ProviderCheck AgentMatrix LiveCheck WindowFramesCheck Gestures QueueCheck Search TimelineCheck; do
    java -ea -cp "$PROBE_CP" "dev.deskpilot.remote.$test"
done
python3 tests/desktop_requests.py
python3 tests/interop.py
python3 tests/agent_transport.py
python3 tests/stream_transport.py
python3 tests/speaker_transport.py
home=$(mktemp -d)
trap 'rm -rf "$home"' EXIT
HOME="$home" xvfb-run -a python3 tests/gui.py
xvfb-run -a python3 tests/window_focus.py
env -u WAYLAND_DISPLAY XDG_SESSION_TYPE=x11 xvfb-run -a python3 tests/clip_transport.py
env -u WAYLAND_DISPLAY XDG_SESSION_TYPE=x11 xvfb-run -a python3 tests/mirror_transport.py
python3 tests/extend_transport.py
python3 tests/panel_eis.py --single
(
    if [[ -n ${ORBIX_PANEL_LIBS:-} ]]; then
        export LD_LIBRARY_PATH="$ORBIX_PANEL_LIBS${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
    fi
    python3 tests/panel_eis.py
    python3 tests/panel_transport.py
)
