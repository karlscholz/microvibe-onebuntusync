"""Minimal SharePoint / OneDrive REST client authenticated with the browser's session cookie.

Only the stdlib. Works against any *.sharepoint.com web the Firefox session can reach:
  - a team site:        https://<tenant>.sharepoint.com/sites/<name>
  - personal OneDrive:  https://<tenant>-my.sharepoint.com/personal/<user>

Reads use the FedAuth cookie (GET needs no digest). Writes (upload / create folder) additionally
need an X-RequestDigest token fetched from _api/contextinfo.
"""
import http.client
import json
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from urllib.parse import unquote, urlparse

import obs_cookies

UA = "Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0"


class KmsiRejected(RuntimeError):
    """401 + X-MSDAVEXT_Error 917656: SharePoint does not accept the session cookie for this
    request. It is the generic "not signed in" answer for API calls — an absent or garbage cookie
    gets exactly the same — so it means either the browser session really is gone / not
    persistent ('Keep me signed in' not set), or it is valid but tied to another network address
    (see _FAMILY). Re-visiting the site in the browser re-mints the cookie in the first case."""


# Address family the requests go out on: 0 = system default order, else AF_INET6 / AF_INET.
# SharePoint ties a session to the network address the browser signed in from. On a dual-stack
# network Firefox usually talks IPv6 while Python's resolver order may put IPv4 first, and the
# very same cookie is then refused with 917656 — no browser visit can fix that. So SP._req
# retries a refused request on the other family and remembers the one that worked.
_FAMILY = 0
_OPENERS = {}


def _opener(family):
    """A urllib opener whose HTTPS connections use only `family` (0 = the stock opener)."""
    if family not in _OPENERS:
        if not family:
            _OPENERS[family] = urllib.request.build_opener()
        else:
            def create_connection(address, timeout=None, source_address=None, **_kw):
                host, port = address
                err = None
                for af, kind, proto, _, sa in socket.getaddrinfo(host, port, family,
                                                                 socket.SOCK_STREAM):
                    sock = None
                    try:
                        sock = socket.socket(af, kind, proto)
                        if isinstance(timeout, (int, float)):
                            sock.settimeout(timeout)
                        if source_address:
                            sock.bind(source_address)
                        sock.connect(sa)
                        return sock
                    except OSError as e:
                        err = e
                        if sock is not None:
                            sock.close()
                raise err or OSError(f"no address of family {family} for {host}")

            class Conn(http.client.HTTPSConnection):
                def __init__(self, *a, **kw):
                    super().__init__(*a, **kw)
                    self._create_connection = create_connection

            class Handler(urllib.request.HTTPSHandler):
                def https_open(self, req):
                    return self.do_open(Conn, req, context=self._context)

            _OPENERS[family] = urllib.request.build_opener(Handler())
    return _OPENERS[family]
CHUNK = 10 * 1024 * 1024          # 10 MB chunk for large uploads
SIMPLE_MAX = 10 * 1024 * 1024     # files <= this go in one POST


def parse_target(url_or_path):
    """A OneDrive/SharePoint folder URL (or raw server-relative path) -> (host, web, folder).

    web    = server-relative path of the owning web (/sites/x, /personal/x, or '')
    folder = server-relative path of the folder to sync
    """
    host = None
    if url_or_path.startswith("http"):
        u = urlparse(url_or_path)
        host = u.netloc
        q = urllib.parse.parse_qs(u.query)
        if "id" in q:
            folder = q["id"][0]
        elif "RootFolder" in q:
            folder = q["RootFolder"][0]
        else:
            folder = unquote(u.path)
        # a listurl query (shared links) overrides the host
        if "listurl" in q:
            host = urlparse(q["listurl"][0]).netloc or host
    else:
        folder = url_or_path
    folder = "/" + folder.strip("/")
    # strip a trailing /Forms/AllItems.aspx or a file component if present
    for marker in ("/Forms/", "/_layouts/"):
        if marker in folder:
            folder = folder.split(marker)[0]
    web = ""
    for pat in ("/sites/", "/teams/", "/personal/"):
        if folder.startswith(pat):
            seg = folder.split("/", 3)
            web = "/" + seg[1] + "/" + seg[2]
            break
    return host, web, folder


