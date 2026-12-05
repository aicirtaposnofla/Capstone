import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from backend import (
    ESTOP, GREY, OK, BAD, WARN,
    FONT, SystemController,
)

CHARTS = {
    "Voltage (V)": [("grid_v", "Grid", "#2563eb"), ("gen_v", "Generator", "#e67e22")],
    "Frequency (Hz)": [("grid_f", "Grid", "#2563eb"), ("gen_f", "Generator", "#e67e22")],
    "Current (A)": [("grid_i", "Grid", "#2563eb"), ("gen_i", "Generator", "#e67e22")],
    "Power (P & Q)": [("active_power", "Active P (W)", "#16a34a"), ("reactive_power", "Reactive Q (VAR)", "#9333ea")],
}


class DashboardUI(tk.Tk):
    def __init__(self, controller: SystemController):
        super().__init__()
        self.ctrl = controller
        self.title("GA Motor-Generator Grid Synchronization Controller (PRDv2)")
        self.geometry("1220x840")
        self.minsize(1050, 740)
        self.auto_poll = tk.BooleanVar(value=True)

        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        self._build_topbar()
        self._build_middle()
        self._build_bottom()
        self.refresh_ui()
        self.tick_clock()
        self.poll_loop()

    def _build_topbar(self):
        bar = tk.Frame(self)
        bar.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 6))
        bar.columnconfigure(0, weight=1)

        self.status_lbl = tk.Label(bar, text="", fg="white", font=(FONT, 12, "bold"), pady=12)
        self.status_lbl.grid(row=0, column=0, sticky="nsew")

        self.hw_lbl = tk.Label(bar, text="VFD-1: OFF | VFD-2: OFF | SENSORS: OK | RELAY: OPEN",
                               font=(FONT, 9, "bold"), bg="#e5e7eb", padx=10, relief="groove", bd=2)
        self.hw_lbl.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

        self.clock_lbl = tk.Label(bar, text="", font=(FONT, 11, "bold"), width=12, padx=6, relief="groove", bd=2)
        self.clock_lbl.grid(row=0, column=2, sticky="nsew", padx=(8, 0))

        self.estop_btn = tk.Label(bar, text="E-STOP", fg="white", bg="#d62828",
                                  font=(FONT, 13, "bold"), width=12, cursor="hand2", relief="raised", bd=3)
        self.estop_btn.grid(row=0, column=3, sticky="nsew", padx=(8, 0))
        self.estop_btn.bind("<Button-1>", lambda _e: self.on_estop_click())

    def _build_middle(self):
        mid = ttk.Frame(self)
        mid.grid(row=1, column=0, sticky="nsew", padx=10, pady=4)
        mid.columnconfigure(0, weight=1)
        mid.rowconfigure(0, weight=1)

        # Left: Real-Time Telemetry Chart
        gf = ttk.LabelFrame(mid, text="Live Telemetry & Power Monitor", padding=8)
        gf.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        gf.columnconfigure(0, weight=1)
        gf.rowconfigure(1, weight=1)

        head = ttk.Frame(gf)
        head.grid(row=0, column=0, sticky="ew")
        head.columnconfigure(1, weight=1)
        self.chart_choice = ttk.Combobox(head, values=list(CHARTS), state="readonly", width=20)
        self.chart_choice.current(0)
        self.chart_choice.grid(row=0, column=0, sticky="w")
        self.chart_choice.bind("<<ComboboxSelected>>", lambda _e: self.draw_chart())

        self.power_readout = ttk.Label(head, text="P: 0.0 W  |  Q: 0.0 VAR", font=(FONT, 10, "bold"))
        self.power_readout.grid(row=0, column=1)

        self.legend = ttk.Frame(head)
        self.legend.grid(row=0, column=2, sticky="e")

        self.canvas = tk.Canvas(gf, bg="white", highlightthickness=1, highlightbackground="#d0d4da")
        self.canvas.grid(row=1, column=0, sticky="nsew", pady=(8, 0))
        self.canvas.bind("<Configure>", lambda _e: self.draw_chart())

        # Right: Control Panel & Manual/Sim Inputs
        ctrl_frame = ttk.LabelFrame(mid, text="Motor-Generator & Sync Controls", padding=10)
        ctrl_frame.grid(row=0, column=1, sticky="ns")

        self.ctrl_entries = {}
        controls = [
            ("rpm", "Motor Speed Setpoint (RPM)", "1800"),
            ("p_set", "Active Power Setpoint (W)", "500"),
            ("q_set", "Reactive Power Setpoint (VAR)", "100"),
            ("i_limit", "Over-Current Limit (A)", "15.0"),
        ]
        for key, label, default in controls:
            ttk.Label(ctrl_frame, text=label).pack(anchor="w", pady=(4, 0))
            e = ttk.Entry(ctrl_frame, width=24)
            e.insert(0, default)
            e.pack(fill="x")
            self.ctrl_entries[key] = e

        btn_row = ttk.Frame(ctrl_frame)
        btn_row.pack(fill="x", pady=(10, 4))
        self.start_btn = ttk.Button(btn_row, text="▶ Start System", command=self.on_start)
        self.start_btn.pack(side="left", expand=True, fill="x", padx=(0, 2))
        self.stop_btn = ttk.Button(btn_row, text="■ Stop", command=self.on_stop)
        self.stop_btn.pack(side="left", expand=True, fill="x", padx=(2, 0))

        self.sync_btn = ttk.Button(ctrl_frame, text="⚡ Connect / Sync to Grid", command=self.on_sync)
        self.sync_btn.pack(fill="x", pady=4)

        ttk.Separator(ctrl_frame, orient="horizontal").pack(fill="x", pady=8)
        ttk.Checkbutton(ctrl_frame, text="Auto-Poll Sensors (Sim Mode)", variable=self.auto_poll).pack(anchor="w")

        # Manual injection inputs (for Acceptance Testing without physical hardware)
        self.manual_entries = {}
        manual_fields = [
            ("grid_v", "Grid V", "220"), ("gen_v", "Gen V", "220"),
            ("grid_f", "Grid Hz", "60"), ("gen_f", "Gen Hz", "60"),
            ("grid_i", "Grid A", "2.5"), ("gen_i", "Gen A", "2.5"),
            ("phase", "Phase (°)", "1.5"),
        ]
        grid_box = ttk.Frame(ctrl_frame)
        grid_box.pack(fill="x", pady=4)
        for idx, (k, lbl, dflt) in enumerate(manual_fields):
            r, c = divmod(idx, 2)
            ttk.Label(grid_box, text=lbl, font=(FONT, 8)).grid(row=r * 2, column=c, sticky="w", padx=2)
            ent = ttk.Entry(grid_box, width=11)
            ent.insert(0, dflt)
            ent.grid(row=r * 2 + 1, column=c, padx=2, pady=(0, 2))
            self.manual_entries[k] = ent

        self.inject_btn = ttk.Button(ctrl_frame, text="Inject Manual Reading", command=self.on_manual_inject)
        self.inject_btn.pack(fill="x", pady=(4, 2))

        self.export_btn = ttk.Button(ctrl_frame, text="Export CSV Log", command=self.on_export_csv)
        self.export_btn.pack(fill="x", pady=(2, 0))

    def _build_bottom(self):
        bot = ttk.Frame(self)
        bot.grid(row=2, column=0, sticky="ew", padx=10, pady=(4, 10))
        bot.columnconfigure(0, weight=3)
        bot.columnconfigure(1, weight=2)

        # History Table
        tf = ttk.LabelFrame(bot, text="Timestamped Telemetry Log", padding=6)
        tf.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        tf.columnconfigure(0, weight=1)
        cols = ["#", "Time", "Grid V", "Gen V", "Grid Hz", "Gen Hz", "Gen A", "Phase", "P (W)", "Q (VAR)"]
        self.table = ttk.Treeview(tf, columns=cols, show="headings", height=5)
        for c in cols:
            self.table.heading(c, text=c)
            self.table.column(c, width=65 if c != "#" else 40, anchor="center")
        self.table.grid(row=0, column=0, sticky="ew")

        # Event / Alarm Log (US22)
        ef = ttk.LabelFrame(bot, text="System Events & Fault Log", padding=6)
        ef.grid(row=0, column=1, sticky="nsew")
        ef.columnconfigure(0, weight=1)
        self.event_list = tk.Listbox(ef, height=5, font=(FONT, 8))
        self.event_list.grid(row=0, column=0, sticky="ew")

    # ---------------- Event Handlers ----------------
    def on_start(self):
        try:
            rpm = float(self.ctrl_entries["rpm"].get())
            p_set = float(self.ctrl_entries["p_set"].get())
            q_set = float(self.ctrl_entries["q_set"].get())
            i_lim = float(self.ctrl_entries["i_limit"].get())
        except ValueError:
            messagebox.showerror("Input Error", "Setpoints must be numeric.")
            return
        ok, msg = self.ctrl.start_system(rpm, p_set, q_set, i_lim)
        if not ok:
            messagebox.showwarning("Startup Blocked", msg)
        self.refresh_ui()

    def on_stop(self):
        self.ctrl.stop_system()
        self.refresh_ui()

    def on_sync(self):
        ok, msg = self.ctrl.attempt_grid_sync()
        if not ok:
            messagebox.showwarning("Sync Interlock Active", msg)
        self.refresh_ui()

    def on_estop_click(self):
        if self.ctrl.state == "FAULT_LOCKOUT":
            self.ctrl.reset_fault()
        else:
            self.ctrl.trigger_fault("MANUAL_ESTOP_PRESSED")
        self.refresh_ui()

    def on_manual_inject(self):
        try:
            vals = {k: float(e.get()) for k, e in self.manual_entries.items()}
        except ValueError:
            messagebox.showerror("Input Error", "Manual fields must be numeric.")
            return
        self.ctrl.poll_cycle(manual_override=vals)
        self.refresh_ui(scroll_to_end=True)

    def on_export_csv(self):
        if not self.ctrl.logger.readings:
            messagebox.showinfo("Export", "No telemetry readings to export yet.")
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV files", "*.csv")])
        if path:
            self.ctrl.logger.export_csv(path)
            messagebox.showinfo("Export Complete", f"Saved {len(self.ctrl.logger.readings)} rows to {path}")

    # ---------------- Periodic Loops ----------------
    def tick_clock(self):
        self.clock_lbl.config(text=time.strftime("%d %b %Y\n%H:%M:%S"))
        self.after(1000, self.tick_clock)

    def poll_loop(self):
        if self.auto_poll.get() and self.ctrl.state in ("RUNNING", "SYNCED"):
            self.ctrl.poll_cycle()
            self.refresh_ui(scroll_to_end=True)
        self.after(500, self.poll_loop)  # 500ms UI poll cycle

    # ---------------- UI Refresh & Charting ----------------
    def refresh_ui(self, scroll_to_end=False):
        readings = self.ctrl.logger.readings
        last = readings[-1] if readings else None

        # Update E-Stop button appearance
        if self.ctrl.state == "FAULT_LOCKOUT":
            self.estop_btn.config(text="RESET FAULT", bg="#f4a300", fg="black")
        else:
            self.estop_btn.config(text="E-STOP", bg="#d62828", fg="white")

        # Hardware status bar
        v1 = "ON" if self.ctrl.vfd_motor.is_enabled else "OFF"
        v2 = "ON" if self.ctrl.vfd_gen.is_enabled else "OFF"
        rel = "CLOSED" if self.ctrl.grid_relay_closed else "OPEN"
        self.hw_lbl.config(text=f"VFD-1: {v1} | VFD-2: {v2} | SENSORS: OK | RELAY: {rel}")

        # Top status banner
        if self.ctrl.state == "FAULT_LOCKOUT":
            self.status_lbl.config(text="FAULT LOCKOUT ACTIVE — Drives Disabled, Press RESET FAULT", bg=ESTOP)
        elif last:
            in_sync, dv, df, dph = self.ctrl.sync_monitor.evaluate_sync(last)
            sync_txt = "IN SYNC RANGE" if in_sync else "OUT OF SYNC RANGE"
            self.status_lbl.config(
                text=f"[{self.ctrl.state}]  {sync_txt}  |  ΔV {dv:.1f}%  Δf {df:.2f} Hz  φ {dph:.1f}°",
                bg=OK if in_sync else (WARN if self.ctrl.state == "RUNNING" else BAD)
            )
            self.power_readout.config(text=f"P: {last.active_power} W  |  Q: {last.reactive_power} VAR")
        else:
            self.status_lbl.config(text=f"[{self.ctrl.state}]  Ready — Configure setpoints and click Start", bg=GREY)

        # Update Telemetry Table (last 50 rows for UI responsiveness)
        self.table.delete(*self.table.get_children())
        start_idx = max(0, len(readings) - 50)
        for i, r in enumerate(readings[start_idx:], start_idx + 1):
            self.table.insert("", "end", values=[
                i, r.timestamp, r.grid_v, r.gen_v, r.grid_f, r.gen_f,
                r.gen_i, r.phase, r.active_power, r.reactive_power
            ])
        if scroll_to_end and readings:
            self.table.yview_moveto(1)

        # Update Event Log
        self.event_list.delete(0, tk.END)
        for ev in self.ctrl.logger.events[-20:]:
            self.event_list.insert(tk.END, ev)
        self.event_list.yview_moveto(1)

        self.draw_chart()

    def draw_chart(self):
        c = self.canvas
        c.delete("all")
        series = CHARTS[self.chart_choice.get()]
        for w in self.legend.winfo_children():
            w.destroy()
        for _, name, color in series:
            tk.Frame(self.legend, bg=color, width=12, height=12).pack(side="left", padx=(8, 3))
            ttk.Label(self.legend, text=name).pack(side="left")

        w, h = c.winfo_width(), c.winfo_height()
        if w < 50 or h < 50:
            return
        rows = self.ctrl.logger.readings[-40:]  # Plot rolling window of last 40 points
        n = len(rows)
        if n == 0:
            c.create_text(w / 2, h / 2, text="Start system or inject reading to plot telemetry", fill=GREY, font=(FONT, 11))
            return

        l, r, t, b = 60, 20, 15, 30
        data = [[getattr(row, k) for row in rows] for k, _, _ in series]
        lo = min(min(d) for d in data)
        hi = max(max(d) for d in data)
        if hi - lo < 1e-6:
            lo, hi = lo - 1, hi + 1
        pad = (hi - lo) * 0.1
        lo, hi = lo - pad, hi + pad

        X = lambda i: l + (i * (w - l - r) / (n - 1) if n > 1 else (w - l - r) / 2)
        Y = lambda v: t + (hi - v) / (hi - lo) * (h - t - b)

        for i in range(6):
            v = lo + (hi - lo) * i / 5
            y = Y(v)
            c.create_line(l, y, w - r, y, fill="#e5e7eb")
            c.create_text(l - 6, y, text=f"{v:.1f}", anchor="e", font=(FONT, 8), fill="#555")

        c.create_line(l, t, l, h - b, fill="#888")
        c.create_line(l, h - b, w - r, h - b, fill="#888")

        for (_, _, color), d in zip(series, data):
            pts = [(X(i), Y(v)) for i, v in enumerate(d)]
            if n > 1:
                c.create_line(*[p for xy in pts for p in xy], fill=color, width=2)
            for x, y in pts:
                c.create_oval(x - 3, y - 3, x + 3, y + 3, fill=color, outline="white")


