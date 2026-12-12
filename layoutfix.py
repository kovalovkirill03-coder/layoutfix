#!/usr/bin/env python3
"""layoutfix — авто-исправление текста, набранного не в той раскладке (Hyprland/Wayland).

Слушает клавиатуры через evdev (группа input), на пробеле проверяет слово по словарям
en/pl/ru/uk; если слово набрано не в той раскладке — стирает его (wtype), печатает
правильный вариант и переключает раскладку (hyprctl).

  Backspace сразу после исправления — откат (слово запоминается в исключениях).
  Pause — вручную перевести последнее слово в другую раскладку.
  SIGUSR1 (layoutfix-toggle) — вкл/выкл.
"""
import json, math, os, re, select, signal, subprocess, sys, time
from collections import defaultdict

import evdev
from evdev import ecodes as E

HERE = os.path.dirname(os.path.realpath(__file__))
CFG_DIR = os.path.expanduser("~/.config/layoutfix")
IGNORE_FILE = os.path.join(CFG_DIR, "ignore.txt")
CONFIG_FILE = os.path.join(CFG_DIR, "config.json")

# ---------- раскладки: keycode -> (обычный, shift) ----------
ROWS = [
    ([E.KEY_GRAVE, E.KEY_1, E.KEY_2, E.KEY_3, E.KEY_4, E.KEY_5, E.KEY_6, E.KEY_7, E.KEY_8, E.KEY_9, E.KEY_0,
      E.KEY_MINUS, E.KEY_EQUAL],
     {"us": ("`1234567890-=", "~!@#$%^&*()_+"),
      "ru": ("ё1234567890-=", "Ё!\"№;%:?*()_+"),
      "ua": ("'1234567890-=", "₴!\"№;%:?*()_+")}),
    ([E.KEY_Q, E.KEY_W, E.KEY_E, E.KEY_R, E.KEY_T, E.KEY_Y, E.KEY_U, E.KEY_I, E.KEY_O, E.KEY_P,
      E.KEY_LEFTBRACE, E.KEY_RIGHTBRACE, E.KEY_BACKSLASH],
     {"us": ("qwertyuiop[]\\", "QWERTYUIOP{}|"),
      "ru": ("йцукенгшщзхъ\\", "ЙЦУКЕНГШЩЗХЪ/"),
      "ua": ("йцукенгшщзхїґ", "ЙЦУКЕНГШЩЗХЇҐ")}),
    ([E.KEY_A, E.KEY_S, E.KEY_D, E.KEY_F, E.KEY_G, E.KEY_H, E.KEY_J, E.KEY_K, E.KEY_L,
      E.KEY_SEMICOLON, E.KEY_APOSTROPHE],
     {"us": ("asdfghjkl;'", "ASDFGHJKL:\""),
      "ru": ("фывапролджэ", "ФЫВАПРОЛДЖЭ"),
      "ua": ("фівапролджє", "ФІВАПРОЛДЖЄ")}),
    ([E.KEY_Z, E.KEY_X, E.KEY_C, E.KEY_V, E.KEY_B, E.KEY_N, E.KEY_M, E.KEY_COMMA, E.KEY_DOT, E.KEY_SLASH],
     {"us": ("zxcvbnm,./", "ZXCVBNM<>?"),
      "ru": ("ячсмитьбю.", "ЯЧСМИТЬБЮ,"),
      "ua": ("ячсмитьбю.", "ЯЧСМИТЬБЮ,")}),
]
KEYMAP = {"us": {}, "ru": {}, "ua": {}}
for codes, lay in ROWS:
    for lname, (lo, up) in lay.items():
        for i, c in enumerate(codes):
            KEYMAP[lname][c] = (lo[i], up[i])
KEYMAP["pl"] = KEYMAP["us"]  # polish programmers: та же латиница

