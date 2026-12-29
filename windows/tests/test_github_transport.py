import io, json, ssl, unittest
from email.message import Message
from unittest.mock import patch
from github_transport import (
    API, JSON_LIMIT, MANIFEST, SIGNATURE, GitHubTransport, create_provider,
    AssetRequest, RepositoryIdentity, Rejected, Cancelled,
)

PIN = RepositoryIdentity(123, "example/Flight-Nexus-QA")
P = "/repos/" + PIN.full_name
TAG = "v1.2.3"
ART = "flight-nexus.zip"
SHA = "a"*64

def repo(**kw):
    return dict(id=123, full_name=PIN.full_name, private=False, visibility="public") | kw

def asset(name, i, size, **kw):
    return dict(name=name, id=i, size=size, state="uploaded",
                url=f"https://{API}{P}/releases/assets/{i}") | kw

def release(**kw):
    return dict(id=12345, tag_name=TAG, draft=False, prerelease=False, assets=[
        asset(MANIFEST, 11, 2), asset(SIGNATURE, 12, 64),
        asset(ART, 13, 3, digest="sha256:"+SHA)
    ]) | kw

class Response:
    def __init__(self, body=b"", status=200, headers=()):
        self.status, self.headers = status, Message()
        for key, val in headers: self.headers[key] = val
        self.buffer = io.BytesIO(body)
        self.closed = False
        self.sizes = []
    def read1(self, n):
        self.sizes.append(n)
        return self.buffer.read(n)
    def close(self): self.closed = True

class Fake:
    def __init__(self, *responses):
        self.responses, self.calls, self.closes = list(responses), [], []
    def connect(self, host, timeout):
        me = self
        if not 0 < timeout <= 8: raise AssertionError(timeout)
        class Connection:
            sock = None
            def request(self, method, path, headers):
                me.calls.append((host, method, path, headers))
            def getresponse(self):
                if not me.responses: raise AssertionError("unexpected HTTP request")
                r = me.responses.pop(0)
                return Response(json.dumps(r).encode()) if isinstance(r, dict) else r
            def close(self): me.closes.append(host)
        return Connection()

