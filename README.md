Working with Ubuntu in a Microsoft company, yet they don't let you use proper clients with OAuth, so you can only use the browser? - Worry no more, this vibecoded solution 2way syncs your stuff by stealing the acces info from your browser where you obv have to be logged in

---

# microvibe-onebuntusync

A tiny, dependency-light two-way sync between a local folder and a OneDrive / SharePoint folder on
Ubuntu — with a top-bar tray icon, like the Google Drive or Nextcloud desktop client. **No OAuth, no
app registration, no admin approval.** It reads the session cookie your **Firefox** already has from
being signed in to OneDrive, and calls the same web API the browser uses. If your admin won't bless a
Linux OneDrive client, this doesn't ask them to — it just rides your own browser session.

## How it works
- **Auth**: Firefox stores cookies in a plaintext SQLite file, so the tool reads your live `FedAuth`
  session (no decryption, no keyring, no extra library) and sends it with each API call. Keep browsing
  OneDrive in Firefox now and then and the session stays fresh automatically.
- **Sync**: the exact algorithm the open-source Nextcloud desktop client uses. A per-file **journal**
  records the last-synced state (local size+mtime+sha1, server ETag). Each cycle, a file changed on
  one side propagates that way; changed on **both** sides, the contents are compared — identical
  reconciles silently, divergent **keeps both** (the server keeps the name, your local copy becomes
  `name (conflicted copy <timestamp>).ext`). Deletes propagate both ways, but only for files already
  in the journal, so a never-synced file is never mistaken for a deletion. Edit-vs-delete → the edit wins.

## Requirements
- Ubuntu with **GNOME** (the stock "AppIndicator" extension ships with Ubuntu — gives the tray icon).
- **Firefox**, signed in to the OneDrive you want to sync.
- Python 3 (system). No pip packages — standard library only.

## Install
```sh
git clone git@github.com:karlscholz/microvibe-onebuntusync.git
cd microvibe-onebuntusync
./install.sh
```
`install.sh` apt-installs the GTK/AppIndicator/notify packages and registers a per-user systemd
service that runs the tray. **On first start** it pops dialogs asking for:
1. the **local folder** to sync,
2. your **OneDrive folder link** (open the folder in the browser, copy the address bar),

after warning you that **both folders must be empty** for the first run. Then it just runs — forever,
in the background, on every login.

## Update
```sh
git pull && ./install.sh
```
Re-running the script re-points the service at the updated clone and restarts it. That's the whole
update path.

## Uninstall
```sh
./uninstall.sh            # remove the service (keeps your config + journal)
./uninstall.sh --purge    # also delete ~/.config/onebuntusync and ~/.local/state/onebuntusync
```

## The tray icon
Click it for a dropdown with:
- a **status line** (Up to date / Syncing / Paused / ⚠ No session),
- the **recent sync actions**, newest first, each with a timestamp and a direction
  (`↑ up`, `↓ down`, `⚑ conflict`, `✗ local`, `✗ cloud`) — the list scrolls when it gets long,
- **Sync now**, **Pause/Resume**, **Open local folder**, **Open online folder**, **Quit**.

Conflicts also raise a desktop **notification**.

## Run it by hand (no service)
```sh
python3 obs_sync.py status          # dry-run: show what would change, touch nothing
python3 obs_sync.py once --apply    # one real cycle
python3 obs_sync.py watch --apply   # loop forever in this terminal
```

## Good to know / limits
- **One tenant, one folder pair** per install (that's the whole point — simple).
- **Re-auth stalls.** When Microsoft forces a fresh sign-in, sync pauses and the tray shows
  "No OneDrive session" — open OneDrive in Firefox once and it resumes.
- **Not a merge tool.** A true both-sides-edit keeps *both* files (never splices two edits into one);
  you reconcile the `(conflicted copy)` yourself — same as Nextcloud/Dropbox.
- **Cloud deletes are recoverable** from the OneDrive Recycle Bin (~93 days). **Local deletes are a
  real delete** (no local trash).
- **Change detection is polling** (every `interval_sec`, default 15s), not push.
- **First adoption** of a non-empty cloud folder would download everything once to checksum it — which
  is exactly why first-run requires both sides empty.

## Safety rails
- **Empty-local guard**: if the local folder is empty but the journal+cloud have files, it refuses
  (won't read "local vanished" as "delete everything online").
- **Bulk-delete guard**: a cycle deleting more than `max(delete_guard_min, delete_guard_pct%)` is held
  until you re-run with `--force-deletes`.
- Both sit on top of the Recycle Bin.

## For AI agents (and humans) contributing here
- This repo is **public**. Nothing personal or unnecessary may leak into it — not in file contents,
  not in commit messages, not in history: no private email addresses, employer/tenant/client names,
  machine usernames, local absolute paths, OneDrive URLs, cookies, tokens or keys.
- Runtime data lives **outside the repo by design** — config in `~/.config/onebuntusync/`, the sync
  journal (which contains your filenames) in `~/.local/state/onebuntusync/`. Never commit a real
  `config.json` or any `*.db`/`*.log`; `.gitignore` already blocks them, keep it that way.
- Keep the code generic: tenant host, personal paths and the OneDrive link come from the user at
  runtime, never hard-coded.
- Author commits only as the name and email on this repository owner's public GitHub profile. Never
  use any other identity. Do **not** add `Co-Authored-By:` or any other attribution trailers.
- When in doubt, leave it out.
