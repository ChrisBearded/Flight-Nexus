"""Display-only quantum planner. No engine, audio or OCR imports or commands.

Constant-jerk acceleration model with symmetric deceleration; drive inputs in SI.
Planning excludes spool/calibration and uses stock drive speeds.
"""
import json
import math
import time
import tkinter as tk
from tkinter import ttk, simpledialog, messagebox, filedialog
from drive_catalog import load_catalog, validate_catalog, save_catalog, read_catalog
from built_in_drives import load_built_in, merged_drives
from pathlib import Path


class Journey:
    def __init__(self, distance_km, drive):
        self.distance = float(distance_km) * 1000
        self.v, self.a = float(drive['v']), float(drive['a1'])
        a2 = float(drive['a2'])
        if not all(math.isfinite(x) and x > 0 for x in (self.distance, self.v, self.a, a2)):
            raise ValueError('Distance and drive parameters must be positive and finite')
        full = 2 * self.v / (self.a + a2)
        self.jerk = (a2 - self.a) / full
        self.accel = full
        if 2 * self.outbound(full) > self.distance:
            lo, hi = 0.0, full
            for _ in range(60):
                mid = (lo + hi) / 2
                if 2 * self.outbound(mid) < self.distance: lo = mid
                else: hi = mid
            self.accel = (lo + hi) / 2
        self.accel_distance = self.outbound(self.accel)
        self.cruise = max(0.0, (self.distance - 2*self.accel_distance) / self.v)
        self.total = 2*self.accel + self.cruise

    def outbound(self, t):
        return self.a*t*t/2 + self.jerk*t*t*t/6

    def position(self, t):
        t = max(0.0, min(self.total, t))
        if t <= self.accel: return self.outbound(t)
        if t >= self.total-self.accel: return self.distance-self.outbound(self.total-t)
        return self.accel_distance + self.v*(t-self.accel)

    def remaining(self, distance_km):
        target = self.distance - max(0.0, min(self.distance, distance_km*1000))
        lo, hi = 0.0, self.total
        for _ in range(50):
            mid = (lo+hi)/2
            if self.position(mid) < target: lo = mid
            else: hi = mid
        return max(0.0, self.total-(lo+hi)/2)


def duration(value):
    seconds = max(0, math.ceil(value))
    return f'{seconds//60}:{seconds%60:02d}'


