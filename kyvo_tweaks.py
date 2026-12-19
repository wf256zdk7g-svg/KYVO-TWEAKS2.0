"""KYVØ TWEAKS v1.1 - safe, reversible Windows tweaks (single file, no extra packages)."""
import os
import re
import json
import math
import time
import shutil
import ctypes
import platform
import tempfile
import threading
import subprocess
import webbrowser
import tkinter as tk

try:
    import winreg
except ImportError:  # lets the file be opened on non-Windows without crashing
    winreg = None

# ---------- brand ----------
BG = "#0a0a0a"
SIDE = "#0f0f0f"
CARD = "#151515"
RED = "#b3122b"
RED_HOVER = "#e0203f"
RED_DARK = "#4a0911"
GREY = "#262626"
GREY_HOVER = "#363636"
GREEN = "#2e9e5b"
FG = "#f1f1f1"
MUTED = "#8b8b8b"
FONT = "Segoe UI"
TIKTOK_URL = "https://www.tiktok.com/@coach.kyvofn"

# ---------- saved state (used for Undo) ----------
APP_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "KyvoTweaks")
STATE_FILE = os.path.join(APP_DIR, "state.json")
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def load_state():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(state):
    os.makedirs(APP_DIR, exist_ok=True)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f)


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, creationflags=NO_WINDOW)


# ---------- system info ----------
class MEMSTATUS(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
        ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def os_name():
    if os.name == "nt":
        return f"Windows {platform.release()} - build {platform.version().split('.')[-1]}"
    return platform.platform()


def cpu_name():
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
            return re.sub(r"\s+", " ", winreg.QueryValueEx(k, "ProcessorNameString")[0]).strip()
    except Exception:
        return platform.processor() or "Unknown"


def ram_info():
    try:
        m = MEMSTATUS()
        m.dwLength = ctypes.sizeof(MEMSTATUS)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        return m.ullTotalPhys / 1024 ** 3, m.dwMemoryLoad
    except Exception:
        return None


def disk_info():
    try:
        d = shutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
        return d.total / 1024 ** 3, d.free / 1024 ** 3
    except Exception:
        return None


# ---------- tweaks ----------
def clear_temp():
    paths = [tempfile.gettempdir(), os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Temp")]
    freed = 0
    for base in paths:
        for root, dirs, files in os.walk(base, topdown=False):
            for f in files:
                p = os.path.join(root, f)
                try:
                    size = os.path.getsize(p)
                    os.remove(p)
                    freed += size
                except Exception:
                    pass  # in use or no permission - skipped safely
            for d in dirs:
                try:
                    os.rmdir(os.path.join(root, d))
                except Exception:
                    pass
    return f"Cleared {freed / 1024 ** 2:.1f} MB of temp files (files in use were skipped)."


def flush_dns():
    r = run(["ipconfig", "/flushdns"])
    return "DNS cache flushed." if r.returncode == 0 else "Could not flush DNS: " + (r.stdout or r.stderr).strip()


GAMEBAR_KEY = r"Software\Microsoft\GameBar"


def game_mode_apply():
    state = load_state()
    prev = None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, GAMEBAR_KEY) as k:
            prev = winreg.QueryValueEx(k, "AutoGameModeEnabled")[0]
    except OSError:
        pass
    state["game_mode_prev"] = prev
    save_state(state)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, GAMEBAR_KEY) as k:
        winreg.SetValueEx(k, "AutoGameModeEnabled", 0, winreg.REG_DWORD, 1)
    return "Game Mode turned on."


def game_mode_undo():
    state = load_state()
    if "game_mode_prev" not in state:
        return "Nothing to undo yet."
    prev = state.pop("game_mode_prev")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, GAMEBAR_KEY) as k:
        if prev is None:
            try:
                winreg.DeleteValue(k, "AutoGameModeEnabled")
            except OSError:
                pass
        else:
            winreg.SetValueEx(k, "AutoGameModeEnabled", 0, winreg.REG_DWORD, int(prev))
    save_state(state)
    return "Game Mode setting restored."


