"""KYVØ TWEAKS - safe Windows PC tweaks (single file, no extra packages needed)."""
import os
import re
import json
import shutil
import ctypes
import platform
import tempfile
import threading
import subprocess
import tkinter as tk
from tkinter import messagebox

try:
    import winreg
except ImportError:  # lets the file be opened on non-Windows without crashing
    winreg = None

# ---------- look ----------
BG = "#0a0a0a"
CARD = "#141414"
RED = "#b3122b"
RED_HOVER = "#d01a38"
GREY = "#2a2a2a"
FG = "#eaeaea"
MUTED = "#8a8a8a"
FONT = "Segoe UI"

# ---------- state (used for Undo) ----------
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


def system_info():
    info = [("OS", platform.platform()), ("CPU", platform.processor() or "Unknown"),
            ("CPU threads", str(os.cpu_count()))]
    try:
        m = MEMSTATUS()
        m.dwLength = ctypes.sizeof(MEMSTATUS)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        info.append(("RAM", f"{m.ullTotalPhys / 1024**3:.1f} GB ({m.dwMemoryLoad}% in use)"))
    except Exception:
        info.append(("RAM", "Unavailable"))
    try:
        d = shutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
        info.append(("System drive", f"{d.free / 1024**3:.0f} GB free of {d.total / 1024**3:.0f} GB"))
    except Exception:
        info.append(("System drive", "Unavailable"))
    return info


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
    return f"Cleared {freed / 1024**2:.1f} MB of temp files (files in use were skipped)."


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
    if prev:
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


