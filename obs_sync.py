#!/usr/bin/env python3
"""Two-way sync between a local folder and OneDrive, using the Nextcloud desktop client's algorithm
(change-detection via a sync journal + checksum-based conflict handling).

Per file the journal records the last-synced state: local size+mtime+sha1, and the server ETag.
Each cycle:
  * local changed  = (size,mtime) differ from journal AND sha1 differs
  * remote changed = ETag differs from journal
  * one side changed            -> propagate that direction
  * both changed                -> compare content: identical reconciles silently; divergent KEEPS
                                   BOTH (server keeps the name, local copy -> 'name (conflicted copy
                                   <ts>).ext'). Nothing is ever lost.
  * present one side, in journal -> deleted on the other side -> propagate the delete
  * deleted one side but edited the other -> the edit wins (restore)

Deletions only propagate for files already in the journal, so "never synced" is never mistaken for
"deleted". Safety rails: empty-local guard, bulk-delete guard, SharePoint Recycle Bin undo.

CLI:  obs_sync.py status | once [--apply] | watch [--apply]   (+ --force-deletes)
"""
import datetime as dt
import fnmatch
import hashlib
import os
import sqlite3
import sys
import time

import obs_client
import obs_config


def log(msg):
    print(f"{dt.datetime.now():%H:%M:%S} {msg}", flush=True)


# ---------------- local scan helpers ----------------
def ignored(name, patterns):
    return any(fnmatch.fnmatch(name, p) for p in patterns)


def scan_local(root, ignore):
    files, dirs = {}, set()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not ignored(d, ignore)]
        reldir = os.path.relpath(dirpath, root)
        reldir = "" if reldir == "." else reldir.replace(os.sep, "/")
        if reldir:
            dirs.add(reldir)
        for fn in filenames:
            if ignored(fn, ignore):
                continue
            rel = (reldir + "/" + fn) if reldir else fn
            try:
                st = os.stat(os.path.join(dirpath, fn))
            except OSError:
                continue
            files[rel] = (st.st_size, int(st.st_mtime))
    return files, dirs


