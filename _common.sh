#!/usr/bin/env bash
# Shared helpers for install.sh / update.sh — not meant to be run directly.

# Install the system packages the tray + dialogs + notifications need (Ubuntu / Debian).
# Skips apt (and therefore sudo) entirely when everything is already present — so re-running
# install.sh as the "reset" button doesn't nag for a password.
obs_install_deps() {
  local pkgs=(python3 python3-gi gir1.2-gtk-3.0 gir1.2-ayatanaappindicator3-0.1 libnotify-bin)
  local missing=()
  local p
  for p in "${pkgs[@]}"; do
    dpkg -s "$p" >/dev/null 2>&1 || missing+=("$p")
  done
  if [ ${#missing[@]} -eq 0 ]; then
    echo "All system packages already present — skipping apt (no sudo needed)."
    return
  fi
  if command -v apt-get >/dev/null 2>&1; then
    echo "Installing missing system packages (needs sudo): ${missing[*]}…"
    sudo apt-get update -qq
    sudo apt-get install -y "${missing[@]}"
  else
    echo "!! apt-get not found — install these yourself: ${missing[*]}"
  fi
}

# (Re-)register the per-user systemd service, pointed at this clone.
obs_register_service() {
  local repo="$1"
  local svc_dir="$HOME/.config/systemd/user"
  mkdir -p "$svc_dir"
  sed -e "s|@WD@|$repo|g" -e "s|@EXEC@|$repo/obs_tray.py|g" \
      "$repo/onebuntusync.service" > "$svc_dir/onebuntusync.service"
  # let the user manager see the graphical session env (needed for the tray + GTK dialogs)
  systemctl --user import-environment DISPLAY WAYLAND_DISPLAY XAUTHORITY DBUS_SESSION_BUS_ADDRESS 2>/dev/null || true
  systemctl --user daemon-reload
  systemctl --user enable onebuntusync.service
}
