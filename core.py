"""Платформонезависимая часть layoutfix: раскладки, словари, логика исправления.

Коды клавиш — в нумерации Linux evdev (= PC scan codes set 1 для основного блока).
"""
import json, math, os, re, sys, time
from collections import defaultdict

# ---------- коды клавиш (evdev) ----------
KEY_ESC, KEY_MINUS, KEY_EQUAL, KEY_BACKSPACE, KEY_TAB = 1, 12, 13, 14, 15
KEY_1, KEY_2, KEY_3, KEY_4, KEY_5, KEY_6, KEY_7, KEY_8, KEY_9, KEY_0 = range(2, 12)
(KEY_Q, KEY_W, KEY_E, KEY_R, KEY_T, KEY_Y, KEY_U, KEY_I, KEY_O, KEY_P,
 KEY_LEFTBRACE, KEY_RIGHTBRACE, KEY_ENTER, KEY_LEFTCTRL) = range(16, 30)
(KEY_A, KEY_S, KEY_D, KEY_F, KEY_G, KEY_H, KEY_J, KEY_K, KEY_L,
 KEY_SEMICOLON, KEY_APOSTROPHE, KEY_GRAVE, KEY_LEFTSHIFT, KEY_BACKSLASH) = range(30, 44)
(KEY_Z, KEY_X, KEY_C, KEY_V, KEY_B, KEY_N, KEY_M, KEY_COMMA, KEY_DOT, KEY_SLASH,
 KEY_RIGHTSHIFT) = range(44, 55)
KEY_LEFTALT, KEY_SPACE, KEY_CAPSLOCK = 56, 57, 58
KEY_102ND, KEY_KPENTER, KEY_RIGHTCTRL, KEY_RIGHTALT = 86, 96, 97, 100
KEY_HOME, KEY_UP, KEY_PAGEUP, KEY_LEFT, KEY_RIGHT, KEY_END, KEY_DOWN, KEY_PAGEDOWN, KEY_INSERT, KEY_DELETE = range(102, 112)
KEY_PAUSE, KEY_LEFTMETA, KEY_RIGHTMETA, KEY_F13 = 119, 125, 126, 183
KEY_OTHER = 0x2FF  # любая прочая клавиша (сброс слова)

ROWS = [
    ([KEY_GRAVE, KEY_1, KEY_2, KEY_3, KEY_4, KEY_5, KEY_6, KEY_7, KEY_8, KEY_9, KEY_0, KEY_MINUS, KEY_EQUAL],
     {"us": ("`1234567890-=", "~!@#$%^&*()_+"),
      "ru": ("ё1234567890-=", "Ё!\"№;%:?*()_+"),
      "ru_mac": ("]1234567890-=", "[!\"№%:,.;()_+"),
      "ua": ("'1234567890-=", "₴!\"№;%:?*()_+")}),
    ([KEY_Q, KEY_W, KEY_E, KEY_R, KEY_T, KEY_Y, KEY_U, KEY_I, KEY_O, KEY_P,
      KEY_LEFTBRACE, KEY_RIGHTBRACE, KEY_BACKSLASH],
     {"us": ("qwertyuiop[]\\", "QWERTYUIOP{}|"),
      "ru": ("йцукенгшщзхъ\\", "ЙЦУКЕНГШЩЗХЪ/"),
      "ru_mac": ("йцукенгшщзхъё", "ЙЦУКЕНГШЩЗХЪЁ"),
      "ua": ("йцукенгшщзхїґ", "ЙЦУКЕНГШЩЗХЇҐ")}),
    ([KEY_A, KEY_S, KEY_D, KEY_F, KEY_G, KEY_H, KEY_J, KEY_K, KEY_L, KEY_SEMICOLON, KEY_APOSTROPHE],
     {"us": ("asdfghjkl;'", "ASDFGHJKL:\""),
      "ru": ("фывапролджэ", "ФЫВАПРОЛДЖЭ"),
      "ru_mac": ("фывапролджэ", "ФЫВАПРОЛДЖЭ"),
      "ua": ("фівапролджє", "ФІВАПРОЛДЖЄ")}),
    ([KEY_Z, KEY_X, KEY_C, KEY_V, KEY_B, KEY_N, KEY_M, KEY_COMMA, KEY_DOT, KEY_SLASH],
     {"us": ("zxcvbnm,./", "ZXCVBNM<>?"),
      "ru": ("ячсмитьбю.", "ЯЧСМИТЬБЮ,"),
      "ru_mac": ("ячсмитьбю/", "ЯЧСМИТЬБЮ?"),
      "ua": ("ячсмитьбю.", "ЯЧСМИТЬБЮ,")}),
]
KEYMAP = {}
for _codes, _lay in ROWS:
    for _name, (_lo, _up) in _lay.items():
        for _i, _c in enumerate(_codes):
            KEYMAP.setdefault(_name, {})[_c] = (_lo[_i], _up[_i])
