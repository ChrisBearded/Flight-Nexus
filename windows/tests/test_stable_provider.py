"""Pure fixture: test-only ephemeral signing keys, fake transport, temp staging."""
import base64
from dataclasses import replace
import hashlib
import io
import json
from pathlib import Path
import stat
import tempfile
import unittest
import zipfile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from stable_provider import StableProvider, RepositoryIdentity, ManifestEnvelope, Rejected, Cancelled

NOW=1900000000
ID=RepositoryIdentity(123456,"FixtureOrg/FixtureRepo")
ENTRY="Flight Nexus.exe"

def make_archive(files=None):
    if files is None: files=[(ENTRY,"fixture installer — never executed".encode())]
    out=io.BytesIO()
    with zipfile.ZipFile(out,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for path,content in files:z.writestr(path,content)
    return out.getvalue(),sum(len(v) for _,v in files),len(files)

class Fixture:
    def __init__(self, root):
        self.root=root
        self.key=Ed25519PrivateKey.generate() # never written or shared
        self.installed="0.28.0-beta.43"
        self.clock=NOW
        self.cancel=False
        self.interrupt=False
        self.archive,self.expanded,self.files=make_archive()
        self.envelope=None
        self.received=[]
        self.provider=self.new_provider()
        self.issue()
    def new_provider(self):
        return StableProvider(identity=ID,public_key=self.key.public_key(),
                              installed=lambda:self.installed,fetch_manifest=lambda:self.envelope,
                              stream_archive=self.stream,staging_root=self.root,
                              clock=lambda:self.clock,cancelled=lambda:self.cancel)
    def sign(self,d,**env):
        raw=json.dumps(d,sort_keys=True,separators=(",",":")).encode()
        return ManifestEnvelope(env.get("repository_id",ID.id),env.get("repository",ID.full_name),
                                env.get("tag",d["tag"]),env.get("draft",False),
                                env.get("prerelease",False),raw,self.key.sign(raw))
    def issue(self,tag="v0.28.0",seq=10,mutate=lambda _:None,**kwargs):
        self.data={"schema":1,"repository_id":ID.id,"repository":ID.full_name,
                   "channel":"stable","platform":"windows-x64","tag":tag,"sequence":seq,
                   "issued_at":NOW-60,"expires_at":NOW+600,
                   "artifact":{"id":999,"name":"fixture-win64.zip","bytes":len(self.archive),
                               "sha256":hashlib.sha256(self.archive).hexdigest(),
                               "unpacked_bytes":self.expanded,"files":self.files,"entrypoint":ENTRY}}
        mutate(self.data)
        self.envelope=self.sign(self.data,**kwargs)
        return self.envelope
    def stream(self,request,cancelled):
        self.received.append(request)
        cut=max(1,len(self.archive)//2)
        yield self.archive[:cut]
        if self.interrupt:self.cancel=True
        yield self.archive[cut:]
    def clean(self):
        return not list(self.root.glob(".incoming-*")) and not list(self.root.glob("ready-*"))

class ProviderTests(unittest.TestCase):
    def test_public_manifest_180_day_lifetime(self):
        with tempfile.TemporaryDirectory() as d:
            f=Fixture(Path(d))
            f.issue(mutate=lambda obj:obj.update(issued_at=NOW,expires_at=NOW+180*24*3600))
            self.assertIsNotNone(f.provider.check())
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="fixture-update-")
        self.f=Fixture(Path(self.tmp.name))
    def tearDown(self):self.tmp.cleanup()
    def test_happy_stage_without_executing(self):
        f=self.f;r=f.provider.check()
        self.assertTrue(f.provider.stage(r))
        self.assertEqual(len(f.received),1)
        self.assertEqual(f.received[0].asset_id,999)
        pending=next(f.root.glob("ready-*"))
        self.assertEqual((pending/"release.zip").read_bytes(),f.archive)
        self.assertEqual((pending/"payload"/ENTRY).read_bytes(),b"fixture installer \xe2\x80\x94 never executed")
        receipt=json.loads((pending/"READY.json").read_text())
        self.assertEqual(receipt["state"],"staged-not-installed")
        self.assertEqual(receipt["files"][ENTRY]["sha256"],hashlib.sha256((pending/"payload"/ENTRY).read_bytes()).hexdigest())
        f.key.public_key().verify(base64.b64decode(receipt["signature_b64"]),base64.b64decode(receipt["manifest_b64"]))
        self.assertEqual(f.installed,"0.28.0-beta.43")
        self.assertFalse(list(f.root.glob(".incoming-*")))
    def test_wrong_signature(self):
        f=self.f
        f.envelope=replace(f.envelope,signature=Ed25519PrivateKey.generate().sign(f.envelope.manifest))
        with self.assertRaises(Rejected):f.provider.check()
        f.envelope=f.issue();f.envelope=replace(f.envelope,manifest=f.envelope.manifest+b" ")
        with self.assertRaises(Rejected):f.provider.check()
        self.assertTrue(f.clean())
    def test_repo_identity_prerelease_draft(self):
        f=self.f
        for opts in [{"repository_id":321},{"repository":"Wrong/Repository"},{"draft":True},{"prerelease":True}]:
            f.issue(**opts)
            with self.assertRaises(Rejected):f.provider.check()
        for tag in ["v0.28.0-beta.44","v00.28.0","0.28.0","v0.28.0+meta","v0.28.0\n"]:
            f.issue(tag)
            with self.assertRaises(Rejected):f.provider.check()
        f.issue(mutate=lambda d:d.update(repository_id=444))
        with self.assertRaises(Rejected):f.provider.check()
    def test_replay_persists_across_instances(self):
        f=self.f;f.provider.check();old=f.envelope
        f.issue("v0.29.0",11);f.provider.check()
        f.envelope=old
        with self.assertRaises(Rejected):f.new_provider().check()
        f.issue("v0.28.0",12)
        with self.assertRaises(Rejected):f.new_provider().check()
        f.issue("v0.30.0",11)
        with self.assertRaises(Rejected):f.new_provider().check()
    def test_current_no_update_and_installed_downgrade(self):
        f=self.f;f.installed="0.28.0"
        self.assertIsNone(f.provider.check())
        f.issue("v0.27.0",100)
        with self.assertRaises(Rejected):f.provider.check()
    def test_refresh_same_artifact_with_monotonic_new_sequence(self):
        f=self.f;f.provider.check()
        f.issue(seq=11,mutate=lambda d:d.update(expires_at=NOW+1200,issued_at=NOW))
        self.assertEqual(f.new_provider().check().tag,"v0.28.0")
        f.issue(seq=12,mutate=lambda d:d["artifact"].update(id=1000))
        with self.assertRaises(Rejected):f.new_provider().check()
    def test_expiry_future_and_duplicate_json(self):
        f=self.f
        for mutation in [lambda d:d.update(expires_at=NOW),lambda d:d.update(issued_at=NOW+200),
                         lambda d:d.update(expires_at=NOW+181*24*3600),lambda d:d.update(sequence=True)]:
            f.issue(mutate=mutation)
            with self.assertRaises(Rejected):f.provider.check()
        f.issue()
        raw=f.envelope.manifest.replace(b'"schema":1',b'"schema":1,"schema":1')
        f.envelope=replace(f.envelope,manifest=raw,signature=f.key.sign(raw))
        with self.assertRaises(Rejected):f.provider.check()
    def test_wrong_size_hash(self):
        f=self.f;r=f.provider.check()
        original=f.archive
        for data in [original[:-1],original+b"x",bytes([original[0]^1])+original[1:]]:
            f.archive=data
            with self.assertRaises(Rejected):f.provider.stage(r)
            self.assertTrue(f.clean())
        f.archive=original
    def test_canceled_download_cleanup(self):
        f=self.f;r=f.provider.check();f.interrupt=True
        with self.assertRaises(Cancelled):f.provider.stage(r)
        self.assertTrue(f.clean())
        f.cancel=False;f.interrupt=False
        self.assertTrue(f.provider.stage(r))
    def test_changed_consent_and_recheck_expiry(self):
        f=self.f;r=f.provider.check()
        f.issue("v0.29.0",11);f.provider.check()
        with self.assertRaises(Rejected):f.provider.stage(r)
        r=f.provider.auth.release;f.clock=NOW+900
        with self.assertRaises(Rejected):f.provider.stage(r)
        self.assertEqual(f.received,[])
    def test_traversal_and_windows_path_aliases(self):
        for bad in ["../escape.exe","/escape.exe","C:escape.exe","a\\escape.exe","a/../escape.exe","NUL.exe","x.exe:stream","a./x","a//x","x "]:
            with self.subTest(path=bad), tempfile.TemporaryDirectory() as d:
                f=Fixture(Path(d))
                # ZipFile.writestr normalizes the OS separator on Windows.
                # Construct the hostile raw central/local header instead.
                raw_name=bad.replace("\\","/")
                f.archive,f.expanded,f.files=make_archive([(ENTRY,b"safe"),(raw_name,b"bad")])
                if raw_name!=bad:
                    f.archive=f.archive.replace(raw_name.encode("ascii"),bad.encode("ascii"))
                f.issue()
                r=f.provider.check()
                with self.assertRaises(Rejected):f.provider.stage(r)
                self.assertTrue(f.clean())
        for files in [[(ENTRY,b"safe"),("Dir/a.txt",b"1"),("dir/b.txt",b"2")],
                      [(ENTRY,b"safe"),("conflict",b"1"),("conflict/a",b"2")]]:
            with tempfile.TemporaryDirectory() as d:
                f=Fixture(Path(d));f.archive,f.expanded,f.files=make_archive(files);f.issue()
                with self.assertRaises(Rejected):f.provider.stage(f.provider.check())
                self.assertTrue(f.clean())
    def test_symlink_and_expanded_limits(self):
        f=self.f;out=io.BytesIO()
        with zipfile.ZipFile(out,"w") as z:
            z.writestr(ENTRY,b"safe")
            i=zipfile.ZipInfo("link");i.create_system=3;i.external_attr=(stat.S_IFLNK|0o777)<<16
            z.writestr(i,b"outside")
        f.archive=out.getvalue();f.expanded=11;f.files=2;f.issue()
        with self.assertRaises(Rejected):f.provider.stage(f.provider.check())
        self.assertTrue(f.clean())
        f.archive,f.expanded,f.files=make_archive()
        f.issue(seq=11,tag="v0.29.0",mutate=lambda d:d["artifact"].update(unpacked_bytes=1))
        with self.assertRaises(Rejected):f.provider.stage(f.provider.check())
        self.assertTrue(f.clean())
    def test_no_replace_occupied_staging(self):
        f=self.f;r=f.provider.check()
        occupied=f.root/("ready-"+r.tag+"-"+r.sha256[:16]);occupied.mkdir()
        (occupied/"keep.txt").write_text("untouched")
        with self.assertRaises(Rejected):f.provider.stage(r)
        self.assertEqual((occupied/"keep.txt").read_text(),"untouched")
    def test_concurrent_state_lock(self):
        f=self.f;f.provider.check()
        with f.provider._lock():
            with self.assertRaises(Rejected):f.new_provider().check()
    def test_corrupt_state_fails_closed(self):
        f=self.f;f.provider.check()
        f.provider.state_path.write_text("broken")
        with self.assertRaises(Rejected):f.new_provider().check()

if __name__=="__main__":unittest.main()



