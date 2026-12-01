"""First-run setup: ask for the local folder and the OneDrive link via GTK dialogs, check the
browser session and that both sides are empty, then write the config. Returns the cfg dict, or
None if the user cancelled or a check failed (in which case it shows why and they restart)."""
import os

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

import obs_client
import obs_cookies
import obs_config

APP = "OneBuntuSync"


def _msg(kind, title, text, buttons=Gtk.ButtonsType.OK):
    d = Gtk.MessageDialog(transient_for=None, modal=True, message_type=kind, buttons=buttons, text=title)
    d.format_secondary_text(text)
    d.set_title(APP)
    r = d.run()
    d.destroy()
    return r


def _ask_folder():
    d = Gtk.FileChooserDialog(title=f"{APP} – choose the LOCAL folder to sync",
                              action=Gtk.FileChooserAction.SELECT_FOLDER)
    d.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, "Use this folder", Gtk.ResponseType.OK)
    d.set_title(APP)
    d.set_current_folder(os.path.expanduser("~"))  # start in the home dir, not the repo/cwd
    path = d.get_filename() if d.run() == Gtk.ResponseType.OK else None
    d.destroy()
    return path


def _ask_url():
    d = Gtk.Dialog(title=APP, modal=True)
    d.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, "OK", Gtk.ResponseType.OK)
    box = d.get_content_area()
    box.set_spacing(8)
    box.set_border_width(12)
    lbl = Gtk.Label(label="Open your OneDrive folder in the browser and paste its link here:")
    lbl.set_xalign(0)
    entry = Gtk.Entry()
    entry.set_width_chars(60)
    entry.set_placeholder_text("https://<tenant>-my.sharepoint.com/personal/.../Documents/<folder>")
    entry.set_activates_default(True)
    d.set_default_response(Gtk.ResponseType.OK)
    box.add(lbl)
    box.add(entry)
    box.show_all()
    url = entry.get_text().strip() if d.run() == Gtk.ResponseType.OK else None
    d.destroy()
    return url or None


def run_first_setup():
    # 1) up-front warning: both sides must be empty
    if _msg(Gtk.MessageType.WARNING, "Both folders must be EMPTY",
            "Before the first sync, BOTH your local folder and the online OneDrive folder must be "
            "empty — so your files only ever flow one clean way the first time and nothing clashes.\n\n"
            "Make sure you're also signed in to this OneDrive in Firefox.\n\nEmpty them, then continue.",
            buttons=Gtk.ButtonsType.OK_CANCEL) != Gtk.ResponseType.OK:
        return None

    # 2) pick local folder
    local = _ask_folder()
    if not local:
        return None

    # 3) paste online link
    url = _ask_url()
    if not url:
        return None

    try:
        host, web, folder = obs_client.parse_target(url)
    except Exception:
        host = web = folder = None
    if not host or not web or not folder:
        _msg(Gtk.MessageType.ERROR, "That link didn't parse",
             "I couldn't read a OneDrive/SharePoint folder out of that link. Open the folder in the "
             "browser and copy the address bar URL, then start again.")
        return None

    # 4) browser session present for that host?
    if not obs_cookies.has_session(host):
        _msg(Gtk.MessageType.ERROR, "Not signed in in Firefox",
             f"No OneDrive session found for {host}. Open it in Firefox, sign in, then start again.")
        return None

    sp = obs_client.SP(host, web)

    # 5) both sides empty?
    local_items = [n for n in os.listdir(local)] if os.path.isdir(local) else []
    try:
        rf, rd = sp.list_folder(folder)
    except Exception as e:
        _msg(Gtk.MessageType.ERROR, "Couldn't read the online folder",
             f"{str(e)[:200]}\n\nCheck the link and that you're signed in, then start again.")
        return None
    if local_items or rf or rd:
        who = []
        if local_items:
            who.append(f"local ({len(local_items)} item(s))")
        if rf or rd:
            who.append(f"online ({len(rf) + len(rd)} item(s))")
        _msg(Gtk.MessageType.ERROR, "Folders are not empty",
             "Both must be empty for the first run: " + " and ".join(who) + " still has files.\n\n"
             "Empty them (or pick empty folders) and start again.")
        return None

    cfg = {"host": host, "web": web, "remote_folder": folder, "remote_url": url,
           "local_root": os.path.abspath(local)}
    cfg.update({k: v for k, v in obs_config.DEFAULTS.items()})
    obs_config.save(cfg)
    _msg(Gtk.MessageType.INFO, "All set",
         f"Syncing:\n  {cfg['local_root']}\n  <->  {host}{folder}\n\nDrop files in either side and they "
         "sync automatically. The tray icon shows recent activity.")
    return obs_config.load()
