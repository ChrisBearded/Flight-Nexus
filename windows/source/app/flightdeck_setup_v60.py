"""Explicit opt-in for trusted LANs on Private or Public Windows profiles."""
import ipaddress,json,os,socket,subprocess,sys,threading,time,re
from pathlib import Path
from dataclasses import dataclass
from bridge_runtime import prepare_bridge_runtime
PRIVATE=tuple(ipaddress.IPv4Network(x) for x in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16'))
FLAG=getattr(subprocess,'CREATE_NO_WINDOW',0)
def ps(code,timeout=15):
    return subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',code],capture_output=True,text=True,check=True,timeout=timeout,creationflags=FLAG).stdout
def quote(s):return "'"+str(s).replace("'","''")+"'"
@dataclass(frozen=True)
class Home:
    index:int
    alias:str
    ip:str
    prefix:int
    category:str
    identity:str=""
    @property
    def network(self):return str(ipaddress.IPv4Network(f'{self.ip}/{self.prefix}',strict=False))
class PublicHome(ValueError):
    def __init__(self,home):
        self.home=home
        super().__init__(f"{home.alias} is Public. If this is your trusted home network, open Windows network settings, select Private, then select Enable / repair.")
def select_home(rows,require_private=False):
    found=[]
    for r in rows:
        try:
            addr=ipaddress.IPv4Address(r['ip']);p=int(r['prefix']);idx=int(r['index'])
            n=ipaddress.IPv4Network(f'{addr}/{p}',strict=False)
            if not 8<=p<=30 or not any(n.subnet_of(x) for x in PRIVATE) or addr in (n.network_address,n.broadcast_address):continue
            if not r['alias'] or idx<1:continue
            h=Home(idx,str(r['alias']),str(addr),p,str(r['category']),str(r.get('identity','')).lower())
            if h not in found:found.append(h)
        except (ValueError,TypeError,KeyError):continue
    if len(found)!=1:raise ValueError('Connect to one home network. Multiple or no eligible adapters detected.')
    if require_private and found[0].category!='Private':
        if found[0].category=='Public':raise PublicHome(found[0])
        raise ValueError('This network is managed or not Private. Use a trusted private home network.')
    if found[0].category not in ('Private','Public'):raise ValueError('Managed network: ask your administrator.')
    if found[0].category=='Public' and not re.fullmatch(r'\{[0-9a-f-]{36}\}',found[0].identity):raise ValueError('Windows network identity unavailable. Public LAN approval cannot be saved.')
    return found[0]
def detect_home(require_private=False):
    raw=ps("""$rows=@(Get-NetIPConfiguration | Where-Object {$_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq 'Up'} | ForEach-Object {$c=$_; $p=Get-NetConnectionProfile -InterfaceIndex $c.InterfaceIndex -ErrorAction SilentlyContinue; foreach($a in $c.IPv4Address){[pscustomobject]@{index=$c.InterfaceIndex;alias=$c.InterfaceAlias;ip=$a.IPAddress;prefix=$a.PrefixLength;category=[string]$p.NetworkCategory;identity=[string]$p.InstanceID}}}); ConvertTo-Json -InputObject $rows -Compress""")
    return select_home(json.loads(raw),require_private)
TAIL=ipaddress.IPv4Network('100.64.0.0/10')
@dataclass(frozen=True)
class Tail:
    index:int
    alias:str
    ip:str
def detect_tail():
    raw=ps("""$rows=@(Get-NetIPAddress -AddressFamily IPv4 | ForEach-Object {$a=$_; $n=Get-NetAdapter -InterfaceIndex $a.InterfaceIndex -ErrorAction SilentlyContinue; $p=Get-NetConnectionProfile -InterfaceIndex $a.InterfaceIndex -ErrorAction SilentlyContinue; if($n.Status -eq 'Up' -and $n.InterfaceDescription -match 'Tailscale' -and $p.NetworkCategory -eq 'Private'){[pscustomobject]@{index=$a.InterfaceIndex;alias=$a.InterfaceAlias;ip=$a.IPAddress}}}); ConvertTo-Json -InputObject $rows -Compress""")
    return select_tail(json.loads(raw))
def select_tail(rows):
    found=[]
    for row in rows:
        try:
            ip=ipaddress.IPv4Address(row['ip'])
            if ip in TAIL and int(row['index'])>0 and row['alias']:found.append(Tail(int(row['index']),str(row['alias']),str(ip)))
        except (ValueError,TypeError,KeyError):pass
    if len(found)!=1:raise ValueError('Tailscale needs one connected private adapter. Home Wi-Fi is independent.')
    return found[0]
def tail_rule_script(tail,port,exe,add=False):
    import hashlib
    if not isinstance(tail,Tail) or select_tail([tail.__dict__])!=tail or not 1024<=int(port)<=65535:raise ValueError('Invalid Tailscale route')
    exe=str(Path(exe).resolve())
    if not Path(exe).is_file():raise ValueError('Companion runtime unavailable')
    name='Flight Nexus Flight Deck Tail '+hashlib.sha256(f'{tail.index}|{tail.ip}|{port}|{exe}'.encode()).hexdigest()[:16]
    base=f"""$ErrorActionPreference='Stop'; $a=Get-NetAdapter -InterfaceIndex {tail.index}; $p=Get-NetConnectionProfile -InterfaceIndex {tail.index}; if($a.Status -ne 'Up' -or $a.InterfaceDescription -notmatch 'Tailscale' -or $p.NetworkCategory -ne 'Private' -or $a.Name -ne {quote(tail.alias)}){{throw 'Tailscale route changed'}}; if(!(Get-NetIPAddress -InterfaceIndex {tail.index} -AddressFamily IPv4 | Where-Object {{$_.IPAddress -eq {quote(tail.ip)}}})){{throw 'Tailscale address changed'}}; $r=Get-NetFirewallRule -Name {quote(name)} -ErrorAction SilentlyContinue;"""
    if add:base+=f"""if(!$r){{New-NetFirewallRule -Name {quote(name)} -DisplayName {quote(name)} -Direction Inbound -Action Allow -Enabled True -Profile Private -InterfaceAlias {quote(tail.alias)} -LocalAddress {quote(tail.ip)} -RemoteAddress '100.64.0.0/10' -Protocol TCP -LocalPort {port} -Program {quote(exe)} | Out-Null; $r=Get-NetFirewallRule -Name {quote(name)}}};"""
    base+=f"""if(!$r){{'MISSING';exit}}; $a=$r|Get-NetFirewallAddressFilter; $p=$r|Get-NetFirewallPortFilter; $g=$r|Get-NetFirewallApplicationFilter; $i=$r|Get-NetFirewallInterfaceFilter; if($r.Enabled -eq 'True' -and $r.Profile -eq 'Private' -and $r.Direction -eq 'Inbound' -and $r.Action -eq 'Allow' -and @($a.LocalAddress).Count -eq 1 -and $a.LocalAddress -eq {quote(tail.ip)} -and @($a.RemoteAddress).Count -eq 1 -and ($a.RemoteAddress -eq '100.64.0.0/10' -or $a.RemoteAddress -eq '100.64.0.0/255.192.0.0') -and $p.Protocol -eq 'TCP' -and @($p.LocalPort).Count -eq 1 -and $p.LocalPort -eq '{port}' -and $g.Program -eq {quote(exe)} -and @($i.InterfaceAlias).Count -eq 1 -and $i.InterfaceAlias -eq {quote(tail.alias)}){{'READY'}}else{{'CONFLICT'}}"""
    return base
def tail_ready(tail,port,exe):return ps(tail_rule_script(tail,port,exe)).strip()=='READY'
def request_tail(tail,port,exe):
    args=subprocess.list2cmdline(['-NoProfile','-NonInteractive','-Command',tail_rule_script(tail,port,exe,True)])
    ps("$p=Start-Process -FilePath powershell.exe -Verb RunAs -ArgumentList "+quote(args)+" -Wait -PassThru; if($p.ExitCode -ne 0){throw 'Tailscale permission not completed'}",timeout=120)
    if not tail_ready(tail,port,exe):raise ValueError('Tailscale firewall permission not verified.')
def rule_name(home,port,exe):
    import hashlib
    key=f'{home.index}|{home.ip}|{home.prefix}|{port}|{Path(exe).resolve()}'
    if home.category=='Public':key+=f'|Public|{home.identity}'
    return 'Flight Nexus Flight Deck '+hashlib.sha256(key.encode()).hexdigest()[:16]
def firewall_script(home,port,exe,add=False):
    # Validate route again in the elevated process; never alter network category or firewall state.
    if not isinstance(home,Home) or select_home([home.__dict__])!=home or not 1024<=int(port)<=65535:raise ValueError('Invalid scoped network')
    exe=str(Path(exe).resolve());name=rule_name(home,port,exe)
    category=home.category
    identity_check=f' -or $p.InstanceID -ne {quote(home.identity)}' if category=='Public' else ''
    if not Path(exe).is_file():raise ValueError('Companion runtime unavailable')
    base=f"""$ErrorActionPreference='Stop'; $p=Get-NetConnectionProfile -InterfaceIndex {home.index}; if($p.NetworkCategory -ne {quote(category)} -or $p.InterfaceAlias -ne {quote(home.alias)}{identity_check}){{throw 'Home network changed'}}; $a=Get-NetIPAddress -InterfaceIndex {home.index} -AddressFamily IPv4 | Where-Object {{$_.IPAddress -eq {quote(home.ip)} -and $_.PrefixLength -eq {home.prefix}}}; if(!$a){{throw 'Home address changed'}}; $r=Get-NetFirewallRule -Name {quote(name)} -ErrorAction SilentlyContinue;"""
    if add:base+=f"""if(!$r){{New-NetFirewallRule -Name {quote(name)} -DisplayName {quote(name)} -Direction Inbound -Action Allow -Enabled True -Profile {category} -InterfaceAlias {quote(home.alias)} -LocalAddress {quote(home.ip)} -RemoteAddress {quote(home.network)} -Protocol TCP -LocalPort {port} -Program {quote(exe)} | Out-Null; $r=Get-NetFirewallRule -Name {quote(name)}}};"""
    # NetFirewall stores subnet masks in either CIDR or dotted notation.
    mask=str(ipaddress.IPv4Network(home.network).netmask);dotted=home.network.split('/')[0]+'/'+mask
    base+=f"""if(!$r){{'MISSING';exit}}; $a=$r|Get-NetFirewallAddressFilter; $p=$r|Get-NetFirewallPortFilter; $g=$r|Get-NetFirewallApplicationFilter; $i=$r|Get-NetFirewallInterfaceFilter; if($r.Enabled -eq 'True' -and $r.Profile -eq {quote(category)} -and $r.Direction -eq 'Inbound' -and $r.Action -eq 'Allow' -and @($a.LocalAddress).Count -eq 1 -and $a.LocalAddress -eq {quote(home.ip)} -and @($a.RemoteAddress).Count -eq 1 -and ($a.RemoteAddress -eq {quote(home.network)} -or $a.RemoteAddress -eq {quote(dotted)}) -and $p.Protocol -eq 'TCP' -and @($p.LocalPort).Count -eq 1 -and $p.LocalPort -eq '{port}' -and $g.Program -eq {quote(exe)} -and @($i.InterfaceAlias).Count -eq 1 -and $i.InterfaceAlias -eq {quote(home.alias)}){{'READY'}}else{{'CONFLICT'}}"""
    return base

def enforced_equivalent_home_rule(home,port,exe):
    """Trust only an enforced, identical Flight Deck rule on the approved local route."""
    exact=firewall_script(home,port,exe)
    guard,separator,_=exact.partition('$r=Get-NetFirewallRule -Name ')
    if not separator:return False
    filters,separator,compare=exact.partition('$a=$r|Get-NetFirewallAddressFilter;')
    if not separator:return False
    condition,separator,_=compare.partition("{'READY'}else{'CONFLICT'}")
    if not separator:return False
    equivalent=guard+"""$candidates=Get-NetFirewallRule -PolicyStore ActiveStore -Enabled True -Direction Inbound -Action Allow | Where-Object {$_.Name -match '^Flight Nexus Flight Deck [0-9a-f]{16}$' -and @($_.EnforcementStatus) -contains 'Enforced' -and $_.EdgeTraversalPolicy -eq 'Block'}; foreach($r in $candidates){$a=$r|Get-NetFirewallAddressFilter;"""+condition+"{'READY';exit}}; 'CONFLICT'"
    return ps(equivalent).strip()=='READY'

def firewall_ready(home,port,exe):
    """Verify effective policy without changing or overriding administrator decisions."""
    name=rule_name(home,port,exe)
    program=quote(str(Path(exe).resolve()))
    # An explicit block wins over an allow, even if the allow is correctly scoped.
    for store in ('ActiveStore','PersistentStore'):
        conflict=ps(f"""$rules=Get-NetFirewallRule -PolicyStore {store} -Enabled True -Direction Inbound -Action Block; foreach($r in $rules){{if(($r|Get-NetFirewallApplicationFilter).Program -eq {program}){{'BLOCKED';break}}}}""").strip()
        if conflict=='BLOCKED':
            raise ValueError('Windows has a block rule for this Flight Nexus runtime. Review this specific rule in Windows Firewall. Flight Deck remains disabled.')
    script=firewall_script(home,port,exe).replace('Get-NetFirewallRule -Name','Get-NetFirewallRule -PolicyStore ActiveStore -Name')
    # The original narrow allow check validates executable, network, port and interface.
    result=ps(script).strip()
    if result=='READY':
        enforced=ps(f"""$r=Get-NetFirewallRule -PolicyStore ActiveStore -Name {quote(name)} -ErrorAction SilentlyContinue; if($r -and @($r.EnforcementStatus) -contains 'Enforced'){{'ENFORCED'}}""").strip()
        if enforced=='ENFORCED':return True
        if enforced_equivalent_home_rule(home,port,exe):return True
        raise ValueError('Windows has not enforced the Flight Deck permission. Review Windows Firewall before retrying.')
    if result in ('CONFLICT','MISSING') and enforced_equivalent_home_rule(home,port,exe):return True
    if result=='CONFLICT':raise ValueError('Flight Deck firewall permission does not match its required scope. Review the rule before retrying.')
    if result!='MISSING':raise ValueError('Windows Firewall status could not be verified. Flight Deck remains disabled.')
    saved=ps(f"$ErrorActionPreference='Stop'; Get-NetFirewallRule -PolicyStore PersistentStore | Where-Object {{$_.Name -eq {quote(name)}}} | ForEach-Object {{$_.Name}}").strip()
    if saved:raise ValueError('Windows saved the Flight Deck rule but has not applied it. Review Windows Firewall before retrying.')
    return False
def request_firewall(home,port,exe):
    # Standard Windows UAC consent; no elevation is attempted during automatic startup.
    command=firewall_script(home,port,exe,True)
    # PowerShell's Start-Process accepts one Windows command-line string.
    args=subprocess.list2cmdline(['-NoProfile','-NonInteractive','-Command',command])
    ps("$p=Start-Process -FilePath powershell.exe -Verb RunAs -ArgumentList "+quote(args)+" -Wait -PassThru; if($p.ExitCode -ne 0){throw 'Firewall setup not completed'}",timeout=120)
    if not firewall_ready(home,port,exe):raise ValueError('Firewall permission was not verified.')
def occupied(port,addresses):
    # Verify the exact sockets we will bind, rather than interpreting stale TCP table entries.
    probes=[]
    try:
        for addr in addresses:
            ipaddress.IPv4Address(addr)
            sock=socket.socket(socket.AF_INET,socket.SOCK_STREAM);probes.append(sock)
            if hasattr(socket,"SO_EXCLUSIVEADDRUSE"):sock.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
            sock.bind((addr,int(port)))
        return False
    except OSError as e:
        if e.errno in (98,10013,10048) or getattr(e,"winerror",None) in (10013,10048):return True
        raise
    finally:
        for sock in probes:sock.close()
def windows_process_birth():
    import ctypes as c
    from ctypes import wintypes as w
    k=c.WinDLL('kernel32',use_last_error=True)
    k.GetCurrentProcess.restype=w.HANDLE
    k.GetProcessTimes.argtypes=(w.HANDLE,)+((c.POINTER(w.FILETIME),)*4)
    k.GetProcessTimes.restype=w.BOOL
    created,exited,kernel,user=(w.FILETIME() for _ in range(4))
    if not k.GetProcessTimes(k.GetCurrentProcess(),*(c.byref(v) for v in (created,exited,kernel,user))):
        raise c.WinError(c.get_last_error())
    return (created.dwHighDateTime<<32)|created.dwLowDateTime
class Setup:
    def __init__(self,profile,bridge,port=8767,exe=None,detect=detect_home,ready=firewall_ready,approve=request_firewall,busy=None,spawn=subprocess.Popen,detect_remote=detect_tail,remote_ready=tail_ready,remote_approve=request_tail,runtime_prepare=prepare_bridge_runtime):
        self.profile=Path(profile);self.bridge=Path(bridge);self.port=port;self.exe=Path(exe or sys.executable)
        self.source_exe=self.exe;self.runtime_prepare=runtime_prepare;self._runtime_ready=False
        self.detect=detect;self.ready=ready;self.approve=approve;self.busy=busy;self.spawn=spawn
        self.child=None;self.home=None;self.tail=None;self.detect_remote=detect_remote;self.remote_ready=remote_ready;self.remote_approve=remote_approve;self.lock=threading.RLock();self.closing=False
        self.config=self.profile/'flightdeck_setup.json'
    def _ensure_runtime(self):
        if not self._runtime_ready:
            self.exe=Path(self.runtime_prepare(self.source_exe))
            self._runtime_ready=True
    def remote_enabled(self):
        try:return json.loads(self.config.read_text(encoding="utf8")).get("tailnet") is True
        except (OSError,ValueError,AttributeError):return False
    def public_approved(self,home):
        try:
            d=json.loads(self.config.read_text(encoding="utf8"))
            approved=d.get("public_networks",[])
            return isinstance(approved,list) and home.identity in approved
        except (OSError,ValueError,AttributeError,TypeError):return False
    def enabled(self):
        try:return json.loads(self.config.read_text(encoding='utf8')).get('enabled') is True
        except (OSError,ValueError,AttributeError):return False
    def save(self,on,tailnet=None,public_home=None):
        if tailnet is None:tailnet=self.remote_enabled()
        self.profile.mkdir(parents=True,exist_ok=True);tmp=self.config.with_suffix('.tmp')
        try:old=json.loads(self.config.read_text(encoding='utf8'));approved=old.get('public_networks',[])
        except (OSError,ValueError,AttributeError):approved=[]
        if not isinstance(approved,list):approved=[]
        approved=[x for x in approved if isinstance(x,str) and re.fullmatch(r'\{[0-9a-f-]{36}\}',x)]
        if public_home and public_home.category=='Public' and public_home.identity not in approved:approved.append(public_home.identity)
        tmp.write_text(json.dumps({'enabled':bool(on),'tailnet':bool(tailnet),'public_networks':approved if on else []}),encoding='utf8');tmp.replace(self.config)
    def port_busy(self):
        if self.busy is not None:return self.busy(self.port)
        return occupied(self.port,[self.home.ip]+([self.tail.ip] if self.tail else []))
    def running(self):return self.child is not None and self.child.poll() is None
    def start(self,allow_permission=False,remote=None,allow_public=False):
        with self.lock:
            if self.closing:raise ValueError('Flight Nexus is closing.')
            if self.running():return 'Companion running'
            self._ensure_runtime()
            self.home=self.detect()
            if self.home.category=="Public" and not (self.public_approved(self.home) or (allow_permission and allow_public)):
                raise ValueError("Public profile detected. Enable on this trusted home LAN and approve Windows permission; no profile change is needed.")
            if remote is None:remote=self.remote_enabled()
            self.tail=None
            if remote:
                try:
                    candidate=self.detect_remote()
                    if not self.remote_ready(candidate,self.port,self.exe):
                        if not allow_permission:raise ValueError("Tailscale permission required")
                        self.remote_approve(candidate,self.port,self.exe)
                    if self.remote_ready(candidate,self.port,self.exe):self.tail=candidate
                except (ValueError,OSError,subprocess.SubprocessError):
                    if allow_permission:raise
                    # Optional remote route cannot prevent the home route from starting.
                    self.tail=None
            # A quick close/reopen can overlap the preceding service's shutdown.
            # Retry only at automatic startup; never kill or replace another process.
            deadline=time.monotonic()+12
            while self.port_busy():
                if self.closing:raise ValueError('Flight Nexus is closing.')
                if time.monotonic()>=deadline:raise ValueError('Flight Deck port is still unavailable. Close another listener if present, then select Enable / repair.')
                time.sleep(.5)
            if not self.ready(self.home,self.port,self.exe):
                if not allow_permission:raise ValueError('Firewall permission required. Select Enable / repair and approve Windows consent.')
                self.approve(self.home,self.port,self.exe)
                if self.closing:raise ValueError('Flight Nexus is closing.')
                if not self.ready(self.home,self.port,self.exe):raise ValueError('Firewall permission not verified.')
            for attempt in range(3):
                if self.closing:raise ValueError('Flight Nexus is closing.')
                started=time.time()
                entry=self.bridge.parent.parent/'app'/'bridge_runtime_entry.py'
                if not entry.is_file():raise ValueError('Flight Deck bridge entry point is missing; repair the app installation.')
                argv=[str(self.exe),'-I','-S','-B','-u',str(entry),'--no-initial-qr','--bind',self.home.ip,'--port',str(self.port),'--profile',str(self.profile)]
                argv+=['--manual-home-network',self.home.network]
                if os.name=='nt':argv+=['--owner-pid',str(os.getpid()),'--owner-created',str(windows_process_birth())]
                if self.tail:argv+=['--tailnet-address',self.tail.ip]
                self.child=self.spawn(argv,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,text=True,creationflags=FLAG)
                until=time.monotonic()+8
                while time.monotonic()<until and self.running() and not self.closing:
                    if self.presence(started)[0]:self.save(True,remote,self.home if allow_permission and allow_public else None);return 'Local service ready; pair or reconnect to verify tablet connection'
                    time.sleep(.1)
                self.stop()
                if self.closing:raise ValueError('Flight Nexus is closing.')
                if attempt==2:break
                time.sleep(1)
                if self.port_busy():
                    until=time.monotonic()+8
                    while self.port_busy() and time.monotonic()<until and not self.closing:time.sleep(.5)
                    if self.port_busy():raise ValueError('Flight Deck port is occupied. Close the other listener and retry.')
            raise ValueError('Companion did not start. Check network and port, then select Enable / repair.')
    def presence(self,started=0):
        try:
            d=json.loads((self.profile/'android-lab/presence.json').read_text(encoding='utf8'))
            fresh=started<=float(d['updated']) and -0.25<=time.time()-float(d['updated'])<4
            return fresh,len(d['devices']),len(d['active'])
        except (OSError,ValueError,TypeError,KeyError):return False,0,0
    def refresh_existing(self):
        with self.lock:
            if self.closing:raise ValueError('Flight Nexus is closing.')
            if not self.enabled():raise ValueError('Flight Deck is disabled. Select Enable / repair first.')
            self._ensure_runtime()
            home=self.detect()
            if home.category=='Public' and not self.public_approved(home):
                raise ValueError('Network permission changed. Select Enable / repair.')
            remote=self.remote_enabled()
            if not self.ready(home,self.port,self.exe):
                raise ValueError('Network permission changed. Select Enable / repair.')
            if remote:
                try:
                    tail=self.detect_remote()
                    allowed=self.remote_ready(tail,self.port,self.exe)
                except (ValueError,OSError,subprocess.SubprocessError):
                    # A missing optional route shouldn't prevent refreshing Home.
                    allowed=True
                if not allowed:raise ValueError('Tailscale permission changed. Select Enable / repair.')
            self.stop()
            return self.start(False,remote)
    def repair_needs_consent(self,remote=False):
        with self.lock:
            if self.closing:raise ValueError('Flight Nexus is closing.')
            if not self.enabled():return True
            self._ensure_runtime()
            home=self.detect()
            if home.category=='Public' and not self.public_approved(home):return True
            if remote and not self.remote_enabled():return True
            if not self.ready(home,self.port,self.exe):return True
            if remote and not self.remote_ready(self.detect_remote(),self.port,self.exe):return True
            return False
    def repair(self,remote=False,allow_public=False,*,allow_permission=True):
        with self.lock:
            self.stop();return self.start(allow_permission,remote,allow_public)
    def check_route(self):
        with self.lock:
            if self.closing or not self.running():return None
            try:current=self.detect()
            except (ValueError,OSError,subprocess.SubprocessError):current=None
            if current!=self.home:
                self.stop()
                try:return self.start(False)
                except (ValueError,OSError,subprocess.SubprocessError) as e:return str(e)
            return None
    def game_focus_status(self):
        """Use the same foreground-process predicate as the input bridge."""
        try:
            if not hasattr(self,'_focus_probe'):
                import importlib.util
                spec=importlib.util.spec_from_file_location('_flightdeck_focus_probe',self.bridge.with_name('shield_trial.py'))
                module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
                self._focus_probe=module.game_focused
            return bool(self._focus_probe())
        except (OSError,ImportError,AttributeError,ValueError):return False
    def control_authorization_needed(self):
        """Read-only check; explicit host consent is required for expanded scope."""
        try:
            v=json.loads((self.profile/'android-lab/presence.json').read_text(encoding='utf8'))
            if not 0<=time.time()-float(v['updated'])<4 or not set(v['active']) & set(v['devices']):return False
            try:current=json.loads((self.profile/'flightdeck_controls.json').read_text(encoding='utf8'))
            except (OSError,ValueError):current={}
            return current.get('enabled') is not True or current.get('mode')!='all_paired'
        except (OSError,ValueError,TypeError,KeyError,AttributeError):return False
    def manual(self,enable):
        with self.lock:
            if enable:
                if not self.running():raise ValueError('Enable Flight Deck first.')
                v=json.loads((self.profile/'android-lab/presence.json').read_text(encoding='utf8'))
                if not 0<=time.time()-float(v['updated'])<4 or not set(v['active']) & set(v['devices']):
                    raise ValueError('A paired device must be connected.')
            target=self.profile/'flightdeck_controls.json';tmp=target.with_suffix('.tmp')
            tmp.write_text(json.dumps({'enabled':bool(enable),'mode':'all_paired' if enable else 'disabled','device':None}),encoding='utf8');tmp.replace(target)
            return 'Cockpit controls enabled for securely paired local devices.' if enable else 'Cockpit controls disabled.'
    def route_qr(self,remote=False):
        with self.lock:
            if not self.running() or (remote and not self.tail):raise ValueError("Enable the requested connection first.")
            self.child.stdin.write("route-tailnet\n" if remote else "route-home\n");self.child.stdin.flush();return "Scan recovery QR in Flight Deck connection settings."
    def pair(self):
        with self.lock:
            if not self.running():raise ValueError('Enable Flight Deck first.')
            self.child.stdin.write('pair-home\n');self.child.stdin.flush();return 'Scan the secure QR in Flight Deck.'
    def stop(self):
        with self.lock:
            c=self.child
            if c is not None and c.poll() is None:
                try:c.stdin.write('quit\n');c.stdin.flush();c.wait(timeout=4)
                except (OSError,subprocess.TimeoutExpired):
                    c.terminate();c.wait(timeout=3)
            self.child=None
    def disable(self):
        self.stop();self.save(False);return 'Flight Deck disabled'
    def close(self):
        self.closing=True
        if self.lock.acquire(blocking=False):
            try:self.stop()
            finally:self.lock.release()
        else:
            # The startup worker checks closing after consent and stops any owned child.
            threading.Thread(target=self.stop,daemon=True).start()



def resume_home_connection(setup):
    """Resume only the saved route; ask once before provisioning a new local rule."""
    if setup.remote_enabled():
        return setup.start(False)
    if not setup.enabled() and setup.config.exists():
        return None
    if setup.repair_needs_consent(False):
        return ('flightdeck-repair-consent', False)
    return setup.start(False, remote=False)
