"""Windows: низкоуровневый хук (pynput), SendInput (ввод Unicode), WM_INPUTLANGCHANGEREQUEST (раскладки)."""
import ctypes, os, subprocess, threading
from ctypes import wintypes as W

from core import *  # noqa: F401,F403  (KEY_* константы)
from core import CHAR_KEYS, log

u32 = ctypes.WinDLL("user32", use_last_error=True)
k32 = ctypes.WinDLL("kernel32", use_last_error=True)

ULONG_PTR = ctypes.c_size_t


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", W.WORD), ("wScan", W.WORD), ("dwFlags", W.DWORD), ("time", W.DWORD),
                ("dwExtraInfo", ULONG_PTR)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", W.LONG), ("dy", W.LONG), ("mouseData", W.DWORD), ("dwFlags", W.DWORD),
                ("time", W.DWORD), ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", W.DWORD), ("wParamL", W.WORD), ("wParamH", W.WORD)]


class _U(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", W.DWORD), ("u", _U)]


INPUT_KEYBOARD, KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 1, 0x2, 0x4
LLKHF_EXTENDED, LLKHF_INJECTED = 0x01, 0x10
WM_INPUTLANGCHANGEREQUEST = 0x0050

u32.SendInput.argtypes = [W.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
u32.GetForegroundWindow.restype = W.HWND
u32.GetWindowThreadProcessId.argtypes = [W.HWND, ctypes.POINTER(W.DWORD)]
u32.GetWindowThreadProcessId.restype = W.DWORD
u32.GetKeyboardLayout.argtypes = [W.DWORD]
u32.GetKeyboardLayout.restype = ctypes.c_void_p
u32.GetKeyboardLayoutList.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)]
u32.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
u32.GetKeyState.argtypes = [ctypes.c_int]
u32.GetKeyState.restype = ctypes.c_short

# основной язык LANGID -> наша раскладка
PRIMARY = {0x09: "us", 0x19: "ru", 0x22: "ua", 0x15: "pl"}

VK = {0x08: KEY_BACKSPACE, 0x09: KEY_TAB, 0x0D: KEY_ENTER, 0x13: KEY_PAUSE, 0x14: KEY_CAPSLOCK,
      0x1B: KEY_ESC, 0x20: KEY_SPACE, 0x21: KEY_PAGEUP, 0x22: KEY_PAGEDOWN, 0x23: KEY_END, 0x24: KEY_HOME,
      0x25: KEY_LEFT, 0x26: KEY_UP, 0x27: KEY_RIGHT, 0x28: KEY_DOWN, 0x2D: KEY_INSERT, 0x2E: KEY_DELETE,
      0x10: KEY_LEFTSHIFT, 0xA0: KEY_LEFTSHIFT, 0xA1: KEY_RIGHTSHIFT,
      0x11: KEY_LEFTCTRL, 0xA2: KEY_LEFTCTRL, 0xA3: KEY_RIGHTCTRL,
      0x12: KEY_LEFTALT, 0xA4: KEY_LEFTALT, 0xA5: KEY_RIGHTALT,
      0x5B: KEY_LEFTMETA, 0x5C: KEY_RIGHTMETA, 0x7C: KEY_F13}


def _hkl_name(hkl):
    return PRIMARY.get((hkl or 0) & 0x3FF)


class Backend:
    def __init__(self):
        self.down = set()

    def _hkls(self):
        n = u32.GetKeyboardLayoutList(0, None)
        arr = (ctypes.c_void_p * n)()
        u32.GetKeyboardLayoutList(n, arr)
        out = {}
        for h in arr:
            name = _hkl_name(h)
            if name and name not in out:
                out[name] = h
        return out

    def layouts(self):
        return list(self._hkls())

    def current(self):
        hwnd = u32.GetForegroundWindow()
        tid = u32.GetWindowThreadProcessId(hwnd, None)
        return _hkl_name(u32.GetKeyboardLayout(tid))

    def caps(self):
        return bool(u32.GetKeyState(0x14) & 1)

    def switch(self, name):
        h = self._hkls().get(name)
        if h:
            u32.PostMessageW(u32.GetForegroundWindow(), WM_INPUTLANGCHANGEREQUEST, 0, h)

    def replace(self, n_back, text):
        ev = []
        for _ in range(n_back):
            for fl in (0, KEYEVENTF_KEYUP):
                ev.append(INPUT(INPUT_KEYBOARD, _U(ki=KEYBDINPUT(0x08, 0, fl, 0, 0))))
        data = text.encode("utf-16-le")
        for i in range(0, len(data), 2):
            unit = int.from_bytes(data[i:i + 2], "little")
            for fl in (KEYEVENTF_UNICODE, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP):
                ev.append(INPUT(INPUT_KEYBOARD, _U(ki=KEYBDINPUT(0, unit, fl, 0, 0))))
        if ev:
            arr = (INPUT * len(ev))(*ev)
            u32.SendInput(len(ev), arr, ctypes.sizeof(INPUT))

    def active_app(self):
        pid = W.DWORD()
        u32.GetWindowThreadProcessId(u32.GetForegroundWindow(), ctypes.byref(pid))
        h = k32.OpenProcess(0x1000, False, pid.value)
        if not h:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(520)
            size = W.DWORD(520)
            if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                return os.path.basename(buf.value)
            return ""
        finally:
            k32.CloseHandle(h)

    def notify(self, msg):
        icon = getattr(self, "tray", None)
        if icon is not None:
            try:
                icon.notify(msg, "layoutfix")
            except Exception:
                pass

    def start(self, put):
        from pynput import keyboard, mouse

        def kfilter(msg, data):
            if data.flags & LLKHF_INJECTED:
                return True
            vk = data.vkCode
            if vk in VK:
                code = VK[vk]
            elif not (data.flags & LLKHF_EXTENDED) and data.scanCode in CHAR_KEYS:
                code = data.scanCode
            else:
                code = KEY_OTHER
            if msg in (0x100, 0x104):
                val = 2 if vk in self.down else 1
                self.down.add(vk)
            else:
                val = 0
                self.down.discard(vk)
            put(("key", code, val))
            return True

        keyboard.Listener(win32_event_filter=kfilter).start()
        mouse.Listener(on_click=lambda x, y, b, pressed, *a: pressed and put(("reset",))).start()


def run_tray(engine, put, quit_cb):
    """иконка в трее: вкл/выкл, открыть настройки, выход."""
    try:
        import pystray
        from PIL import Image, ImageDraw, ImageFont
    except Exception as e:
        log("трей недоступен:", e)
        return None

    def img(on):
        im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((2, 2, 62, 62), 12, fill=(46, 125, 50) if on else (120, 120, 120))
        try:
            font = ImageFont.load_default(size=30)
        except Exception:
            font = None
        d.text((9, 14), "Aб", fill="white", font=font)
        return im

    def toggle(icon, item):
        put(("toggle",))

    def settings(icon, item):
        subprocess.Popen(["explorer", engine.dir])

    icon = pystray.Icon("layoutfix", img(True), "layoutfix", menu=pystray.Menu(
        pystray.MenuItem("Включено", toggle, checked=lambda item: engine.enabled),
        pystray.MenuItem("Настройки (папка)", settings),
        pystray.MenuItem("Выход", lambda icon, item: (icon.stop(), quit_cb()))))

    def on_toggle(enabled):
        icon.icon = img(enabled)
        icon.update_menu()
    engine.on_toggle = on_toggle
    threading.Thread(target=icon.run, daemon=True).start()
    return icon
