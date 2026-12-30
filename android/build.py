#!/usr/bin/env python3
# Offline unsigned audit fixture. Never installs, signs or publishes.
import argparse,hashlib,json,os,pathlib,subprocess,tempfile,zipfile
P=pathlib.Path
root=P(__file__).resolve().parent
lock=json.loads((root/"build-lock.json").read_text(encoding="utf-8"))
a=argparse.ArgumentParser()
a.add_argument("--sdk",type=P,required=True)
a.add_argument("--jdk",type=P,required=True)
a.add_argument("--output",type=P,required=True)
args=a.parse_args()
sdk=args.sdk;jdk=args.jdk
bt=sdk/"build-tools/36.0.0";jar=sdk/"platforms/android-35/android.jar"
tools={"android.jar":jar,"d8.jar":bt/"lib/d8.jar","aapt.exe":bt/"aapt.exe","zipalign.exe":bt/"zipalign.exe","javac.exe":jdk/"bin/javac.exe","java.exe":jdk/"bin/java.exe"}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def check(p,h):assert p.is_file() and sha(p)==h,f"Missing or changed locked input: {p.name}"
for k,p in tools.items():check(p,lock["tools"][k])
for mapping in (lock["dependency"],lock["fixture_source_sha256"]):
 for n,h in mapping.items():check(root/n,h)
source=root/"src";qr=root/"third-party/core-3.5.3.jar"
def run(*v):
 p=subprocess.run(list(map(str,v)),capture_output=True,text=True,errors="replace")
 if p.returncode:raise RuntimeError(p.stdout[-1500:]+"\n"+p.stderr[-3000:])
 return p.stdout
out=args.output.resolve();assert not out.exists(),"Refusing overwrite"
out.parent.mkdir(parents=True,exist_ok=True)
with tempfile.TemporaryDirectory(prefix="flightdeck-audit-") as td:
 t=P(td);classes=t/"classes";classes.mkdir();dex=t/"dex";dex.mkdir()
 run(tools["javac.exe"],"-encoding","UTF-8","-source","8","-target","8","-cp",os.pathsep.join(map(str,[jar,qr])),"-d",classes,*sorted(source.glob("*.java")))
 run(tools["java.exe"],"-cp",tools["d8.jar"],"com.android.tools.r8.D8","--min-api","26","--lib",jar,"--output",dex,*sorted(classes.rglob("*.class")),qr)
 aapt=t/"base.apk";norm=t/"normalized.apk"
 run(tools["aapt.exe"],"package","-f","--min-sdk-version","26","--target-sdk-version","35","-M",source/"AndroidManifest.xml","-A",source/"assets","-S",source/"res","-I",jar,"-F",aapt)
 with zipfile.ZipFile(aapt) as before,zipfile.ZipFile(norm,"w") as z:
  def add(name,data,method):
   i=zipfile.ZipInfo(name,(1980,1,1,0,0,0));i.compress_type=method;i.create_system=0
   z.writestr(i,data)
  for n in sorted(before.namelist()):add(n,before.read(n),before.getinfo(n).compress_type)
  for p in sorted(dex.glob("*.dex")):add(p.name,p.read_bytes(),zipfile.ZIP_DEFLATED)
  for p in sorted((root/"third-party/zxing-3.5.3-notices").glob("*")):add("assets/licenses/zxing/"+p.name,p.read_bytes(),zipfile.ZIP_DEFLATED)
 run(tools["zipalign.exe"],"-f","4",norm,out)
 run(tools["zipalign.exe"],"-c","4",out)
 badging=run(tools["aapt.exe"],"dump","badging",out)
 assert "name='com.flightnexus.flightdeck' versionCode='166' versionName='1.1.47'" in badging
 with zipfile.ZipFile(out) as z:
  assert z.testzip() is None
  dexdata=z.read("classes.dex")
  assert b"Lcom/google/zxing/" in dexdata
  assert b"PublicStableVerifier" in dexdata and b"PublicNativeUpdater" in dexdata
  assert b"flight-nexus-private-updates" not in dexdata
  assert b"ChrisBearded/Flight-Nexus" in dexdata and b"PublicInstallHandoff" in dexdata
  assert b"GithubPublicSource" in dexdata and b"PublicReleaseConfig" in dexdata
  assert b"RSA PRIVATE KEY" not in dexdata and b"PRIVATE KEY-----" not in dexdata
  assert not any("serenity" in n.lower() for n in z.namelist())
  assert all("assets/"+n in z.namelist() for n in ("emma-wake.webp","emma-listen.webp","emma-exit.webp","onyx-wake.webp","onyx-listen.webp","onyx-exit.webp"))
  assert z.read("assets/fd-idle.js")==source.joinpath("assets/fd-idle.js").read_bytes()
  assert z.read("assets/mfd.html")==source.joinpath("assets/mfd.html").read_bytes()
print("PASS: unsigned audit fixture; package, alignment, lock, CRC, contents and public gate and absence of private network domain checked")
print("SHA256",sha(out))
