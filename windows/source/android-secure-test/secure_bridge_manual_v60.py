"""Opt-in TLS MFD test server. Display state only; no game controls."""
from contextlib import ExitStack
import subprocess
import socket
import argparse, base64, datetime as dt, hashlib, ipaddress, json, os, re, secrets, ssl, sys, threading, time
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID
class ExclusiveServer(ThreadingHTTPServer):
    allow_reuse_address=False
    allow_reuse_port=False
    def server_bind(self):
        if hasattr(socket,"SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        super().server_bind()
ROOT=Path(__file__).resolve().parent.parent
sys.path[:0]=[str(ROOT/"companion"),str(ROOT/"remembered-device-prototype")]
from mfd_remembered_devices import RememberedDevices
from bridge import DisplayState
from ship_lights_preview import read_ship_lights
from ship_states_preview import read_ship_states
from all_ship_states_preview import read_all_ship_states
from ship_status_owner import read_ship_status, read_ship_art
from ship_states_worker import start_reader
from shield_trial import ShieldTrial
from power_control_v26 import PowerTrial
from quick_controls_v26 import QuickControls
from emergency_control_v30 import EmergencyControls
from manual_cockpit_v60 import ManualCockpit
PRIVATE=tuple(map(ipaddress.IPv4Network,["10.0.0.0/8","172.16.0.0/12","192.168.0.0/16"]))
B64=lambda raw:base64.urlsafe_b64encode(raw).decode().rstrip("=")
def unb64(x):
    if not isinstance(x,str) or len(x)>220 or not re.fullmatch(r"[A-Za-z0-9_-]+",x):raise ValueError()
    return base64.urlsafe_b64decode(x+"="*((-len(x))%4))
def identity(folder,ips):
    folder.mkdir(parents=True,exist_ok=True)
    keyfile=folder/"pc.key"; crt=folder/"pc.pem"
    if keyfile.exists():key=serialization.load_pem_private_key(keyfile.read_bytes(),password=None)
    else:
        key=ec.generate_private_key(ec.SECP256R1())
        with keyfile.open("xb") as f:f.write(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    dn=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,"Flight Nexus MFD private preview")])
    now=dt.datetime.now(dt.timezone.utc)
    cert=(x509.CertificateBuilder().subject_name(dn).issuer_name(dn).public_key(key.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(now-dt.timedelta(minutes=10)).not_valid_after(now+dt.timedelta(days=365))
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ip) for ip in ips]),False)
        .add_extension(x509.BasicConstraints(ca=False,path_length=None),True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),False).sign(key,hashes.SHA256()))
    crt.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    fingerprint=hashlib.sha256(key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    return crt,keyfile,fingerprint
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-initial-qr",action="store_true",help="Wait for explicit pairing request")
    parser.add_argument("--headless",action="store_true",help="Run as a detached preview service without stdin")
    parser.add_argument("--bind",required=True)
    parser.add_argument("--tailnet-address",help="Optional Tailscale IPv4 address already assigned to this PC")
    parser.add_argument("--manual-home-network",required=True)
    parser.add_argument("--shield-peer",help=argparse.SUPPRESS)
    parser.add_argument("--port",type=int,default=8766)
    parser.add_argument("--pair-route",choices=("home","tailnet"),default="home")
    parser.add_argument("--profile",type=Path,default=ROOT/"UserData")
    parser.add_argument("--owner-pid",type=int,help=argparse.SUPPRESS)
    parser.add_argument("--owner-created",type=int,help=argparse.SUPPRESS)
    x=parser.parse_args()
    if x.owner_pid is not None or x.owner_created is not None:
        if os.name!="nt" or x.headless or x.owner_pid is None or x.owner_created is None:
            parser.error("Invalid managed Flight Deck launcher.")
        from flightdeck_owner_guard import watch_owner
        watch_owner(x.owner_pid,x.owner_created)
    ip=ipaddress.IPv4Address(x.bind)
    if not any(ip in r for r in PRIVATE) and not ip.is_loopback:parser.error("Choose a private home IPv4 address.")
    if not 1024<=x.port<=65535:parser.error("Invalid port.")
    tail=ipaddress.IPv4Address(x.tailnet_address) if x.tailnet_address else None
    if tail and tail not in ipaddress.IPv4Network("100.64.0.0/10"):parser.error("Use this PC's assigned Tailscale address.")
    if x.shield_peer:parser.error("Legacy control peer disabled in manual QA")
    network=ipaddress.IPv4Network(x.manual_home_network)
    if ip not in network or not any(network.subnet_of(r) for r in PRIVATE):parser.error("Invalid home network")
    peer=None
    if peer and (peer==ip or not any(peer in r and ip in r for r in PRIVATE)):parser.error("Use the Galaxy home IPv4 address, not Tailscale.")
    ips=[ip]+([tail] if tail else [])
    directory=x.profile/"android-lab";certificate,keyfile,pin=identity(directory,ips)
    trust=RememberedDevices(directory/"paired.json")
    state=DisplayState(x.profile/"mfd_display_state.json")
    def approved_cockpit_device():
        try:
            v=json.loads((x.profile/"flightdeck_controls.json").read_text(encoding="utf8"))
            device=v.get("device")
            if v.get("enabled") is not True:return frozenset()
            labels=trust.list_labels()
            if v.get("mode")=="all_paired":return frozenset(labels)
            return frozenset({device}) if isinstance(device,str) and device in labels and re.fullmatch(r"[a-f0-9]{32}",device) else frozenset()
        except (OSError,ValueError,AttributeError,TypeError):return frozenset()
    from quick_controls_v26 import send as default_send
    from shield_trial import game_focused
    # Optional local reminder. No sampler exists until the local user opts in.
    idle_flag=x.profile/'flightdeck_idle_enabled'
    idle=None
    if idle_flag.is_file():
        from idle_sampler import Sampler,session_is_live
        idle=Sampler(lambda:session_is_live(x.profile),game_focused)
    from universal_bindings import Router, keyboard
    import on_foot_context as foot
    from universal_digital import send as send_digital, send_camera_slot
    joystick_router=Router(x.profile,default_send,game_focused,approved_cockpit_device,digital=send_digital)
    def send_saved_ship_tap(profile,action):
        if action not in ("Launch Decoy","Launch Noise","Rear View","Decoy Burst Decrease","Decoy Burst Increase") or not game_focused():return False
        try:
            with (profile/'flightdeck_all_states_preview.json').open(encoding='utf-8') as stream:
                snapshot=json.loads(stream.read(4096))
            stamp=snapshot.get('t')
            if snapshot.get('v')!=3 or snapshot.get('actor')!='seated' or type(stamp) is not int or not 0<=time.time()*1000-stamp<=1500:return False
            with (profile/'flightdeck_ship_bindings_draft.json').open(encoding='utf-8') as stream:
                bindings=json.loads(stream.read(4096))
            value=bindings.get(action)
            if not keyboard(value):return False
            return send_digital(value,.08)
        except (ValueError,OSError,TypeError,AttributeError):return False
    def route_camera_slot(profile,action,slot,save):
        import xml.etree.ElementTree as ET
        try:
            with (profile/'flightdeck_all_states_preview.json').open(encoding='utf-8') as stream:
                snap=json.loads(stream.read(4096))
            stamp=snap.get('t')
            if snap.get('v')!=3 or snap.get('actor')!='seated' or type(stamp) is not int or not 0<=time.time()*1000-stamp<=1500 or not game_focused():return False
            bindings=Path(r'C:\Program Files\Roberts Space Industries\StarCitizen\LIVE\USER\client\0\Profiles\default\actionmaps.xml')
            if not bindings.is_file():return 'Camera bindings unavailable'
            if bindings.is_file():
                with bindings.open('rb') as stream:raw=stream.read(262145)
                if len(raw)>262144:return False
                settings=ET.fromstring(raw)
                names={f'view_{ "save" if save else "load" }_view_{slot}','view_option'}
                for node in settings.iter('action'):
                    name=node.get('name')
                    if name not in names:continue
                    allowed={'kb1_f4'} if name=='view_option' else {f'kb1_np_{slot}',f'kb1_numpad{slot}'}
                    for entry in node.findall('rebind'):
                        binding=entry.get('input','')
                        if binding.startswith('kb1_') and binding.strip().lower() not in allowed:return 'Camera binding changed'
            return send_camera_slot(slot,save)
        except (ValueError,OSError,TypeError,AttributeError,ET.ParseError):return False
    def route_action(action):
        camera=re.fullmatch(r'Camera (Save|Recall) ([1-9])',action)
        if camera:return route_camera_slot(x.profile,action,int(camera[2]),camera[1]=='Save')
        if action in ("Launch Decoy","Launch Noise","Rear View","Decoy Burst Decrease","Decoy Burst Increase"):return send_saved_ship_tap(x.profile,action)
        if action in foot.ACTIONS:return foot.send(x.profile,action,keyboard,game_focused,send_digital)
        return joystick_router.send(action)
    manual=ManualCockpit(ip,network,trust.list_labels,sender=route_action,automatic=approved_cockpit_device)
    trial=ShieldTrial(x.profile,ip,peer)
    power=PowerTrial(x.profile,ip,peer)
    quick=QuickControls(ip,peer)
    emergency=EmergencyControls(ip,peer)
    def trace_power(action,result):
        # No pairing secrets, device addresses, or cockpit data are recorded.
        try:
            names={f'{device}_{op}' for device in ('weapons','thrusters','shield') for op in ('plus','minus','toggle')}
            names.add('ship_toggle')
            known={'Reconnect','Invalid test action','Power test not armed for this device','Wait before another tap','Star Citizen must be in focus','Tap sent; check cockpit','Windows did not accept the tap'}
            row={'ts':time.time(),'action':action if action in names else 'unrecognized',
                 'result':result if result in known else 'Unhandled result'}
            log=x.profile/'mfd_power_taps.jsonl'
            if log.exists() and log.stat().st_size>=65536:
                log.replace(log.with_suffix('.previous.jsonl'))
            with log.open('a',encoding='utf-8') as stream:
                stream.write(json.dumps(row,separators=(',',':'))+'\n')
        except OSError:
            pass
    session_lock=threading.Lock();sessions={};seen={}
    halt=threading.Event()
    mailbox=directory/"revoke";mailbox.mkdir(exist_ok=True)
    def forget(device):
        if not trust.forget(device):return False
        with session_lock:
            seen.pop(device,None)
            manual.disarm()
            for token,(who,_) in tuple(sessions.items()):
                if who==device:sessions.pop(token,None)
        return True
    def active_devices(now):
        # Caller holds session_lock.
        labels=trust.list_labels()
        return [device for device,stamp in seen.items() if device in labels and 0<=now-stamp<5]
    def presence():
        target=directory/"presence.json";tmp=target.with_suffix(".tmp")
        while not halt.is_set():
            try:
                for f in mailbox.glob("*.request"):
                    if re.fullmatch(r"[a-f0-9]{32}",f.stem):
                        forget(f.stem);f.unlink(missing_ok=True)
                labels=trust.list_labels()
                with session_lock:
                    now=time.monotonic()
                    active=active_devices(now)
                    manual.observe_active(active)
                tmp.write_text(json.dumps({"updated":time.time(),"active":active,"devices":labels}),encoding="utf-8")
                tmp.replace(target)
            except OSError:pass
            halt.wait(.65)
    def session(handler,observe=True):
        token=handler.headers.get("Authorization","").removeprefix("Bearer ")
        with session_lock:
            match=sessions.get(token);now=time.monotonic()
            if not match or match[1]<=now or match[0] not in trust.list_labels():return None
            if not observe:return match[0]
            sessions[token]=(match[0],now+90)
            if handler.client_address[0] not in {str(addr) for addr in ips}:seen[match[0]]=now
            manual.observe_active(active_devices(now))
            return match[0]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def reply(self,status,value):
            data=json.dumps(value).encode();self.send_response(status);self.send_header("Cache-Control","no-store");self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(data)));self.end_headers();self.wfile.write(data)
        def issue(self,device):
            token=secrets.token_urlsafe(24)
            with session_lock:
                now=time.monotonic()
                for k,(who,until) in tuple(sessions.items()):
                    if who==device or until<=now:sessions.pop(k,None)
                manual.observe_active(active_devices(now))
                sessions[token]=(device,now+90)
            return token
        def do_POST(self):
            try:
                size=int(self.headers.get("Content-Length","0"))
                if not 1<=size<=2048:raise ValueError()
                if self.path not in {"/enroll","/challenge","/verify","/shield-test","/power-test","/quick-control","/emergency-control"}:return self.reply(404,{})
                v=json.loads(self.rfile.read(size))
                if self.path=="/emergency-control":
                    device=session(self)
                    if not device:return self.reply(401,{"result":"Reconnect"})
                    if not isinstance(v,dict) or set(v)!={"action"} or v.get("action") not in ("start","cancel"):
                        return self.reply(400,{"result":"Invalid self-destruct command"})
                    result=manual.handle(self.connection.getsockname()[0],self.client_address[0],device,v["action"],"emergency")
                    return self.reply(200,{"result":result})
                if self.path=="/quick-control":
                    device=session(self)
                    if not device:return self.reply(401,{"result":"Reconnect"})
                    if not isinstance(v,dict) or set(v)!={"action"} or not isinstance(v["action"],str):
                        return self.reply(400,{"result":"Invalid action"})
                    result=manual.handle(self.connection.getsockname()[0],self.client_address[0],device,v["action"])
                    return self.reply(200,{"result":result})
                if self.path=="/power-test":
                    device=session(self)
                    if not device:
                        trace_power('',"Reconnect")
                        return self.reply(401,{"result":"Reconnect"})
                    if not isinstance(v,dict) or set(v)!={"action"} or not isinstance(v["action"],str):
                        trace_power('',"Invalid test action")
                        return self.reply(400,{"result":"Invalid test action"})
                    result=manual.handle(self.connection.getsockname()[0],self.client_address[0],device,v["action"],"power")
                    trace_power(v["action"],result)
                    return self.reply(200,{"result":result})
                if self.path=="/shield-test":
                    if not session(self):return self.reply(401,{"result":"Reconnect"})
                    if not isinstance(v,dict) or set(v)!={"action"} or not isinstance(v["action"],str):
                        return self.reply(400,{"result":"Invalid test action"})
                    result=trial.handle(self.connection.getsockname()[0],self.client_address[0],v["action"])
                    return self.reply(200,{"result":result})
                if self.path=="/enroll":
                    device=trust.enroll(unb64(v["code"]),v["label"],unb64(v["public"]),unb64(v["signature"]))
                    if device:return self.reply(200,{"device":device,"token":self.issue(device)})
                if self.path=="/challenge":
                    nonce=trust.begin_resume(v["device"])
                    if nonce:return self.reply(200,{"nonce":B64(nonce)})
                if self.path=="/verify" and trust.verify_resume(v["device"],unb64(v["signature"])):
                    return self.reply(200,{"token":self.issue(v["device"])})
                return self.reply(401,{"error":"Not paired"})
            except (ValueError,TypeError,AttributeError,KeyError):return self.reply(400,{"error":"Invalid request"})
        def do_GET(self):
            if self.path not in {"/state","/ship-art/iron","/ship-art/meteor","/ai-reply"}:return self.reply(404,{})
            device=session(self,observe=self.path!="/ai-reply")
            if not device:return self.reply(401,{"error":"Reconnect"})
            if self.path=="/ai-reply":return self.reply(200,read_reply(x.profile))
            if self.path!="/state":
                art=read_ship_art(self.path.removeprefix("/ship-art/"))
                return self.reply(200,{"webp":art}) if art else self.reply(404,{})
            data=state.snapshot(self.headers.get("X-MFD-Ack",""),self.client_address[0])
            if self.headers.get("X-MFD-AI","")=="1":
                from fd_ai_state import read_reply
                from emma_phase_state import add_phase
                data["ai_reply"]=add_phase(read_reply(x.profile),x.profile)
            if idle is not None and idle_flag.is_file() and device in approved_cockpit_device():
                data["idle_estimate"]=idle.payload()
            data["power_test"]=manual.ready(self.connection.getsockname()[0],self.client_address[0],device)
            data["quick_ready"]=manual.ready(self.connection.getsockname()[0],self.client_address[0],device)
            data["emergency_ready"]=manual.ready(self.connection.getsockname()[0],self.client_address[0],device)
            data["on_foot"]=foot.state(x.profile,keyboard,data["quick_ready"])
            data["emergency_pending"]=manual.pending(device)
            data["shield_trial"]=trial.available(self.connection.getsockname()[0],self.client_address[0])
            ship_lights=read_ship_lights(x.profile)
            data["ship_status"]=read_ship_status(x.profile)
            batch=read_all_ship_states(x.profile)
            if batch is None:batch=read_ship_states(x.profile)
            if batch is not None:
                data["ship_states"]=batch
                data["ship_lights"]=batch["lights"]
            elif ship_lights is not None:data["ship_lights"]=ship_lights
            return self.reply(200,data)
    with ExitStack() as stack:
        if idle is not None:stack.callback(idle.start())
        servers=[]
        for bind in ips:
            server=stack.enter_context(ExclusiveServer((str(bind),x.port),Handler))
            sslctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);sslctx.minimum_version=ssl.TLSVersion.TLSv1_2
            sslctx.load_cert_chain(certificate,keyfile);server.socket=sslctx.wrap_socket(server.socket,server_side=True)
            servers.append(server)
        for server in servers:threading.Thread(target=server.serve_forever,daemon=True).start()
        stack.callback(start_reader(x.profile))
        tracker=threading.Thread(target=presence,daemon=True);tracker.start()
        qr_process=None
        def route_qr(remote=False):
            nonlocal qr_process
            if remote and not tail:return
            if qr_process is not None and qr_process.poll() is None:qr_process.terminate()
            addr=tail if remote else ip
            descriptor=f"MFDR1|{addr}|{x.port}|{pin}|{trust.host_id}"
            qr_process=subprocess.Popen([sys.executable,str(Path(__file__).with_name("pair_qr_window_v56.py"))],stdin=subprocess.PIPE,text=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            qr_process.stdin.write(descriptor+"\n");qr_process.stdin.close()
        def pair():
            nonlocal qr_process
            manual.disarm()
            if qr_process is not None and qr_process.poll() is None:qr_process.terminate()
            code=B64(trust.begin_enrollment())
            addr=tail if x.pair_route=="tailnet" and tail else ip
            descriptor=f"MFD1|{addr}|{x.port}|{pin}|{trust.host_id}|{code}"
            qr_process=subprocess.Popen([sys.executable,str(Path(__file__).with_name("pair_qr_window_v51.py"))],stdin=subprocess.PIPE,text=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            qr_process.stdin.write(descriptor+"\n");qr_process.stdin.close()
            print("Fresh private pairing QR opened. Type pair to renew, quit to stop.",flush=True)
        print("Flight Deck companion ready (display only).",flush=True)
        if not x.no_initial_qr:pair()
        if tail:print(f"Tailscale display-only route: {tail}",flush=True)
        try:
            if x.headless:
                while not halt.wait(1.0):pass
            else:
                for line in sys.stdin:
                    command=line.strip()
                    if command=="quit":break
                    if command=="manual-arm":
                        # Persistent owner consent controls readiness.
                        continue
                    if command=="manual-disarm":manual.disarm();continue
                    if command in ("pair","pair-home","pair-tailnet"):
                        if command=="pair-home":x.pair_route="home"
                        if command=="pair-tailnet":x.pair_route="tailnet"
                        pair()
                    elif command in ("route-home","route-tailnet"):route_qr(command=="route-tailnet")
                    elif command=="devices":print(trust.list_labels(),flush=True)
                    elif command.startswith("forget "):
                        if forget(command[7:].strip()):print("Device forgotten.",flush=True)
                    else:print("Commands: pair-home, pair-tailnet, pair, devices, forget ID, quit",flush=True)
        finally:
            if qr_process is not None and qr_process.poll() is None:qr_process.terminate()
            manual.disarm()
            halt.set()
            for server in servers:server.shutdown()
            tracker.join(1.5)
            (directory/"presence.json").unlink(missing_ok=True)
if __name__=="__main__":main()

