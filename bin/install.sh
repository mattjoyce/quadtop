#!/usr/bin/env bash
# Install quadtop into the M5 Cardputer Zero launcher.
# Run on the Cardputer from a checkout of this repo:  bin/install.sh
# Re-run after moving the checkout. Uninstall:        bin/install.sh --remove
set -euo pipefail

here=$(cd "$(dirname "$0")/.." && pwd)
apps=/usr/share/APPLaunch/applications
images=/usr/share/APPLaunch/share/images
entry=$apps/quadtop.desktop

if [ ! -d "$apps" ]; then
    echo "no $apps here: this installs into the Cardputer Zero launcher (APPLaunch)" >&2
    exit 1
fi

# The .deb owns the same files; mixing the two breaks whichever goes second.
if dpkg -S "$entry" >/dev/null 2>&1; then
    echo "QuadTop is installed from its .deb. Remove that first: sudo apt remove quadtop" >&2
    exit 1
fi

if [ "${1:-}" = "--remove" ]; then
    sudo rm -f "$entry" "$images/quadtop.png"
    echo "removed $entry"
else
    chmod +x "$here/bin/quadtop"
    tmp=$(mktemp)
    # The launcher only runs an absolute, executable Exec path with no arguments.
    cat > "$tmp" <<DESKTOP
[Desktop Entry]
Name=QuadTop
Exec=$here/bin/quadtop
Terminal=true
Icon=share/images/quadtop.png
Type=Application
DESKTOP
    icon=$(mktemp)
    python3 "$here/packaging/make_icon.py" "$icon"
    sudo install -m 644 "$icon" "$images/quadtop.png"
    rm -f "$icon"
    sudo install -m 644 "$tmp" "$entry"
    rm -f "$tmp"
    echo "installed $entry -> $here/bin/quadtop"
fi

# The launcher reads its app list only at startup.
systemctl --user restart APPLaunch.service && echo "launcher restarted"