# ---------- UI ----------
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("KYVØ TWEAKS")
        self.configure(bg=BG)
        self.geometry("760x840")
        self.minsize(640, 600)

        tk.Label(self, text="KYVØ TWEAKS", bg=BG, fg=FG, font=(FONT, 24, "bold")).pack(anchor="w", padx=24, pady=(20, 0))
        tk.Label(self, text="Safe, reversible Windows tweaks. Nothing runs until you press Apply.",
                 bg=BG, fg=MUTED, font=(FONT, 10)).pack(anchor="w", padx=24, pady=(0, 12))

        self.info_card()
        self.tweak_card("Clear temp files",
                        "Deletes files in your user Temp folder and Windows\\Temp. Files in use are skipped. "
                        "Deleted files can't be restored.",
                        lambda: self.do(clear_temp, confirm="Delete temporary files now?"), None)
        self.tweak_card("Flush DNS cache",
                        "Runs 'ipconfig /flushdns'. Clears cached website addresses; Windows rebuilds them automatically.",
                        lambda: self.do(flush_dns), None)
        self.tweak_card("Game Mode",
                        "Sets the Windows Game Mode switch (HKCU\\Software\\Microsoft\\GameBar) to ON for your account.",
                        lambda: self.do(game_mode_apply, confirm="Turn Windows Game Mode on?"),
                        lambda: self.do(game_mode_undo))
        self.tweak_card("High Performance power plan",
                        "Switches the active power plan to High Performance. Uses more power; may not exist on some laptops. "
                        "Your previous plan is remembered for Undo.",
                        lambda: self.do(power_apply, confirm="Switch to the High Performance power plan?"),
                        lambda: self.do(power_undo))
        self.tweak_card("Startup apps",
                        "Shows apps in your user startup list. Disable or re-enable each one. "
                        "Only your own startup entries are touched, never system ones.",
                        self.open_startup, None, apply_text="Manage")

        tk.Label(self, text="Log", bg=BG, fg=MUTED, font=(FONT, 9)).pack(anchor="w", padx=24, pady=(10, 0))
        self.log = tk.Text(self, height=6, bg=CARD, fg=FG, relief="flat", font=("Consolas", 9),
                           state="disabled", padx=10, pady=8)
        self.log.pack(fill="both", expand=True, padx=24, pady=(2, 20))
        self.write("Ready. Tweaks only change what's described on each card.")
        if os.name == "nt":
            try:
                if not ctypes.windll.shell32.IsUserAnAdmin():
                    self.write("Tip: run as administrator to also clear Windows\\Temp.")
            except Exception:
                pass

    # -- widgets
    def button(self, parent, text, cmd, color=RED, hover=RED_HOVER):
        b = tk.Button(parent, text=text, command=cmd, bg=color, fg="white", activebackground=hover,
                      activeforeground="white", relief="flat", font=(FONT, 10, "bold"), padx=16, pady=6, cursor="hand2", bd=0)
        b.bind("<Enter>", lambda e: b.config(bg=hover))
        b.bind("<Leave>", lambda e: b.config(bg=color))
        return b

    def info_card(self):
        card = tk.Frame(self, bg=CARD)
        card.pack(fill="x", padx=24, pady=6)
        tk.Label(card, text="Your PC", bg=CARD, fg=FG, font=(FONT, 12, "bold")).pack(anchor="w", padx=16, pady=(12, 4))
        for k, v in system_info():
            row = tk.Frame(card, bg=CARD)
            row.pack(fill="x", padx=16, pady=1)
            tk.Label(row, text=k, bg=CARD, fg=MUTED, font=(FONT, 9), width=12, anchor="w").pack(side="left")
            tk.Label(row, text=v, bg=CARD, fg=FG, font=(FONT, 9), anchor="w", justify="left", wraplength=540).pack(side="left")
        tk.Frame(card, bg=CARD, height=10).pack()

    def tweak_card(self, title, desc, apply_cmd, undo_cmd, apply_text="Apply"):
        card = tk.Frame(self, bg=CARD)
        card.pack(fill="x", padx=24, pady=6)
        left = tk.Frame(card, bg=CARD)
        left.pack(side="left", fill="x", expand=True, padx=16, pady=12)
        tk.Label(left, text=title, bg=CARD, fg=FG, font=(FONT, 11, "bold")).pack(anchor="w")
        tk.Label(left, text=desc, bg=CARD, fg=MUTED, font=(FONT, 9), wraplength=430, justify="left").pack(anchor="w", pady=(2, 0))
        right = tk.Frame(card, bg=CARD)
        right.pack(side="right", padx=16)
        self.button(right, apply_text, apply_cmd).pack(pady=2, fill="x")
        if undo_cmd:
            self.button(right, "Undo", undo_cmd, color=GREY, hover="#3a3a3a").pack(pady=2, fill="x")

    # -- actions
    def write(self, msg):
        self.log.config(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def do(self, func, confirm=None):
        if os.name != "nt" or winreg is None:
            self.write("These tweaks only work on Windows.")
            return
        if confirm and not messagebox.askokcancel("KYVØ TWEAKS", confirm):
            return

        def worker():
            try:
                msg = func()
            except Exception as e:
                msg = f"Failed: {e}"
            self.after(0, lambda: self.write(msg))

        threading.Thread(target=worker, daemon=True).start()

    def open_startup(self):
        if os.name != "nt" or winreg is None:
            self.write("Startup manager only works on Windows.")
            return
        win = tk.Toplevel(self)
        win.title("Startup apps")
        win.configure(bg=BG)
        win.geometry("560x420")
        tk.Label(win, text="Your startup apps", bg=BG, fg=FG, font=(FONT, 14, "bold")).pack(anchor="w", padx=20, pady=(16, 2))
        tk.Label(win, text="Disabling stops an app launching at sign-in. You can re-enable it anytime.",
                 bg=BG, fg=MUTED, font=(FONT, 9)).pack(anchor="w", padx=20, pady=(0, 8))
        box = tk.Frame(win, bg=BG)
        box.pack(fill="both", expand=True, padx=20, pady=(0, 16))
        items = list_startup()
        if not items:
            tk.Label(box, text="No user startup entries found.", bg=BG, fg=MUTED).pack(anchor="w")
        for name, path in items:
            row = tk.Frame(box, bg=CARD)
            row.pack(fill="x", pady=4)
            text = tk.Frame(row, bg=CARD)
            text.pack(side="left", fill="x", expand=True, padx=12, pady=8)
            tk.Label(text, text=name, bg=CARD, fg=FG, font=(FONT, 10, "bold")).pack(anchor="w")
            tk.Label(text, text=path[:70], bg=CARD, fg=MUTED, font=(FONT, 8)).pack(anchor="w")
            btn = self.button(row, "", None)
            btn.pack(side="right", padx=12)

            def refresh(b=btn, n=name):
                on = startup_enabled(n)
                b.config(text="Disable" if on else "Enable", bg=RED if on else GREY)

            def toggle(n=name, r=refresh):
                try:
                    set_startup(n, not startup_enabled(n))
                    self.write(f"{n}: startup {'enabled' if startup_enabled(n) else 'disabled'}.")
                except Exception as e:
                    self.write(f"Could not change {n}: {e}")
                r()

            btn.config(command=toggle)
            refresh()


if __name__ == "__main__":
    App().mainloop()
