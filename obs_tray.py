#!/usr/bin/env python3
"""OneBuntuSync tray app — the top-right icon and the always-on two-way sync loop.

Click the icon for: a status line, the last sync actions (timestamp + direction, newest first,
scrolls when long), Sync now, Pause/Resume, Open local folder, Open online folder, Quit.
Conflicts raise a desktop notification. On first ever start it runs the setup dialogs.

Needs: python3-gi, gir1.2-gtk-3.0, gir1.2-ayatanaappindicator3-0.1, libnotify-bin (see install.sh).
"""
import collections
import datetime as dt
import shutil
import subprocess
import threading
import time
from html import escape
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib  # noqa: E402

_IND = None
for _v in ("AyatanaAppIndicator3", "AppIndicator3"):
    try:
        gi.require_version(_v, "0.1")
        _IND = __import__("gi.repository", fromlist=[_v])
        _IND = getattr(_IND, _v)
        break
    except (ValueError, ImportError):
        continue
if _IND is None:
    raise SystemExit("Missing tray binding. Run: sudo apt install gir1.2-ayatanaappindicator3-0.1")

import obs_client
import obs_config
import obs_cookies
import obs_sync
import obs_firstrun

ICONS = {"idle": "emblem-ok-symbolic", "sync": "emblem-synchronizing-symbolic",
         "paused": "media-playback-pause-symbolic", "error": "dialog-warning-symbolic",
         "offline": "network-offline-symbolic"}
RECENT_SHOW = 12  # rows shown in the dropdown (older ones scroll off / are kept in memory)
APP_NAME = "OneBuntuSync"  # shown bold at the top of the dropdown so it's obvious what it is


