# Development

The Linux host is Python with Tk and asyncio. The native Android application uses Java and a small shell build. No Gradle project or remote planning service is required for testing.

## Linux build environment

On Ubuntu 24.04 with the standard repositories enabled, install the following.

```sh
sudo apt update
sudo apt install python3-venv python3-dev python3-tk build-essential openjdk-17-jdk curl zip xvfb xauth xclip libxtst6 desktop-file-utils libarchive-tools zstd
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements.txt
```

Install Android SDK command-line tools and set ANDROID_HOME to your SDK directory. Install platform 35 and build-tools 35.0.0. The build downloads ZXing Core 3.5.3. JVM tests use org.json 20240303. Both JARs are SHA-256 checked.

```sh
"$ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager" 'platforms;android-35' 'build-tools;35.0.0'
bash scripts/check.sh
bash scripts/package-linux.sh
```

The check script runs Python tests, a simulated pointer benchmark, a signed debug build, JVM probes, a TLS pairing and reconnect exercise, the dashboard in a temporary home, and a clipboard round trip under Xvfb. Keep graphical tests on an isolated display. They replace clipboard contents. CI signs a temporary APK with a disposable fixture, checks that incorrect credentials and tags fail, then discards the fixture. The package script extracts both native packages and compares their files with the staging tree. CI also tests installation on Ubuntu and in an Arch container.

For a quick unit test run, use `PYTHONPATH=linux python3 -m unittest discover -s tests`. For a standalone debug build, run `bash android/build.sh`. Its APK and local signing key are generated under android/build. See [publishing](docs/RELEASING.md) for release signing.

## Review checklist

- Add regression tests for new commands and permission checks. Validate input on the Linux side even when Android has checked it.
- Keep pairing credentials, provider keys and clipboard payloads out of logs and fixtures.
- Test changes on the relevant desktop session and phone. Include versions, expected behavior and actual results in the pull request.
- Run live media and desktop probes only in a disposable session. They can switch windows, send input or change playback. The optional Robolectric fixture in tests/android is separate from the default CI checks.
