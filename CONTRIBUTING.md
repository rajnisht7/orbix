# Development

The Linux host is Python with Tk and asyncio. The native Android application uses Java and a small shell build. No Gradle project or remote planning service is required for testing.

## Linux build environment

On Ubuntu 24.04 with the standard repositories enabled, install the following.

```sh
sudo apt update
sudo apt install dbus-daemon libglib2.0-bin nodejs python3-venv python3-dev python3-tk build-essential openjdk-17-jdk curl zip xvfb xauth xclip libxtst6 libei1 libeis1 desktop-file-utils libarchive-tools zstd ffmpeg gstreamer1.0-tools gstreamer1.0-plugins-base gstreamer1.0-plugins-good pulseaudio pulseaudio-utils
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements.txt
```

Install Android SDK command-line tools and set ANDROID_HOME to your SDK directory. Install platform 35 and build-tools 35.0.0. The build downloads ZXing Core 3.5.3. JVM tests use org.json 20240303. Both JARs are SHA-256 checked.

```sh
"$ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager" 'platforms;android-35' 'build-tools;35.0.0'
bash scripts/check.sh
bash scripts/check-interactions.sh
bash scripts/package-linux.sh
```

The check script runs Python tests, a simulated pointer benchmark, a signed debug build, JVM probes, a TLS pairing and reconnect exercise, the dashboard in a temporary home, and a clipboard round trip under Xvfb. Keep graphical tests on an isolated display. They replace clipboard contents. CI signs a temporary APK with a disposable fixture, checks that incorrect credentials and tags fail, then discards the fixture. The package script extracts both native packages and compares their files with the staging tree. CI also tests installation on Ubuntu and in an Arch container.

Set `ORBIX_QR_MATRIX=1` when running `bash scripts/check.sh` to exercise 2,052 QR payloads in addition to the live pairing round trip. The default run includes four regression payloads. The generated images are aligned and use ZXing's pure barcode mode. The Android camera still uses normal detection.

Run the interaction checks after the main checks. They need Python 3.11+, FFmpeg with libvpx and Google Chrome or Chromium. Set `ORBIX_TEST_BROWSER` to an executable path to select a browser. The script fetches checksum-pinned Robolectric dependencies into a temporary directory. For offline runs, set `ROBOLECTRIC_JARS` to an existing directory prepared with `python3 tests/robolectric/dependencies.py /path/to/new-directory`.

These tests use Android API 35 under Robolectric, temporary X displays, a loopback TLS host and local video fixtures. Provider replies and system actions are simulated. No API key, actual account or live YouTube session is needed.

For a quick unit test run, use `PYTHONPATH=linux python3 -m unittest discover -s tests`. For a standalone debug build, run `bash android/build.sh`. Its APK and local signing key are generated under android/build. See [publishing](docs/RELEASING.md) for release signing.

## Review checklist

- Add regression tests for new commands and permission checks. Validate input on the Linux side even when Android has checked it.
- Keep pairing credentials, provider keys and clipboard payloads out of logs and fixtures.
- Test changes on the relevant desktop session and phone. Include versions, expected behavior and actual results in the pull request.
- Run live media and desktop probes only in a disposable session. They can switch windows, send input or change playback.

The automation matrix exercises generated inputs across the scheduler, GIO action discovery, launcher failures, progress and laptop alerts, actions and replies. Use Node 18 or newer for the widget's model fixture. The D-Bus test runs on a disposable session bus and emulates the Plasma notification service. To validate a release on real devices, test a non-sensitive laptop conversation and confirm recipient delivery of a phone reply. Check the bell while visible and tap an Android alert while the app is in the background. Replace and dismiss notifications before replying, revoke access while connected, restart Plasma and repeat with two paired phones.

## Second monitor checks

The main suite streams a moving GStreamer pattern over loopback TLS using the real host and Java client. Set `ORBIX_DISPLAY_SOAK=1` when running `bash scripts/check.sh` to receive 2,052 frames per profile. The portal and input sink are simulated. Inter-frame gaps include client processing and exclude the initial deliberate stall. They do not measure display latency.

Before release, use a paired physical phone and a Wayland compositor. Check that a new output appears, drag a window between displays, and confirm the original desktop stays independent. Exercise both touch settings, cursor alignment, profile changes, zoom and rotation. Deny the picker, revoke access and disconnect Wi-Fi during playback. Confirm the extra output disappears and Mirror still works. Check motion on the phone and compare both screens with a high-speed camera for latency.

### Speaker routing

The main suite starts an isolated PulseAudio server on loopback with a temporary cookie, two PCM players and a simulated KWin display. The Java client checks that the laptop channel stays silent in the phone stream. The window event test uses Node. The Android tests simulate taps and elapsed time on API 35.

Before release, play separate clips in two apps on Plasma 6 with PipeWire. Move one app to the phone. Switch back and forth, unplug headphones, revoke audio access, disconnect Wi-Fi and close the viewer during approval. Check the desktop default and each player's previous output after cleanup. Test a shared browser process and a separate browser. Measure A/V timing on a physical phone.
