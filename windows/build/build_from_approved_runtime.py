"""Public build recipe from an approved matching runtime/assets ZIP and sources.

No network, private channels, credentials or per-user paths. Input rights and
provenance must be independently cleared. This is an unsigned archive builder.
"""
import argparse,hashlib,json,os,pathlib,re,shutil,struct,subprocess,zipfile
DATE=(2026,12,29,0,0,0)
EXCLUDED={"app/launch_owner_head_v26.py","app/public_fixture_adapter.py","app/public_fixture_smoke.py"}
def sha(p):
 with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def valid(name):
 if (not name or name.startswith(("/","\\")) or "\\" in name or ":" in name or
     any(p in ("","..",".") or p.endswith(("."," ")) for p in name.split("/"))):
  raise ValueError("Unsafe archive member")
 return name
def info(name):
 x=zipfile.ZipInfo(valid(name),DATE);x.create_system=3;x.external_attr=0o100644<<16;x.compress_type=zipfile.ZIP_DEFLATED
 return x
def build(runtime,runtime_sha,source,manifest,wrapper,csc,out,tag):
 if not re.fullmatch(r"v(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)",tag):raise ValueError("Stable tag required")
 if not re.fullmatch("[0-9a-f]{64}",runtime_sha) or sha(runtime)!=runtime_sha:
  raise ValueError("Approved runtime archive checksum mismatch")
 out.mkdir(exist_ok=False,parents=True)
 overlay={}
 for row in json.loads(manifest.read_text(encoding="utf-8-sig")):
  name=valid(row["entry"]);p=source/name
  if name in overlay or not p.is_file() or p.stat().st_size!=row["bytes"] or sha(p)!=row["sha256"]:
   raise ValueError("Source manifest mismatch")
  overlay[name]=p
 if "app/launch_candidate.py" not in overlay:raise ValueError("Missing public launcher")
 records={}
 payload=out/"payload-stable.zip"
 with zipfile.ZipFile(runtime) as frozen,zipfile.ZipFile(payload,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=1,allowZip64=True) as z:
  names=sorted(({valid(n) for n in frozen.namelist() if not n.endswith("/")}-EXCLUDED)|set(overlay))
  if len({n.casefold() for n in names})!=len(names):raise ValueError("Case alias")
  if any(n.startswith("app/updater/") or n=="app/flightdeck_tester_install_provider.py" for n in names):
   raise ValueError("Private transport present in runtime input")
  for name in names:
   h=hashlib.sha256();size=0
   inp=overlay[name].open("rb") if name in overlay else frozen.open(name)
   with inp,z.open(info(name),"w",force_zip64=True) as dst:
    while block:=inp.read(1024*1024):dst.write(block);h.update(block);size+=len(block)
   records[name]={"bytes":size,"sha256":h.hexdigest()}
 payload_hash=sha(payload)
 text=wrapper.read_text(encoding="utf-8-sig")
 if f'const string Tag="{tag}";' not in text:raise ValueError("Wrapper compiled tag mismatch")
 if text.count("@PAYLOAD_SHA256@")!=1:raise ValueError("Unexpected wrapper template")
 source_out=out/"FlightNexus.PublicStable.Frozen.cs"
 source_out.write_text(text.replace("@PAYLOAD_SHA256@",payload_hash),encoding="utf-8",newline="\n")
 stub=out/"stub.exe"
 subprocess.run([str(csc),"/nologo","/target:exe","/platform:x64","/optimize+","/debug-",
                 "/reference:System.IO.Compression.dll","/reference:System.IO.Compression.FileSystem.dll",
                 "/reference:System.Windows.Forms.dll","/out:"+str(stub),str(source_out)],check=True)
 exe=out/"Flight Nexus.exe"
 with exe.open("xb") as target:
  for p in (stub,payload):
   with p.open("rb") as inp:shutil.copyfileobj(inp,target,1024*1024)
  target.write(struct.pack("<q",payload.stat().st_size))
 config=out/"Flight Nexus.exe.config"
 config.write_text('<?xml version="1.0" encoding="utf-8"?><configuration><startup><supportedRuntime version="v4.0" sku=".NETFramework,Version=v4.8"/></startup><runtime><AppContextSwitchOverrides value="Switch.System.IO.UseLegacyPathHandling=false;Switch.System.IO.BlockLongPaths=false"/></runtime></configuration>',encoding="utf-8")
 archive=out/f"Flight-Nexus-{tag}-win64.zip"
 with zipfile.ZipFile(archive,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=1,allowZip64=True) as z:
  for p in (exe,config):
   with p.open("rb") as inp,z.open(info(p.name),"w",force_zip64=True) as dst:shutil.copyfileobj(inp,dst,1024*1024)
 (out/"build.json").write_text(json.dumps({"runtime_sha256":runtime_sha,"source_manifest_sha256":sha(manifest),
  "payload_sha256":payload_hash,"compiler_sha256":sha(csc),"wrapper_source_sha256":sha(source_out),
  "wrapper_sha256":sha(exe),"archive_sha256":sha(archive),"entrypoint":exe.name,
  "archive_bytes":archive.stat().st_size,"archive_unpacked_bytes":exe.stat().st_size+config.stat().st_size,
  "archive_files":2,"entries":records,"unsigned":True},indent=2,sort_keys=True),encoding="utf-8")
if __name__=="__main__":
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument("--runtime",type=pathlib.Path,required=True)
 p.add_argument("--runtime-sha256",required=True)
 p.add_argument("--source",type=pathlib.Path,required=True)
 p.add_argument("--source-manifest",type=pathlib.Path,required=True)
 p.add_argument("--wrapper",type=pathlib.Path,required=True)
 p.add_argument("--csc",type=pathlib.Path,required=True)
 p.add_argument("--out",type=pathlib.Path,required=True)
 p.add_argument("--tag",default="v0.28.1")
 a=p.parse_args()
 build(a.runtime,a.runtime_sha256,a.source,a.source_manifest,a.wrapper,a.csc,a.out,a.tag)
