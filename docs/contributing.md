# Contributing to OneBuntuSync

[← back to README](../README.md)

## This repo is public — keep it clean

Nothing personal or unnecessary may leak into it — not in file contents, not in commit messages, not
in history: **no** private email addresses, employer / tenant / client names, machine usernames,
local absolute paths, OneDrive URLs, cookies, tokens or keys.

- **Runtime data lives outside the repo by design** — config in `~/.config/onebuntusync/`, the sync
  journal (which contains your filenames) in `~/.local/state/onebuntusync/`. Never commit a real
  `config.json` or any `*.db` / `*.log`; `.gitignore` already blocks them — keep it that way.
- **Keep the code generic.** The tenant host, personal paths and the OneDrive link come from the user
  at runtime, never hard-coded.
- **Author commits only** as the name and email on this repository owner's public GitHub profile.
  Never use any other identity. Do **not** add `Co-Authored-By:` or any other attribution trailers.
- **When in doubt, leave it out.**

## Code layout

| file | job |
|------|-----|
| `obs_cookies.py` | read the Firefox `FedAuth` session cookie |
| `obs_client.py`  | the OneDrive / SharePoint web API (list, up/download, move, delete) |
| `obs_sync.py`    | the two-way sync engine (Nextcloud-style journal + conflict handling) |
| `obs_config.py`  | XDG config / state paths |
| `obs_firstrun.py`| the GTK first-run setup dialogs |
| `obs_tray.py`    | the tray icon and the always-on sync loop |
| `install.sh` | clean install / reset — deps, service, wipe setup, run first-run |
| `update.sh`  | update in place — pull latest, restart, keep the setup |
| `uninstall.sh` | remove the service (`--purge` also deletes config + journal) |
| `_common.sh` | shared shell helpers for install / update |

See [how-it-works.md](how-it-works.md) for what each part actually does.
