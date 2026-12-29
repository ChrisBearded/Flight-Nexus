"""Local QR window; invitation is received on stdin, never placed on command line or saved."""
import sys,tkinter as tk,base64
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from mfd_companion_ui import qr_image_png
code=sys.stdin.readline().strip()
if not code.startswith(('MFD1|','MFDR1|')) or len(code)>300:raise SystemExit(1)
repair=code.startswith('MFDR1|')
r=tk.Tk();r.title('Flight Deck | Secure Pairing');r.configure(bg='#0e2335')
tk.Label(r,text='Scan recovery QR in Flight Deck connection settings' if repair else 'Scan in Flight Deck > Settings > Pair > Scan QR',bg='#0e2335',fg='#39e5eb',font=('Segoe UI',12,'bold')).pack(padx=16,pady=12)
img=tk.PhotoImage(data=base64.b64encode(qr_image_png(code)).decode(),format='png')
tk.Label(r,image=img,bg='white').pack(padx=16,pady=8)
tk.Label(r,text='Existing pairing only. No new device authorization.' if repair else 'Private, single-use invitation. Expires in 2 minutes.',bg='#0e2335',fg='white').pack(pady=8)
r.after(115000,r.destroy);r.mainloop()
