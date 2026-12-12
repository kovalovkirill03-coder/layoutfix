"""macOS: CGEventTap через pynput (чтение), CGEvent Unicode (ввод), Text Input Sources (раскладки).

Нужны разрешения: «Универсальный доступ» и «Мониторинг ввода» для терминала/приложения.
"""
import ctypes, os, subprocess
from ctypes import c_bool, c_char_p, c_int32, c_long, c_uint32, c_void_p

import Quartz

from core import *  # noqa: F401,F403
from core import log

CF = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
HIT = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/Carbon.framework/Carbon")
CF.CFStringGetCString.argtypes = [c_void_p, c_char_p, c_long, c_uint32]
CF.CFStringGetCString.restype = c_bool
CF.CFArrayGetCount.argtypes = [c_void_p]
CF.CFArrayGetCount.restype = c_long
CF.CFArrayGetValueAtIndex.argtypes = [c_void_p, c_long]
CF.CFArrayGetValueAtIndex.restype = c_void_p
CF.CFRelease.argtypes = [c_void_p]
HIT.TISCopyCurrentKeyboardInputSource.restype = c_void_p
HIT.TISGetInputSourceProperty.argtypes = [c_void_p, c_void_p]
HIT.TISGetInputSourceProperty.restype = c_void_p
HIT.TISCreateInputSourceList.argtypes = [c_void_p, c_bool]
HIT.TISCreateInputSourceList.restype = c_void_p
HIT.TISSelectInputSource.argtypes = [c_void_p]
HIT.TISSelectInputSource.restype = c_int32
kID = c_void_p.in_dll(HIT, "kTISPropertyInputSourceID").value

# ID источника ввода -> наша раскладка
IDS = {"US": "us", "ABC": "us", "British": "us", "USInternational-PC": "us", "British-PC": "us",
       "PolishPro": "pl", "Russian": "ru_mac", "RussianWin": "ru", "Ukrainian-PC": "ua", "Ukrainian": "ua"}

# kVK (виртуальные коды macOS) -> evdev
MAC = {0: KEY_A, 1: KEY_S, 2: KEY_D, 3: KEY_F, 4: KEY_H, 5: KEY_G, 6: KEY_Z, 7: KEY_X, 8: KEY_C, 9: KEY_V,
       11: KEY_B, 12: KEY_Q, 13: KEY_W, 14: KEY_E, 15: KEY_R, 16: KEY_Y, 17: KEY_T, 18: KEY_1, 19: KEY_2,
       20: KEY_3, 21: KEY_4, 22: KEY_6, 23: KEY_5, 24: KEY_EQUAL, 25: KEY_9, 26: KEY_7, 27: KEY_MINUS,
       28: KEY_8, 29: KEY_0, 30: KEY_RIGHTBRACE, 31: KEY_O, 32: KEY_U, 33: KEY_LEFTBRACE, 34: KEY_I,
       35: KEY_P, 36: KEY_ENTER, 37: KEY_L, 38: KEY_J, 39: KEY_APOSTROPHE, 40: KEY_K, 41: KEY_SEMICOLON,
       42: KEY_BACKSLASH, 43: KEY_COMMA, 44: KEY_SLASH, 45: KEY_N, 46: KEY_M, 47: KEY_DOT, 48: KEY_TAB,
       49: KEY_SPACE, 50: KEY_GRAVE, 51: KEY_BACKSPACE, 53: KEY_ESC, 76: KEY_KPENTER, 105: KEY_F13,
       115: KEY_HOME, 116: KEY_PAGEUP, 117: KEY_DELETE, 119: KEY_END, 121: KEY_PAGEDOWN, 123: KEY_LEFT,
       124: KEY_RIGHT, 125: KEY_DOWN, 126: KEY_UP}
# модификаторы: kVK -> (evdev, бит флага)
MODK = {56: (KEY_LEFTSHIFT, Quartz.kCGEventFlagMaskShift), 60: (KEY_RIGHTSHIFT, Quartz.kCGEventFlagMaskShift),
        59: (KEY_LEFTCTRL, Quartz.kCGEventFlagMaskControl), 62: (KEY_RIGHTCTRL, Quartz.kCGEventFlagMaskControl),
        58: (KEY_LEFTALT, Quartz.kCGEventFlagMaskAlternate), 61: (KEY_RIGHTALT, Quartz.kCGEventFlagMaskAlternate),
        55: (KEY_LEFTMETA, Quartz.kCGEventFlagMaskCommand), 54: (KEY_RIGHTMETA, Quartz.kCGEventFlagMaskCommand),
        57: (KEY_CAPSLOCK, Quartz.kCGEventFlagMaskAlphaShift)}


