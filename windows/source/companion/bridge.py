#!/usr/bin/env python3
"""Flight Nexus MFD isolated, read-only LAN lab. No game integration."""
import argparse, hmac, re, ipaddress, json, secrets, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

THEMES = ('default', 'drake', 'rsi', 'aegis', 'anvil', 'origin', 'argo', 'crusader', 'gatac', 'banu', 'misc', 'kruger', 'grey')
PAGES = {"components", "shields"}
LAN = [ipaddress.IPv4Network(net) for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]

class DisplayState:
    def __init__(self, theme_state=None):
        self.theme_state = theme_state
        self.lock = threading.Lock()
        self.theme, self.page, self.revision = "default", "components", 0
        self.page_revision = 0
        self.page_nonce = None
        self.acked_nonce = None

    def preview_display(self):
        from mfd_palette_source import read_owner_palette
        synced=read_owner_palette(self.theme_state)
        if synced is not None:return synced
        if self.theme_state is None:
            return self.theme,None
        try:
            raw=json.loads(self.theme_state.read_text(encoding="utf-8"))
            wanted=raw.get("theme")
            p=raw.get("palette")
            keys=("background","panel","accent","border","surface","ink","muted")
            valid=(isinstance(p,dict) and isinstance(p.get("name"),str) and
                   0<len(p["name"])<=80 and p["name"].isprintable() and
                   isinstance(p.get("light"),bool) and
                   all(isinstance(p.get(k),str) and re.fullmatch(r"#[0-9A-Fa-f]{6}",p[k]) for k in keys))
            palette={k:p[k] for k in (*keys,"name","light")} if valid else None
            return (wanted if wanted in THEMES else "default"),palette
        except (OSError, ValueError, AttributeError, TypeError):
            return "default",None

    def preview_theme(self):
        return self.preview_display()[0]

    def preview_page(self):
        if self.theme_state is None:
            return
        try:
            req=json.loads(self.theme_state.with_name("mfd_page_request.json").read_text(encoding="utf-8"))
            nonce,page=req.get("nonce"),req.get("page")
            if page in PAGES and isinstance(nonce,str) and re.fullmatch(r"[a-f0-9]{24}",nonce) and nonce!=self.page_nonce:
                self.page_nonce=nonce
                self.page=page
                self.page_revision+=1
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    def snapshot(self, acknowledgment="", requester=None):
        with self.lock:
            self.preview_page()
            if self.page_nonce and acknowledgment==self.page_nonce and acknowledgment!=self.acked_nonce:
                path=self.theme_state.with_name("mfd_page_ack.json")
                temp=path.with_suffix(".tmp")
                try:
                    temp.write_text(json.dumps({"nonce":self.page_nonce}),encoding="utf-8")
                    temp.replace(path)
                    self.acked_nonce=acknowledgment
                except OSError:
                    pass
            theme,palette=self.preview_display()
            data=dict(theme=theme, page=self.page, revision=self.revision, page_revision=self.page_revision, page_nonce=self.page_nonce)
            if palette is not None:data["palette"]=palette
            return data

    def command(self, line):
        cmd = " ".join(line.strip().lower().replace(",", " ").split())
        if cmd.startswith("cortana "):
            cmd = cmd.removeprefix("cortana ")
        verb, sep, value = cmd.partition(" ")
        if verb == "show" and value in PAGES:
            field = "page"
        elif verb == "theme" and value in THEMES:
            field = "theme"
        else:
            return False
        with self.lock:
            setattr(self, field, value)
            self.revision += 1
            if field == "page":
                self.page_revision += 1
        return True

def make_server(address, state, token, content):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, payload, mime):
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            if self.headers.get("Host", "") not in {str(address[0])+":"+str(self.server.server_port)}:
                self.reply(421, b"Use the pairing address shown on the PC.", "text/plain")
            elif self.path == "/":
                self.reply(200, content, "text/html; charset=utf-8")
            elif self.path == "/state":
                bearer = self.headers.get("Authorization", "")
                if not hmac.compare_digest(bearer.encode("utf-8"), ("Bearer "+token).encode("ascii")):
                    self.reply(401, b"Not paired", "text/plain")
                    return
                self.reply(200, json.dumps(state.snapshot(self.headers.get("X-MFD-Ack",""),self.client_address[0])) .encode("utf-8"), "application/json")
            else:
                self.reply(404, b"Not found", "text/plain")
    return ThreadingHTTPServer(address, Handler)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default="127.0.0.1", help="PC private Wi-Fi IPv4 address; loopback by default")
    parser.add_argument("--port", default=8765, type=int)
    parser.add_argument("--theme-state", type=Path, help="Display state from the separate Flight Nexus preview")
    args = parser.parse_args()
    try:
        ip = ipaddress.IPv4Address(args.bind)
        if (str(ip) != "127.0.0.1" and not any(ip in net for net in LAN)) or not 1024 <= args.port <= 65535:
            raise ValueError
    except ValueError:
        parser.error("Use 127.0.0.1 or the PC's private IPv4 address and a port 1024–65535.")
    token = secrets.token_urlsafe(24)
    state = DisplayState(args.theme_state)
    content = Path(__file__).with_name("mfd.html").read_bytes()
    with make_server((str(ip), args.port), state, token, content) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        print(f"\nOpen on the phone/tablet: http://{ip}:{args.port}/#{token}")
        print("Share this temporary link only with your own devices. Use trusted home Wi-Fi only.")
        print("Try: theme default | theme argo | theme drake | show shields | show components | quit\n")
        try:
            while True:
                line = input("MFD lab> ")
                if line.strip().lower() == "quit":
                    break
                print(state.snapshot() if state.command(line) else "Use a theme or show command from the examples.")
        except (KeyboardInterrupt, EOFError):
            pass
        finally:
            server.shutdown()

if __name__ == "__main__":
    main()

