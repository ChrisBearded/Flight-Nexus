"""Responsive, read-only post-gain peak and clipping meter."""
import tkinter as tk
def add_meter(app,parent,action):
    bg=parent.cget('bg')
    row=tk.Frame(parent,bg=bg);row.pack(fill='x',pady=(8,1))
    tk.Label(row,text='LIVE INPUT LEVEL',bg=bg,fg='#91b6c9',font=('Segoe UI',9,'bold')).pack(side='left')
    read=tk.Label(row,text='-- dBFS',bg=bg,fg='#76dceb',font=('Segoe UI',10,'bold'));read.pack(side='right')
    canvas=tk.Canvas(parent,height=49,bg=bg,highlightthickness=0);canvas.pack(fill='x')
    status=tk.Label(parent,text='MIC MUTED',bg=bg,fg='#91b6c9',font=('Segoe UI',9,'bold'),anchor='w');status.pack(fill='x')
    app.mic_peak_canvas=canvas;app.mic_peak_status=status
    pending=[False]
    def draw(*_):
        pending[0]=False
        if not canvas.winfo_exists() or not canvas.winfo_ismapped():return
        canvas.delete('all')
        w=max(1,canvas.winfo_width());n=40;left=3;span=max(1,w-6)
        peak=app.meter_peak.get();held=app.meter_hold.get();clip=app.meter_clip.get()
        active=app.status.get() in ('LISTENING','CALIBRATING')
        def x(db):return left+span*max(0,min(1,(db+60)/60))
        for i in range(n):
            db=-60+60*(i+1)/n
            color='#36c989' if db<=-12 else '#e6b64b' if db<=-3 else '#ec5151'
            fill=color if active and peak>=db else '#213948'
            canvas.create_rectangle(left+i*span/n,4,left+(i+1)*span/n-max(1,span/n*.22),25,fill=fill,outline='')
        if active and held>-60:
            canvas.create_line(x(held),1,x(held),28,fill='#e2edf6',width=2)
        for db,anchor in ((-60,'w'),(-30,'center'),(-12,'center'),(0,'e')):
            canvas.create_text(x(db),40,text=str(db),anchor=anchor,fill='#91b6c9',font=('Segoe UI',8))
        if not active:msg,col='MIC MUTED','#91b6c9'
        elif clip:msg,col='CLIPPING / REDUCE GAIN','#ec5151'
        elif peak>=-3:msg,col='NEAR CLIPPING','#e6b64b'
        elif peak>=-30:msg,col='HEALTHY SIGNAL','#36c989'
        else:msg,col='LOW / QUIET','#91b6c9'
        status.configure(text=msg,fg=col)
        read.configure(text=(f'{peak:.1f} dBFS' if active else '-- dBFS'),fg=col)
    def schedule(*_):
        if not pending[0] and canvas.winfo_exists() and canvas.winfo_ismapped():
            pending[0]=True;canvas.after_idle(draw)
    for var in (app.meter_peak,app.meter_hold,app.meter_clip,app.status):var.trace_add('write',schedule)
    canvas.bind('<Configure>',schedule);canvas.bind('<Map>',schedule)
    btn=action(parent,'Start calibration',app._toggle_calibration)
    btn.pack(fill='x',pady=(5,3))
    app.calibration_text.trace_add('write',lambda *_:btn.configure(text=app.calibration_text.get()) if btn.winfo_exists() else None)
    app.mic_calibration_button=btn