HIGH_PERF = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"


def active_plan():
    out = run(["powercfg", "/getactivescheme"]).stdout
    m = re.search(r"([0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12})", out)
    return m.group(1) if m else None


def power_apply():
    prev = active_plan()
    r = run(["powercfg", "/setactive", HIGH_PERF])
    if r.returncode != 0:
        return "High Performance plan isn't available on this PC, so nothing was changed."
    if prev and prev.lower() != HIGH_PERF:
        state = load_state()
        state["power_prev"] = prev
        save_state(state)
    return "High Performance power plan is now active."


def power_undo():
    state = load_state()
    prev = state.get("power_prev")
    if not prev:
        return "Nothing to undo yet."
    r = run(["powercfg", "/setactive", prev])
    if r.returncode == 0:
        state.pop("power_prev", None)
        save_state(state)
        return "Previous power plan restored."
    return "Could not restore the previous power plan."


# ---------- startup apps (current user only) ----------
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APPROVED_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"


def list_startup():
    items = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            i = 0
            while True:
                try:
                    name, val, _ = winreg.EnumValue(k, i)
                except OSError:
                    break
                items.append((name, str(val)))
                i += 1
    except OSError:
        pass
    return items


def startup_enabled(name):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPROVED_KEY) as k:
            return winreg.QueryValueEx(k, name)[0][0] % 2 == 0
    except OSError:
        return True


def set_startup(name, enabled):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, APPROVED_KEY) as k:
        winreg.SetValueEx(k, name, 0, winreg.REG_BINARY, bytes([2 if enabled else 3]) + b"\x00" * 11)


# ---------- animation helpers ----------
def lerp_color(c1, c2, t):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def round_rect(cv, x1, y1, x2, y2, r, **kw):
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return cv.create_polygon(pts, smooth=True, **kw)


def ease_out(p):
    return 1 - (1 - p) ** 3


def animate(widget, duration, step, delay=0, done=None):
    """Runs step(eased_progress) every ~16 ms for `duration` ms."""
    def start():
        t0 = time.time()

        def tick():
            try:
                p = min(1.0, (time.time() - t0) * 1000 / duration)
                step(ease_out(p))
                if p < 1:
                    widget.after(16, tick)
                elif done:
                    done()
            except tk.TclError:
                pass  # window closed mid-animation
        tick()
    widget.after(delay, start)


def reveal(widget, delay=0, duration=450, bg=BG):
    """Wipes a widget into view from left to right."""
    cover = tk.Frame(widget, bg=bg)
    cover.place(x=0, y=0, relwidth=1, relheight=1)
    cover.lift()

    def step(e):
        if e >= 1:
            cover.destroy()
        else:
            cover.place_configure(relx=e, relwidth=1 - e)
    animate(widget, duration, step, delay, done=lambda: cover.winfo_exists() and cover.destroy())


def dark_title_bar(win):
    if os.name != "nt":
        return
    try:
        win.update()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        for attr, val in ((20, 1), (19, 1), (35, 0x000A0A0A), (34, 0x002B12B3)):
            v = ctypes.c_int(val)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(v), ctypes.sizeof(v))
    except Exception:
        pass


