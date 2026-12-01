#!/usr/bin/env bash
# Update an existing OneBuntuSync install — pulls the latest code and restarts the service,
# KEEPING your current setup (folder choice + sync journal).
#
# For a clean start from scratch (re-ask the folders), use ./install.sh instead.
set -euo pipefail

REPO="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
# shellcheck source=_common.sh
source "$REPO/_common.sh"

echo "OneBuntuSync: updating $REPO"

# Pull the latest code (fast-forward only; skipped if this isn't a git clone).
if [ -d "$REPO/.git" ]; then
  git -C "$REPO" pull --ff-only || echo "!! git pull failed — continuing with the current checkout."
fi

obs_install_deps
obs_register_service "$REPO"
systemctl --user restart onebuntusync.service

echo
echo "Done — updated and restarted. Your folder setup was kept."
echo "  • Logs: journalctl --user -u onebuntusync -f"