# индексы раскладок в hyprland (kb_layout = us,ru,pl,ua) — читаются при старте
LAYOUT_LANGS = {"us": ("en", "pl"), "pl": ("pl", "en"), "ru": ("ru", "uk"), "ua": ("uk", "ru")}
LATIN = ("us", "pl")
CYR = ("ru", "ua")
BREAK_KEYS = {E.KEY_ENTER, E.KEY_KPENTER, E.KEY_TAB, E.KEY_ESC, E.KEY_UP, E.KEY_DOWN, E.KEY_LEFT,
              E.KEY_RIGHT, E.KEY_HOME, E.KEY_END, E.KEY_PAGEUP, E.KEY_PAGEDOWN, E.KEY_DELETE, E.KEY_INSERT}
MODS = {E.KEY_LEFTCTRL, E.KEY_RIGHTCTRL, E.KEY_LEFTALT, E.KEY_RIGHTALT, E.KEY_LEFTMETA, E.KEY_RIGHTMETA}
SHIFTS = {E.KEY_LEFTSHIFT, E.KEY_RIGHTSHIFT}


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# ---------- словари и модель ----------
def norm(w):
    return w.lower().replace("ё", "е").replace("ʼ", "'").replace("’", "'")


class Lang:
    def __init__(self, path):
        self.rank = {}
        self.tri = defaultdict(float)
        self.bi = defaultdict(float)
        with open(path, encoding="utf-8") as f:
            for i, line in enumerate(f):
                parts = line.split()
                if not parts:
                    continue
                w = norm(parts[0])
                if w not in self.rank:
                    self.rank[w] = i
                if i < 30000 and w.replace("'", "").replace("-", "").isalpha():
                    wt = 1.0 / math.log(i + 3)
                    s = "^^" + w + "$"
                    for j in range(len(s) - 2):
                        self.tri[s[j:j + 3]] += wt
                        self.bi[s[j:j + 2]] += wt
        self.V = len(set(c for k in self.tri for c in k)) + 1

    def known(self, w, top=50000):
        r = self.rank.get(norm(w))
        return r is not None and r < top

    def score(self, w):
        """средний log P на символ (char-trigram, сглаживание)."""
        s = "^^" + norm(w) + "$"
        tot = 0.0
        for j in range(len(s) - 2):
            tot += math.log((self.tri.get(s[j:j + 3], 0) + 0.01) / (self.bi.get(s[j:j + 2], 0) + 0.01 * self.V))
        return tot / (len(s) - 2)


def core(s):
    """слово без пунктуации по краям; None если внутри не-буквы."""
    m = re.match(r"^[^\w']*(.*?)[^\w]*$", s, re.S)
    c = m.group(1).strip("'") if m else ""
    if not c or not re.fullmatch(r"[^\W\d_]+(?:['\-][^\W\d_]+)*", c):
        return None
    return c