def notify(title, body):
    try:
        subprocess.Popen(["notify-send", "-a", APP_NAME, title, body],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except FileNotFoundError:
        pass


class Tray:
    def __init__(self, cfg):
        self.cfg = cfg
        self.paused = False
        self.wake = threading.Event()
        self.stop = threading.Event()
        self.status = "starting…"
        self.recent = collections.deque(maxlen=200)  # (hh:mm:ss, glyph, rel)
        self._kmsi_last = 0.0  # last time we auto-opened the browser to refresh the session

        self.ind = _IND.Indicator.new("onebuntusync", ICONS["idle"],
                                      _IND.IndicatorCategory.APPLICATION_STATUS)
        self.ind.set_status(_IND.IndicatorStatus.ACTIVE)
        self.ind.set_title(APP_NAME)
        self._build_menu()
        threading.Thread(target=self.loop, daemon=True).start()

    # ---- menu (main thread) ----
    def _build_menu(self):
        m = Gtk.Menu()

        def item(label, cb=None, enabled=True):
            it = Gtk.MenuItem(label=label)
            it.set_sensitive(enabled)
            if cb:
                it.connect("activate", cb)
            m.append(it)
            return it

        def markup_item(markup, enabled=False):
            it = Gtk.MenuItem()
            lbl = Gtk.Label()
            lbl.set_markup(markup)
            lbl.set_xalign(0)
            it.add(lbl)
            it.set_sensitive(enabled)
            m.append(it)
            return it

        # Top row: tool name bold and at full brightness (sensitive, so GTK doesn't grey it),
        # the status next to it dimmed via alpha so it keeps the muted look of the other rows.
        markup_item(
            f"<b>{escape(APP_NAME)}</b>  -  <span alpha='55%'>{escape(self.status)}</span>",
            enabled=True,
        )
        m.append(Gtk.SeparatorMenuItem())
        if self.recent:
            item("Recent activity", enabled=False)
            for ts, glyph, rel in list(self.recent)[-RECENT_SHOW:][::-1]:
                name = rel if len(rel) <= 48 else "…" + rel[-47:]
                item(f"  {ts}  {glyph}  {name}", enabled=False)
        else:
            item("No activity yet", enabled=False)
        m.append(Gtk.SeparatorMenuItem())
        item("Sync now", self.on_now)
        item("Resume" if self.paused else "Pause", self.on_pause)
        m.append(Gtk.SeparatorMenuItem())
        item("Open local folder", self.on_local)
        item("Open online folder", self.on_cloud)
        m.append(Gtk.SeparatorMenuItem())
        item("Quit", self.on_quit)
        m.show_all()
        self.ind.set_menu(m)

    def refresh(self, status=None, icon=None):
        def _do():
            if status is not None:
                self.status = status
            if icon is not None:
                self.ind.set_icon_full(ICONS.get(icon, ICONS["idle"]), icon)
            self._build_menu()
            return False
        GLib.idle_add(_do)

    # ---- actions ----
    def on_now(self, _):
        self.paused = False
        self.wake.set()

    def on_pause(self, _):
        self.paused = not self.paused
        self.refresh(status="Paused" if self.paused else "Resuming…",
                     icon="paused" if self.paused else "sync")

    def on_local(self, _):
        subprocess.Popen(["xdg-open", self.cfg["local_root"]])

    def on_cloud(self, _):
        subprocess.Popen(["xdg-open", self.cloud_url()])

    def cloud_url(self):
        """The online folder link, trimmed to what's needed (keeps id/listurl, drops view state)."""
        url = self.cfg.get("remote_url") or f"https://{self.cfg['host']}"
        try:
            u = urlsplit(url)
            q = [(k, v) for k, v in parse_qsl(u.query) if k in ("id", "listurl")]
            return urlunsplit((u.scheme, u.netloc, u.path, urlencode(q, quote_via=quote), ""))
        except ValueError:
            return url

    def kmsi_reopen(self):
        """SharePoint refused the session cookie on IPv4 and IPv6 alike (917656), so the browser
        session itself is stale: visiting the site usually re-mints it via SSO, so open the
        online folder — explicitly in Firefox, whose cookie jar the sync reads (the default
        browser may be a different one). A running Firefox gets a new tab, otherwise a new
        session starts. At most once per 15 min.
        Silent on purpose — no desktop notification; the tray status line and the journal
        carry the state. If sync stays red: sign out and back in with 'Stay signed in' = yes."""
        if time.time() - self._kmsi_last < 900:
            return
        self._kmsi_last = time.time()
        ff = shutil.which("firefox")
        subprocess.Popen([ff, self.cloud_url()] if ff else ["xdg-open", self.cloud_url()],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        obs_sync.log("[SIGN-IN] session cookie refused (917656) — opened the online folder in "
                     "Firefox to refresh the session")

    def on_quit(self, _):
        self.stop.set()
        Gtk.main_quit()

    # ---- worker ----
    def loop(self):
        iv = self.cfg.get("interval_sec", 15)
        while not self.stop.is_set():
            if self.paused:
                self.refresh(status="Paused", icon="paused")
                self.wake.wait(timeout=1); self.wake.clear()
                continue
            if not obs_cookies.has_session(self.cfg["host"]):
                self.refresh(status="⚠ No OneDrive session — sign in in Firefox", icon="offline")
                self.wake.wait(timeout=5); self.wake.clear()
                continue
            self.refresh(status="Syncing…", icon="sync")
            try:
                s = obs_sync.run_once(self.cfg, apply=True)
            except Exception as e:
                s = {"ok": False, "error": f"{type(e).__name__}: {e}"[:140], "actions": [],
                     "kmsi": isinstance(e, obs_client.KmsiRejected)}
            now = dt.datetime.now().strftime("%H:%M:%S")
            for glyph, rel in s.get("actions", []):
                self.recent.append((now, glyph, rel))
            if s.get("conflicts"):
                for glyph, rel in s.get("actions", []):
                    if "conflict" in glyph:
                        notify("Sync conflict", f"{rel}\nBoth versions kept — see the (conflicted copy) file.")
            if s.get("ok"):
                n = len(s.get("actions", []))
                st = (f"Synced {n} change{'s' if n != 1 else ''} · {now[:5]}" if n else f"Up to date · {now[:5]}")
                ic = "error" if s.get("deletes_blocked") else "idle"
                if s.get("deletes_blocked"):
                    st = f"⚠ deletes held (bulk guard) · {now[:5]}"
            else:
                st = f"Error · {now[:5]}"; ic = "error"
                if s.get("kmsi"):
                    st = f"⚠ sign-in refused, refreshing in Firefox · {now[:5]}"
                    self.kmsi_reopen()
                elif s.get("error"):
                    notify(f"{APP_NAME} error", s["error"])
            self.refresh(status=st, icon=ic)
            for _ in range(iv):
                if self.stop.is_set() or self.wake.is_set():
                    break
                time.sleep(1)
            self.wake.clear()


def main():
    if not obs_config.exists():
        cfg = obs_firstrun.run_first_setup()
        if not cfg:
            return  # cancelled / failed -> exit cleanly
    else:
        cfg = obs_config.load()
    Tray(cfg)
    Gtk.main()


if __name__ == "__main__":
    main()
