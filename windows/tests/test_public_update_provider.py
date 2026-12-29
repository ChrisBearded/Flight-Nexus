import base64, hashlib, io, json, os, tempfile, time, unittest, zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from public_update_provider import (REPOSITORY, SPKI_B64, SPKI_SHA256, pinned_key,
    PublicBinding, install_public_update_notice, state_path, Rejected)
from test_github_transport import PIN, Fake, Response, repo, release, asset, MANIFEST, SIGNATURE, ART, TAG

class InitializerTests(unittest.TestCase):
    def test_actual_public_pin(self):
        self.assertEqual((REPOSITORY.id, REPOSITORY.full_name),(1517315364,"ChrisBearded/Flight-Nexus"))
        self.assertEqual(hashlib.sha256(base64.b64decode(SPKI_B64)).hexdigest(),SPKI_SHA256)
        self.assertEqual(len(pinned_key().public_bytes_raw()),32)
    def test_private_repository_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            f=Fake(dict(id=REPOSITORY.id,full_name=REPOSITORY.full_name,private=True,visibility="private"))
            b=PublicBinding(installed_version="1.2.2",local_appdata=Path(d),connect=f.connect)
            with self.assertRaises(Rejected): b.check()
            self.assertEqual(len(f.calls),1)
            self.assertFalse(b.root.exists())
    def test_signed_offline_prepare_yes_no_install(self):
        entry, content = "Flight Nexus.exe",b"test bytes; no execute"
        output=io.BytesIO()
        with zipfile.ZipFile(output,"w") as z:z.writestr(entry,content)
        payload=output.getvalue(); digest=hashlib.sha256(payload).hexdigest(); now=int(time.time())
        m=json.dumps(dict(schema=1,repository_id=PIN.id,repository=PIN.full_name,
          channel="stable",platform="windows-x64",tag=TAG,sequence=1,issued_at=now-1,expires_at=now+600,
          artifact=dict(id=13,name=ART,bytes=len(payload),sha256=digest,unpacked_bytes=len(content),
          files=1,entrypoint=entry))).encode()
        key=Ed25519PrivateKey.generate()
        a=[asset(MANIFEST,11,len(m)),asset(SIGNATURE,12,64),asset(ART,13,len(payload),digest="sha256:"+digest)]
        f=Fake(repo(),release(assets=a),Response(m),Response(key.sign(m)),
               repo(),release(assets=a),Response(payload))
        with tempfile.TemporaryDirectory() as d:
            b=PublicBinding(installed_version="1.2.2",local_appdata=Path(d),connect=f.connect,
                            identity=PIN,key=key.public_key())
            r=b.check()
            self.assertEqual(r.sha256,digest)
            self.assertEqual(len(f.calls),4)
            self.assertTrue(b.stage(r))
            self.assertEqual(b.current(),"1.2.2")
            self.assertEqual([p.read_bytes() for p in b.root.rglob(entry)],[content])
            self.assertEqual(len(f.calls),7)
            self.assertEqual(b.root,Path(d)/"FlightNexusPublicUpdates"/"stable-windows-x64")
    def test_invalid_versions_and_locations_rejected(self):
        with self.assertRaises(Rejected):state_path("relative")
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):PublicBinding(installed_version="unknown",local_appdata=Path(d))
    def test_ui_glue_captures_actual_version_and_explicit_consent(self):
        class Root:
            def bind(self,*a,**kw):self.bound=a[1]
        app=SimpleNamespace(root=Root())
        palette=object()
        result=object()
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,{"LOCALAPPDATA":d}), \
          patch("public_update_provider.attach_update_notice",return_value=result) as attach, \
          patch("public_update_provider.messagebox.askyesno",side_effect=[False,True]) as dialog, \
          patch("github_transport.GitHubTransport._verified_connection") as network:
            self.assertIs(install_public_update_notice(app,palette,running_build_version="1.2.2"),result)
            c=attach.call_args.kwargs
            self.assertEqual(c["current"](),"1.2.2")
            offered=SimpleNamespace(tag="v1.2.3",bytes=100)
            self.assertFalse(c["consent"](offered))
            self.assertTrue(c["consent"](offered))
            self.assertIn("separate confirmation",dialog.call_args.args[1])
            network.assert_not_called()
            app.root.bound(SimpleNamespace(widget=app.root))
            with self.assertRaises(Exception):c["check"]()
            network.assert_not_called()
if __name__=="__main__":unittest.main()

