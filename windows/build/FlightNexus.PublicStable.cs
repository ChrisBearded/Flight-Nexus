using System;
using System.IO;
using System.IO.Compression;
using System.Diagnostics;
using System.Security.Cryptography;
using System.Threading;
using Microsoft.Win32;
using System.Windows.Forms;
using System.Runtime.InteropServices;
using System.Text;
using Microsoft.Win32.SafeHandles;

// Unsigned production-shaped prep wrapper; stable bootstrap owns app lease.
// No direct running application launch. Verified public layout only.
class FlightNexusPublicStable {
 const string Tag="v0.28.3";
 const string Expected="@PAYLOAD_SHA256@";
 static readonly Version MinimumRuntime=new Version(14,51,36247,0);
 static bool HasRuntime(out string installed) {
  installed="not detected";
  using(var baseKey=RegistryKey.OpenBaseKey(RegistryHive.LocalMachine,RegistryView.Registry64))
  using(var key=baseKey.OpenSubKey(@"SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64")) {
   if(key==null) return false;
   installed=Convert.ToString(key.GetValue("Version",""));
   Version v;
   foreach(string dll in new string[]{"vcruntime140.dll","vcruntime140_1.dll","msvcp140.dll"}) { if(!File.Exists(Path.Combine(Environment.SystemDirectory,dll))) return false; }
    return Convert.ToInt32(key.GetValue("Installed",0))==1 && Version.TryParse(installed.TrimStart('v','V'),out v) && v>=MinimumRuntime;
  }
 }
 static bool EnsureRuntime(string log) {
  string found;
  if(HasRuntime(out found)) {
   File.AppendAllText(log,"VC++ runtime present: "+found+Environment.NewLine);
   return true;
  }
  File.AppendAllText(log,"VC++ runtime missing or older than QA baseline: "+found+Environment.NewLine);
  if(MessageBox.Show("Flight Nexus needs Microsoft Visual C++ x64 runtime (QA baseline "+MinimumRuntime+"). Download the official Microsoft installer and open it now? Internet and administrator approval are required.","Flight Nexus prerequisite",MessageBoxButtons.YesNo,MessageBoxIcon.Information)!=DialogResult.Yes) return false;
  string temp=Path.Combine(Path.GetTempPath(),"FlightNexus-VC-"+Guid.NewGuid().ToString("N"));
  Directory.CreateDirectory(temp);
  string installer=Path.Combine(temp,"vc_redist.x64.exe");
  string ps=Path.Combine(temp,"download.ps1");
  try {
   File.WriteAllText(ps,@"$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12
$destination=Join-Path $PSScriptRoot 'vc_redist.x64.exe'
Invoke-WebRequest -UseBasicParsing -Uri 'https://aka.ms/vc14/vc_redist.x64.exe' -OutFile $destination
$sig=Get-AuthenticodeSignature -LiteralPath $destination
if($sig.Status -ne 'Valid' -or $sig.SignerCertificate.GetNameInfo([System.Security.Cryptography.X509Certificates.X509NameType]::SimpleName,$false) -ne 'Microsoft Corporation'){throw 'Microsoft installer signature verification failed'}
");
   var downloader=new ProcessStartInfo(Path.Combine(Environment.SystemDirectory,@"WindowsPowerShell\v1.0\powershell.exe"),"-NoProfile -NonInteractive -ExecutionPolicy RemoteSigned -File \""+ps+"\"");
   downloader.UseShellExecute=false;
   downloader.CreateNoWindow=true;
   using(var dl=Process.Start(downloader)) {
    dl.WaitForExit();
    if(dl.ExitCode!=0 || !File.Exists(installer)) throw new Exception("Official runtime download or signature verification failed. Download manually from https://aka.ms/vc14/vc_redist.x64.exe");
   }
   var setup=new ProcessStartInfo(installer,"/install /norestart");
   setup.UseShellExecute=true;
   setup.Verb="runas";
   using(var p=Process.Start(setup)){
    p.WaitForExit();
    File.AppendAllText(log,"Runtime installer exit: "+p.ExitCode+Environment.NewLine);
    if(p.ExitCode==3010 || p.ExitCode==1641) {
     MessageBox.Show("Windows must restart before Flight Nexus can start. Restart Windows and open Flight Nexus again.","Flight Nexus",MessageBoxButtons.OK,MessageBoxIcon.Information);
     return false;
    }
    if(p.ExitCode!=0 && p.ExitCode!=1638) throw new Exception("Runtime installation returned "+p.ExitCode+".");
   }
   if(!HasRuntime(out found)) throw new Exception("Required runtime was not detected after setup. Restart Windows or check Microsoft installation.");
   File.AppendAllText(log,"VC++ runtime verified after installation: "+found+Environment.NewLine);
   return true;
  } finally {try{Directory.Delete(temp,true);}catch{}}
 }

 static int ProviderSetup(string root,string arg) {
  string py=ShortExisting(Path.Combine(root,@"runtime\python.exe"));
  string script=Path.Combine(root,@"app\provider_setup.py");
  var p=new ProcessStartInfo(py,"-I -B \""+script+"\" "+arg);
  p.WorkingDirectory=root; p.UseShellExecute=false; p.CreateNoWindow=true;
  using(var proc=Process.Start(p)){proc.WaitForExit();return proc.ExitCode;}
 }
 static bool EnsureProviders(string root,string log) {
  using(var mutex=new Mutex(false,@"Local\FlightNexusPublicProviderSetupV1")) {
   bool locked=false;
   try {
    try{locked=mutex.WaitOne(TimeSpan.FromMinutes(10));}catch(AbandonedMutexException){locked=true;}
    if(!locked)throw new Exception("Another dependency setup is running.");
    int check=ProviderSetup(root,"--check");
    if(check==0){File.AppendAllText(log,"Provider dependencies already present"+Environment.NewLine);return true;}
    if(check!=2)throw new Exception("Dependency check failed. See "+Path.Combine(root,"provider-setup.log"));
    if(MessageBox.Show("First-time setup needs the official OpenCV Contrib 5.1.0.95 (including FFmpeg), Shapely 2.2.0 (including GEOS), NumPy 2.5.4 (including OpenBLAS), Pygame CE 2.5.8, Tesseract OCR 5.5.3, audio library downloads, Sherpa-ONNX 2.0.3 and SentencePiece 0.2.3 speech library downloads if missing. Flight Nexus verifies their exact checksums. Tesseract may open its installer and request administrator approval. Keep English and orientation data selected. Continue?","Flight Nexus setup",MessageBoxButtons.YesNo,MessageBoxIcon.Information)!=DialogResult.Yes)return false;
    if(ProviderSetup(root,"--install")!=0)throw new Exception("Dependency setup failed. See "+Path.Combine(root,"provider-setup.log"));
    if(ProviderSetup(root,"--check")!=0)throw new Exception("Dependency verification failed after setup.");
    File.AppendAllText(log,"Provider dependency setup verified"+Environment.NewLine);return true;
   } finally{if(locked)mutex.ReleaseMutex();}
  }
 }
 static void EnsurePlainDirectory(string path) {
  Directory.CreateDirectory(path);
  if((File.GetAttributes(path)&FileAttributes.ReparsePoint)!=0)throw new Exception("Unsafe fixture directory.");
 }
 static string Hash(string path) {
  using(var sha=SHA256.Create())using(var f=File.OpenRead(path))
   return BitConverter.ToString(sha.ComputeHash(f)).Replace("-","").ToLowerInvariant();
 }
 // The deliberately isolated workspace is deep; use Win32 extended paths
 // only for archive members beneath the newly created extraction directory.
 [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
 static extern bool CreateDirectoryW(string name,IntPtr security);
 [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
 static extern uint GetFileAttributesW(string name);
 [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
 static extern SafeFileHandle CreateFileW(string name,uint access,uint share,IntPtr security,uint creation,uint attrs,IntPtr template);
 static string Extended(string path){return @"\\?\"+path;}
 static void EnsureMemberDirectory(string path){
  string ext=Extended(path);
  if(!CreateDirectoryW(ext,IntPtr.Zero)){
   int code=Marshal.GetLastWin32Error();
   if(code!=183)throw new IOException("Could not create fixture member directory; Win32 "+code);
  }
  uint attrs=GetFileAttributesW(ext);
  if(attrs==0xffffffff||(attrs&0x10)==0||(attrs&0x400)!=0)throw new IOException("Unsafe fixture member directory.");
 }
 [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
 static extern bool MoveFileExW(string existing,string target,uint flags);
 static void CommitExtracted(string temp,string root){
  // No replacement, same-volume, extended paths, durable rename request.
  if(!MoveFileExW(Extended(temp),Extended(root),8))
   throw new IOException("Could not commit extracted payload; Win32 "+Marshal.GetLastWin32Error());
 }
 static void ExtractMember(ZipArchiveEntry entry,string prefix){
  string name=entry.FullName;
  if(name.Length==0||name.StartsWith("/")||name.IndexOf(':')>=0||name.IndexOf('\\')>=0)throw new Exception("Invalid archive path.");
  string[] parts=name.Split('/');
  string dest=prefix.TrimEnd(Path.DirectorySeparatorChar);
  for(int i=0;i<parts.Length;i++){
   string part=parts[i];
   if(i==parts.Length-1&&part.Length==0)return;
   if(part.Length==0||part==".."||part=="."||part.EndsWith(".")||part.EndsWith(" "))throw new Exception("Invalid archive path.");
   dest+=Path.DirectorySeparatorChar+part;
   if(i<parts.Length-1){EnsureMemberDirectory(dest);continue;}
   using(var handle=CreateFileW(Extended(dest),0x40000000,0,IntPtr.Zero,1,0x80,IntPtr.Zero)){
    if(handle.IsInvalid)throw new IOException("Could not create fixture member; Win32 "+Marshal.GetLastWin32Error());
    using(var to=new FileStream(handle,FileAccess.Write))using(var from=entry.Open())from.CopyTo(to);
   }
  }
 }
 [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
 static extern uint GetShortPathNameW(string path,StringBuilder result,uint capacity);
 static string ShortExisting(string path){
  // Use already-existing 8.3 aliases only. Never create aliases, junctions
  // or drive mappings. The normal production installation must use a short
  // path or validate its native library loader's long-path support.
  var result=new StringBuilder(32768);
  uint n=GetShortPathNameW(path,result,(uint)result.Capacity);
  return n>0&&n<result.Capacity?result.ToString():path;
 }
 static int Main(string[] args) {
  if(args.Length!=1 || (args[0]!="--verify" && args[0]!="--check-runtime" && args[0]!="--check-providers" && args[0]!="--prepare")) {
   Console.Error.WriteLine("Use approved Flight Nexus public bootstrap. This wrapper only prepares verified runtime files.");
   return 2;
  }

  // No owner/private installation root. The trusted external public bootstrap
  // provisions this namespace, signed version archive, and app-use lease.
  string workspace=null;string root=null;string marker=null;string log=null;
  try {
   string local=Environment.GetEnvironmentVariable("LOCALAPPDATA");
   if(String.IsNullOrWhiteSpace(local)||!Path.IsPathRooted(local))throw new Exception("Public local application data unavailable.");
   string publicHome=Path.GetFullPath(Path.Combine(local,"FlightNexusPublic"));
   string markerPath=Path.Combine(publicHome,".public-layout-v1");
   if(!Directory.Exists(publicHome)||(File.GetAttributes(publicHome)&FileAttributes.ReparsePoint)!=0||
      !File.Exists(markerPath)||(File.GetAttributes(markerPath)&FileAttributes.ReparsePoint)!=0||
      File.ReadAllText(markerPath)!="Flight Nexus public layout v1")
       throw new Exception("Run the trusted public bootstrap before preparing Flight Nexus.");
   string versions=Path.Combine(publicHome,"versions");
   if(!Directory.Exists(versions)||(File.GetAttributes(versions)&FileAttributes.ReparsePoint)!=0)
       throw new Exception("Invalid public version directory.");
   workspace=Path.Combine(versions,Tag);
   if(!String.Equals(Path.GetFullPath(Path.GetDirectoryName(Application.ExecutablePath)),workspace,StringComparison.OrdinalIgnoreCase)||
      !String.Equals(Path.GetFileName(Application.ExecutablePath),"Flight Nexus.exe",StringComparison.OrdinalIgnoreCase))
       throw new Exception("Unexpected public entrypoint path.");
   if(!Directory.Exists(workspace)||(File.GetAttributes(workspace)&FileAttributes.ReparsePoint)!=0)
       throw new Exception("Unsafe public version directory.");
   root=Path.Combine(workspace,"payload");marker=Path.Combine(root,".payload-sha256");
   log=Path.Combine(workspace,"public-prepare.log");
   if(Directory.Exists(root)&&(File.GetAttributes(root)&FileAttributes.ReparsePoint)!=0)
       throw new Exception("Unsafe public payload directory.");
   using(var mutex=new Mutex(false,@"Local\FlightNexusPublicPrepareV1")) {
    bool locked=false;
    try {
     try{locked=mutex.WaitOne(TimeSpan.FromMinutes(5));}catch(AbandonedMutexException){locked=true;}
     if(!locked)throw new Exception("Another fixture extraction is in progress.");
     if(!File.Exists(marker)||File.ReadAllText(marker)!=Expected||!File.Exists(Path.Combine(root,@"runtime\pythonw.exe"))||!File.Exists(Path.Combine(root,@"app\launch_candidate.py"))) {
      if(Directory.Exists(root))throw new Exception("Incomplete existing fixture extraction; use a new build output.");
      string temp=Path.Combine(workspace,"extract-"+Guid.NewGuid().ToString("N"));
      string zip=temp+".zip";
      if(Directory.Exists(temp)||File.Exists(zip))throw new Exception("Temporary extraction path already exists.");
      Directory.CreateDirectory(temp);
      try {
       using(var f=File.OpenRead(Application.ExecutablePath)) {
        f.Seek(-8,SeekOrigin.End);
        long size=new BinaryReader(f).ReadInt64();
        if(size<=0 || size>f.Length-8)throw new Exception("Invalid embedded payload.");
        f.Seek(-8-size,SeekOrigin.End);
        using(var output=File.Create(zip)) {
         byte[] buffer=new byte[1024*1024];
         while(size>0){int n=f.Read(buffer,0,(int)Math.Min(size,buffer.Length));if(n<=0)throw new EndOfStreamException();output.Write(buffer,0,n);size-=n;}
        }
       }
       if(Hash(zip)!=Expected)throw new Exception("Embedded payload checksum mismatch.");
       string prefix=Path.GetFullPath(temp)+Path.DirectorySeparatorChar;
       using(var archive=ZipFile.OpenRead(zip)) {
        foreach(var e in archive.Entries)ExtractMember(e,prefix);
       }
       File.WriteAllText(Path.Combine(temp,".payload-sha256"),Expected);
       CommitExtracted(temp,root);
      } finally {
       // Cleanup only uniquely generated children of the dedicated fixture root.
       if(File.Exists(zip))File.Delete(zip);
       if(Directory.Exists(temp))try{Directory.Delete(Extended(temp),true);}catch{/* Leave only isolated partial for review. */}
      }
     }
    } finally{if(locked)mutex.ReleaseMutex();}
   }
   EnsurePlainDirectory(root);
   File.WriteAllText(log,"Verified public stable payload: "+Expected+Environment.NewLine+"Public bootstrap supervises actual application child."+Environment.NewLine);
   if(args[0]=="--verify")return 0;
   if(args[0]=="--check-runtime"){string found;bool ok=HasRuntime(out found);File.AppendAllText(log,"VC++ prerequisite present: "+ok+Environment.NewLine);return ok?0:2;}
   if(args[0]=="--check-providers")return ProviderSetup(root,"--check");
   if(!EnsureRuntime(log))return 2;
   return EnsureProviders(root,log)?0:2;
  }catch(Exception ex){try{File.WriteAllText(log,ex.Message);}catch{}Console.Error.WriteLine(ex.Message);return 1;}
 }
}
