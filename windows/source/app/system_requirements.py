"""Read-only, on-demand hardware assessment. Estimates, not certification."""
import ctypes, json, os, platform, queue, shutil, subprocess, threading
from pathlib import Path
import tkinter as tk
from tkinter import ttk
from nexus_scroll_theme import apply_scrollbar_theme
import dashboard as base

GIB=1024**3
REQUIREMENTS=[
 ('Windows','64-bit Windows 10 22H2','Windows 11'),
 ('Processor','4 physical cores, AVX2','6+ physical cores, AVX2'),
 ('Memory','8 GB RAM','16 GB RAM'),
 ('Storage','3 GB free','5 GB free on SSD'),
 ('Graphics','Integrated or dedicated GPU','Modern integrated or dedicated GPU'),
 ('Voice Command','Windows-compatible microphone','Headset microphone'),
 ('Head Tracker','720p / 30 FPS webcam','1080p / 60 FPS webcam'),
]
def inspect():
    ps=r"""
$ErrorActionPreference='Stop'
$o=Get-CimInstance Win32_OperatingSystem
$c=@(Get-CimInstance Win32_Processor)
$s=Get-CimInstance Win32_ComputerSystem
$g=@(Get-CimInstance Win32_VideoController | ForEach-Object Name)
[pscustomobject]@{os=$o.Caption;arch=$o.OSArchitecture;build=[int]$o.BuildNumber;cpu=($c.Name -join ', ');cores=[int](($c|Measure-Object NumberOfCores -Sum).Sum);ram=[long]$s.TotalPhysicalMemory;gpu=$g}|ConvertTo-Json -Compress
"""
    flags=getattr(subprocess,'CREATE_NO_WINDOW',0)
    r=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',ps],capture_output=True,encoding='utf-8',errors='replace',timeout=15,creationflags=flags,check=True)
    info=json.loads(r.stdout)
    info['avx2']=bool(ctypes.windll.kernel32.IsProcessorFeaturePresent(40))
    data=Path(os.environ.get('FLIGHT_NEXUS_DATA_DIR',str(Path.home())))
    cache=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))
    locations={str(p.anchor).casefold():p for p in (data,cache)}
    info['drives']=[{'drive':str(p.anchor),'free':shutil.disk_usage(p.anchor).free} for p in locations.values()]
    return info

def assess(info):
    osok='64' in info.get('arch','') and info.get('build',0)>=19045
    cores=info.get('cores',0); avx=info.get('avx2',False)
    ram=info.get('ram',0)/GIB
    # Manufacturers report nominal memory; use the physical total, not available RAM.
    drives=info.get('drives',[])
    disk=min((d['free']/GIB for d in drives),default=0)
    status=lambda minimum,recommended:'Recommended' if recommended else ('Meets estimate' if minimum else 'Below estimate')
    return [
      ('OS',info.get('os','Unknown')+' / '+info.get('arch',''),status(osok,osok and info['build']>=22000)),
      ('CPU',str(info.get('cpu','Unknown'))+' | '+str(cores)+' cores | AVX2 '+('yes' if avx else 'no'),status(cores>=4 and avx,cores>=6 and avx)),
      ('RAM',f'{ram:.1f} GB installed',status(ram>=7.5,ram>=15.5)),
      ('Storage',', '.join(f"{d['drive']} {d['free']/GIB:.1f} GB free" for d in drives),status(disk>=3,disk>=5)),
      ('GPU',', '.join(info.get('gpu',[])) or 'Unknown','Detected only'),
    ]

def attach(app):
    parent=app.body
    card=tk.Frame(parent,bg=base.PANEL,highlightbackground=base.EDGE,highlightthickness=1)
    card.pack(fill='x',pady=(8,4))
    content=tk.Frame(card,bg=base.PANEL)
    opened=False
    def toggle():
        nonlocal opened
        opened=not opened
        app.sound.play('click')
        header.configure(text=('?' if opened else '?')+'  SYSTEM REQUIREMENTS')
        if opened:content.pack(fill='both',padx=12,pady=(0,10))
        else:content.pack_forget()
    header=app.button(card,'?  SYSTEM REQUIREMENTS',toggle)
    header.pack(fill='x',padx=6,pady=6)
    # A bounded, independently scrollable body keeps the global settings usable on small/portrait displays.
    canvas=tk.Canvas(content,bg=base.PANEL,highlightthickness=0,height=260)
    scroll=ttk.Scrollbar(content,orient='vertical',command=canvas.yview,style='Nexus.Vertical.TScrollbar')
    apply_scrollbar_theme(card.winfo_toplevel(),card)
    canvas.configure(yscrollcommand=scroll.set)
    scroll.pack(side='right',fill='y');canvas.pack(side='left',fill='both',expand=True)
    inner=tk.Frame(canvas,bg=base.PANEL,padx=8,pady=8)
    window=canvas.create_window((0,0),window=inner,anchor='nw')
    labels=[]
    def label(text,colour=base.TEXT,bold=False,size=10):
        w=app.label(inner,text,size,colour,bold,justify='left',wraplength=300)
        w.pack(anchor='w',fill='x',pady=(1,3));labels.append(w);return w
    def resized(e):
        canvas.itemconfigure(window,width=e.width)
        for w in labels:
            if w.winfo_exists():w.configure(wraplength=max(120,e.width-20))
    canvas.bind('<Configure>',resized)
    inner.bind('<Configure>',lambda e:canvas.configure(scrollregion=canvas.bbox('all')))
    label('Flight Nexus only ? not Star Citizen',base.CYAN,True,12)
    label('Provisional hardware targets. Minimum performance is not yet validated by low-end benchmarks.',base.MUTED)
    for name,minimum,recommended in REQUIREMENTS:
        label(name,base.CYAN,True)
        label('Minimum: '+minimum+'\nRecommended: '+recommended)
    label('Microphone and webcam are only needed for their respective modules. Windows 10 support ended in 2025; Windows 11 is preferred. SSD type and peripheral performance are not tested.',base.MUTED)
    label('SYSTEM CHECK',base.CYAN,True,12)
    status=label('Select Check My System to inspect this PC locally.',base.MUTED)
    result=tk.Frame(inner,bg=base.PANEL)
    result.pack(fill='x')
    pending=queue.Queue()
    def check():
        button.configure(state='disabled')
        status.configure(text='Checking hardware?',fg=base.MUTED)
        for w in result.winfo_children():w.destroy()
        def run():
            try:pending.put((True,assess(inspect())))
            except Exception as exc:pending.put((False,str(exc)))
        def poll():
            if not card.winfo_exists():return
            try:ok,rows=pending.get_nowait()
            except queue.Empty:card.after(100,poll);return
            button.configure(state='normal')
            if not ok:
                status.configure(text='Hardware check unavailable. Try again.',fg=base.GOLD);return
            status.configure(text='Hardware comparison complete ? not a performance benchmark.',fg=base.CYAN)
            for name,value,verdict in rows:
                color=base.GREEN if verdict in ('Recommended','Meets estimate') else base.GOLD if verdict=='Below estimate' else base.MUTED
                w=app.label(result,f'{name}: {verdict}\n{value}',10,color,False,justify='left',wraplength=max(120,canvas.winfo_width()-20))
                w.pack(fill='x',anchor='w',pady=3);labels.append(w)
            canvas.update_idletasks();canvas.yview_moveto(1)
        threading.Thread(target=run,daemon=True).start()
        card.after(100,poll)
    button=app.button(inner,'CHECK MY SYSTEM',check);button.pack(anchor='w',pady=7)
    app.system_requirements_toggle=header
    app.system_requirements_check=button
    app.system_requirements_status=status
