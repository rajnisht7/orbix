#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 022
version=$(python3 scripts/version.py)
out=$PWD/dist
mkdir -p "$out"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
root=$work/root
desktop-file-validate packaging/orbix.desktop
install -Dm755 packaging/orbix "$root/usr/bin/orbix"
install -Dm644 packaging/orbix.desktop "$root/usr/share/applications/orbix.desktop"
install -Dm644 packaging/orbix.svg "$root/usr/share/icons/hicolor/scalable/apps/orbix.svg"
install -Dm644 -t "$root/usr/share/orbix" linux/*.py linux/kwin.js linux/window_surface.html
cp -R packaging/org.orbix.replies "$root/usr/share/orbix/"
install -Dm644 -t "$root/usr/share/doc/orbix" docs/GUIDE.md SECURITY.md
install -Dm644 LICENSE "$root/usr/share/doc/orbix/copyright"
mkdir "$root/DEBIAN"
cat >"$root/DEBIAN/control" <<CONTROL
Package: orbix
Version: $version-1
Section: net
Priority: optional
Architecture: all
Maintainer: Orbix maintainers <${GITHUB_REPOSITORY_OWNER:-rajnisht7}@users.noreply.github.com>
Depends: python3 (>= 3.11), python3-tk, python3-pil.imagetk, python3-cryptography, python3-evdev, python3-dbus-next, python3-psutil, python3-qrcode, python3-aiohttp
Recommends: libei1, wireplumber, brightnessctl, wl-clipboard, xclip, libglib2.0-bin, wmctrl, x11-utils, xdg-utils, acl, libxtst6, xdg-desktop-portal, gstreamer1.0-tools, gstreamer1.0-plugins-good, gstreamer1.0-gl, gstreamer1.0-plugins-base, gstreamer1.0-pipewire
Suggests: network-manager, bluez, pulseaudio-utils, ffmpeg, v4l2loopback-dkms, v4l2loopback-utils, pkexec
Description: Android remote for a Linux desktop
 Pair a phone to control playback, apps, keyboard, pointer and clipboard over a local network.
CONTROL
deb="$out/orbix_${version}-1_all.deb"
dpkg-deb --root-owner-group --build "$root" "$deb"
dpkg-deb -x "$deb" "$work/deb"
rm -r "$root/DEBIAN"
diff -qr "$root/usr" "$work/deb/usr"

arch="$out/orbix-$version-1-any.pkg.tar.zst"
(
    cd "$root"
    cat >.PKGINFO <<INFO
pkgname = orbix
pkgbase = orbix
pkgver = $version-1
pkgdesc = Android remote for a Linux desktop
builddate = ${SOURCE_DATE_EPOCH:-$(date +%s)}
packager = Orbix maintainers
size = $(du -sb usr | cut -f1)
arch = any
depend = python>=3.11
depend = tk
depend = python-pillow
depend = python-cryptography
depend = python-evdev
depend = python-dbus-next
depend = python-psutil
depend = python-qrcode
depend = python-aiohttp
optdepend = wireplumber: volume controls
optdepend = wl-clipboard: Wayland clipboard
optdepend = xclip: X11 clipboard
optdepend = wmctrl: X11 windows
optdepend = xorg-xprop: active X11 window
optdepend = brightnessctl: display backlight
optdepend = bluez-utils: Bluetooth
optdepend = networkmanager: Wi-Fi
optdepend = xdg-utils: open links
optdepend = libpulse: phone audio and microphone
optdepend = ffmpeg: webcam output
optdepend = v4l2loopback-dkms: virtual webcam
optdepend = v4l2loopback-utils: create additional cameras
optdepend = polkit: authorize virtual camera setup
optdepend = libxtst: X11 mirror input
optdepend = libei: independent touchscreen input
optdepend = xdg-desktop-portal: Wayland sharing
optdepend = gstreamer: Wayland capture
optdepend = gst-plugin-pipewire: Wayland capture
optdepend = gst-plugins-base: mirror scaling
optdepend = gst-plugins-base-libs: Live Window OpenGL capture
optdepend = gst-plugins-good: mirror encoding
INFO
    owner=(--uid 0 --gid 0 --uname root --gname root)
    bsdtar -cf - "${owner[@]}" --format=mtree --options='!all,use-set,type,uid,gid,mode,time,size,sha256' .PKGINFO usr | gzip -n >.MTREE
    bsdtar -cf - "${owner[@]}" .PKGINFO .MTREE usr | zstd -q -o "$arch" -f
)
mkdir "$work/arch"
bsdtar -xf "$arch" -C "$work/arch"
diff -qr "$root/usr" "$work/arch/usr"
for pkg in deb arch; do
    python3 -B "$work/$pkg/usr/share/orbix/orbix.py" --help >/dev/null
done
folder=orbix-$version
install -Dm644 -t "$work/$folder/linux" linux/*.py linux/kwin.js linux/window_surface.html
cp -R packaging/org.orbix.replies "$work/$folder/"
install -Dm644 -t "$work/$folder" requirements.txt SECURITY.md LICENSE
install -Dm644 docs/GUIDE.md "$work/$folder/README.md"
install -m755 start.sh "$work/$folder/"
tar --owner=0 --group=0 -C "$work" -czf "$out/$folder-linux.tar.gz" "$folder"
cmp LICENSE "$work/deb/usr/share/doc/orbix/copyright"
tar -xOzf "$out/$folder-linux.tar.gz" "$folder/LICENSE" | cmp LICENSE -