def _cfstr(ref):
    if not ref:
        return ""
    buf = ctypes.create_string_buffer(512)
    return buf.value.decode() if CF.CFStringGetCString(ref, buf, 512, 0x08000100) else ""


def _src_name(src):
    sid = _cfstr(HIT.TISGetInputSourceProperty(src, kID))
    if sid.startswith("com.apple.keylayout."):
        return IDS.get(sid[len("com.apple.keylayout."):])
    return None


class Backend:
    def __init__(self):
        self.pid = os.getpid()
        self._list = None
        self._kb = None

    def _sources(self):
        if self._list:
            CF.CFRelease(self._list)
        self._list = HIT.TISCreateInputSourceList(None, False)  # только включённые
        out = {}
        for i in range(CF.CFArrayGetCount(self._list)):
            src = CF.CFArrayGetValueAtIndex(self._list, i)
            name = _src_name(src)
            if name and name not in out:
                out[name] = src
        return out

    def layouts(self):
        return list(self._sources())

    def current(self):
        src = HIT.TISCopyCurrentKeyboardInputSource()
        try:
            return _src_name(src)
        finally:
            CF.CFRelease(src)

    def caps(self):
        fl = Quartz.CGEventSourceFlagsState(Quartz.kCGEventSourceStateCombinedSessionState)
        return bool(fl & Quartz.kCGEventFlagMaskAlphaShift)

    def switch(self, name):
        src = self._sources().get(name)
        if src:
            HIT.TISSelectInputSource(src)

    def _post(self, ev):
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)

    def replace(self, n_back, text):
        for _ in range(n_back):
            for down in (True, False):
                self._post(Quartz.CGEventCreateKeyboardEvent(None, 51, down))
        # печатаем Unicode-строку кусками (лимит ~20 символов на событие)
        for i in range(0, len(text), 16):
            chunk = text[i:i + 16]
            for down in (True, False):
                ev = Quartz.CGEventCreateKeyboardEvent(None, 0, down)
                Quartz.CGEventSetFlags(ev, 0)
                Quartz.CGEventKeyboardSetUnicodeString(ev, len(chunk.encode("utf-16-le")) // 2, chunk)
                self._post(ev)

    def active_app(self):
        try:
            from AppKit import NSWorkspace
            app = NSWorkspace.sharedWorkspace().frontmostApplication()
            return str(app.localizedName() or "")
        except Exception:
            return ""

    def notify(self, msg):
        subprocess.Popen(["osascript", "-e", f'display notification "{msg}" with title "layoutfix"'],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def start(self, put):
        from pynput import keyboard, mouse

        def intercept(etype, event):
            try:
                if Quartz.CGEventGetIntegerValueField(event, Quartz.kCGEventSourceUnixProcessID) == self.pid:
                    return event  # наш собственный ввод
                kc = Quartz.CGEventGetIntegerValueField(event, Quartz.kCGKeyboardEventKeycode)
                if etype == Quartz.kCGEventFlagsChanged:
                    if kc in MODK:
                        code, bit = MODK[kc]
                        pressed = bool(Quartz.CGEventGetFlags(event) & bit)
                        if code == KEY_CAPSLOCK:
                            put(("key", code, 1))
                        else:
                            put(("key", code, 1 if pressed else 0))
                elif etype in (Quartz.kCGEventKeyDown, Quartz.kCGEventKeyUp):
                    code = MAC.get(kc, KEY_OTHER)
                    if etype == Quartz.kCGEventKeyUp:
                        val = 0
                    else:
                        val = 2 if Quartz.CGEventGetIntegerValueField(event, Quartz.kCGKeyboardEventAutorepeat) else 1
                    put(("key", code, val))
            except Exception as e:
                log("intercept:", e)
            return event

        keyboard.Listener(darwin_intercept=intercept).start()
        mouse.Listener(on_click=lambda x, y, b, pressed, *a: pressed and put(("reset",))).start()