KEYMAP["pl"] = KEYMAP["us"]  # Polish (programmers) — та же латиница
CHAR_KEYS = set(KEYMAP["us"])

LANGS = {"us": ("en", "pl"), "pl": ("pl", "en"), "ru": ("ru", "uk"), "ru_mac": ("ru", "uk"),
         "ua": ("uk", "ru")}
SCRIPT = {"us": "lat", "pl": "lat", "ru": "cyr", "ru_mac": "cyr", "ua": "cyr"}
BREAK_KEYS = {KEY_ENTER, KEY_KPENTER, KEY_TAB, KEY_ESC, KEY_UP, KEY_DOWN, KEY_LEFT, KEY_RIGHT, KEY_HOME,
              KEY_END, KEY_PAGEUP, KEY_PAGEDOWN, KEY_DELETE, KEY_INSERT, KEY_OTHER}
ALTS = {KEY_LEFTALT, KEY_RIGHTALT}
MODS = {KEY_LEFTCTRL, KEY_RIGHTCTRL, KEY_LEFTMETA, KEY_RIGHTMETA} | ALTS
SHIFTS = {KEY_LEFTSHIFT, KEY_RIGHTSHIFT}

BASE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.realpath(__file__)))


def config_dir():
    if sys.platform == "win32":
        return os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "layoutfix")
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support/layoutfix")
    return os.path.expanduser("~/.config/layoutfix")


def log(*a):
    try:
        print(time.strftime("%H:%M:%S"), *a, flush=True)
    except Exception:
        pass


# ---------- словари ----------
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
        d = os.path.join(BASE, "dicts")
        self.L = {l: Lang(os.path.join(d, l + ".txt")) for l in ("en", "pl", "ru", "uk")}
        self.ignore = set(ignore)
        self.pref = {"cyr": "ru", "lat": "us"}  # последняя использованная раскладка каждого алфавита

    @staticmethod
    def render(keys, layout):
        km = KEYMAP[layout]
        out = []
        for code, shift, caps in keys:
            lo, up = km[code]
            out.append((up if shift ^ caps else lo) if lo.isalpha() else (up if shift else lo))
        return "".join(out)

    def rank(self, w, langs):
        return min(self.L[l].rank.get(norm(w), 10 ** 9) for l in langs)

    def valid(self, w, langs, top=50000):
        return self.rank(w, langs) < top

    def best_score(self, w, langs):
        return max(self.L[l].score(w) for l in langs)

    def decide(self, keys, cur, alts):
        """-> (новый_текст, раскладка) или None. alts — раскладки другого алфавита."""
        text = self.render(keys, cur)
        c_cur = core(text)
        if c_cur and norm(c_cur) in self.ignore:
            return None
        cur_rank = self.rank(c_cur, LANGS[cur]) if c_cur else 10 ** 9
        best = None
        for alt in alts:
            t = self.render(keys, alt)
            c = core(t)
            if not c or norm(c) in self.ignore:
                continue
            n = len(c)
            if n > 2 and cur_rank < 50000:
                continue
            # обрезанная по краям «пунктуация» в alt должна быть не-буквой и в текущей раскладке
            i0 = t.find(c)
            if any(text[j].isalpha() for j in list(range(i0)) + list(range(i0 + n, len(t)))):
                continue
            langs = LANGS[alt][:1]
            alt_rank = self.rank(c, langs)
            ok = False
            if n == 2:
                ok = alt_rank < 1500 and alt_rank * 20 < cur_rank
            elif n > 2 and alt_rank < 50000:
                ok = True
            elif n >= 5 and c_cur:
                # неизвестно обоим словарям — сравниваем вероятности букв
                sa = self.best_score(c, langs)
                sc = self.best_score(c_cur, LANGS[cur])
                ok = sa - sc > 2.0 and sc < -4.5
            elif n >= 4 and not c_cur:
                ok = self.best_score(c, langs) > -3.2
            if ok:
                score = -alt_rank if alt == self.pref[SCRIPT[alt]] else -10 ** 10 - alt_rank
                if best is None or score > best[0]:
                    best = (score, t, alt)
        return (best[1], best[2]) if best else None

    def decide_short(self, keys, cur, target):
        """короткое слово (2–3 буквы, или 1) перед исправленным словом."""
        c_cur = core(self.render(keys, cur))
        t = self.render(keys, target)
        c = core(t)
        if not c or len(c) > 3 or norm(c) in self.ignore:
            return None
        if c_cur and self.valid(c_cur, LANGS[cur][:1], 300):
            return None
        return t if self.valid(c, LANGS[target][:1], 3000) else None

    def pick_manual(self, keys, alts):
        """для ручного перевода: лучшая раскладка из alts."""
        good = [a for a in alts if (c := core(self.render(keys, a))) and self.valid(c, LANGS[a][:1])]
        pool = good or alts
        pref = self.pref[SCRIPT[pool[0]]]
        return pref if pref in pool else pool[0]


