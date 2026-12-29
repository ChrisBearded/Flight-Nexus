"""Flight Nexus v27: view-only, live curve previews for the owner's v26 tracker.

This widget reads the same curve-strength variables used by the tracking engine.
It never opens a camera or sends input to the game. No model dependencies.
"""
import tkinter as tk
from yaw_curve_v18 import curved_yaw


def curve_points(strength, samples=51, maximum=105.0):
    """Return actual normalized v18 curve response as (input, output) pairs."""
    strength = float(strength)
    if samples < 2:
        raise ValueError("Need at least two points")
    return [(i / (samples - 1),
             curved_yaw(maximum * i / (samples - 1), strength, maximum) / maximum)
            for i in range(samples)]


class CurvePreview(tk.Frame):
    """Side-by-side yaw/pitch plots; redraw when a live slider changes."""
    def __init__(self, master, yaw_var, pitch_var,
                 bg="#15283b", fg="#e6f2fb"):
        super().__init__(master, bg=bg)
        self.yaw_var, self.pitch_var = yaw_var, pitch_var
        self.surface_color, self.text_color = bg, fg
        title = tk.Frame(self, bg=bg)
        title.pack(fill="x", pady=(0, 4))
        tk.Label(title, text="LIVE RESPONSE CURVES", bg=bg, fg=fg,
                 font=("Segoe UI", 10, "bold")).pack(side="left")
        tk.Label(title, text="Preview updates as you move the sliders; SAVE SETTINGS to keep changes.",
                 bg=bg, fg="#a5bbcc", font=("Segoe UI", 9)).pack(side="right")
        plots = tk.Frame(self, bg=bg)
        plots.pack(fill="x")
        self.canvases = []
        for name, variable, color in (
                ("LEFT / RIGHT", yaw_var, "#55e2dc"),
                ("UP / DOWN", pitch_var, "#f5c777")):
            group = tk.Frame(plots, bg=bg)
            group.pack(side="left", fill="both", expand=True, padx=4)
            tk.Label(group, text=name, bg=bg, fg=fg, font=("Segoe UI", 9)).pack(anchor="w")
            chart = tk.Canvas(group, bg="#0c1827", highlightthickness=1,
                              highlightbackground="#30495d", height=136, width=245)
            chart.pack(fill="x", expand=True, pady=(2, 0))
            chart.bind("<Configure>", lambda event, c=chart, v=variable, col=color:
                       self.draw(c, v, col))
            self.canvases.append((chart, variable, color))
            variable.trace_add("write", lambda *_: self.redraw())
        self.after_idle(self.redraw)

    def redraw(self):
        if not self.winfo_exists():
            return
        for canvas, variable, color in self.canvases:
            self.draw(canvas, variable, color)

    def draw(self, canvas, variable, color):
        if not canvas.winfo_exists():
            return
        width = max(canvas.winfo_width(), 90)
        height = max(canvas.winfo_height(), 80)
        left, right, top, bottom = 29, width - 12, 10, height - 25
        if right <= left or bottom <= top:
            return
        canvas.delete("all")

        def pos(x, y):
            return (left + x * (right - left), bottom - y * (bottom - top))

        for f in (0.0, 0.25, 0.5, 0.75, 1.0):
            x0, _ = pos(f, 0)
            _, y0 = pos(0, f)
            canvas.create_line(x0, top, x0, bottom, fill="#294153")
            canvas.create_line(left, y0, right, y0, fill="#294153")
        canvas.create_line(*pos(0, 0), *pos(1, 1), fill="#71869a", dash=(4, 3))
        coords = []
        for x, y in curve_points(variable.get()):
            coords.extend(pos(x, y))
        canvas.create_line(*coords, fill=color, width=2, smooth=True)
        canvas.create_text(left, height - 10, text="CENTER", fill="#a5bbcc",
                           anchor="w", font=("Segoe UI", 8))
        canvas.create_text(right, height - 10, text="FULL TURN", fill="#a5bbcc",
                           anchor="e", font=("Segoe UI", 8))
        canvas.create_text(right, top + 4, text="STRENGTH %.2f" % variable.get(),
                           fill=color, anchor="ne", font=("Segoe UI", 8, "bold"))