class AnimButton(tk.Canvas):
    """Rounded button with a smooth hover colour fade."""

    def __init__(self, parent, text, command, color=RED, hover=RED_HOVER, width=96, height=34, bg=CARD, size=10):
        super().__init__(parent, width=width, height=height, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self.cmd, self.base, self.hot = command, color, hover
        self.bw, self.bh = width, height
        self.t, self.goal, self.busy, self.flashing = 0.0, 0.0, False, False
        self.shape = round_rect(self, 1, 1, width - 1, height - 1, 10, fill=color, outline="")
        self.text_id = self.create_text(width / 2, height / 2, text=text, fill="white", font=(FONT, size, "bold"))
        self.bind("<Enter>", lambda e: self.go(1.0))
        self.bind("<Leave>", lambda e: self.go(0.0))
        self.bind("<ButtonRelease-1>", self.clicked)

    def clicked(self, e):
        if self.cmd and 0 <= e.x <= self.bw and 0 <= e.y <= self.bh:
            self.cmd()

    def go(self, goal):
        self.goal = goal
        if not self.busy:
            self.busy = True
            self.fade()

    def fade(self):
        try:
            d = self.goal - self.t
            if abs(d) < 0.04:
                self.t, self.busy = self.goal, False
            else:
                self.t += d * 0.4
                self.after(16, self.fade)
            if not self.flashing:
                self.itemconfig(self.shape, fill=lerp_color(self.base, self.hot, self.t))
        except tk.TclError:
            pass

    def set_style(self, text, color, hover):
        self.base, self.hot = color, hover
        self.itemconfig(self.text_id, text=text)
        self.itemconfig(self.shape, fill=lerp_color(color, hover, self.t))

    def flash(self, text, color=GREEN):
        old = self.itemcget(self.text_id, "text")
        self.flashing = True
        self.itemconfig(self.shape, fill=color)
        self.itemconfig(self.text_id, text=text)

        def back():
            try:
                self.flashing = False
                self.itemconfig(self.text_id, text=old)
                self.itemconfig(self.shape, fill=lerp_color(self.base, self.hot, self.t))
            except tk.TclError:
                pass
        self.after(1400, back)


class Bar(tk.Canvas):
    """Slim progress bar that animates to its value."""

    def __init__(self, parent, bg):
        super().__init__(parent, height=6, bg=bg, highlightthickness=0, bd=0)
        self.val = 0.0
        self.bind("<Configure>", lambda e: self.draw())

    def draw(self):
        w = self.winfo_width()
        if w < 12:
            return
        self.delete("all")
        round_rect(self, 0, 0, w, 6, 3, fill=GREY, outline="")
        if self.val > 0.01:
            round_rect(self, 0, 0, max(8, w * self.val), 6, 3, fill=RED, outline="")

    def animate_to(self, target, delay=0):
        def step(e):
            self.val = target * e
            self.draw()
        animate(self, 900, step, delay)


# ---------- app ----------
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("KYVØ TWEAKS")
        self.configure(bg=BG)
        w, h = 1020, 720
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{w}x{h}+{max(0, (sw - w) // 2)}+{max(0, (sh - h) // 2 - 20)}")
        self.minsize(980, 690)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        self.pulse_t = 0.0

        self.build_sidebar()
        self.build_main()
        dark_title_bar(self)
        self.pulse()

        self.write("Welcome to KYVØ TWEAKS. Nothing changes until you press Apply.")
        if os.name == "nt":
            try:
                if not ctypes.windll.shell32.IsUserAnAdmin():
                    self.write("Tip: run as administrator to also clear Windows\\Temp.")
            except Exception:
                pass

    # -- sidebar
    def build_sidebar(self):
        sb = tk.Frame(self, bg=SIDE, width=300)
        sb.grid(row=0, column=0, sticky="ns")
        sb.pack_propagate(False)

        tk.Label(sb, text="KYVØ", bg=SIDE, fg=FG, font=(FONT, 36, "bold")).pack(anchor="w", padx=28, pady=(28, 0))
        tk.Label(sb, text="T W E A K S", bg=SIDE, fg=RED_HOVER, font=(FONT, 11, "bold")).pack(anchor="w", padx=31)
        accent = tk.Canvas(sb, width=244, height=3, bg=SIDE, highlightthickness=0)
        accent.pack(anchor="w", padx=31, pady=(14, 20))
        animate(accent, 900, lambda e: (accent.delete("all"), accent.create_rectangle(0, 0, 70 * e, 3, fill=RED, width=0)), 150)

        info = tk.Frame(sb, bg=SIDE)
        info.pack(fill="x", padx=28)
        tk.Label(info, text="YOUR PC", bg=SIDE, fg=MUTED, font=(FONT, 8, "bold")).pack(anchor="w", pady=(0, 6))
        self.stat_row(info, "System", os_name())
        self.stat_row(info, "CPU", cpu_name())
        self.stat_row(info, "Threads", str(os.cpu_count()))

        ram = ram_info()
        bar1 = self.meter(info, "Memory", f"{ram[0]:.0f} GB - {ram[1]}% used" if ram else "Unavailable")
        if ram:
            bar1.animate_to(ram[1] / 100, 500)
        disk = disk_info()
        bar2 = self.meter(info, "System drive", f"{disk[1]:.0f} GB free of {disk[0]:.0f} GB" if disk else "Unavailable")
        if disk:
            bar2.animate_to(1 - disk[1] / disk[0], 650)
        reveal(info, 100, bg=SIDE)

        # bottom: socials + footer
        tk.Label(sb, text="KYVØ TWEAKS v1.1 - Premium tweaks coming soon", bg=SIDE, fg="#555555",
                 font=(FONT, 8)).pack(side="bottom", anchor="w", padx=28, pady=(0, 18))
        tk.Label(sb, text="@coach.kyvofn", bg=SIDE, fg=MUTED, font=(FONT, 9)).pack(side="bottom", pady=(6, 14))
        tt = AnimButton(sb, "\u266a   Follow on TikTok", self.open_tiktok, RED, RED_HOVER, width=244, height=46, bg=SIDE, size=11)
        tt.pack(side="bottom", padx=28)
        reveal(tt, 700, bg=SIDE)

    def stat_row(self, parent, label, value):
        row = tk.Frame(parent, bg=SIDE)
        row.pack(fill="x", pady=3)
        tk.Label(row, text=label, bg=SIDE, fg=MUTED, font=(FONT, 9), width=8, anchor="w").pack(side="left", anchor="n")
        tk.Label(row, text=value, bg=SIDE, fg=FG, font=(FONT, 9), anchor="w", justify="left", wraplength=165).pack(side="left", fill="x")

    def meter(self, parent, label, right_text):
        top = tk.Frame(parent, bg=SIDE)
        top.pack(fill="x", pady=(14, 5))
        tk.Label(top, text=label, bg=SIDE, fg=MUTED, font=(FONT, 9)).pack(side="left")
        tk.Label(top, text=right_text, bg=SIDE, fg=FG, font=(FONT, 9)).pack(side="right")
        bar = Bar(parent, SIDE)
        bar.pack(fill="x")
        return bar

    def open_tiktok(self):
        webbrowser.open(TIKTOK_URL)
        self.write("Opening TikTok: @coach.kyvofn")

    # -- main area
    def build_main(self):
        main = tk.Frame(self, bg=BG)
        main.grid(row=0, column=1, sticky="nsew", padx=30, pady=(26, 22))

        head = tk.Frame(main, bg=BG)
        head.pack(fill="x", pady=(0, 10))
        titles = tk.Frame(head, bg=BG)
        titles.pack(side="left")
        tk.Label(titles, text="Tweaks", bg=BG, fg=FG, font=(FONT, 22, "bold")).pack(anchor="w")
        tk.Label(titles, text="Safe and reversible. Each card shows exactly what it changes.",
                 bg=BG, fg=MUTED, font=(FONT, 10)).pack(anchor="w")
        status = tk.Frame(head, bg=BG)
        status.pack(side="right", anchor="n", pady=8)
        self.dot = tk.Canvas(status, width=14, height=14, bg=BG, highlightthickness=0)
        self.dot.pack(side="left")
        self.dot_id = self.dot.create_oval(2, 2, 12, 12, fill=RED, outline="")
        self.status = tk.Label(status, text="Ready", bg=BG, fg=MUTED, font=(FONT, 10))
        self.status.pack(side="left", padx=(6, 0))

        cards = [
            ("Clear temp files",
             "Deletes files in your user Temp folder and Windows\\Temp. Files in use are skipped. Deleted files can't be restored.",
             clear_temp, "Delete temporary files now?", None, "Apply", None),
            ("Flush DNS cache",
             "Runs 'ipconfig /flushdns'. Clears cached website addresses; Windows rebuilds them automatically.",
             flush_dns, None, None, "Apply", None),
            ("Game Mode",
             "Sets the Windows Game Mode switch (HKCU\\Software\\Microsoft\\GameBar) to ON for your account.",
             game_mode_apply, "Turn Windows Game Mode on?", game_mode_undo, "Apply", None),
            ("High Performance power plan",
             "Switches the active power plan to High Performance. Uses more power and may not exist on some laptops. Your previous plan is remembered for Undo.",
             power_apply, "Switch to the High Performance power plan?", power_undo, "Apply", None),
            ("Startup apps",
             "Shows apps in your own startup list. Disable or re-enable each one. System startup entries are never touched.",
             None, None, None, "Manage", self.open_startup),
        ]
        for i, c in enumerate(cards):
            self.tweak_card(main, i, *c)

        tk.Label(main, text="ACTIVITY", bg=BG, fg=MUTED, font=(FONT, 8, "bold")).pack(anchor="w", pady=(14, 4))
        self.log = tk.Text(main, height=5, bg=CARD, fg=FG, relief="flat", font=("Consolas", 9),
                           state="disabled", padx=12, pady=8, bd=0, highlightthickness=0)
        self.log.pack(fill="both", expand=True)
        reveal(self.log, 750)

    def tweak_card(self, parent, i, title, desc, func, confirm, undo_func, apply_text, custom):
        card = tk.Frame(parent, bg=CARD)
        card.pack(fill="x", pady=5)
        tk.Frame(card, bg=RED, width=3).pack(side="left", fill="y")
        text = tk.Frame(card, bg=CARD)
        text.pack(side="left", fill="x", expand=True, padx=(16, 8), pady=12)
        tk.Label(text, text=title, bg=CARD, fg=FG, font=(FONT, 11, "bold")).pack(anchor="w")
        tk.Label(text, text=desc, bg=CARD, fg=MUTED, font=(FONT, 9), wraplength=350, justify="left").pack(anchor="w", pady=(2, 0))
        right = tk.Frame(card, bg=CARD)
        right.pack(side="right", padx=16)

        def on_apply():
            if custom:
                custom()
            else:
                self.do(func, confirm, apply_btn)

        apply_btn = AnimButton(right, apply_text, on_apply, width=92)
        if undo_func:
            undo_btn = AnimButton(right, "Undo", lambda: self.do(undo_func, None, undo_btn), GREY, GREY_HOVER, width=78)
            undo_btn.pack(side="right", padx=(8, 0))
        apply_btn.pack(side="right")
        reveal(card, 250 + 100 * i)

    # -- behaviour
    def write(self, msg):
        self.log.config(state="normal")
        self.log.insert("end", f"[{time.strftime('%H:%M')}]  {msg}\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def pulse(self):
        try:
            self.pulse_t += 0.09
            k = (math.sin(self.pulse_t) + 1) / 2
            self.dot.itemconfig(self.dot_id, fill=lerp_color(RED_DARK, RED_HOVER, k))
            self.after(40, self.pulse)
        except tk.TclError:
            pass

    def confirm(self, message):
        win = tk.Toplevel(self)
        win.title("KYVØ TWEAKS")
        win.configure(bg=CARD)
        win.resizable(False, False)
        win.transient(self)
        result = {"ok": False}

        def close(ok):
            result["ok"] = ok
            win.destroy()

        tk.Label(win, text="Before we do this", bg=CARD, fg=FG, font=(FONT, 13, "bold")).pack(anchor="w", padx=26, pady=(22, 4))
        tk.Label(win, text=message, bg=CARD, fg=MUTED, font=(FONT, 10), wraplength=340, justify="left").pack(anchor="w", padx=26, pady=(0, 18))
        row = tk.Frame(win, bg=CARD)
        row.pack(anchor="e", padx=22, pady=(0, 22))
        AnimButton(row, "Cancel", lambda: close(False), GREY, GREY_HOVER, width=100).pack(side="left", padx=6)
        AnimButton(row, "Continue", lambda: close(True), RED, RED_HOVER, width=100).pack(side="left", padx=6)
        win.protocol("WM_DELETE_WINDOW", lambda: close(False))
        win.update_idletasks()
        x = self.winfo_rootx() + (self.winfo_width() - win.winfo_width()) // 2
        y = self.winfo_rooty() + (self.winfo_height() - win.winfo_height()) // 2
        win.geometry(f"+{x}+{y}")
        dark_title_bar(win)
        try:
            win.grab_set()
        except tk.TclError:
            pass
        self.wait_window(win)
        return result["ok"]

    def do(self, func, confirm=None, btn=None):
        if os.name != "nt" or winreg is None:
            self.write("These tweaks only work on Windows.")
            return
        if confirm and not self.confirm(confirm):
            return
        self.status.config(text="Working...")

        def worker():
            try:
                msg = func()
            except Exception as e:
                msg = f"Failed: {e}"
            self.after(0, lambda: self.finish(msg, btn))

        threading.Thread(target=worker, daemon=True).start()

    def finish(self, msg, btn):
        self.write(msg)
        self.status.config(text="Ready")
        if btn:
            bad = msg.startswith(("Failed", "Could not", "High Performance plan isn't"))
            btn.flash("Failed" if bad else "Done \u2713", RED_DARK if bad else GREEN)

    def open_startup(self):
        if os.name != "nt" or winreg is None:
            self.write("Startup manager only works on Windows.")
            return
        win = tk.Toplevel(self)
        win.title("Startup apps")
        win.configure(bg=BG)
        win.geometry("580x460")
        tk.Label(win, text="Startup apps", bg=BG, fg=FG, font=(FONT, 18, "bold")).pack(anchor="w", padx=24, pady=(22, 0))
        tk.Label(win, text="Disabling stops an app launching at sign-in. You can re-enable it anytime.",
                 bg=BG, fg=MUTED, font=(FONT, 9)).pack(anchor="w", padx=24, pady=(0, 12))
        box = tk.Frame(win, bg=BG)
        box.pack(fill="both", expand=True, padx=24, pady=(0, 20))
        items = list_startup()
        if not items:
            tk.Label(box, text="No user startup entries found.", bg=BG, fg=MUTED, font=(FONT, 10)).pack(anchor="w")
        for i, (name, path) in enumerate(items):
            row = tk.Frame(box, bg=CARD)
            row.pack(fill="x", pady=4)
            tk.Frame(row, bg=RED, width=3).pack(side="left", fill="y")
            text = tk.Frame(row, bg=CARD)
            text.pack(side="left", fill="x", expand=True, padx=14, pady=10)
            tk.Label(text, text=name, bg=CARD, fg=FG, font=(FONT, 10, "bold")).pack(anchor="w")
            tk.Label(text, text=path[:62], bg=CARD, fg=MUTED, font=(FONT, 8)).pack(anchor="w")
            btn = AnimButton(row, "", None, width=90)
            btn.pack(side="right", padx=14)

            def refresh(b=btn, n=name):
                on = startup_enabled(n)
                b.set_style("Disable" if on else "Enable", RED if on else GREY, RED_HOVER if on else GREY_HOVER)

            def toggle(n=name, r=refresh):
                try:
                    set_startup(n, not startup_enabled(n))
                    self.write(f"{n}: startup {'enabled' if startup_enabled(n) else 'disabled'}.")
                except Exception as e:
                    self.write(f"Could not change {n}: {e}")
                r()

            btn.cmd = toggle
            refresh()
            reveal(row, 80 * i)
        dark_title_bar(win)


if __name__ == "__main__":
    App().mainloop()
