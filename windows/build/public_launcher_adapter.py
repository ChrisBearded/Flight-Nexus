"""Supervised public Windows launcher. No process or network at import."""
import ctypes, hashlib, os, subprocess, sys, time
from pathlib import Path
from ctypes import wintypes
import secrets

def main():
    import tkinter as tk
    from tkinter import messagebox
    local=Path(os.environ["LOCALAPPDATA"])
    root=local/"FlightNexusPublic"
    base=root/"versions"/"v0.28.3"/"payload"
    # The signed installer supplies this immutable bootstrap path, not prefs.
    sys.path[:0]=[str(base/"app"),str(base/"companion-deps")]
    from public_bootstrap import make_transaction, normal_open, valid_health
    from apply_fixture import checked, safe_dir, read_small, persist, exists, check_pe
    from stable_provider import Rejected, strict_json
    api=ctypes.WinDLL("kernel32",use_last_error=True)
    api.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
    api.OpenProcess.restype=wintypes.HANDLE
    api.CloseHandle.argtypes=[wintypes.HANDLE]
    api.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD]
    api.WaitForSingleObject.restype=wintypes.DWORD
    api.GetShortPathNameW.argtypes=[wintypes.LPCWSTR,wintypes.LPWSTR,wintypes.DWORD]
    api.GetShortPathNameW.restype=wintypes.DWORD
    def short_existing(path):
        # Existing 8.3 alias only; no alias creation or drive mapping.
        short=ctypes.create_unicode_buffer(32768)
        length=api.GetShortPathNameW(str(path),short,len(short))
        return short.value if 0<length<len(short) else str(path)
    pid_file=root/"owned-child.json"
    def clear_old_child():
        if not exists(pid_file):return
        obj=strict_json(read_small(pid_file,1024))
        pid=obj.get("pid") if isinstance(obj,dict) else None
        if type(pid) is not int or not 1<=pid<=0xffffffff:raise Rejected("Invalid child lease")
        handle=api.OpenProcess(0x00100000,False,pid)
        if not handle:
            # Access denied is not proof of exit. ERROR_INVALID_PARAMETER means absent PID.
            if ctypes.get_last_error()!=87:raise Rejected("Cannot establish previous app exit")
        else:
            try:
                if api.WaitForSingleObject(handle,0)!=0:raise Rejected("Flight Nexus or prior child may still be running; close it normally.")
            finally:api.CloseHandle(handle)
        pid_file.unlink()
    def dialog(title,message,ask=False):
        r=tk.Tk();r.withdraw()
        try:
            if ask:return messagebox.askyesno(title,message,parent=r)
            messagebox.showerror(title,message,parent=r)
        finally:r.destroy()
    class Child:
        def __init__(self,proc):self.proc=proc;self.pid=proc.pid
        def poll(self):return self.proc.poll()
        def wait(self):
            value=self.proc.wait()
            if exists(pid_file):
                obj=strict_json(read_small(pid_file,1024))
                if obj=={"pid":self.pid}:pid_file.unlink()
            return value
    def launch(entry, profile, marker, nonce, tag):
        version=safe_dir(entry.parent)
        if entry.name!="Flight Nexus.exe" or version.name!=tag:raise Rejected("Invalid wrapper location")
        check_pe(entry)
        # Wrapper validates compiled embedded payload and asks for prerequisites itself.
        env=os.environ.copy()
        for name in list(env):
            if name.startswith(("PYTHON","FD_PUBLIC_HEALTH_")):env.pop(name,None)
        env["FLIGHT_NEXUS_DATA_DIR"]=str(profile)
        result=subprocess.run([str(entry),"--prepare"],cwd=str(version),env=env,creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode:raise Rejected("Flight Nexus preparation did not complete; see public-prepare.log")
        payload=safe_dir(version/"payload")
        runtime=payload/"runtime"/"pythonw.exe"
        script=payload/"app"/"launch_candidate.py"
        safe_dir(runtime.parent);safe_dir(script.parent)
        check_pe(runtime);checked(script)
        env["FD_PUBLIC_HEALTH_MARKER"]=str(marker)
        env["FD_PUBLIC_HEALTH_NONCE"]=nonce
        # Actual app is this exact process, no shell, no command from data.
        proc=subprocess.Popen([short_existing(runtime),"-B",str(script)],cwd=str(payload),env=env)
        child=Child(proc)
        try:persist(pid_file,{"pid":child.pid})
        except Exception:
            child.wait() # never interrupt running process
            raise
        return child
    def active(version, profile):
        nonce=secrets.token_hex(32)
        marker=root/("health-"+nonce+".json")
        child=launch(version/"Flight Nexus.exe",profile,marker,nonce,version.name)
        deadline=time.monotonic()+90
        try:
            while child.poll() is None and time.monotonic()<deadline:
                if valid_health(marker,nonce,version.name,child.pid):return child
                time.sleep(.1)
            child.wait()
            raise Rejected("Flight Nexus did not report healthy initialization; check public profile startup-error.log")
        finally:
            if exists(marker):checked(marker);marker.unlink()
    try:
        tx=make_transaction(local)
        with tx.application_lease():
            clear_old_child() # before recovery may change profile
            return normal_open(tx,confirm_install=lambda c:dialog("Install Flight Nexus update",f"Install verified Flight Nexus {c.tag} now? Your public profile is backed up before activation.",True),
                launch_trial=launch,launch_active=active,deadline=90)
    except (Rejected,OSError) as e:
        dialog("Flight Nexus",str(e));return 2
if __name__=="__main__":
    sys.exit(main())

