Working with Ubuntu in a microsoft-suite-based company, yet they don't let you use proper clients with OAuth, so you can only use the browser? - Worry no more, this vibecoded solution 2way syncs your stuff by stealing the access info from your browser where you obv have to be logged in. And when you touch the same file on both sides, we just took nextcloud's proven conflict handling so nothing gets lost.

---

# OneBuntuSync

A little top-bar icon that keeps **one local folder** and **one OneDrive folder** in sync, **both ways** — like the Google Drive or Nextcloud client. No OAuth, no app registration, no admin approval: it just rides the OneDrive session your Firefox is already logged in to.

## Setup (once)

1. Be signed in to OneDrive in **Firefox**.
2. Have an **empty** local folder and an **empty** OneDrive folder ready.
3. Run:
   ```sh
   git clone git@github.com:karlscholz/microvibe-onebuntusync.git
   cd microvibe-onebuntusync
   ./install.sh
   ```

On first start a window asks for your **local folder**, then for your **OneDrive folder link** (open the folder in the browser, copy the address bar). Done — the icon appears top-right and it syncs from then on, forever, on every login.

## Using it

- **It just works.** Add / change / delete a file in either folder and it happens on the other side within seconds.
- **Click the tray icon** for the status and your last sync actions (and Sync now / Pause / Open folders / Quit).
- **Keep it alive:** open OneDrive in Firefox now and then. If the session ever goes stale the icon says *"No session"* — reopen OneDrive and it resumes.

## Update / reset / remove

```sh
./update.sh                  # update to the latest version — keeps your setup
./install.sh                 # start over clean — re-asks for the folders
./uninstall.sh               # remove  (add --purge to also delete your settings)
```

`./install.sh` doubles as the **"something's off, reset me"** button: it wipes OneBuntuSync's own
settings and runs the setup dialogs again. It never touches your local folder or your OneDrive.

## Want the details?

- **How it works, the tray, limits & safety:** [docs/how-it-works.md](docs/how-it-works.md)
- **Contributing — and the "this repo is public, don't leak anything" rules:** [docs/contributing.md](docs/contributing.md)

> ⚠️ This repo is **public**. Never commit secrets or personal data (emails, employer/tenant names, local paths, OneDrive URLs, cookies, tokens). Your real settings live outside the repo by design. See [docs/contributing.md](docs/contributing.md).
