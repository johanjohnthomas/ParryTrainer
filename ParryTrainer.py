import ctypes
import os
import queue
import random
import sys
import threading
import time
import traceback
import tkinter as tk

import keyboard
import pygame
import pystray
from PIL import Image, ImageTk

MIN_INTERVAL = 30          # seconds, shortest wait between alerts
MAX_INTERVAL = 900         # seconds, longest wait between alerts
RESPONSE_TIME = 1.2        # seconds you have to press the parry key

FADE_IN_TIME = 0.08
FADE_OUT_TIME = 0.35

# All sounds below are the current ones from Deadlock's own game files.

# The attack you have to parry: ([sound files - one is picked at random], weight).
# With these weights: heavy melee 50%, Puddle Punch 25%, Baba stomp 25%.
ALERTS = [
    (["heavy_melee_charge.mp3"], 2),                                    # heavy melee wind-up
    (["puddle_punch.mp3"], 1),                                          # Viscous Puddle Punch
    (["baba_stomp_01.mp3", "baba_stomp_02.mp3", "baba_stomp_03.mp3"], 1),  # Baba bench ground pound
]

SUCCESS_SOUND = "parry_success.mp3"   # plays the instant you parry

# When you miss, one of each list plays together (getting hit + the heavy impact).
HIT_SOUNDS = [f"hit_0{i}.mp3" for i in range(1, 7)]
HIT_IMPACT_SOUNDS = [f"hit_impact_0{i}.mp3" for i in range(1, 7)]

# Miss images: (image, seconds shown, weight - higher is picked more often)
LOSE_IMAGES = [
    ("incredible_stare.png", 2.0, 3),
    ("incredible_skull.png", 2.0, 1),
]

# Parry rewards: (voice line, image, seconds shown, weight)
PAIRS_WIN = [
    ("shiv_parry_01.mp3", "shiv_victory.png", 2.5, 1),
    ("shiv_parry_02.mp3", "shiv_victory.png", 2.5, 1),
    ("shiv_parry_03.mp3", "shiv_victory.png", 2.5, 1),
]

APP_DIR = os.path.dirname(os.path.abspath(sys.argv[0]))
LOG_FILE = os.path.join(APP_DIR, "ParryTrainer.log")


def log(msg: str):
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg.rstrip() + "\n")
    except OSError:
        pass


def _log_exception(exc_type, exc, tb):
    log("".join(traceback.format_exception(exc_type, exc, tb)))


sys.excepthook = _log_exception
threading.excepthook = lambda a: _log_exception(a.exc_type, a.exc_value, a.exc_traceback)

# Hard crashes (inside Tcl, SDL, etc.) skip Python's error handling entirely;
# faulthandler still writes every thread's stack to the log when that happens.
import faulthandler
try:
    _fault_file = open(LOG_FILE, "a", encoding="utf-8")
    faulthandler.enable(file=_fault_file, all_threads=True)
except OSError:
    pass


def resource_path(filename: str) -> str:
    if hasattr(sys, "_MEIPASS"):
        p = os.path.join(sys._MEIPASS, filename)
        if os.path.exists(p):
            return p
    return os.path.join(APP_DIR, filename)


def load_sound(filename: str) -> pygame.mixer.Sound:
    return pygame.mixer.Sound(resource_path(filename))


def load_image(filename: str) -> Image.Image:
    return Image.open(resource_path(filename)).convert("RGB")


