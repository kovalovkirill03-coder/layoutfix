"""Linux / Hyprland: evdev (чтение клавиш), wtype (ввод), hyprctl (раскладки)."""
import json, select, subprocess, threading, time

import evdev
from evdev import ecodes as E

from core import CHAR_KEYS, KEY_OTHER, log

KNOWN = {E.KEY_BACKSPACE, E.KEY_SPACE, E.KEY_ENTER, E.KEY_KPENTER, E.KEY_TAB, E.KEY_ESC, E.KEY_UP, E.KEY_DOWN,
         E.KEY_LEFT, E.KEY_RIGHT, E.KEY_HOME, E.KEY_END, E.KEY_PAGEUP, E.KEY_PAGEDOWN, E.KEY_DELETE,
         E.KEY_INSERT, E.KEY_CAPSLOCK, E.KEY_PAUSE, E.KEY_F13, E.KEY_LEFTSHIFT, E.KEY_RIGHTSHIFT,
         E.KEY_LEFTCTRL, E.KEY_RIGHTCTRL, E.KEY_LEFTALT, E.KEY_RIGHTALT, E.KEY_LEFTMETA, E.KEY_RIGHTMETA} | CHAR_KEYS


def hypr(*args):
    return subprocess.run(["hyprctl", *args], capture_output=True, text=True).stdout


class Backend:
    def __init__(self):
        self.devs = {}

    def _kb(self):
        d = json.loads(hypr("devices", "-j"))
        return next((k for k in d["keyboards"] if k.get("main")), d["keyboards"][0])

    def layouts(self):
        return [x.strip() for x in self._kb()["layout"].split(",")]

    def current(self):
        kb = self._kb()
        names = [x.strip() for x in kb["layout"].split(",")]
        i = kb.get("active_layout_index", 0)
        return names[i] if 0 <= i < len(names) else None

    def caps(self):
        return None  # отслеживаем сами по нажатиям

    def switch(self, name):
        names = self.layouts()
        if name in names:
            hypr("switchxkblayout", "all", str(names.index(name)))

    def replace(self, n_back, text):
        args = ["wtype"]
        for _ in range(n_back):
            args += ["-k", "BackSpace"]
        if text:
            args += ["--", text]
        subprocess.run(args)

    def active_app(self):
        try:
            return (json.loads(hypr("activewindow", "-j")) or {}).get("class", "")
        except Exception:
            return ""

    def notify(self, msg):
        subprocess.Popen(["notify-send", "-a", "layoutfix", "-t", "1500", "layoutfix", msg],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # --- чтение клавиатур ---
    def _rescan(self):
        for path in evdev.list_devices():
            if path in self.devs:
                continue
            try:
                d = evdev.InputDevice(path)
            except OSError:
                continue
            if d.name.startswith("wtype") or "virtual" in d.name.lower():
                d.close()
                continue
            caps = d.capabilities().get(E.EV_KEY, [])
            if (E.KEY_A in caps and E.KEY_SPACE in caps) or E.BTN_LEFT in caps:
                self.devs[path] = d
            else:
                d.close()

    def _loop(self, put):
        last = 0
        while True:
            if time.time() - last > 5:
                self._rescan()
                last = time.time()
            try:
                r, _, _ = select.select(list(self.devs.values()), [], [], 5)
            except (InterruptedError, ValueError):
                continue
            for d in r:
                try:
                    for ev in d.read():
                        if ev.type != E.EV_KEY:
                            continue
                        if ev.code >= E.BTN_MISC:
                            if ev.value == 1:
                                put(("reset",))
                            continue
                        put(("key", ev.code if ev.code in KNOWN else KEY_OTHER, ev.value))
                except OSError:
                    self.devs.pop(d.path, None)
                    try:
                        d.close()
                    except Exception:
                        pass

    def start(self, put):
        self._rescan()
        log("устройств ввода:", len(self.devs))
        threading.Thread(target=self._loop, args=(put,), daemon=True).start()
