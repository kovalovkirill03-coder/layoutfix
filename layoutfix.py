#!/usr/bin/env python3
"""layoutfix — авто-исправление текста, набранного не в той раскладке (Windows / macOS / Linux-Hyprland).

  Backspace сразу после исправления — откат (слово уходит в исключения).
  Pause (на Mac — короткое нажатие правого Option) — вручную перевести последнее слово.
  Shift + та же клавиша — вкл/выкл.
"""
import os, queue, signal, sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import core  # noqa: E402


def make_backend():
    if sys.platform == "win32":
        import backend_windows as b
    elif sys.platform == "darwin":
        import backend_macos as b
    elif os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        import backend_hyprland as b
    else:
        sys.exit("layoutfix: на Linux пока поддерживается только Hyprland")
    return b.Backend()


def main():
    for st in (sys.stdout, sys.stderr):
        try:
            st.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    if len(sys.argv) > 1 and sys.argv[1] == "test":
        sys.exit(1 if core.selftest(sys.argv[2:]) else 0)

    if sys.platform == "win32" and sys.stdout is None:  # собранный .exe без консоли — лог в файл
        os.makedirs(core.config_dir(), exist_ok=True)
        sys.stdout = sys.stderr = open(os.path.join(core.config_dir(), "log.txt"), "a", encoding="utf-8")

    q = queue.Queue()
    backend = make_backend()
    engine = core.Engine(backend)
    if hasattr(signal, "SIGUSR1"):
        signal.signal(signal.SIGUSR1, lambda *a: q.put(("toggle",)))
    if sys.platform == "win32":
        import backend_windows
        backend.tray = backend_windows.run_tray(engine, q.put, lambda: q.put(("quit",)))
    backend.start(q.put)
    core.log("готово")
    while True:
        try:
            ev = q.get(timeout=1)
        except queue.Empty:
            continue
        except KeyboardInterrupt:
            break
        if ev[0] == "quit":
            break
        try:
            engine.handle(ev)
        except Exception as e:
            core.log("ошибка:", repr(e))
    os._exit(0)


if __name__ == "__main__":
    main()
