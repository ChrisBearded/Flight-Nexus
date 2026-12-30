using System;
using System.IO;
using System.Diagnostics;
using System.Reflection;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Threading;
using System.Windows.Forms;
using System.Text;

class PublicLauncher {
 const string Tag="v0.28.1";
 const string WrapperSha="@WRAPPER_SHA@";
 const string ConfigSha="@CONFIG_SHA@";
 const string AdapterSha="@ADAPTER_SHA@";
 const string Marker="Flight Nexus public layout v1";
 static string Hash(string path) {
  using(var f=File.OpenRead(path))using(var sha=SHA256.Create())
   return BitConverter.ToString(sha.ComputeHash(f)).Replace("-","").ToLowerInvariant();
 }
 static void PlainDir(string p) {
  if(!Directory.Exists(p)||(File.GetAttributes(p)&FileAttributes.ReparsePoint)!=0)
    throw new IOException("Invalid public directory.");
 }
 static void PlainFile(string p) {
  if(!File.Exists(p)||(File.GetAttributes(p)&(FileAttributes.ReparsePoint|FileAttributes.Directory))!=0)
    throw new IOException("Invalid public file.");
 }
 static void SafeAncestors(string p) {
  for(var d=new DirectoryInfo(p);d!=null;d=d.Parent) PlainDir(d.FullName);
 }
 static void PrivateRoot(string root,SecurityIdentifier user) {
  var acl=new DirectorySecurity();
  acl.SetAccessRuleProtection(true,false);
  foreach(var sid in new[]{user,new SecurityIdentifier(WellKnownSidType.LocalSystemSid,null),
          new SecurityIdentifier(WellKnownSidType.BuiltinAdministratorsSid,null)}) {
   acl.AddAccessRule(new FileSystemAccessRule(sid,FileSystemRights.FullControl,
      InheritanceFlags.ContainerInherit|InheritanceFlags.ObjectInherit,PropagationFlags.None,AccessControlType.Allow));
  }
  Directory.CreateDirectory(root,acl);
 }
 static void Resource(string name,string target,string expected) {
  if(File.Exists(target)) {
   PlainFile(target);if(Hash(target)!=expected)throw new IOException("Existing public bootstrap file failed verification.");
   return;
  }
  string tmp=target+".new-"+Guid.NewGuid().ToString("N");
  try {
   using(var src=Assembly.GetExecutingAssembly().GetManifestResourceStream(name))
   using(var dst=new FileStream(tmp,FileMode.CreateNew,FileAccess.Write,FileShare.None)){
    if(src==null)throw new IOException("Installer resource missing.");
    src.CopyTo(dst);dst.Flush(true);
   }
   if(Hash(tmp)!=expected)throw new IOException("Installer resource SHA-256 mismatch.");
   File.Move(tmp,target);
  } finally{if(File.Exists(tmp))File.Delete(tmp);}
 }
 static int Run(string exe,string args,string cwd,string profile) {
  PlainFile(exe);
  var info=new ProcessStartInfo(exe,args);
  info.UseShellExecute=false;info.CreateNoWindow=true;info.WorkingDirectory=cwd;
  info.EnvironmentVariables["LOCALAPPDATA"]=Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
  info.EnvironmentVariables["FLIGHT_NEXUS_DATA_DIR"]=profile;
  foreach(string n in new[]{"PYTHONPATH","PYTHONHOME","PYTHONSTARTUP","FD_PUBLIC_HEALTH_MARKER","FD_PUBLIC_HEALTH_NONCE"})
   info.EnvironmentVariables.Remove(n);
  using(var p=Process.Start(info)){p.WaitForExit();return p.ExitCode;}
 }
 static void WriteOnce(string path,string value) {
  if(File.Exists(path))return;
  string tmp=path+".new-"+Guid.NewGuid().ToString("N");
  try{using(var f=new FileStream(tmp,FileMode.CreateNew,FileAccess.Write,FileShare.None)){
   var b=new UTF8Encoding(false).GetBytes(value);f.Write(b,0,b.Length);f.Flush(true);}
   File.Move(tmp,path);
  } finally{if(File.Exists(tmp))File.Delete(tmp);}
 }
 static void InstallShortcut(string launcher) {
  string programs=Environment.GetFolderPath(Environment.SpecialFolder.Programs);
  string link=Path.Combine(programs,"Flight Nexus.lnk");
  if(File.Exists(link))return; // Never overwrite another shortcut.
  dynamic shell=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
  dynamic shortcut=shell.CreateShortcut(link);
  shortcut.TargetPath=launcher;shortcut.WorkingDirectory=Path.GetDirectoryName(launcher);
  shortcut.Description="Flight Nexus public launcher";shortcut.Save();
 }
 [STAThread] static int Main(string[] args) {
  if(args.Length!=0)return 2;
  try {
   string local=Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
   if(String.IsNullOrEmpty(local)||!Path.IsPathRooted(local))throw new IOException("Local application data unavailable.");
   SafeAncestors(local);
   var user=WindowsIdentity.GetCurrent().User;
   using(var mutex=new Mutex(false,@"Local\FlightNexusPublicLauncherV1-"+user.Value)) {
    bool held=false;
    try{
     try{held=mutex.WaitOne(0);}catch(AbandonedMutexException){held=true;}
     if(!held){MessageBox.Show("Flight Nexus is already opening or running. Close it normally before reopening.","Flight Nexus");return 2;}
     string root=Path.Combine(local,"FlightNexusPublic");
     string marker=Path.Combine(root,".public-layout-v1");
     string pointer=Path.Combine(root,"active.json");
     string installed=Path.Combine(root,"Flight Nexus Launcher.exe");
     string versions=Path.Combine(root,"versions");
     string profile=Path.Combine(root,"profile");
     string bootstrap=Path.Combine(root,"public_launcher_adapter.py");
     string initial=Path.Combine(versions,Tag);
     string wrapper=Path.Combine(initial,"Flight Nexus.exe");
     if(!Directory.Exists(root)){
      if(MessageBox.Show("Install Flight Nexus for this Windows account? No existing private Flight Nexus installation or preferences will be changed.","Install Flight Nexus",MessageBoxButtons.YesNo,MessageBoxIcon.Information)!=DialogResult.Yes)return 0;
      PrivateRoot(root,user);
      WriteOnce(marker,Marker);
     }
     PlainDir(root);PlainFile(marker);
     if(File.ReadAllText(marker)!=Marker)throw new IOException("Invalid public install marker.");
     // A downloaded matching Setup is a fresh-install path, not a bootstrap
     // migration. Any incompatible prior public layout stays byte-for-byte
     // untouched; the user uses the installed public launcher to update.
     bool priorBootstrap=false;
     if(File.Exists(bootstrap)){PlainFile(bootstrap);priorBootstrap=Hash(bootstrap)!=AdapterSha;}
     if(File.Exists(installed)){
      PlainFile(installed);
      priorBootstrap=priorBootstrap||(!String.Equals(Path.GetFullPath(Application.ExecutablePath),Path.GetFullPath(installed),StringComparison.OrdinalIgnoreCase)&&Hash(installed)!=Hash(Application.ExecutablePath));
     }
     if(Directory.Exists(versions)){
      PlainDir(versions);
      priorBootstrap=priorBootstrap||(!Directory.Exists(initial)&&(File.Exists(pointer)||Directory.GetDirectories(versions).Length>0));
     }
     if(priorBootstrap){
      MessageBox.Show("Existing Flight Nexus public installation detected. Use its installed Start menu launcher for updates. This fresh Setup has not changed your versions, launcher or profile.","Flight Nexus",MessageBoxButtons.OK,MessageBoxIcon.Information);
      return 0;
     }
     Directory.CreateDirectory(versions);PlainDir(versions);
     Directory.CreateDirectory(profile);PlainDir(profile);
     Directory.CreateDirectory(initial);PlainDir(initial);
     Resource("wrapper",wrapper,WrapperSha);
     Resource("wrapper-config",wrapper+".config",ConfigSha);
     Resource("adapter",bootstrap,AdapterSha);
     if(!File.Exists(pointer)){
      // Prepare only on first run and only through explicit prerequisite UI.
      if(Run(wrapper,"--prepare",initial,profile)!=0){
       MessageBox.Show("Setup did not complete. Reopen Flight Nexus to continue. Public preferences have not been changed.","Flight Nexus");return 2;
      }
      WriteOnce(pointer,"{\"tag\":\""+Tag+"\"}");
     }
     PlainFile(pointer);
     if(!File.Exists(installed)){
      string tmp=installed+".new-"+Guid.NewGuid().ToString("N");
      try{File.Copy(Application.ExecutablePath,tmp,false);if(Hash(tmp)!=Hash(Application.ExecutablePath))throw new IOException("Launcher copy verification failed.");File.Move(tmp,installed);}
      finally{if(File.Exists(tmp))File.Delete(tmp);}
     }
     PlainFile(installed);
     try{InstallShortcut(installed);}catch{ /* Launch is still available from this executable. */ }
     string payload=Path.Combine(initial,"payload");
     PlainDir(payload);PlainDir(Path.Combine(payload,"runtime"));
     // The initial public bootstrap runtime never changes during a later update.
     return Run(Path.Combine(payload,@"runtime\pythonw.exe"),"-I -B \""+bootstrap+"\"",payload,profile);
    } finally {if(held)mutex.ReleaseMutex();}
   }
  }catch(Exception ex){MessageBox.Show(ex.Message,"Flight Nexus setup",MessageBoxButtons.OK,MessageBoxIcon.Error);return 1;}
 }
}
