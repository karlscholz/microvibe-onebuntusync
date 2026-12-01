#!/usr/bin/env bash
# Remove the OnebuntuSync service. Add --purge to also delete config + sync journal.
set -euo pipefail

systemctl --user disable --now onebuntusync.service 2>/dev/null || true
rm -f "$HOME/.config/systemd/user/onebuntusync.service"
systemctl --user daemon-reload 2>/dev/null || true
echo "Service removed."

if [ "${1:-}" = "--purge" ]; then
  rm -rf "$HOME/.config/onebuntusync" "$HOME/.local/state/onebuntusync"
  echo "Purged config and sync journal."
else
  echo "Kept config + journal in ~/.config/onebuntusync and ~/.local/state/onebuntusync (use --purge to remove)."
fi