class TransportTests(unittest.TestCase):
    def make(self, *responses):
        fake = Fake(*responses)
        return GitHubTransport(PIN, connect=fake.connect), fake
    def archive(self, transport, cancel=lambda:False, **kw):
        d=dict(repository_id=123, tag=TAG, asset_id=13, name=ART, bytes=3, sha256=SHA) | kw
        return b"".join(transport.stream_archive(AssetRequest(**d), cancel))
    def test_manifest_exact_ids_and_tokenless(self):
        t,f=self.make(repo(),release(),Response(b"{}"),Response(b"a"*64))
        e=t.fetch_manifest()
        self.assertEqual((e.repository_id,e.tag,e.manifest,e.signature),(123,TAG,b"{}",b"a"*64))
        self.assertEqual([c[:3] for c in f.calls],[(API,"GET",P),(API,"GET",P+"/releases/latest"),
                         (API,"GET",P+"/releases/assets/11"),(API,"GET",P+"/releases/assets/12")])
        self.assertTrue(all("Authorization" not in c[3] for c in f.calls))
    def test_validated_asset_redirect_and_tag_lookup(self):
        r=Response(b"abc",headers=[("Content-Length","3")])
        t,f=self.make(repo(),release(),Response(status=302,headers=[("Location","https://release-assets.githubusercontent.com/path?ticket=value")]),r)
        self.assertEqual(self.archive(t),b"abc")
        self.assertEqual(f.calls[1][2],P+"/releases/tags/"+TAG)
        self.assertEqual(f.calls[3][:3],("release-assets.githubusercontent.com","GET","/path?ticket=value"))
        self.assertNotIn("X-GitHub-Api-Version",f.calls[3][3])
        self.assertTrue(r.closed)
    def test_invalid_repo(self):
        for d in [repo(id=456),repo(full_name="other/project"),repo(private=True),repo(visibility="internal"),repo(id=True)]:
            t,f=self.make(d)
            with self.assertRaises(Rejected): t.fetch_manifest()
            self.assertEqual(len(f.calls),1)
    def test_wrong_release(self):
        for d in [release(draft=True),release(prerelease=True),release(tag_name="v1.2.3-beta.1"),release(tag_name="v9.9.9")]:
            t,f=self.make(repo(),d)
            with self.assertRaises(Rejected): self.archive(t)
            self.assertEqual(len(f.calls),2)
    def test_wrong_asset(self):
        for kw in [dict(id=14),dict(name="different.zip"),dict(size=4),dict(state="new"),dict(digest="sha256:"+"b"*64),dict(url="https://evil.example/file")]:
            t,f=self.make(repo(),release(assets=[asset(ART,13,3) | kw]))
            with self.assertRaises(Rejected): self.archive(t)
            self.assertEqual(len(f.calls),2)
    def test_redirect_allowlist_is_exact(self):
        for url in ["https://release-assets.githubusercontent.com.evil.test/x",
                    "http://release-assets.githubusercontent.com/x",
                    "https://github.com@release-assets.githubusercontent.com/x",
                    "https://release-assets.githubusercontent.com:443/x", "//release-assets.githubusercontent.com/x",
                    "https://release-assets.githubusercontent.com/x#abc",
                    "https://release-assets.githubusercontent.com//evil.test",
                    "https://release-assets.githubusercontent.com\\@evil.test/x"]:
            t,f=self.make(repo(),release(),Response(status=302,headers=[("Location",url)]))
            with self.assertRaises(Rejected): self.archive(t)
            self.assertEqual(len(f.calls),3)
    def test_second_redirect_rejected(self):
        loc=("Location","https://release-assets.githubusercontent.com/next")
        t,f=self.make(repo(),release(),Response(status=302,headers=[loc]),Response(status=302,headers=[loc]))
        with self.assertRaises(Rejected): self.archive(t)
        self.assertEqual(len(f.calls),4)
    def test_metadata_bounds_header_and_stream(self):
        for r in [Response(headers=[("Content-Length",str(JSON_LIMIT+1))]),
                  Response(b"x"*(JSON_LIMIT+1))]:
            t,f=self.make(r)
            with self.assertRaises(Rejected): t.fetch_manifest()
            self.assertTrue(r.closed)
            self.assertLessEqual(sum(r.sizes),JSON_LIMIT+1)
    def test_archive_wrong_length_or_encoding(self):
        for r in [Response(b"ab"),Response(b"abcd"),Response(b"abc",headers=[("Content-Length","4")]),
                  Response(b"abc",headers=[("Content-Encoding","gzip")]),
                  Response(b"abc",headers=[("Content-Length","3"),("Content-Length","3")])]:
            t,_=self.make(repo(),release(),r)
            with self.assertRaises(Rejected): self.archive(t)
            self.assertTrue(r.closed)
    def test_cancellation_closes_stream(self):
        r=Response(b"abc")
        t,f=self.make(repo(),release(),r)
        with self.assertRaises(Cancelled):
            self.archive(t,cancel=lambda:bool(r.sizes))
        self.assertTrue(r.closed)
        self.assertEqual(len(f.closes),3)
    def test_unconfigured_no_connections(self):
        f=Fake()
        with self.assertRaises(Rejected):
            create_provider(installed=lambda:"v1.0.0",staging_root="unused",connect=f.connect)
        self.assertEqual(f.calls,[])
    def test_tls_uses_verified_default_context(self):
        with patch("github_transport.http.client.HTTPSConnection") as c:
            GitHubTransport._verified_connection(API,5)
            ctx=c.call_args.kwargs["context"]
            self.assertEqual(ctx.verify_mode,ssl.CERT_REQUIRED)
            self.assertTrue(ctx.check_hostname)
    def test_no_release_on_verified_public_repo(self):
        t,_=self.make(repo(),Response(status=404))
        self.assertIsNone(t.fetch_manifest())
    def test_api_redirect_and_json_artifact_are_not_accepted(self):
        t,f=self.make(Response(status=302,headers=[("Location","https://api.github.com/else")]))
        with self.assertRaises(Rejected): t.fetch_manifest()
        self.assertEqual(len(f.calls),1)
        t,f=self.make(repo(),release(),Response(b"abc",headers=[("Content-Type","application/json")]))
        with self.assertRaises(Rejected): self.archive(t)
    def test_invalid_manifest_asset_listing(self):
        for assets in [[asset(MANIFEST,11,2),asset(MANIFEST.upper(),22,2),asset(SIGNATURE,12,64)],
                       [asset(MANIFEST,11,16385),asset(SIGNATURE,12,64)],
                       [asset(MANIFEST,11,2),asset(SIGNATURE,12,63)]]:
            t,f=self.make(repo(),release(assets=assets))
            with self.assertRaises(Rejected): t.fetch_manifest()
            self.assertEqual(len(f.calls),2)
    def test_deadline_expiry_closes_connection(self):
        fake=Fake(repo())
        readings=iter([0,0,26])
        t=GitHubTransport(PIN,connect=fake.connect,clock=lambda:next(readings))
        with self.assertRaises(Rejected): t.fetch_manifest()
        self.assertEqual(len(fake.closes),1)


    def test_real_verifier_and_consent_stage_through_transport(self):
        import hashlib, tempfile, time, zipfile
        from pathlib import Path
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        entry, content = "Flight Nexus.exe", b"Offline fixture only; never executed"
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as z: z.writestr(entry, content)
        payload = output.getvalue()
        digest = hashlib.sha256(payload).hexdigest()
        now = int(time.time())
        manifest = json.dumps(dict(schema=1, repository_id=PIN.id, repository=PIN.full_name,
            channel="stable", platform="windows-x64", tag=TAG, sequence=1,
            issued_at=now-1, expires_at=now+600, artifact=dict(id=13,name=ART,bytes=len(payload),
            sha256=digest,unpacked_bytes=len(content),files=1,entrypoint=entry))).encode()
        key = Ed25519PrivateKey.generate()
        assets=[asset(MANIFEST,11,len(manifest)),asset(SIGNATURE,12,64),asset(ART,13,len(payload),digest="sha256:"+digest)]
        f=Fake(repo(),release(assets=assets),Response(manifest),Response(key.sign(manifest)),
               repo(),release(assets=assets),Response(payload))
        with tempfile.TemporaryDirectory() as work:
            provider=create_provider(identity=PIN,public_key=key.public_key(),installed=lambda:"1.2.2",
                                     staging_root=Path(work),connect=f.connect)
            offer=provider.check()
            self.assertEqual(offer.sha256,digest)
            self.assertEqual(len(f.calls),4)
            provider.stage(offer)
            self.assertEqual(len(f.calls),7)
            self.assertEqual([p.read_bytes() for p in Path(work).rglob(entry)],[content])
            self.assertEqual(len(f.responses),0)


if __name__=="__main__": unittest.main()