# ---------- движок ----------
class Engine:
    """Получает события клавиш, вызывает backend для замены текста и смены раскладки.

    backend: layouts() -> [имена], current() -> имя|None, switch(имя), replace(n_back, text),
             active_app() -> str, notify(msg), caps() -> bool|None
    """

    def __init__(self, backend):
        self.b = backend
        self.dir = config_dir()
        os.makedirs(self.dir, exist_ok=True)
        self.cfg_file = os.path.join(self.dir, "config.json")
        self.ignore_file = os.path.join(self.dir, "ignore.txt")
        self.cfg = {"exclude_apps": ["keepassxc", "org.keepassxc.KeePassXC", "1password", "bitwarden"],
                    "notify": False, "autoswitch": True,
                    "manual_key": "ralt_tap" if sys.platform == "darwin" else "pause"}
        if os.path.exists(self.cfg_file):
            try:
                self.cfg.update(json.load(open(self.cfg_file, encoding="utf-8")))
            except Exception as e:
                log("config.json:", e)
        else:
            json.dump(self.cfg, open(self.cfg_file, "w", encoding="utf-8"), indent=2)
        if not os.path.exists(self.ignore_file):
            open(self.ignore_file, "w", encoding="utf-8").write("vs\n")
        ign = [norm(x.strip()) for x in open(self.ignore_file, encoding="utf-8") if x.strip()]
        log("загрузка словарей…")
        self.brain = Brain(ign)
        self.names = [n for n in backend.layouts() if n in KEYMAP]
        log("раскладки:", self.names)
        self.enabled = True
        self.on_toggle = None
        self.buf, self.prev, self.last_fix, self.last_word = [], None, None, None
        self.shift, self.mods = set(), set()
        c = backend.caps()
        self.caps = bool(c)
        self.ralt_alone = False

    # --- вспомогательное ---
    def reset(self):
        self.buf, self.prev, self.last_fix = [], None, None

    def alts_for(self, cur):
        a = [n for n in self.names if SCRIPT[n] != SCRIPT[cur]]
        if not a:
            a = ["ru", "ua"] if SCRIPT[cur] == "lat" else ["us"]
        return a

    def current(self):
        cur = self.b.current()
        return cur if cur in KEYMAP else None

    def switch_to(self, name):
        if self.cfg.get("autoswitch", True):
            self.b.switch(name)

    def save_ignore(self, w):
        w = norm(w)
        self.brain.ignore.add(w)
        with open(self.ignore_file, "a", encoding="utf-8") as f:
            f.write(w + "\n")

    def toggle(self):
        self.enabled = not self.enabled
        self.reset()
        msg = "включено" if self.enabled else "выключено"
        log(msg)
        self.b.notify(msg)
        if self.on_toggle:
            self.on_toggle(self.enabled)

    # --- действия ---
    def word_end(self):
        keys, self.buf, self.last_fix = self.buf, [], None
        if not keys:
            self.prev = None
            return
        cur = self.current()
        if not cur:
            self.prev = None
            return
        self.last_word = (keys, cur)
        self.brain.pref[SCRIPT[cur]] = cur
        app = (self.b.active_app() or "").lower()
        if app and any(app == x.lower() or app == x.lower() + ".exe" for x in self.cfg["exclude_apps"]):
            self.prev = (keys, cur)
            return
        res = self.brain.decide(keys, cur, self.alts_for(cur))
        if not res:
            self.prev = (keys, cur)
            return
        new, alt = res
        orig = self.brain.render(keys, cur)
        back, new_full, orig_full = len(orig) + 1, new + " ", orig + " "
        if self.prev and self.prev[1] == cur:  # «z nt,z» -> «я тебя»
            short = self.brain.decide_short(self.prev[0], cur, alt)
            if short:
                p = self.brain.render(self.prev[0], cur)
                back += len(p) + 1
                new_full, orig_full = short + " " + new_full, p + " " + orig_full
        self.b.replace(back, new_full)
        self.switch_to(alt)
        log(f"{orig_full.strip()!r} -> {new_full.strip()!r} [{cur}->{alt}]")
        if self.cfg.get("notify"):
            self.b.notify(f"{orig_full.strip()} → {new_full.strip()}")
        self.last_fix = (orig_full, new_full, cur)
        self.prev = None

    def undo(self):
        orig_full, new_full, layout = self.last_fix
        self.last_fix = None
        self.b.replace(len(new_full) - 1, orig_full)  # пробел уже стёрт Backspace'ом пользователя
        self.switch_to(layout)
        for w in orig_full.split():
            c = core(w)
            if c:
                self.save_ignore(c)
        log(f"откат: {new_full.strip()!r} -> {orig_full.strip()!r}")

    def manual(self):
        if self.last_fix and not self.buf:
            o, n, l = self.last_fix
            self.last_fix = None
            self.b.replace(len(n), o)
            self.switch_to(l)
            return
        cur = self.current()
        if self.buf and cur:
            keys, trail = self.buf, 0
        elif self.last_word:
            (keys, cur), trail = self.last_word, 1
        else:
            return
        alt = self.brain.pick_manual(keys, self.alts_for(cur))
        orig, new = self.brain.render(keys, cur), self.brain.render(keys, alt)
        self.b.replace(len(orig) + trail, new + (" " if trail else ""))
        self.switch_to(alt)
        self.last_word = (keys, alt)
        self.buf = [] if trail else keys
        log(f"вручную: {orig!r} -> {new!r}")

    def hotkey(self):
        if self.shift:
            self.toggle()
        elif self.enabled:
            self.manual()

    # --- события ---
    def handle(self, ev):
        kind = ev[0]
        if kind == "toggle":
            return self.toggle()
        if kind == "reset":
            self.reset()
            self.last_word = None
            return
        _, code, val = ev
        ralt_tap = self.cfg.get("manual_key") == "ralt_tap"
        if code in SHIFTS:
            (self.shift.add if val else self.shift.discard)(code)
            return
        if code in MODS:
            if val == 1:
                self.mods.add(code)
                self.ralt_alone = code == KEY_RIGHTALT and len(self.mods) == 1
                if not (ralt_tap and code == KEY_RIGHTALT):
                    self.reset()
            elif val == 0:
                self.mods.discard(code)
                if code == KEY_RIGHTALT and ralt_tap:
                    if self.ralt_alone:
                        self.ralt_alone = False
                        self.hotkey()
                    else:
                        self.reset()
            return
        self.ralt_alone = False
        if val == 0:
            return
        if code == KEY_CAPSLOCK:
            if val == 1:
                c = self.b.caps()
                self.caps = (not self.caps) if c is None else c
            return
        if code == KEY_PAUSE or (code == KEY_F13 and self.cfg.get("manual_key") == "f13"):
            if val == 1:
                self.hotkey()
            return
        if not self.enabled:
            return
        if self.mods:
            self.reset()
            return
        if code == KEY_BACKSPACE:
            if self.last_fix and not self.buf:
                return self.undo()
            self.last_fix = None
            if self.buf:
                self.buf.pop()
            else:
                self.prev = self.last_word = None
            return
        if code == KEY_SPACE:
            return self.word_end()
        if code in CHAR_KEYS:
            self.last_fix = None
            self.buf.append((code, bool(self.shift), self.caps))
            if len(self.buf) > 40:
                self.reset()
            return
        self.reset()
        self.last_word = None


def selftest(args):
    b = Brain()
    inv = {}
    for lay in ("us", "ru", "ua", "ru_mac"):
        inv[lay] = {}
        for code, (lo, up) in KEYMAP[lay].items():
            inv[lay].setdefault(lo, (code, False))
            inv[lay].setdefault(up, (code, True))
    bad = 0
    for item in args:
        spec, _, expect = item.partition("=")
        lay, word = spec.split(":", 1)
        keys = [(inv[lay][ch][0], inv[lay][ch][1], False) for ch in word]
        alts = [n for n in ("us", "ru", "ua") if SCRIPT[n] != SCRIPT[lay]]
        res = b.decide(keys, lay, alts)
        got = res[0] if res else ""
        mark = ""
        if "=" in item:
            mark = "OK" if got == expect else "FAIL"
            bad += mark == "FAIL"
        print(f"{lay}:{word!r:20} -> {got!r:16} {mark}")
    return bad
