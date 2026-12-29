"""PC-side trust store for a future authenticated MFD transport.

Dormant: not imported by the browser preview or temporary HTTP pairing lab.
Device private keys never enter the PC process. Wire only over authenticated TLS.
"""
from pathlib import Path
import base64, json, re, secrets, threading, time
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

LIMIT = 8
DEVICE_RE = re.compile(r"^[a-f0-9]{32}$")
HOST_RE = DEVICE_RE

def proof_message(kind, host_id, nonce, binding):
    if kind not in ("enroll", "resume"):raise ValueError("Invalid proof purpose")
    if not HOST_RE.fullmatch(host_id) or not isinstance(nonce, bytes) or len(nonce)!=32:raise ValueError("Invalid proof context")
    if not isinstance(binding,bytes) or len(binding)>200:raise ValueError("Invalid proof binding")
    return b"FlightNexus-MFD-device-v1\0"+kind.encode("ascii")+b"\0"+bytes.fromhex(host_id)+nonce+len(binding).to_bytes(2,"big")+binding

def _key(der):
    if not isinstance(der,bytes) or not 60<=len(der)<=130:raise ValueError("Use an ECDSA P-256 public key in SPKI DER.")
    key=serialization.load_der_public_key(der)
    if not isinstance(key,ec.EllipticCurvePublicKey) or not isinstance(key.curve,ec.SECP256R1):raise ValueError("Use ECDSA P-256.")
    if key.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)!=der:
        raise ValueError("Noncanonical public key.")
    return key

def _verify(key,message,signature):
    if not isinstance(signature,bytes) or not 8<=len(signature)<=80:return False
    try:key.verify(signature,message,ec.ECDSA(hashes.SHA256()));return True
    except (InvalidSignature,ValueError):return False

class RememberedDevices:
    def __init__(self,path,clock=time.monotonic):
        self.path=Path(path);self.clock=clock;self.lock=threading.RLock()
        self.enrollment=None;self.pending={}
        if self.path.exists():
            if self.path.stat().st_size>32768:raise ValueError("Invalid MFD trust store.")
            doc=json.loads(self.path.read_text(encoding="utf-8"))
            if doc.get("version")!=1 or not HOST_RE.fullmatch(doc.get("host_id","")):raise ValueError("Invalid MFD trust store.")
            self.host_id=doc["host_id"];self.devices=doc["devices"]
            if not isinstance(self.devices,dict) or len(self.devices)>LIMIT:raise ValueError("Invalid device store.")
            for device,d in self.devices.items():
                if not DEVICE_RE.fullmatch(device) or not isinstance(d,dict) or not 1<=len(d["label"])<=60:
                    raise ValueError("Invalid device entry.")
                _key(base64.b64decode(d["public_key"],validate=True))
        else:
            self.host_id=secrets.token_hex(16);self.devices={}
            self._save(self.devices)

    def _save(self,devices):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        tmp=self.path.with_name(self.path.name+".tmp")
        try:
            with tmp.open("w",encoding="utf-8",newline="\n") as out:
                json.dump({"version":1,"host_id":self.host_id,"devices":devices},out,separators=(",",":"))
                out.flush()
            tmp.replace(self.path)
        finally:
            if tmp.exists():tmp.unlink()

    def begin_enrollment(self):
        with self.lock:
            code=secrets.token_bytes(32);self.enrollment=(code,self.clock()+120)
            return code

    def enroll(self,code,label,public_der,signature):
        if not isinstance(code,bytes) or len(code)!=32:return None
        if not isinstance(label,str):return None
        label=" ".join(label.split())
        if not 1<=len(label)<=60 or not all(c.isprintable() for c in label):return None
        try:key=_key(public_der)
        except (TypeError,ValueError):return None
        with self.lock:
            current=self.enrollment
            if current is None or self.clock()>current[1] or not secrets.compare_digest(code,current[0]):return None
            if not _verify(key,proof_message("enroll",self.host_id,code,public_der),signature):return None
            encoded=base64.b64encode(public_der).decode("ascii")
            # A fresh invitation and proof of possession are required even for an existing device.
            # Preserve its identity and permissions; never add a duplicate trust record.
            for device,entry in self.devices.items():
                if entry["public_key"]==encoded:
                    self.enrollment=None
                    self.pending.pop(device,None)
                    return device
            if len(self.devices)>=LIMIT:return None
            device=secrets.token_hex(16)
            next_devices={**self.devices,device:{"label":label,"public_key":encoded}}
            self._save(next_devices);self.devices=next_devices;self.enrollment=None
            return device

    def begin_resume(self,device):
        if not isinstance(device,str) or not DEVICE_RE.fullmatch(device):return None
        with self.lock:
            if device not in self.devices:return None
            nonce=secrets.token_bytes(32);self.pending[device]=(nonce,self.clock()+60)
            return nonce

    def verify_resume(self,device,signature):
        if not isinstance(device,str) or not DEVICE_RE.fullmatch(device):return False
        with self.lock:
            pending=self.pending.pop(device,None);entry=self.devices.get(device)
            if pending is None or entry is None or self.clock()>pending[1]:return False
            key=_key(base64.b64decode(entry["public_key"],validate=True))
            return _verify(key,proof_message("resume",self.host_id,pending[0],bytes.fromhex(device)),signature)

    def forget(self,device):
        with self.lock:
            if device not in self.devices:return False
            next_devices=dict(self.devices);next_devices.pop(device)
            self._save(next_devices);self.devices=next_devices;self.pending.pop(device,None)
            return True

    def list_labels(self):
        with self.lock:return {key:value["label"] for key,value in self.devices.items()}

