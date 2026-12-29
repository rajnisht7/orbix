# Publishing Orbix

The release pipeline publishes to **GitHub Releases**. It builds a directly installable Android APK, Debian and Arch packages, a Linux source bundle, a clean source ZIP and SHA-256 checksums. Google Play and distribution package registries are separate services.

## External Arch package

The release workflow generates the Arch binary package directly. A separately maintained AUR checkout needs `'libei: independent touchscreen input'` in the `optdepends` array of its PKGBUILD. After editing the package, regenerate `.SRCINFO` with `makepkg --printsrcinfo > .SRCINFO` and verify it lists libei before publishing.

## First push

Extract the project and open a terminal **inside the folder containing README.md and .github**. Create an empty GitHub repository without an initial commit. Use Git so hidden workflow files are included.

```sh
git init -b main
git add .
git status --short
git commit -m "Import Orbix desktop and Android clients"
git remote add origin https://github.com/YOUR_ACCOUNT/Orbix.git
git push -u origin main
```

Replace the remote URL with your repository URL. Confirm that **Actions → CI** passes. Before publishing publicly, decide what license to grant for the project. The bundled Apache license covers ZXing only.

## Create the Android signing identity once

If you have already shipped a production APK, use its original signing key. For a first release, install a JDK and run the following outside the repository. Use a strong password at the prompt. PKCS12 normally uses the same password for the store and key.

```sh
umask 077
mkdir -p "$HOME/.keys/orbix"
export ORBIX_KEYSTORE="$HOME/.keys/orbix/release.p12"
export ORBIX_ALIAS=orbix
keytool -genkeypair -storetype PKCS12 -keystore "$ORBIX_KEYSTORE" \
  -alias "$ORBIX_ALIAS" -keyalg RSA -keysize 4096 -validity 10000 -dname "CN=Orbix Release"
keytool -exportcert -keystore "$ORBIX_KEYSTORE" -alias "$ORBIX_ALIAS" | sha256sum
```

Save an encrypted backup of the keystore and password separately. Losing the key prevents in-place updates. The last command prints the **certificate** SHA-256. Verify keytool completed successfully. Keep the 64 hexadecimal characters without the trailing filename.

## Set up GitHub

In **Settings → Environments** create an environment named **release**. Limit deployments to release tags matching `v*` and require a trusted reviewer where supported. Protect the same tags with a repository ruleset. Review changes to workflows and signing scripts before allowing a release. Allow GitHub Actions to publish releases in your repository.

| Environment setting | Kind | Value |
| --- | --- | --- |
| ORBIX_KEYSTORE_BASE64 | Secret | Base64 of the production keystore, without line breaks |
| ORBIX_ALIAS | Secret | Signing alias, normally `orbix` |
| ORBIX_STORE_PASSWORD | Secret | Store password |
| ORBIX_KEY_PASSWORD | Secret | Private key password |
| ORBIX_CERT_SHA256 | Variable | Expected signing certificate fingerprint |

With GitHub CLI authenticated in your repository, set the keystore directly from the file. The remaining secrets can be pasted into the hidden prompts. Set the fingerprint under environment **Variables**.

```sh
base64 -w 0 "$ORBIX_KEYSTORE" | gh secret set ORBIX_KEYSTORE_BASE64 --env release
gh secret set ORBIX_ALIAS --env release
gh secret set ORBIX_STORE_PASSWORD --env release
gh secret set ORBIX_KEY_PASSWORD --env release
```

The app's optional provider credentials are unrelated to CI. Keep them off GitHub. The build and test jobs run without signing secrets. Only the signing step receives the keystore. Only the publishing job has write permission.

## Publish a version

1. Edit `android/AndroidManifest.xml`. Use a stable three-part versionName and increase versionCode with every Android update. The first public release uses versionName `0.1.0` and versionCode `15` to follow the internal builds. Keep the application ID unchanged.
2. Update the install examples and release notes. Commit and push the changes, review the passing CI run and test the candidate on actual devices.
3. From the reviewed commit, run the following for the included version.

```sh
version=$(python3 scripts/version.py)
git tag -a "v$version" -m "Orbix $version"
git push origin "v$version"
```

Approve the environment deployment if configured. The workflow checks the tag, reruns CI, signs the APK, verifies the certificate and publishes all assets with generated notes. Find them under **Releases**. Manually running **Release** requires selecting a matching existing tag. A branch dispatch fails intentionally.

If a build fails before publishing, fix the configuration and rerun. For source changes after publication, increment both versions and create a new tag. Do not move a published tag. If an upload was interrupted, inspect any draft before retrying. The workflow does not overwrite an existing release.

## Local release rehearsal

Use the build environment in [CONTRIBUTING.md](../CONTRIBUTING.md). Set ORBIX_KEYSTORE and ORBIX_ALIAS as above. In Bash, enter the certificate fingerprint and passwords locally.

```bash
read -rp "Expected certificate SHA-256 " ORBIX_CERT_SHA256
read -rsp "Store password " ORBIX_STORE_PASSWORD
echo
read -rsp "Key password " ORBIX_KEY_PASSWORD
echo
export ORBIX_CERT_SHA256 ORBIX_STORE_PASSWORD ORBIX_KEY_PASSWORD
bash android/build.sh release
unset ORBIX_STORE_PASSWORD ORBIX_KEY_PASSWORD
bash scripts/package-linux.sh
```

The APK is at `android/build/Orbix-release.apk`. Linux files are in `dist/`. Verify the APK with `"$ANDROID_HOME/build-tools/35.0.0/apksigner" verify --verbose --print-certs android/build/Orbix-release.apk`. Never distribute the unsigned candidate or the debug APK as a release.

Before announcing a release, check an upgrade on a phone with the previous signing identity, fresh pairing, reconnect, input permissions, clipboard consent, a media-end task and a revoked phone. Test the desktop launcher under the intended Wayland and X11 sessions.
