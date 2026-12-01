#!/usr/bin/env bash
# Install (or update) OnebuntuSync as a per-user service with a tray icon.
# Run again after `git pull` to update — it re-points the service at this clone and restarts it.
set -euo pipefail

REPO="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
echo "OnebuntuSync: installing from $REPO"

# --- dependencies (Ubuntu / Debian) ---
if command -v apt-get >/dev/null 2>&1; then
  echo "Installing system packages (needs sudo)…"
  sudo apt-get update -qq
  sudo apt-get install -y \
    python3 python3-gi gir1.2-gtk-3.0 gir1.2-ayatanaappindicator3-0.1 libnotify-bin
else
  echo "!! apt-get not found — install these yourself: python3-gi, gir1.2-gtk-3.0, gir1.2-ayatanaappindicator3-0.1, libnotify-bin"
fi

# --- user service ---
SVC_DIR="$HOME/.config/systemd/user"
mkdir -p "$SVC_DIR"
sed -e "s|@WD@|$REPO|g" -e "s|@EXEC@|$REPO/obs_tray.py|g" \
    "$REPO/onebuntusync.service" > "$SVC_DIR/onebuntusync.service"

# make sure the user manager can see the graphical session env (for the tray + dialogs)
systemctl --user import-environment DISPLAY WAYLAND_DISPLAY XAUTHORITY DBUS_SESSION_BUS_ADDRESS 2>/dev/null || true
systemctl --user daemon-reload
systemctl --user enable onebuntusync.service
systemctl --user restart onebuntusync.service

echo
echo "Done. The tray icon should appear top-right."
echo "  • First start asks for your LOCAL folder and your OneDrive LINK (both must be empty)."
echo "  • Make sure you're signed in to that OneDrive in Firefox first."
echo "  • Logs:   journalctl --user -u onebuntusync -f"
echo "  • Update: git pull && ./install.sh"