def sha1(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


# ---------------- journal ----------------
def _jdb():
    obs_config.ensure_state_dir()
    db = sqlite3.connect(obs_config.JOURNAL_PATH)
    db.execute("CREATE TABLE IF NOT EXISTS j(rel TEXT PRIMARY KEY, size INT, mtime INT, sha1 TEXT, etag TEXT)")
    return db


def load_journal():
    db = _jdb()
    d = {rel: {"size": s, "mtime": m, "sha1": h, "etag": e} for rel, s, m, h, e in db.execute("SELECT * FROM j")}
    db.close()
    return d


def write_journal(entries):
    db = _jdb()
    db.execute("DELETE FROM j")
    db.executemany("INSERT INTO j VALUES(?,?,?,?,?)",
                   [(rel, e["size"], e["mtime"], e["sha1"], e["etag"]) for rel, e in entries.items()])
    db.commit()
    db.close()


# ---------------- remote scan ----------------
def scan_remote(sp, root_rel):
    files, dirs = {}, set()
    stack = [("", root_rel)]
    while stack:
        rel, abspath = stack.pop()
        fs, folders = sp.list_folder(abspath)
        for name, length, mtime, etag in fs:
            files[rel + name] = {"size": length, "etag": etag, "mtime": mtime}
        for d in folders:
            dr = rel + d
            dirs.add(dr)
            stack.append((dr + "/", abspath + "/" + d))
    return files, dirs


# ---------------- decision ----------------
def classify(local, remote, journal, lroot):
    """del_local = delete on the LOCAL side; del_remote = delete on the SERVER.
    resolve = needs a content compare at apply time (both-new or both-changed)."""
    up, down, del_local, del_remote, resolve = [], [], [], [], []
    for rel in set(local) | set(remote) | set(journal):
        L = local.get(rel)
        R = remote.get(rel)
        j = journal.get(rel)

        def l_changed():
            if not L or not j:
                return L is not None
            if L[0] == j["size"] and L[1] == j["mtime"]:
                return False
            return sha1(os.path.join(lroot, rel)) != j["sha1"]

        def r_changed():
            return bool(R) and (not j or R["etag"] != j["etag"])

        if L and R:
            if not j:
                resolve.append(rel)
            else:
                lc, rc = l_changed(), r_changed()
                if lc and rc:
                    resolve.append(rel)
                elif lc:
                    up.append(rel)
                elif rc:
                    down.append(rel)
        elif L and not R:
            if not j:
                up.append(rel)
            elif l_changed():
                up.append(rel)                      # server-deleted but locally edited -> restore up
            else:
                del_local.append(rel)               # was synced, server deleted -> delete LOCAL
        elif R and not L:
            if not j:
                down.append(rel)
            elif r_changed():
                down.append(rel)                    # locally-deleted but server edited -> restore down
            else:
                del_remote.append(rel)              # was synced, deleted locally -> delete SERVER
    return {"up": up, "down": down, "del_local": del_local, "del_remote": del_remote, "resolve": resolve}


# ---------------- apply ----------------
def conflict_name(rel):
    stem, ext = os.path.splitext(rel)
    return f"{stem} (conflicted copy {dt.datetime.now():%Y-%m-%d %H%M%S}){ext}"


def run_once(cfg, apply=False, force_deletes=False):
    host, web, root = cfg["host"], cfg["web"], cfg["remote_folder"]
    lroot, ignore = cfg["local_root"], cfg.get("ignore", [])
    if not os.path.isdir(lroot):
        log(f"!! local root {lroot} missing -- refusing")
        return {"ok": False, "reason": "no_local_root", "actions": []}
    sp = obs_client.SP(host, web)
    local, ldirs = scan_local(lroot, ignore)
    remote, rdirs = scan_remote(sp, root)
    journal = load_journal()

    if not local and journal and remote:
        log(f"!! SAFETY: local empty but {len(journal)} files were synced & cloud has {len(remote)}. Refusing.")
        return {"ok": False, "reason": "empty_local_guard", "actions": []}

    acts = classify(local, remote, journal, lroot)

    conflicts = []
    for rel in acts["resolve"]:
        with open(os.path.join(lroot, rel), "rb") as f:
            lb = f.read()
        rb = sp.download(root + "/" + rel)
        if hashlib.sha1(lb).hexdigest() != hashlib.sha1(rb).hexdigest():
            conflicts.append((rel, rb))

    deletions = len(acts["del_local"]) + len(acts["del_remote"])
    guard = max(cfg.get("delete_guard_min", 50),
                int(max(len(local), len(remote)) * cfg.get("delete_guard_pct", 20) / 100))
    blocked = deletions > guard and not force_deletes

    verb = "APPLY" if apply else "dry-run"
    log(f"[{verb}] ↑{len(acts['up'])} ↓{len(acts['down'])} conflict={len(conflicts)} "
        f"del-local={len(acts['del_local'])} del-remote={len(acts['del_remote'])} "
        f"(local={len(local)} cloud={len(remote)})")
    if blocked:
        log(f"!! SAFETY: {deletions} deletions exceed guard ({guard}); SKIPPING deletes. Use --force-deletes.")

    planned = ([("↑ up", r) for r in acts["up"]] + [("↓ down", r) for r in acts["down"]]
               + [("⚑ conflict", r) for r, _ in conflicts]
               + ([] if blocked else [("✗ local", r) for r in acts["del_local"]]
                  + [("✗ cloud", r) for r in acts["del_remote"]]))
    if not apply:
        return {"ok": True, "applied": False, "up": len(acts["up"]), "down": len(acts["down"]),
                "conflicts": len(conflicts), "del_local": len(acts["del_local"]),
                "del_remote": len(acts["del_remote"]), "deletes_blocked": blocked,
                "local": len(local), "cloud": len(remote), "actions": planned}

    done = []
    # downloads
    for rel in acts["down"]:
        data = sp.download(root + "/" + rel)
        p = os.path.join(lroot, rel)
        os.makedirs(os.path.dirname(p) or lroot, exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)
        done.append(("↓ down", rel)); log(f"   ↓ downloaded {rel}")
    # conflicts
    for rel, rb in conflicts:
        p = os.path.join(lroot, rel)
        cp = os.path.join(lroot, conflict_name(rel))
        try:
            os.rename(p, cp)
        except OSError:
            pass
        with open(p, "wb") as f:
            f.write(rb)
        done.append(("⚑ conflict", rel)); log(f"   ⚑ conflict {rel} (local kept as {os.path.basename(cp)})")
    # uploads
    for rel in acts["up"]:
        with open(os.path.join(lroot, rel), "rb") as f:
            data = f.read()
        parent = root + "/" + os.path.dirname(rel) if os.path.dirname(rel) else root
        sp.ensure_folder(parent)
        sp.upload(parent, os.path.basename(rel), data)
        done.append(("↑ up", rel)); log(f"   ↑ uploaded {rel}")
    # deletions
    if not blocked:
        for rel in acts["del_local"]:
            try:
                os.remove(os.path.join(lroot, rel)); done.append(("✗ local", rel)); log(f"   ✗ deleted local {rel}")
            except OSError as e:
                log(f"   ! del local {rel}: {e}")
        for rel in acts["del_remote"]:
            try:
                sp.delete(root + "/" + rel); done.append(("✗ cloud", rel)); log(f"   ✗ deleted cloud {rel}")
            except RuntimeError as e:
                log(f"   ! del cloud {rel}: {str(e)[:70]}")

    rebuild_journal(sp, lroot, root, ignore, old=journal)
    log(f"[{verb}] done.")
    return {"ok": True, "applied": True, "up": len(acts["up"]), "down": len(acts["down"]),
            "conflicts": len(conflicts), "del_local": len(acts["del_local"]),
            "del_remote": len(acts["del_remote"]), "deletes_blocked": blocked,
            "local": len(local), "cloud": len(remote), "actions": done}


def rebuild_journal(sp, lroot, root, ignore, old):
    local, _ = scan_local(lroot, ignore)
    remote, _ = scan_remote(sp, root)
    entries = {}
    for rel, (sz, mt) in local.items():
        R = remote.get(rel)
        if not R:
            continue
        o = old.get(rel)
        h = o["sha1"] if (o and o["size"] == sz and o["mtime"] == mt and o["sha1"]) else sha1(os.path.join(lroot, rel))
        entries[rel] = {"size": sz, "mtime": mt, "sha1": h, "etag": R["etag"]}
    write_journal(entries)


def watch(cfg, apply=False, force_deletes=False):
    iv = cfg.get("interval_sec", 15)
    log(f"two-way watching {cfg['local_root']} <-> {cfg['host']}{cfg['remote_folder']} every {iv}s (apply={apply})")
    while True:
        try:
            run_once(cfg, apply=apply, force_deletes=force_deletes)
        except Exception as e:
            log(f"!! cycle error: {type(e).__name__}: {str(e)[:200]}")
        time.sleep(iv)


if __name__ == "__main__":
    args = sys.argv[1:]
    cmd = args[0] if args else "status"
    apply = "--apply" in args
    force = "--force-deletes" in args
    cfg = obs_config.load()
    if cmd == "status":
        run_once(cfg, apply=False)
    elif cmd == "once":
        run_once(cfg, apply=apply, force_deletes=force)
    elif cmd == "watch":
        watch(cfg, apply=apply, force_deletes=force)
    else:
        print(__doc__)