class Brain:
    def __init__(self, ignore=()):
        d = os.path.join(HERE, "dicts")
        self.L = {l: Lang(os.path.join(d, l + ".txt")) for l in ("en", "pl", "ru", "uk")}
        self.ignore = set(ignore)
        self.pref = {True: "ru", False: "us"}  # предпочитаемая кириллица/латиница

    def render(self, keys, layout):
        km = KEYMAP[layout]
        out = []
        for code, shift, caps in keys:
            lo, up = km[code]
            if lo.isalpha():
                out.append(up if shift ^ caps else lo)
            else:
                out.append(up if shift else lo)
        return "".join(out)

    def valid(self, w, langs, top=50000):
        return any(self.L[l].known(w, top) for l in langs)

    def best_score(self, w, langs):
        return max(self.L[l].score(w) for l in langs)

    def decide(self, keys, cur):
        """-> (новый_текст, новая_раскладка) или None."""
        text = self.render(keys, cur)
        c_cur = core(text)
        if not c_cur:
            # в текущей раскладке это не слово (напр. 'ghbdtn/' -> ok, но '[jhjij' -> не слово)
            pass
        elif norm(c_cur) in self.ignore:
            return None
        alts = CYR if cur in LATIN else ("us", "pl")
        best = None
        for alt in alts:
            t = self.render(keys, alt)
            c = core(t)
            if not c or norm(c) in self.ignore:
                continue
            n = len(c)
            langs = LAYOUT_LANGS[alt][:1]
            cur_langs = LAYOUT_LANGS[cur]
            cur_rank = min(self.L[l].rank.get(norm(c_cur), 10 ** 9) for l in cur_langs) if c_cur else 10 ** 9
            if n > 2 and cur_rank < 50000:
                continue
            # обрезанная по краям «пунктуация» в alt должна быть не-буквой и в текущей раскладке
            i0 = t.find(c)
            if any(text[j].isalpha() for j in list(range(i0)) + list(range(i0 + n, len(t)))):
                continue
            ok = False
            alt_rank = min((self.L[l].rank.get(norm(c), 10 ** 9) for l in langs))
            if n == 1:
                ok = False
            elif n == 2:
                ok = alt_rank < 1500 and alt_rank * 20 < cur_rank
            elif alt_rank < 50000:
                ok = True
            elif n >= 5 and c_cur:
                # неизвестно обоим словарям — сравниваем вероятности букв
                sa = self.best_score(c, langs)
                sc = self.best_score(c_cur, cur_langs)
                ok = sa - sc > 2.0 and sc < -4.5
            elif n >= 4 and not c_cur:
                ok = self.best_score(c, langs) > -3.2
            if ok:
                score = -alt_rank if alt == self.pref.get(alt in CYR, alt) else -10 ** 8 - alt_rank
                if best is None or score > best[0]:
                    best = (score, t, alt)
        if best:
            return best[1], best[2]
        return None

    def decide_short(self, keys, cur, target):
        """короткое слово (1–3 буквы) перед исправленным словом."""
        text = self.render(keys, cur)
        c_cur = core(text)
        t = self.render(keys, target)
        c = core(t)
        if not c or len(c) > 3 or norm(c) in self.ignore:
            return None
        if c_cur and self.valid(c_cur, LAYOUT_LANGS[cur][:1], 300):
            return None
        if self.valid(c, LAYOUT_LANGS[target][:1], 3000):
            return t
        return None


# ---------- окружение ----------
def hypr(*args):
    return subprocess.run(["hyprctl", *args], capture_output=True, text=True).stdout


def hypr_layouts():
    d = json.loads(hypr("devices", "-j"))
    kb = next((k for k in d["keyboards"] if k.get("main")), d["keyboards"][0])
    names = [x.strip() for x in kb["layout"].split(",")]
    return names, kb.get("active_layout_index", 0)


def active_class():
    try:
        return (json.loads(hypr("activewindow", "-j")) or {}).get("class", "")
    except Exception:
        return ""


def wtype_replace(n_back, text):
    args = ["wtype"]
    for _ in range(n_back):
        args += ["-k", "BackSpace"]
    if text:
        args += ["--", text]
    subprocess.run(args)