class PressFApp:
    def __init__(self):
        self.running = True
        self.alert_active = False
        self.f_pressed = False
        self.tray_icon = None
        self.min_interval = MIN_INTERVAL
        self.max_interval = MAX_INTERVAL
        self._reset_timer = False
        self._key_hook = None
        self._live_images = set()   # keeps on-screen images alive until closed

        pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)
        pygame.mixer.set_num_channels(8)

        self.alerts = [([load_sound(f) for f in files], w) for files, w in ALERTS]
        self.lose_images = [(load_image(i), t, w) for i, t, w in LOSE_IMAGES]
        self.pairs_win = [(load_sound(s), load_image(i), t, w) for s, i, t, w in PAIRS_WIN]
        self.hit_sounds = [load_sound(f) for f in HIT_SOUNDS]
        self.hit_impact_sounds = [load_sound(f) for f in HIT_IMPACT_SOUNDS]
        self.success_sound = load_sound(SUCCESS_SOUND)

        # All tkinter work happens on this one thread. Creating a new tk.Tk()
        # on a fresh thread for every popup is what crashed Tcl before.
        self._ui_queue = queue.Queue()
        ready = threading.Event()
        self._ui_thread = threading.Thread(target=self._ui_main, args=(ready,), daemon=True)
        self._ui_thread.start()
        ready.wait()

        self.hotkey = "f"
        self._hook_key(self.hotkey)

    # ---------- UI thread ----------

    def _ui_main(self, ready: threading.Event):
        self.root = tk.Tk()
        self.root.withdraw()
        ready.set()
        self._poll_ui_queue()
        self.root.mainloop()

    def _poll_ui_queue(self):
        while True:
            try:
                fn = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            try:
                fn()
            except Exception:
                log(traceback.format_exc())
        if self.running:
            self.root.after(30, self._poll_ui_queue)

    def _ui(self, fn):
        """Run fn on the UI thread."""
        self._ui_queue.put(fn)

    # ---------- keyboard ----------

    def _hook_key(self, key: str):
        if self._key_hook is not None:
            keyboard.unhook(self._key_hook)
        # suppress=True lets _on_key decide: returning False swallows the key.
        self._key_hook = keyboard.on_press_key(key, self._on_key, suppress=True)

    def _on_key(self, _event):
        if self.alert_active:
            self.f_pressed = True
            return False   # it was a parry: don't type it into whatever has focus
        return True        # normal typing passes through untouched

    # ---------- alerts ----------

    def _alert_loop(self):
        while self.running:
            self._reset_timer = False
            delay = random.uniform(self.min_interval, self.max_interval)
            for _ in range(int(delay * 10)):
                if not self.running:
                    return
                if self._reset_timer:
                    break
                time.sleep(0.1)
            if self.running and not self._reset_timer:
                self._trigger_alert()

    def _trigger_alert(self):
        if self.alert_active:
            return
        alert_files = random.choices(self.alerts, weights=[a[1] for a in self.alerts])[0][0]
        sound = random.choice(alert_files)
        lose_img, lose_time, _ = random.choices(self.lose_images, weights=[p[2] for p in self.lose_images])[0]
        win = random.choices(self.pairs_win, weights=[p[3] for p in self.pairs_win])[0]

        self.f_pressed = False
        self.alert_active = True
        sound.play()

        def _wait():
            deadline = time.time() + RESPONSE_TIME
            while time.time() < deadline and self.running:
                if self.f_pressed:
                    self.success_sound.play()
                    break
                time.sleep(0.02)
            self.alert_active = False
            if not self.running:
                return
            log("Alert: parried" if self.f_pressed else "Alert: missed")
            if self.f_pressed:
                snd, img, show_time, _ = win
                snd.play()
            else:
                img, show_time = lose_img, lose_time
                random.choice(self.hit_sounds).play()
                random.choice(self.hit_impact_sounds).play()
            self._ui(lambda: self._show_overlay(img, show_time))

        threading.Thread(target=_wait, daemon=True).start()

    def _show_overlay(self, pil_img: Image.Image, show_time: float):
        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.attributes("-alpha", 0.0)
        win.configure(bg="black")
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        win.geometry(f"{sw}x{sh}+0+0")

        # Scale to fit the screen without stretching.
        scale = min(sw / pil_img.width, sh / pil_img.height)
        size = (max(1, round(pil_img.width * scale)), max(1, round(pil_img.height * scale)))
        tk_img = ImageTk.PhotoImage(pil_img.resize(size, Image.LANCZOS), master=win)
        self._live_images.add(tk_img)
        tk.Label(win, image=tk_img, bg="black", bd=0).pack(fill="both", expand=True)

        steps_in, steps_out = 15, 20
        delay_in = max(1, int(FADE_IN_TIME * 1000 / steps_in))
        delay_out = max(1, int(FADE_OUT_TIME * 1000 / steps_out))
        hold = max(0, int((show_time - FADE_IN_TIME - FADE_OUT_TIME) * 1000))

        def close():
            win.destroy()
            self._live_images.discard(tk_img)

        def fade_out(step=0):
            if step <= steps_out:
                win.attributes("-alpha", 1.0 - step / steps_out)
                win.after(delay_out, fade_out, step + 1)
            else:
                close()

        def fade_in(step=0):
            if step <= steps_in:
                win.attributes("-alpha", step / steps_in)
                win.after(delay_in, fade_in, step + 1)
            else:
                win.after(hold, fade_out)

        fade_in()

    # ---------- tray dialogs ----------

    def _test_alert(self, *_):
        threading.Thread(target=self._trigger_alert, daemon=True).start()

    def _change_key(self, *_):
        self._ui(self._show_key_dialog)

    def _show_key_dialog(self):
        win = tk.Toplevel(self.root)
        win.title("Change parry key")
        win.geometry("300x130")
        win.attributes("-topmost", True)
        win.resizable(False, False)
        tk.Label(win, text=f"Current parry key: [{self.hotkey.upper()}]",
                 font=("Arial", 12, "bold")).pack(pady=12)
        tk.Label(win, text="Press any button...", font=("Arial", 11)).pack()
        win.focus_force()

        def apply_key(new_key):
            if new_key:
                self.hotkey = new_key
                self._hook_key(new_key)
                if self.tray_icon:
                    self.tray_icon.update_menu()
            if win.winfo_exists():
                win.destroy()

        def read_key():
            key = keyboard.read_key(suppress=False)
            self._ui(lambda: apply_key(key))

        threading.Thread(target=read_key, daemon=True).start()

    def _change_interval(self, *_):
        self._ui(self._show_interval_dialog)

    def _show_interval_dialog(self):
        win = tk.Toplevel(self.root)
        win.title("Change melee sound interval")
        win.geometry("300x200")
        win.attributes("-topmost", True)
        win.resizable(False, False)

        tk.Label(win, text="MIN Interval (s):", font=("Arial", 11)).pack(pady=(16, 2))
        min_var = tk.StringVar(win, value=str(self.min_interval))
        tk.Entry(win, textvariable=min_var, font=("Arial", 11), justify="center", width=10).pack()
        tk.Label(win, text="MAX Interval (s):", font=("Arial", 11)).pack(pady=(12, 2))
        max_var = tk.StringVar(win, value=str(self.max_interval))
        tk.Entry(win, textvariable=max_var, font=("Arial", 11), justify="center", width=10).pack()
        status = tk.Label(win, text="", font=("Arial", 10), fg="red")
        status.pack(pady=4)

        def apply():
            try:
                new_min = float(min_var.get().replace(",", "."))
                new_max = float(max_var.get().replace(",", "."))
                if new_min <= 0 or new_max <= 0:
                    raise ValueError
            except ValueError:
                status.config(text="Input correct numbers!")
                return
            if new_min >= new_max:
                status.config(text="Min has to be less than Max!")
                return
            self.min_interval, self.max_interval = new_min, new_max
            self._reset_timer = True
            if self.tray_icon:
                self.tray_icon.update_menu()
            win.destroy()

        tk.Button(win, text="Apply", font=("Arial", 11), command=apply).pack(pady=6)
        win.focus_force()

    # ---------- tray ----------

    def _build_menu(self):
        return pystray.Menu(
            pystray.MenuItem(lambda item: f"Key: [{self.hotkey.upper()}]", None, enabled=False),
            pystray.MenuItem("Change key", self._change_key),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                lambda item: f"Melee sound interval: {self.min_interval:g}–{self.max_interval:g}s",
                None, enabled=False),
            pystray.MenuItem("Change melee sound interval", self._change_interval),
            pystray.MenuItem("Test alert now", self._test_alert),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", self._quit),
        )

    def _quit(self, *_):
        log("Quit chosen from tray menu")
        self.running = False
        if self.tray_icon:
            self.tray_icon.stop()

    def run(self):
        threading.Thread(target=self._alert_loop, daemon=True).start()
        self.tray_icon = pystray.Icon(
            "Parry Trainer", Image.open(resource_path("icon.ico")).convert("RGBA"),
            "Parry Trainer – working", menu=self._build_menu())
        self.tray_icon.run()
        log("Tray loop ended, exiting")

        # Tray closed: shut down cleanly, then exit without letting the
        # interpreter tear Tk down from the wrong thread.
        self.running = False
        keyboard.unhook_all()
        self._ui(self.root.quit)
        self._ui_thread.join(timeout=2)
        pygame.mixer.quit()
        os._exit(0)


if __name__ == "__main__":
    try:
        log(f"Started (pid {os.getpid()})")
        PressFApp().run()
    except Exception:
        log(traceback.format_exc())
        raise
