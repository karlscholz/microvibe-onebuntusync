"""Read SharePoint/OneDrive session cookies straight from the local Firefox profile.

Firefox stores cookies in a *plaintext* sqlite db (unlike Chrome/Edge which encrypt them),
so no keyring, no decryption, no external library is needed. We copy the db first (it may be
locked while Firefox runs) and read it with the stdlib.

The daemon re-reads these periodically, so whenever you browse OneDrive/SharePoint in Firefox
and the session refreshes, the sync automatically picks up the fresh FedAuth cookie.
"""
import glob
import os
import shutil
import sqlite3
import tempfile
import time

FF_GLOBS = [
    "~/snap/firefox/common/.mozilla/firefox/*/cookies.sqlite",
    "~/.mozilla/firefox/*/cookies.sqlite",
    "~/.var/app/org.mozilla.firefox/.mozilla/firefox/*/cookies.sqlite",  # flatpak
]


def _profiles():
    out = []
    for g in FF_GLOBS:
        for p in glob.glob(os.path.expanduser(g)):
            # skip obvious non-profile dirs
            if os.path.isfile(p):
                out.append(p)
    # newest-modified profile first (most likely the active session)
    return sorted(out, key=os.path.getmtime, reverse=True)


def _host_matches(cookie_host, host):
    """A cookie applies to `host` if its domain is the host itself or a dot-suffix parent."""
    if cookie_host == host:
        return True
    if cookie_host.startswith(".") and host.endswith(cookie_host):
        return True
    return False


def read_cookies(host, auth_only=False):
    """Return {name: value} of cookies that apply to `host`, merged across Firefox profiles.

    auth_only=True keeps just the session-relevant ones (FedAuth/rtFa/SPA_RT/EdgeAccessCookie).
    """
    wanted = {"FedAuth", "rtFa", "SPA_RT", "EdgeAccessCookie"}
    ck = {}
    for prof in _profiles():
        tmp = tempfile.mktemp(suffix=".sqlite")
        try:
            shutil.copy(prof, tmp)
            db = sqlite3.connect(tmp)
            try:
                rows = db.execute(
                    "select host, name, value, expiry from moz_cookies"
                ).fetchall()
            finally:
                db.close()
        except Exception:
            continue
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        now = time.time()
        for chost, name, value, expiry in rows:
            if not _host_matches(chost, host):
                continue
            if expiry and 0 < expiry < now:  # expired (0 = session cookie, keep)
                continue
            if auth_only and name not in wanted:
                continue
            # don't let a parent-domain cookie overwrite an exact-host one
            if name in ck and chost.startswith("."):
                continue
            ck[name] = value
    return ck


def cookie_header(host):
    """Build a Cookie: header string for `host`, or '' if no session cookie is present."""
    ck = read_cookies(host)
    if "FedAuth" not in ck:
        return ""
    return "; ".join(f"{k}={v}" for k, v in ck.items())


def has_session(host):
    return "FedAuth" in read_cookies(host, auth_only=True)


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        sys.exit("usage: obs_cookies.py <host, e.g. yourtenant-my.sharepoint.com>")
    h = sys.argv[1]
    ck = read_cookies(h)
    print(f"{h}: {len(ck)} cookies")
    for k in sorted(ck):
        print(f"  {k} = {ck[k][:24]}{'...' if len(ck[k]) > 24 else ''}  ({len(ck[k])} chars)")
    print("session usable:", has_session(h))
