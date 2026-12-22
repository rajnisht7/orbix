#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
sdk=${ANDROID_HOME:?Set ANDROID_HOME to your Android SDK}
tools=${BUILD_TOOLS:-$sdk/build-tools/35.0.0}
platform=${ANDROID_JAR:-$sdk/platforms/android-35/android.jar}
mode=${1:-debug}
case "$mode" in
    debug|release|unsigned) ;;
    *) echo "Usage: bash android/build.sh [debug|release|unsigned]" >&2; exit 2 ;;
esac
mkdir -p build
rm -f "build/Orbix-$mode.apk"
work=$(mktemp -d "$PWD/build/run-XXXXXX")
trap 'rm -rf "$work"' EXIT
if [[ ! -f build/core.jar ]]; then
    curl --retry 3 -fsSL https://repo.maven.apache.org/maven2/com/google/zxing/core/3.5.3/core-3.5.3.jar -o build/core.jar
fi
echo '8d8064c1636fdaef7189dd9055c7d59950a8940a12f2293956446ec3c109fd82  build/core.jar' | sha256sum -c -
if [[ -n ${ECJ:-} ]]; then
    java -jar "$ECJ" -proc:none -1.8 -cp "$platform:build/core.jar" -d "$work" ./*.java
else
    javac --release 8 -encoding UTF-8 -g:none -classpath "$platform:build/core.jar" -d "$work" ./*.java
fi
"$tools/aapt2" compile --dir res -o "$work/resources.zip"
"$tools/aapt2" link -A assets -I "$platform" --manifest AndroidManifest.xml "$work/resources.zip" -o "$work/app.apk"
"$tools/d8" --release --min-api 26 --lib "$platform" --output "$work" "$work"/dev/deskpilot/remote/*.class build/core.jar
(cd "$work" && zip -q app.apk classes.dex)
"$tools/zipalign" -f -p 4 "$work/app.apk" "$work/aligned.apk"
if [[ $mode == unsigned ]]; then
    python3 ../scripts/version.py
    mv "$work/aligned.apk" build/Orbix-unsigned.apk
    exit
fi
if [[ $mode == release ]]; then
    python3 ../scripts/version.py
    bash sign.sh "$work/aligned.apk" build/Orbix-release.apk
    exit
fi
key=build/debug.jks
if [[ ! -e $key ]]; then
    keytool -genkeypair -keystore "$key" -storepass android -keypass android -alias debug \
        -keyalg RSA -keysize 2048 -validity 3650 -dname "CN=Orbix Debug"
fi
"$tools/apksigner" sign --ks "$key" --ks-pass pass:android --out build/Orbix-debug.apk "$work/aligned.apk"
"$tools/apksigner" verify --verbose build/Orbix-debug.apk
