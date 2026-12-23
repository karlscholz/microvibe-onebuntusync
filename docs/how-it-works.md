# How OneBuntuSync works

[← back to README](../README.md)

The whole thing is a small Python tray app (standard library only) plus a few modules:
`obs_cookies` (auth), `obs_client` (the OneDrive web API), `obs_sync` (the sync engine),
`obs_config` (paths), `obs_firstrun` (the setup dialogs) and `obs_tray` (the icon + loop).

## Auth — browser cookies, no OAuth

Firefox stores its cookies in a **plaintext SQLite** file, so the tool reads your live `FedAuth`
session cookie (no decryption, no keyring, no extra library) and sends it with each call to the
**same web API the browser uses**. That's why it needs no app registration and no admin consent —
it rides your own signed-in session.

Keep browsing OneDrive in Firefox occasionally and the session stays fresh automatically. When
Microsoft forces a fresh sign-in, sync pauses and the tray shows *"No OneDrive session"* — open
OneDrive in Firefox once and it resumes.

SharePoint ties a session to the network address it was signed in from. On a dual-stack network
Firefox usually talks IPv6 while Python may default to IPv4, and the very same cookie is then
refused (HTTP 401, `X-MSDAVEXT_Error: 917656` — the generic "not signed in" answer). So a refused
call is retried on the other address family and the working one is remembered. Only if both are
refused is the browser session itself stale: the tray then quietly opens the online folder in
Firefox (at most every 15 min, no notification), which normally re-mints it.

## Sync — the Nextcloud algorithm

The exact approach the open-source Nextcloud desktop client uses. A per-file **journal** records the
last-synced state (local `size`+`mtime`+`sha1`, server `ETag`). Each cycle:

- changed on **one** side → propagates that way;
- changed on **both** sides → the contents are compared: identical reconciles silently, divergent
  **keeps both** (the server keeps the name, your local copy becomes
  `name (conflicted copy <timestamp>).ext`);
- **deletes** propagate both ways, but only for files already in the journal — so a never-synced
  file is never mistaken for a deletion;
- **edit-vs-delete** → the edit wins.

Conflicts also raise a desktop notification.

## Change detection

Polling every `interval_sec` (default 15s), not push.

## The tray icon

Click it for:

- a **status line** — *Up to date / Syncing / Paused / ⚠ No session*;
- the **recent sync actions**, newest first, each with a timestamp and a direction
  (`↑ up`, `↓ down`, `⚑ conflict`, `✗ local`, `✗ cloud`) — the list scrolls when it gets long;
- **Sync now**, **Pause/Resume**, **Open local folder**, **Open online folder**, **Quit**.

## Run it by hand (no service)

```sh
python3 obs_sync.py status          # dry-run: show what would change, touch nothing
python3 obs_sync.py once --apply    # one real cycle
python3 obs_sync.py watch --apply   # loop forever in this terminal
```

## Requirements

- Ubuntu with **GNOME** (the stock "AppIndicator" extension ships with Ubuntu — gives the tray icon).
- **Firefox**, signed in to the OneDrive you want to sync.
- Python 3 (system). No pip packages — standard library only.

`install.sh` apt-installs the GTK / AppIndicator / notify packages, registers a per-user systemd
service that runs the tray, and **resets** any previous setup (its config + journal) so it starts
fresh with the setup dialogs — it never touches your local folder or your OneDrive. `update.sh`
pulls the latest code and restarts **without** resetting, keeping your folder choice. Both share
`_common.sh`.

## Good to know / limits

- **One tenant, one folder pair** per install (that's the whole point — simple).
- **Re-auth stalls.** When Microsoft forces a fresh sign-in, sync pauses until you reopen OneDrive in Firefox.
- **Not a merge tool.** A true both-sides edit keeps *both* files (never splices two edits into one);
  you reconcile the `(conflicted copy)` yourself — same as Nextcloud/Dropbox.
- **Cloud deletes are recoverable** from the OneDrive Recycle Bin (~93 days). **Local deletes are a
  real delete** (no local trash).
- **First adoption** of a non-empty cloud folder would download everything once to checksum it —
  which is exactly why first-run requires both sides empty.

## Safety rails

- **Empty-local guard**: if the local folder is empty but the journal + cloud have files, it refuses
  (won't read "local vanished" as "delete everything online").
- **Bulk-delete guard**: a cycle deleting more than `max(delete_guard_min, delete_guard_pct%)` is held
  until you re-run with `--force-deletes`.
- Both sit on top of the Recycle Bin.

## Where your settings live

Outside the repo, by design:

- config — `~/.config/onebuntusync/config.json`
- sync journal (contains your filenames) — `~/.local/state/onebuntusync/`

These are created by the first-run dialogs and are **never** part of the repo.