class TravelPanel(tk.Frame):
    def __init__(self, parent, directory, profile_id='default'):
        super().__init__(parent, bg='#101F2E', padx=12, pady=8)
        self.directory = Path(directory)
        self.catalog_path = self.directory/'quantum_drives.json'
        self.catalog_error = ''
        try: self.catalog = load_catalog(self.catalog_path)
        except (OSError, ValueError, TypeError) as exc:
            self.catalog = {'source':'User-provided drive specifications','drives':[]}
            self.catalog_error = str(exc)
        try:
            self.builtin_catalog=load_built_in()
            self.builtin_error=''
        except (OSError,ValueError,TypeError) as exc:
            # A damaged/missing bundled snapshot may never erase user data.
            self.builtin_catalog={'drives':[], 'game_version':'Unavailable'}
            self.builtin_error=str(exc)
        self.drives=merged_drives(self.builtin_catalog,self.catalog)
        self.game_version=self.builtin_catalog['game_version']
        self.settings_path = self.directory/'travel_display_settings.json'
        try: saved = json.loads(self.settings_path.read_text(encoding='utf-8'))
        except (OSError, ValueError, TypeError): saved = {}
        self._saved = saved if isinstance(saved, dict) else {}
        self._profile_id = profile_id
        known = self._saved.get('drives_by_profile', {})
        if not isinstance(known, dict):
            known = {}
        self._profile_drives = {k: v for k, v in known.items()
                                if isinstance(k, str) and isinstance(v, str) and v in self.drives}
        # Migrate the one previous universal choice to the CURRENT ship only.
        # Other ships must explicitly choose their own installed drives.
        if 'drives_by_profile' not in self._saved and self._saved.get('drive') in self.drives:
            self._profile_drives[profile_id] = self._saved['drive']
            try:
                self._save_drives()
            except OSError:
                pass  # Still retain the selected drive in memory for this session.
        self.selection = tk.StringVar(value=self._profile_drives.get(
            profile_id, 'Select installed quantum drive'))
        self.input = tk.StringVar(value='')
        self.output = tk.StringVar(value='Select your drive, then enter distance or use HUD.' if self.drives else 'Add a drive or import a catalog to enable estimates.')
        if self.catalog_error: self.output.set('Catalog could not be read. Import a valid catalog; existing file is preserved.')
        self.live = tk.StringVar(value='LIVE REMAINING  --:--')
        self.reset()
        self.latest_distance = None
        self.latest_at = 0
        self.plan = None
        # Keep the travel model active while its optional controls are hidden.
        self._estimate_open = False
        header = tk.Frame(self, bg=self['bg'])
        header.pack(fill='x')
        self.label('QUANTUM TRAVEL ESTIMATE', bold=True, parent=header).pack(side='left')
        self._estimate_toggle = tk.Button(
            header, text='SHOW ESTIMATE +', command=self.toggle_estimate,
            bg='#172B3C', fg='#76DCEB', activebackground='#294254',
            activeforeground='#E7F2F7', relief='flat', cursor='hand2')
        self._estimate_toggle.pack(side='right')
        self._estimate_body = tk.Frame(self, bg=self['bg'])
        row = tk.Frame(self._estimate_body, bg=self['bg']); row.pack(fill='x', pady=4)
        combo = ttk.Combobox(row, textvariable=self.selection, values=list(self.drives), state='readonly', width=23)
        self.drive_combo = combo
        # Browser is the only visible selection method. Keep drive_combo
        # alive (unmapped) for old code paths and catalog refreshes.
        combo.bind('<<ComboboxSelected>>', self.changed)
        self.browse_button=tk.Button(row,text='BROWSE ALL QUANTUM DRIVES',
                                     command=self.browse_catalog,padx=12,pady=4)
        self.browse_button.pack(side='left',padx=(0,10))
        tk.Entry(row, textvariable=self.input, width=9).pack(side='left', padx=(0,3))
        self.label('Gm', parent=row).pack(side='left')
        tk.Button(row, text='Estimate', command=self.calculate).pack(side='left', padx=4)
        tk.Button(row, text='Use HUD', command=self.use_hud).pack(side='left')
        subtitle=tk.Frame(self._estimate_body,bg=self['bg'])
        subtitle.pack(fill='x',pady=(0,5))
        self.label(f'{len(self.drives)} quantum drives available  |  Data source: '
                   f'{self.game_version.split("-")[0]} LIVE  ·  Star Citizen Wiki API',
                   parent=subtitle).pack(side='left')
        self._nexus_drive_source_subtitle=subtitle
        self.spec_origin=tk.StringVar(value='')
        self.spec_numbers=tk.StringVar(value='')
        self.spec_extra=tk.StringVar(value='')
        self.label('',variable=self.spec_origin,parent=self._estimate_body).pack(anchor='w')
        self.label('',variable=self.spec_numbers,parent=self._estimate_body).pack(anchor='w')
        self.label('',variable=self.spec_extra,parent=self._estimate_body).pack(anchor='w')
        self.selection.trace_add('write',lambda *_:self.refresh_drive_specs())
        self.after_idle(self.refresh_drive_specs)
        self.label('', variable=self.output, parent=self._estimate_body).pack(anchor='w')
        self.label('', variable=self.live, bold=True, parent=self._estimate_body).pack(anchor='w', pady=(3,0))
        tools = tk.Frame(self._estimate_body,bg=self['bg']); tools.pack(fill='x',pady=4)
        tk.Button(tools,text='Add / edit drive',command=self.add_drive).pack(side='left')
        tk.Button(tools,text='Import catalog',command=self.import_catalog).pack(side='left',padx=5)
        self.label('Per-ship drive selection; game-data reference plus custom overrides. '
                   'ETA is approximate and excludes spool/calibration.',parent=self._estimate_body).pack(anchor='w')
        self.after(250, self.tick)

    def update_catalog(self, data):
        # Validate before changing the file or UI; retain all previous ship selections.
        data=validate_catalog(data)
        save_catalog(self.catalog_path,data)
        self.catalog=data
        self.catalog_error=''
        self.drives=merged_drives(self.builtin_catalog,data)
        self.drive_combo.configure(values=list(self.drives))
        known=self._saved.get('drives_by_profile',{})
        if isinstance(known,dict):
            self._profile_drives.update({k:v for k,v in known.items() if isinstance(k,str) and isinstance(v,str) and v in self.drives})
        self.set_profile(self._profile_id)

    def refresh_drive_specs(self):
        drive=self.drives.get(self.selection.get())
        if not drive:
            self.spec_origin.set('Select a drive to view its stock performance.')
            self.spec_numbers.set('')
            self.spec_extra.set('')
            return
        source=('CUSTOM OVERRIDE' if drive.get('origin')=='custom override'
                else self.game_version)
        maker=drive.get('manufacturer','Custom')
        grade=drive.get('grade','-')
        kind=drive.get('class','-')
        self.spec_origin.set(f"{drive['name']}  |  S{drive['size']}  |  {maker}  |  {grade} / {kind}  |  {source}")
        self.spec_numbers.set(
            'Speed {:,.1f} Mm/s  |  Initial {:,.2f} Mm/s²  |  Final {:,.2f} Mm/s²'.format(
                drive['v']/1e6,drive['a1']/1e6,drive['a2']/1e6))
        optional=[]
        for key,caption,unit in (
            ('engage_speed','Engage','Mm/s'),
            ('spool_up_time','Spool','s'),
            ('cooldown_time','Cooldown','s'),
            ('calibration_delay','Calibration','s'),
            ('fuel_consumption','Fuel','SCU/Gm')):
            val=drive.get(key)
            if isinstance(val,(int,float)):
                if key=='engage_speed':val/=1e6
                optional.append(f'{caption} {val:g} {unit}')
        self.spec_extra.set('  |  '.join(optional) if optional
                            else 'Custom values (speed and accelerations).')

    def browse_catalog(self):
        """Search all bundled drives and assign one to the current ship."""
        parent=self.winfo_toplevel()
        win=tk.Toplevel(parent)
        win.title('Flight Nexus | Quantum Drive Database')
        win.geometry('1010x640')
        win.minsize(740,430)
        win.transient(parent)
        B='#071827'; C='#39e5eb'; T='#e2f3fb'; M='#91b4c8'; P='#102b3d'
        win.configure(bg=B)
        style=ttk.Style(win)
        style.configure('EpicCatalog.Treeview',background='#0b2131',
                        fieldbackground='#0b2131',foreground=T,
                        font=('Segoe UI',9),rowheight=27,borderwidth=0)
        style.configure('EpicCatalog.Treeview.Heading',background=P,foreground=C,
                        font=('Segoe UI',9,'bold'),padding=(6,9),relief='flat')
        style.map('EpicCatalog.Treeview',
                  background=[('selected','#1c6983')],
                  foreground=[('selected','#ffffff')])
        head=tk.Frame(win,bg=B,padx=14,pady=10)
        head.pack(fill='x')
        tk.Label(head,text=f'{len(self.drives)} QUANTUM DRIVES',
                 bg=B,fg=C,font=('Segoe UI',16,'bold')).pack(anchor='w')
        source=f'Data source: Star Citizen {self.game_version.split("-")[0]} LIVE  ·  Star Citizen Wiki API'
        tk.Label(head,text=source,bg=B,fg=M,font=('Segoe UI',9),
                 wraplength=940,justify='left').pack(anchor='w',pady=(3,1))
        tk.Label(head,text='Offline catalog. Custom drive values take priority.',
                 bg=B,fg=M,font=('Segoe UI',9),wraplength=940,
                 justify='left').pack(anchor='w',pady=(1,8))
        search=tk.StringVar()
        tk.Label(head,text='SEARCH DRIVE  /  NAME, SIZE, MANUFACTURER, GRADE OR CLASS',
                 bg=B,fg=M,font=('Segoe UI',9,'bold')).pack(anchor='w')
        entry=tk.Entry(head,textvariable=search,font=('Segoe UI',11),
                       bg=P,fg=T,insertbackground=C,relief='flat',
                       highlightbackground='#306179',highlightcolor=C,
                       highlightthickness=1)
        entry.pack(fill='x',pady=(5,9),ipady=5)
        frame=tk.Frame(win,bg=B,padx=14)
        frame.pack(fill='both',expand=True)
        columns=('size','name','manufacturer','grade','speed','accel1','accel2','origin')
        tree=ttk.Treeview(frame,columns=columns,show='headings',selectmode='browse',
                          height=11,style='EpicCatalog.Treeview')
        tree.tag_configure('alternate',background='#112f40',foreground=T)
        tree.tag_configure('regular',background='#0b2131',foreground=T)
        headings={'size':'Size','name':'Quantum drive','manufacturer':'Manufacturer',
                  'grade':'Grade / Class','speed':'Top speed (Mm/s)',
                  'accel1':'Initial (Mm/s²)','accel2':'Final (Mm/s²)','origin':'Source'}
        widths={'size':48,'name':136,'manufacturer':140,'grade':125,
                'speed':135,'accel1':128,'accel2':122,'origin':120}
        for key in columns:
            tree.heading(key,text=headings[key])
            tree.column(key,width=widths[key],anchor='center' if key not in ('name','manufacturer') else 'w')
        vertical=ttk.Scrollbar(frame,orient='vertical',command=tree.yview)
        horizontal=ttk.Scrollbar(win,orient='horizontal',command=tree.xview)
        tree.configure(yscrollcommand=vertical.set,xscrollcommand=horizontal.set)
        vertical.pack(side='right',fill='y')
        tree.pack(side='left',fill='both',expand=True)
        horizontal.pack(fill='x',padx=14)
        keys={}
        count=tk.StringVar(value='')
        bottom=tk.Frame(win,bg=B,padx=14,pady=12)
        bottom.pack(fill='x')
        tk.Label(bottom,textvariable=count,bg=B,fg=M,
                 font=('Segoe UI',9)).pack(side='left')
        def render(*_):
            query=search.get().casefold().strip()
            for iid in tree.get_children():
                tree.delete(iid)
            keys.clear()
            for key,d in self.drives.items():
                haystack=' '.join(str(d.get(k,'')) for k in
                                  ('name','size','manufacturer','grade','class')).casefold()
                if query and query not in haystack:
                    continue
                rid=tree.insert('', 'end',
                    tags=('alternate' if len(keys)%2 else 'regular',),values=(
                    f"S{d['size']}",d['name'],d.get('manufacturer','Custom'),
                    f"{d.get('grade','-')} / {d.get('class','-')}",
                    f"{d['v']/1e6:,.2f}",f"{d['a1']/1e6:,.3f}",
                    f"{d['a2']/1e6:,.3f}",
                    'Custom' if d.get('origin')=='custom override' else 'Game data'))
                keys[rid]=key
            count.set(f'{len(keys)} of {len(self.drives)} drives  •  Private game-data snapshot')
        def choose(_event=None):
            picked=tree.selection()
            if not picked: return
            choice=keys.get(picked[0])
            if not choice:return
            self.selection.set(choice)
            self.changed()
            win.destroy()
        tk.Button(bottom,text='USE SELECTED DRIVE',
                  command=choose,bg='#17718f',fg='#ffffff',
                  activebackground='#2693ad',activeforeground='#ffffff',
                  relief='flat',font=('Segoe UI',9,'bold'),
                  padx=15,pady=8,cursor='hand2').pack(side='right')
        tk.Button(bottom,text='CANCEL',command=win.destroy,
                  bg=P,fg=T,activebackground='#295469',activeforeground=T,
                  relief='flat',font=('Segoe UI',9,'bold'),
                  padx=15,pady=8,cursor='hand2').pack(side='right',padx=8)
        tree.bind('<Double-Button-1>',choose)
        entry.bind('<Return>',lambda _:tree.focus_set())
        search.trace_add('write',render)
        render()
        entry.focus_set()
        return win

    def add_drive(self):
        parent=self.winfo_toplevel()
        if self.catalog_error:
            messagebox.showerror('Drive catalog','Import a valid catalog first; existing unreadable data will not be overwritten.',parent=parent)
            return
        existing=self.drives.get(self.selection.get(),{})
        name=simpledialog.askstring('Drive name','Drive name:',initialvalue=existing.get('name',''),parent=parent)
        if name is None:return
        size=simpledialog.askinteger('Drive size','Size (1-4):',minvalue=1,maxvalue=4,initialvalue=existing.get('size',1),parent=parent)
        if size is None:return
        vals={}
        for key,label in [('v','Maximum speed (m/s)'),('a1','Initial acceleration (m/s²)'),('a2','Final acceleration (m/s²)')]:
            val=simpledialog.askfloat('Drive specifications',label,initialvalue=existing.get(key),parent=parent)
            if val is None:return
            vals[key]=val
        try:
            row={'name':name.strip(),'size':size,**vals}
            rows=[d for d in self.catalog['drives'] if (d['size'],d['name'].casefold())!=(size,row['name'].casefold())]
            self.update_catalog({**self.catalog,'drives':rows+[row]})
            self.selection.set(f"S{size} - {row['name']}")
            self.changed()
        except (OSError,ValueError,TypeError) as exc:messagebox.showerror('Drive catalog',str(exc),parent=parent)

    def import_catalog(self):
        parent=self.winfo_toplevel()
        path=filedialog.askopenfilename(title='Import your authorized drive catalog',filetypes=[('JSON catalog','*.json')],parent=parent)
        if not path:return
        try:
            incoming=read_catalog(Path(path))
            if not messagebox.askyesno('Import catalog','Import '+str(len(incoming['drives']))+' drive records? Matching names will be updated; other records will be retained. Import only data you are permitted to use.',parent=parent):return
            if self.catalog_error:
                raise ValueError('Existing catalog is unreadable. Back it up outside the app and remove or repair it before importing.')
            rows={(d['size'],d['name'].casefold()):d for d in self.catalog['drives']}
            rows.update({(d['size'],d['name'].casefold()):d for d in incoming['drives']})
            self.update_catalog({**self.catalog,'drives':list(rows.values()),'source':'User-provided drive specifications'})
        except (OSError,ValueError,TypeError) as exc:messagebox.showerror('Drive catalog',str(exc),parent=parent)

    def label(self, text, variable=None, bold=False, parent=None):
        return tk.Label(parent if parent is not None else self, text=text, textvariable=variable,
                        bg=self['bg'], fg='#76DCEB' if bold else '#829BAE',
                        font=('Segoe UI', 10 if bold else 9, 'bold' if bold else 'normal'), anchor='w')

    def toggle_estimate(self):
        self._estimate_open = not self._estimate_open
        if self._estimate_open:
            self._estimate_body.pack(fill='x', pady=(4, 0))
            self._estimate_toggle.configure(text='HIDE ESTIMATE -')
        else:
            self._estimate_body.pack_forget()
            self._estimate_toggle.configure(text='SHOW ESTIMATE +')

    def countdown(self):
        """Current remaining seconds using the same model as the lower live label."""
        if self.journey is None or self.remaining_seconds is None:
            return None
        age = time.monotonic() - self.sample_at
        if age < 0 or age >= 7:
            return None
        return max(0.0, self.remaining_seconds - age)

    def reset(self):
        self.journey = None
        self.preflight = None
        self.remaining_seconds = None
        self.sample_at = 0
        self.in_motion = False
        self.partial = False

    def _save_drives(self):
        """Save independent ship choices without losing unrelated or legacy settings."""
        self._saved['drives_by_profile'] = dict(self._profile_drives)
        tmp = self.settings_path.with_suffix('.tmp')
        tmp.write_text(json.dumps(self._saved, indent=2) + '\n', encoding='utf-8')
        tmp.replace(self.settings_path)

    def set_profile(self, profile_id):
        """Load this ship's drive; never inherit another ship's estimate."""
        if not isinstance(profile_id, str) or not profile_id:
            return
        self._profile_id = profile_id
        self.reset()
        self.latest_distance = None
        self.latest_at = 0
        self.plan = None
        self.input.set('')
        drive = self._profile_drives.get(profile_id)
        self.selection.set(drive if drive in self.drives else 'Select installed quantum drive')
        self.output.set('Drive ready for this ship. Enter distance or Use HUD.' if drive
                        else 'Select this ship\'s installed quantum drive to enable estimates.')
        self.live.set('LIVE REMAINING  --:--  |  Waiting for next jump')

    def changed(self, _event=None):
        self.reset()
        self.plan = None
        self.live.set('LIVE REMAINING  --:--  |  Waiting for next jump')
        drive = self.selection.get()
        if drive not in self.drives:
            self.output.set('Select your installed quantum drive first.')
            return
        self._profile_drives[self._profile_id] = drive
        self._saved['drive'] = drive  # Legacy preference retained for older versions.
        try:
            self._save_drives()
        except OSError:
            self.output.set('Drive chosen for this session; could not save preference.')
            return
        if self.input.get().strip():
            self.calculate()
        else:
            self.output.set('Drive saved for this ship. Enter distance or Use HUD.')

    def calculate(self):
        drive = self.drives.get(self.selection.get())
        if drive is None:
            self.output.set('Select your installed quantum drive first.'); return
        try:
            km = float(self.input.get())*1_000_000
            self.plan = Journey(km, drive)
        except (ValueError, OverflowError):
            self.plan = None
            self.output.set('Enter a positive distance in Gm, or select Use HUD.'); return
        self.output.set(f'EST. TOTAL  {duration(self.plan.total)}  |  {km/1_000_000:g} Gm')

    def use_hud(self):
        if self.latest_distance is None or time.monotonic()-self.latest_at >= 7:
            self.output.set('No fresh HUD distance. Enter distance manually.'); return
        self.input.set(f'{self.latest_distance/1_000_000:.6f}')
        self.calculate()

    def observe(self, event):
        kind = event.get('type')
        if kind in ('started', 'stopped', 'error') or (kind == 'state' and event.get('state') == 'READY'):
            self.reset()
            self.latest_distance = None
            return
        if kind != 'telemetry': return
        distance = event.get('distance')
        if not isinstance(distance, (int,float)) or not math.isfinite(distance) or distance <= 0: return
        now = time.monotonic()
        self.latest_distance, self.latest_at = distance, now
        drive = self.drives.get(self.selection.get())
        if drive is None: return
        moving = event.get('moving',0) >= 2
        if not moving and not self.in_motion:
            self.preflight = (distance, now)
            preview = Journey(distance,drive)
            self.live.set(f'HUD TRIP ESTIMATE  {duration(preview.total)}  |  {distance/1_000_000:.2f} Gm')
            return
        if not moving: return
        if self.journey is None:
            known = self.preflight is not None and now-self.preflight[1]<7 and self.preflight[0]>=distance
            self.partial = not known
            self.journey = Journey(self.preflight[0] if known else distance, drive)
            self.in_motion = True
        # A new/farther target needs a fresh start; never reuse the previous route.
        if distance*1000 > self.journey.distance*1.02:
            self.reset()
            return
        self.remaining_seconds = self.journey.remaining(distance)
        self.sample_at = now

    def tick(self):
        if self.journey is not None and self.remaining_seconds is not None:
            age = time.monotonic()-self.sample_at
            if age >= 7:
                self.live.set('LIVE REMAINING  --:--  |  Waiting for HUD')
            else:
                remaining = max(0,self.remaining_seconds-age)
                prefix = 'PARTIAL TRIP EST.' if self.partial else 'EST. REMAINING'
                text = 'Awaiting arrival' if remaining <= 0 else duration(remaining)
                self.live.set(f'{prefix}  {text}  |  MODEL TOTAL {duration(self.journey.total)}')
        elif self.latest_distance is None:
            self.live.set('LIVE REMAINING  --:--  |  Waiting for next jump')
        elif time.monotonic()-self.latest_at >= 7:
            self.live.set('LIVE REMAINING  --:--  |  Waiting for HUD')
        self.after(250, self.tick)
