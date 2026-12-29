"""Tokenless, pinned GitHub release reader. No production pins or live calls here."""
from contextlib import contextmanager
import http.client
import re
import ssl
import time
from urllib.parse import urlsplit

from stable_provider import (AssetRequest, ManifestEnvelope, RepositoryIdentity,
                             StableProvider, MAX_ARCHIVE, MAX_MANIFEST, ASSET, HEX,
                             Rejected, Cancelled, semver, strict_json, clean_integer)

API = "api.github.com"
CDN = frozenset({"release-assets.githubusercontent.com", "objects.githubusercontent.com"})
MANIFEST = "flight-nexus-windows-x64.manifest.json"
SIGNATURE = "flight-nexus-windows-x64.manifest.sig"
JSON_LIMIT = 512 * 1024
MAX_ID = 2**63 - 1
BLOCK = 128 * 1024

class GitHubTransport:
    def __init__(self, identity, *, connect=None, cancelled=lambda: False, clock=time.monotonic):
        if not isinstance(identity, RepositoryIdentity):
            raise Rejected("Public repository pin required")
        identity.validate()
        self.identity, self.cancelled, self.clock = identity, cancelled, clock
        self.base = "/repos/" + identity.full_name
        self._connect = connect or self._verified_connection

    @staticmethod
    def _verified_connection(host, timeout):
        return http.client.HTTPSConnection(host, timeout=timeout, context=ssl.create_default_context())

    def _check(self, until, cancel):
        if self.cancelled() or cancel():
            raise Cancelled("Update request cancelled")
        left = until - self.clock()
        if left <= 0:
            raise Rejected("GitHub request deadline exceeded")
        return min(8, left)

    @staticmethod
    def _redirect(location):
        if (not isinstance(location, str) or not location.isascii() or len(location) > 8192
                or any(ord(c) < 33 or ord(c) == 127 for c in location) or "\\" in location):
            raise Rejected("Invalid asset redirect")
        try:
            u = urlsplit(location)
            if (u.scheme != "https" or u.netloc not in CDN or u.fragment
                    or not u.path.startswith("/") or u.path.startswith("//")):
                raise Rejected("Untrusted asset redirect")
            return u.netloc, u.path + ("?" + u.query if u.query else "")
        except ValueError:
            raise Rejected("Invalid asset redirect") from None

    @contextmanager
    def _request(self, host, path, accept, until, cancel):
        connection = None
        try:
            connection = self._connect(host, self._check(until, cancel))
            connection.request("GET", path, headers={
                "Accept": accept, "Accept-Encoding": "identity",
                "User-Agent": "Flight-Nexus-Stable-Updater",
                **({"X-GitHub-Api-Version": "2022-11-28"} if host == API else {}),
            })
            self._check(until, cancel)
            response = connection.getresponse()
            self._check(until, cancel)
            try:
                yield response, connection
            finally:
                response.close()
        except (OSError, http.client.HTTPException):
            raise Rejected("GitHub HTTPS request failed") from None
        finally:
            if connection is not None:
                connection.close()

    @staticmethod
    def _validate_length(response, limit, exact=None):
        fields = response.headers.get_all("Content-Length") or []
        encodings = response.headers.get_all("Content-Encoding") or []
        if len(encodings) > 1 or encodings and encodings[0].lower() != "identity":
            raise Rejected("Unexpected response encoding")
        if len(fields) > 1 or (fields and response.headers.get_all("Transfer-Encoding")):
            raise Rejected("Ambiguous response framing")
        if fields:
            v = fields[0]
            if not re.fullmatch(r"[0-9]{1,12}", v) or int(v) > limit or (exact is not None and int(v) != exact):
                raise Rejected("Unexpected response length")

    def _chunks(self, response, connection, limit, exact, until, cancel):
        self._validate_length(response, limit, exact)
        size = 0
        while True:
            timeout = self._check(until, cancel)
            # http.client may transfer socket ownership to the response on Connection: close.
            stream = getattr(response, "fp", None)
            raw = getattr(stream, "raw", None)
            sock = connection.sock or getattr(raw, "_sock", None)
            if sock is not None:
                sock.settimeout(timeout)
            piece = response.read1(min(BLOCK, limit - size + 1))
            self._check(until, cancel)
            if not piece:
                break
            size += len(piece)
            if size > limit:
                raise Rejected("GitHub response exceeds size limit")
            yield piece
        if exact is not None and size != exact:
            raise Rejected("GitHub asset size mismatch")

    def _json(self, path, until, cancel, optional=False):
        with self._request(API, path, "application/vnd.github+json", until, cancel) as (r, c):
            if optional and r.status == 404:
                return None
            if r.status != 200:
                raise Rejected("GitHub metadata request rejected")
            d = strict_json(b"".join(self._chunks(r, c, JSON_LIMIT, None, until, cancel)))
            if not isinstance(d, dict):
                raise Rejected("Invalid GitHub metadata")
            return d

    def _repo(self, until, cancel):
        d = self._json(self.base, until, cancel)
        if (not clean_integer(d.get("id"), 1, MAX_ID) or d["id"] != self.identity.id
                or d.get("full_name") != self.identity.full_name or d.get("private") is not False
                or d.get("visibility") != "public"):
            raise Rejected("GitHub repository identity mismatch")

    def _assets(self, d, tag=None):
        actual = d.get("tag_name")
        semver(actual)
        if (d.get("draft") is not False or d.get("prerelease") is not False
                or (tag is not None and actual != tag)
                or not clean_integer(d.get("id"), 1, MAX_ID)):
            raise Rejected("Unexpected GitHub release")
        records = d.get("assets")
        if not isinstance(records, list) or len(records) > 100:
            raise Rejected("Invalid GitHub asset listing")
        by_name, ids = {}, set()
        for a in records:
            if not isinstance(a, dict):
                raise Rejected("Invalid GitHub asset")
            n, i, size = a.get("name"), a.get("id"), a.get("size")
            if (not isinstance(n, str) or not 0 < len(n) <= 255 or not clean_integer(i, 1, MAX_ID)
                    or not clean_integer(size, 0, MAX_ARCHIVE) or n.casefold() in by_name or i in ids):
                raise Rejected("Invalid or duplicate GitHub asset")
            by_name[n.casefold()] = a
            ids.add(i)
        return actual, by_name

    def _asset_record(self, assets, name, limit, exact=None, asset_id=None):
        a = assets.get(name.casefold())
        if (a is None or a["name"] != name or a.get("state") != "uploaded" or not 0 < a["size"] <= limit
                or (exact is not None and a["size"] != exact)
                or (asset_id is not None and a["id"] != asset_id)
                or a.get("url") != f"https://{API}{self.base}/releases/assets/{a['id']}"):
            raise Rejected("GitHub asset identity mismatch")
        return a

    def _binary(self, asset_id, size, until, cancel):
        path = self.base + f"/releases/assets/{asset_id}"
        accept = "application/octet-stream"
        with self._request(API, path, accept, until, cancel) as (r, c):
            if r.status == 200:
                if r.headers.get_content_type() in {"application/json", "application/vnd.github+json"}:
                    raise Rejected("Expected binary GitHub asset")
                yield from self._chunks(r, c, size, size, until, cancel)
                return
            if r.status != 302 or len(r.headers.get_all("Location") or []) != 1:
                raise Rejected("GitHub asset request rejected")
            host, target = self._redirect(r.headers["Location"])
        with self._request(host, target, accept, until, cancel) as (r, c):
            if r.status != 200:
                raise Rejected("GitHub asset redirect rejected")
            yield from self._chunks(r, c, size, size, until, cancel)

    def fetch_manifest(self):
        until, cancel = self.clock() + 25, lambda: False
        self._repo(until, cancel)
        release = self._json(self.base + "/releases/latest", until, cancel, optional=True)
        if release is None:
            return None
        tag, assets = self._assets(release)
        m = self._asset_record(assets, MANIFEST, MAX_MANIFEST)
        s = self._asset_record(assets, SIGNATURE, 64, exact=64)
        raw = b"".join(self._binary(m["id"], m["size"], until, cancel))
        sig = b"".join(self._binary(s["id"], 64, until, cancel))
        return ManifestEnvelope(self.identity.id, self.identity.full_name, tag, False, False, raw, sig)

    def stream_archive(self, request, cancelled):
        if (not isinstance(request, AssetRequest) or type(request.repository_id) is not int
                or request.repository_id != self.identity.id or not clean_integer(request.asset_id, 1, MAX_ID)
                or not clean_integer(request.bytes, 1, MAX_ARCHIVE) or not isinstance(request.name, str)
                or not ASSET.fullmatch(request.name) or not isinstance(request.sha256, str)
                or not HEX.fullmatch(request.sha256)):
            raise Rejected("Invalid approved asset request")
        semver(request.tag)
        until = self.clock() + 900
        self._repo(until, cancelled)
        # Re-fetch the approved tag, never latest: consent is bound to one artifact.
        release = self._json(self.base + "/releases/tags/" + request.tag, until, cancelled)
        _, assets = self._assets(release, request.tag)
        a = self._asset_record(assets, request.name, MAX_ARCHIVE, request.bytes, request.asset_id)
        if a.get("digest") is not None and a["digest"] != "sha256:" + request.sha256:
            raise Rejected("GitHub asset digest mismatch")
        yield from self._binary(a["id"], request.bytes, until, cancelled)

def create_provider(*, identity=None, public_key=None, installed, staging_root,
                    connect=None, cancelled=lambda: False):
    """Without explicit independent release pins, no network path is constructed."""
    if identity is None or public_key is None:
        raise Rejected("Public update trust has not been configured")
    transport = GitHubTransport(identity, connect=connect, cancelled=cancelled)
    return StableProvider(identity=identity, public_key=public_key, installed=installed,
                          fetch_manifest=transport.fetch_manifest, stream_archive=transport.stream_archive,
                          staging_root=staging_root, cancelled=cancelled)

