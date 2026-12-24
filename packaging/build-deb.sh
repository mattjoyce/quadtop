#!/usr/bin/env bash
# Build quadtop_<version>_all.deb for the CardputerZero Store, from this checkout.
#   packaging/build-deb.sh            -> dist/quadtop_<version>_all.deb
# Layout follows docs/store-rules.md: entry in /usr/bin, code in
# /usr/share/quadtop, launcher entry and icon under /usr/share/APPLaunch.
# No maintainer scripts: the launcher picks up new entries by itself.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 022
# Same commit, same .deb: every timestamp comes from the commit.
export SOURCE_DATE_EPOCH=${SOURCE_DATE_EPOCH:-$(git log -1 --format=%ct)}
version=$(python3 -c 'import quadtop; print(quadtop.__version__)')
maintainer=${QUADTOP_MAINTAINER:-"Matt Joyce <mattjoyce@users.noreply.github.com>"}
# Stage in /tmp: a network or NTFS checkout may ignore chmod.
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
mkdir -p "$stage/DEBIAN" dist

install -D -m 755 bin/quadtop "$stage/usr/bin/quadtop"
mkdir -p "$stage/usr/share/quadtop"
# Tracked files only, so nothing stray in the checkout ships.
git ls-files -z quadtop | tar --null -T - -cf - | tar -xf - -C "$stage/usr/share/quadtop"
find "$stage/usr/share/quadtop" -type f -exec chmod 644 {} +
mkdir -p "$stage/usr/share/APPLaunch/applications" "$stage/usr/share/APPLaunch/share/images"
cat > "$stage/usr/share/APPLaunch/applications/quadtop.desktop" <<DESKTOP
[Desktop Entry]
Name=QuadTop
Comment=Live Betaflight monitor over USB
Exec=/usr/bin/quadtop
Terminal=true
Icon=share/images/quadtop.png
Type=Application
DESKTOP
python3 packaging/make_icon.py "$stage/usr/share/APPLaunch/share/images/quadtop.png"
install -D -m 644 README.md "$stage/usr/share/doc/quadtop/README.md"
install -D -m 644 LICENSE "$stage/usr/share/doc/quadtop/copyright"

find "$stage" -type d -exec chmod 755 {} +
find "$stage/usr/share" -type f -exec chmod 644 {} +
size=$(du -sk "$stage/usr" | cut -f1)
cat > "$stage/DEBIAN/control" <<CONTROL
Package: quadtop
Version: $version
Architecture: all
Maintainer: $maintainer
Depends: python3 (>= 3.9), udisks2
Installed-Size: $size
Section: utils
Priority: optional
Homepage: https://github.com/mattjoyce/quadtop
Description: btop-style Betaflight monitor for the Cardputer Zero
 Shows a Betaflight flight controller's live state over USB MSP on the
 Cardputer Zero's 45x10 launcher terminal: arming blockers, battery, radio
 link, sticks and switches, attitude, motors, trends, and blackbox logs.
 Read-only except for two guarded blackbox actions (flash erase and a
 reboot into USB mass storage), each refused unless the FC is disarmed.
CONTROL
chmod 644 "$stage/DEBIAN/control"
find "$stage" -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +
out="dist/quadtop_${version}_all.deb"
dpkg-deb --root-owner-group --build "$stage" "$out" >/dev/null
echo "$out"