def notify(msg):
    subprocess.Popen(["notify-send", "-a", "layoutfix", "-t", "1500", "layoutfix", msg],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ---------- демон ----------
class Daemon:
    def __init__(self):
        os.makedirs(CFG_DIR, exist_ok=True)
        self.cfg = {"exclude_classes": ["keepassxc", "org.keepassxc.KeePassXC"], "notify": False,
                    "autoswitch": True}
        if os.path.exists(CONFIG_FILE):
            self.cfg.update(json.load(open(CONFIG_FILE)))
        else:
            json.dump(self.cfg, open(CONFIG_FILE, "w"), indent=2)
        ign = []
        if os.path.exists(IGNORE_FILE):
            ign = [norm(x.strip()) for x in open(IGNORE_FILE, encoding="utf-8") if x.strip()]
        log("загрузка словарей…")
        self.brain = Brain(ign)
        self.names, _ = hypr_layouts()
        log("раскладки:", self.names)
        self.enabled = True
        self.buf = []          # [(code, shift, caps)]
        self.prev = None       # (keys, layout_at_type) предыдущее слово, отделённое одним пробелом
        self.last_fix = None   # (orig_text, new_text, orig_layout_idx) для отката
        self.last_word = None  # (keys, typed_len) для ручного Pause
        self.shift = set()
        self.mods = set()
        self.caps = False
        signal.signal(signal.SIGUSR1, self.toggle)
        self.devs = {}
        self.rescan()

    def toggle(self, *_):
        self.enabled = not self.enabled
        self.reset()
        log("включено" if self.enabled else "выключено")
        notify("включено" if self.enabled else "выключено")

    def rescan(self):
        for path in evdev.list_devices():
            if path in self.devs:
                continue
            try:
                d = evdev.InputDevice(path)
            except OSError:
                continue
            if d.name.startswith("wtype") or "virtual" in d.name.lower():
                d.close(); continue
            caps = d.capabilities().get(E.EV_KEY, [])
            if E.KEY_A in caps and E.KEY_SPACE in caps or E.BTN_LEFT in caps:
                self.devs[path] = d
            else:
                d.close()

    def reset(self):
        self.buf = []
        self.prev = None
        self.last_fix = None

    def cur_layout(self):
        _, idx = hypr_layouts()
        return self.names[idx] if idx < len(self.names) else "us", idx

    def switch_to(self, name):
        if self.cfg.get("autoswitch", True) and name in self.names:
            hypr("switchxkblayout", "all", str(self.names.index(name)))

    def save_ignore(self, w):
        w = norm(w)
        self.brain.ignore.add(w)
        with open(IGNORE_FILE, "a", encoding="utf-8") as f:
            f.write(w + "\n")

    def on_word_end(self):
        """пробел только что напечатан; self.buf — слово."""
        keys = self.buf
        self.buf = []
        self.last_fix = None
        if not keys:
            self.prev = None
            return
        cur, idx = self.cur_layout()
        if cur not in KEYMAP:
            self.prev = None
            return
        self.last_word = (keys, cur)
        self.brain.pref[cur in CYR] = cur
        cls = active_class()
        if any(cls.lower() == x.lower() for x in self.cfg["exclude_classes"]):
            self.prev = (keys, cur)
            return
        res = self.brain.decide(keys, cur)
        if not res:
            self.prev = (keys, cur)
            return
        new, alt = res
        orig = self.brain.render(keys, cur)
        back = len(orig) + 1
        new_full = new + " "
        orig_full = orig + " "
        # короткое слово перед ним («z nt,z» -> «я тебя»)
        if self.prev and self.prev[1] == cur:
            short = self.brain.decide_short(self.prev[0], cur, alt)
            if short:
                p_orig = self.brain.render(self.prev[0], cur)
                back += len(p_orig) + 1
                new_full = short + " " + new_full
                orig_full = p_orig + " " + orig_full
        wtype_replace(back, new_full)
        self.switch_to(alt)
        log(f"{orig_full.strip()!r} -> {new_full.strip()!r} [{cur}->{alt}]")
        if self.cfg.get("notify"):
            notify(f"{orig_full.strip()} → {new_full.strip()}")
        self.last_fix = (orig_full, new_full, cur)
        self.prev = None

    def undo(self):
        orig_full, new_full, layout = self.last_fix
        self.last_fix = None
        # backspace пользователя уже стёр пробел
        wtype_replace(len(new_full) - 1, orig_full)
        self.switch_to(layout)
        for w in orig_full.split():
            c = core(w)
            if c:
                self.save_ignore(c)
        log(f"откат: {new_full.strip()!r} -> {orig_full.strip()!r}")

    def manual(self):
        """Pause: перевести текущее/последнее слово в другую раскладку."""
        cur, _ = self.cur_layout()
        if self.last_fix and not self.buf:
            o, n, l = self.last_fix
            self.last_fix = None
            wtype_replace(len(n), o)
            self.switch_to(l)
            return
        if self.buf:
            keys, trail = self.buf, 0
        elif self.last_word:
            keys, trail = self.last_word[0], 1
            cur = self.last_word[1]
        else:
            return
        alt = "ru" if cur in LATIN else "us"
        if alt == "ru" and "ua" in self.names and self.names.index("ua") >= 0:
            t_ru, t_ua = self.brain.render(keys, "ru"), self.brain.render(keys, "ua")
            c = core(t_ua)
            if c and self.brain.valid(c, ("uk",)) and not self.brain.valid(core(t_ru) or "", ("ru",)):
                alt = "ua"
        orig = self.brain.render(keys, cur)
        new = self.brain.render(keys, alt)
        wtype_replace(len(orig) + trail, new + (" " if trail else ""))
        self.switch_to(alt)
        self.last_word = (keys, alt)
        self.buf = keys if not trail else []
        log(f"вручную: {orig!r} -> {new!r}")

    def on_key(self, code, val):
        if code in SHIFTS:
            (self.shift.add if val else self.shift.discard)(code)
            return
        if code in MODS:
            if val == 1:
                self.mods.add(code)
                if code in (E.KEY_LEFTALT, E.KEY_RIGHTALT) and self.shift or self.mods - {E.KEY_LEFTALT, E.KEY_RIGHTALT}:
                    pass
            elif val == 0:
                self.mods.discard(code)
            # любой модификатор (Ctrl/Alt/Super, в т.ч. Alt+Shift) — сбрасываем слово
            self.buf = []
            self.prev = None
            self.last_fix = None
            return
        if val == 0:
            return
        if code == E.KEY_CAPSLOCK:
            if val == 1:
                self.caps = not self.caps
            return
        if not self.enabled:
            return
        if self.mods:
            self.reset()
            return
        if code == E.KEY_PAUSE:
            if val == 1:
                self.manual()
            return
        if code == E.KEY_BACKSPACE:
            if self.last_fix and not self.buf:
                self.undo()
                return
            self.last_fix = None
            if self.buf:
                self.buf.pop()
            else:
                self.prev = None
                self.last_word = None
            return
        if code == E.KEY_SPACE:
            self.on_word_end()
            return
        if code in KEYMAP["us"]:
            if self.last_fix:
                self.last_fix = None
            self.buf.append((code, bool(self.shift), self.caps))
            if len(self.buf) > 40:
                self.reset()
            return
        if code in BREAK_KEYS or code >= E.BTN_MISC:
            self.reset()
            self.last_word = None
            return
        self.reset()

    def run(self):
        log("готово")
        last_scan = time.time()
        while True:
            if time.time() - last_scan > 5:
                self.rescan(); last_scan = time.time()
            try:
                r, _, _ = select.select(list(self.devs.values()), [], [], 5)
            except InterruptedError:
                continue
            for d in r:
                try:
                    for ev in d.read():
                        if ev.type == E.EV_KEY:
                            try:
                                self.on_key(ev.code, ev.value)
                            except Exception as e:
                                log("ошибка:", repr(e))
                except OSError:
                    self.devs.pop(d.path, None)
                    try: d.close()
                    except Exception: pass


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "test":
        b = Brain()
        import itertools
        inv = {}
        for lay in ("us", "ru", "ua"):
            inv[lay] = {}
            for code, (lo, up) in KEYMAP[lay].items():
                inv[lay][lo] = (code, False)
                inv[lay][up] = (code, True)
        for line in sys.argv[2:]:
            lay, word = line.split(":", 1)
            keys = [(inv[lay][ch][0], inv[lay][ch][1], False) for ch in word]
            print(f"{lay}:{word!r:20} -> {b.decide(keys, lay)}")
        sys.exit()
    Daemon().run()
