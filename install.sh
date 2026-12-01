#!/usr/bin/env bash
# Clean install of OneBuntuSync — sets everything up from scratch.
# It installs the deps, registers the tray service, and RESETS any previous setup so the
# first-run dialogs (empty-folders warning + folder chooser) run again. Run it any time
# something's off and you just want to start clean.
#
# To update an existing setup WITHOUT losing your folder choice, use ./update.sh instead.
set -euo pipefail

REPO="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
# shellcheck source=_common.sh
source "$REPO/_common.sh"

echo "OneBuntuSync: clean install from $REPO"

obs_install_deps

# Stop any running instance, then wipe the previous setup so the next start is a fresh first-run.
# This removes only OneBuntuSync's own settings (config = folder pointers) and its sync journal.
# It does NOT touch your local folder or anything in OneDrive.
systemctl --user stop onebuntusync.service 2>/dev/null || true
rm -rf "$HOME/.config/onebuntusync" "$HOME/.local/state/onebuntusync"
echo "Reset previous setup (config + sync journal). Your local folder and OneDrive are untouched."

obs_register_service "$REPO"
systemctl --user restart onebuntusync.service

echo
echo "Done. A setup window should appear and the tray icon shows up top-right."
echo "  • It asks for your LOCAL folder and your OneDrive LINK — both must be EMPTY."
echo "  • Make sure you're signed in to that OneDrive in Firefox first."
echo "  • Logs:            journalctl --user -u onebuntusync -f"
echo "  • Update later:    ./update.sh   (keeps your setup)"