class SP:
    def __init__(self, host, web):
        self.host = host
        self.web = web.rstrip("/")
        self.base = f"https://{host}{self.web}/_api"
        self._digest = None

    # ---- low level -------------------------------------------------------
    def _headers(self, extra=None):
        ch = obs_cookies.cookie_header(self.host)
        if not ch:
            raise RuntimeError(
                f"no Firefox session cookie for {self.host}. "
                f"Open https://{self.host} in Firefox and sign in, then retry."
            )
        h = {
            "Cookie": ch,
            "Accept": "application/json;odata=nometadata",
            "User-Agent": UA,
        }
        if extra:
            h.update(extra)
        return h

    def _req(self, path, method="GET", data=None, extra=None, raw=False, timeout=60):
        """One API call on the address family the session is valid on (see _FAMILY).

        A 917656 refusal is retried on the other family before it counts as "not signed in";
        a refused request was not executed, so repeating it (also a POST) is safe.
        """
        global _FAMILY
        args = (path, method, data, extra, raw, timeout)
        try:
            return self._req_once(*args, family=_FAMILY)
        except KmsiRejected as refused:
            for fam in (socket.AF_INET6, socket.AF_INET):
                if fam == _FAMILY:
                    continue
                try:
                    out = self._req_once(*args, family=fam)
                except KmsiRejected:
                    continue
                except urllib.error.URLError:
                    continue            # that family is not routable on this network
                except RuntimeError:
                    _FAMILY = fam       # signed in on this family — this is a real API error
                    raise
                _FAMILY = fam
                return out
            raise refused
        except urllib.error.URLError:
            if not _FAMILY:
                raise
            _FAMILY = 0                 # the pinned family is gone (network change): unpin, retry
            return self._req(*args)

    def _req_once(self, path, method, data, extra, raw, timeout, family):
        url = path if path.startswith("http") else self.base + path
        req = urllib.request.Request(url, data=data, method=method, headers=self._headers(extra))
        try:
            with _opener(family).open(req, timeout=timeout) as r:
                body = r.read()
                return (r.status, body) if raw else (r.status, json.loads(body) if body else {})
        except urllib.error.HTTPError as e:
            detail = e.read()[:500].decode("utf-8", "replace")
            # SharePoint often sends an empty 401 body; the real reason sits in this header.
            dav = e.headers.get("X-MSDAVEXT_Error", "")
            if dav:
                detail = (detail + "\n" if detail else "") + unquote(dav.replace("+", " "))
            if dav.startswith("917656"):
                detail += (
                    f"\n=> SharePoint did not accept the browser's session cookie (the generic"
                    f" 'not signed in' answer; IPv4 and IPv6 are both tried before giving up)."
                    f"\n=> Fix: open https://{self.host} in Firefox once (a fresh page load usually"
                    f" restores the session). If that alone doesn't help: sign out, sign"
                    f" back in and answer 'Stay signed in?' / 'Angemeldet bleiben?' with YES."
                )
            cls = KmsiRejected if dav.startswith("917656") else RuntimeError
            raise cls(f"HTTP {e.code} {method} {url}\n{detail}") from None

    def digest(self, refresh=False):
        if self._digest is None or refresh:
            _, j = self._req("/contextinfo", method="POST", data=b"")
            self._digest = j.get("FormDigestValue") or j.get("GetContextWebInformation", {}).get("FormDigestValue")
        return self._digest

    def _write_headers(self, extra=None):
        h = {"X-RequestDigest": self.digest()}
        if extra:
            h.update(extra)
        return h

    # ---- reads -----------------------------------------------------------
    def web_title(self):
        _, j = self._req("/web?$select=Title,ServerRelativeUrl")
        return j.get("Title"), j.get("ServerRelativeUrl")

    @staticmethod
    def _q(server_rel):
        return urllib.parse.quote(server_rel.replace("'", "''"), safe="")

    def list_folder(self, server_rel):
        """Return (files, folders): files=[(name,length,mtime,etag)], folders=[name]."""
        p = (f"/web/GetFolderByServerRelativePath(decodedurl='{self._q(server_rel)}')"
             f"?$expand=Files,Folders&$select=Files/Name,Files/Length,Files/TimeLastModified,Files/ETag,Folders/Name")
        _, j = self._req(p)
        files = [(f["Name"], int(f["Length"]), f.get("TimeLastModified"), f.get("ETag", ""))
                 for f in j.get("Files", [])]
        folders = [d["Name"] for d in j.get("Folders", []) if not d["Name"].startswith("Forms")]
        return files, folders

    def download(self, file_rel):
        """Return the file's bytes."""
        p = f"/web/GetFileByServerRelativePath(decodedurl='{self._q(file_rel)}')/$value"
        _, body = self._req(p, raw=True, timeout=300)
        return body

    def walk(self, root_rel, skip=None):
        """Yield (relpath, length, mtime) for every file under root_rel (recursive)."""
        stack = [("", root_rel)]
        while stack:
            rel, abspath = stack.pop()
            files, folders = self.list_folder(abspath)
            for name, length, mtime, _etag in files:
                yield (rel + name, length, mtime)
            for d in folders:
                if skip and skip(d):
                    continue
                stack.append((rel + d + "/", abspath + "/" + d))

    # ---- writes ----------------------------------------------------------
    def folder_exists(self, server_rel):
        # NB: GetFolderByServerRelativePath returns HTTP 200 with Exists=false for a missing
        # folder (it does NOT 404), so we must read the Exists property, not just the status.
        try:
            _, j = self._req(f"/web/GetFolderByServerRelativePath(decodedurl='{self._q(server_rel)}')?$select=Exists")
            return bool(j.get("Exists", False))
        except RuntimeError as e:
            if "HTTP 404" in str(e):
                return False
            raise

    def ensure_folder(self, server_rel):
        """Create server_rel and any missing parents under self.web (idempotent, locale-proof).

        Uses the parent folder's AddSubFolderUsingPath -- folders made via web/folders/addUsingPath
        read fine but are NOT writable (not registered as document-library items).
        """
        base = self.web  # e.g. /sites/X or /personal/x
        rest = server_rel[len(base):].strip("/") if server_rel.startswith(base) else server_rel.strip("/")
        parent = base
        for seg in rest.split("/"):
            if not seg:
                continue
            cur = parent + "/" + seg
            if not self.folder_exists(cur):
                p = (f"/web/GetFolderByServerRelativePath(decodedurl='{self._q(parent)}')"
                     f"/AddSubFolderUsingPath(decodedurl='{self._q(seg)}')")
                try:
                    self._req(p, method="POST", data=b"", extra=self._write_headers())
                except RuntimeError as e:
                    if "HTTP 403" in str(e):  # digest expired
                        self.digest(refresh=True)
                        self._req(p, method="POST", data=b"", extra=self._write_headers())
                    elif not self.folder_exists(cur):  # genuine failure
                        raise
            parent = cur

    def delete(self, server_rel, is_folder=False):
        """Delete (recycle) a file or folder by server-relative path."""
        api = "GetFolderByServerRelativePath" if is_folder else "GetFileByServerRelativePath"
        p = f"/web/{api}(decodedurl='{self._q(server_rel)}')"
        try:
            self._req(p, method="POST", data=b"",
                      extra=self._write_headers({"X-HTTP-Method": "DELETE", "If-Match": "*"}))
        except RuntimeError as e:
            if "HTTP 403" in str(e):
                self.digest(refresh=True)
                self._req(p, method="POST", data=b"",
                          extra=self._write_headers({"X-HTTP-Method": "DELETE", "If-Match": "*"}))
            else:
                raise

    def move(self, src_rel, dst_rel):
        """Server-side move/rename a file (keeps version history & share links). Overwrites dest."""
        p = (f"/web/GetFileByServerRelativePath(decodedurl='{self._q(src_rel)}')"
             f"/MoveTo(newurl='{self._q(dst_rel)}',flags=1)")
        try:
            self._req(p, method="POST", data=b"", extra=self._write_headers())
        except RuntimeError as e:
            if "HTTP 403" in str(e):
                self.digest(refresh=True)
                self._req(p, method="POST", data=b"", extra=self._write_headers())
            else:
                raise

    def upload(self, folder_rel, name, content):
        """Upload bytes `content` as `name` into folder_rel (server-relative). Overwrites."""
        if len(content) <= SIMPLE_MAX:
            return self._upload_simple(folder_rel, name, content)
        return self._upload_chunked(folder_rel, name, content)

    def _upload_simple(self, folder_rel, name, content):
        p = (f"/web/GetFolderByServerRelativePath(decodedurl='{self._q(folder_rel)}')"
             f"/Files/AddUsingPath(decodedurl='{self._q(name)}',overwrite=true)")
        # Retry on 404 (folder may still be settling) with a short backoff; refresh digest on 403.
        last = None
        for d in (0, 1, 2, 4):
            if d:
                time.sleep(d)
            try:
                hdr = self._write_headers({"Content-Type": "application/octet-stream"})
                return self._req(p, method="POST", data=content, extra=hdr)
            except RuntimeError as e:
                last = e
                if "HTTP 403" in str(e):
                    self.digest(refresh=True)
                elif "HTTP 404" in str(e):
                    self.ensure_folder(folder_rel)
                else:
                    raise
        raise last

    def _upload_chunked(self, folder_rel, name, content):
        file_rel = folder_rel + "/" + name
        # 1) create (or truncate) the file empty
        self._upload_simple(folder_rel, name, b"")
        uid = str(uuid.uuid4())
        fq = self._q(file_rel)
        view = memoryview(content)
        offset = 0
        total = len(content)
        # first chunk -> StartUpload
        first = bytes(view[0:CHUNK])
        self._req(f"/web/GetFileByServerRelativePath(decodedurl='{fq}')/StartUpload(uploadId=guid'{uid}')",
                  method="POST", data=first, extra=self._write_headers())
        offset = len(first)
        # middle chunks -> ContinueUpload
        while total - offset > CHUNK:
            chunk = bytes(view[offset:offset + CHUNK])
            self._req(f"/web/GetFileByServerRelativePath(decodedurl='{fq}')"
                      f"/ContinueUpload(uploadId=guid'{uid}',fileOffset={offset})",
                      method="POST", data=chunk, extra=self._write_headers())
            offset += len(chunk)
        # last chunk -> FinishUpload
        last = bytes(view[offset:total])
        self._req(f"/web/GetFileByServerRelativePath(decodedurl='{fq}')"
                  f"/FinishUpload(uploadId=guid'{uid}',fileOffset={offset})",
                  method="POST", data=last, extra=self._write_headers())
        return (200, {"chunked": True, "bytes": total})


if __name__ == "__main__":
    import sys

    host, web, folder = parse_target(sys.argv[1])
    print(f"host={host}  web={web}  folder={folder}")
    sp = SP(host, web)
    print("web:", sp.web_title())
    files, folders = sp.list_folder(folder)
    print(f"folder has {len(files)} files, {len(folders)} subfolders")
    for n, l, m, e in files[:10]:
        print(f"  {l:>12,}  {m}  {n}")
    for d in folders[:10]:
        print(f"  <dir> {d}")
