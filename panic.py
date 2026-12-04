"""Кнопка паники. Намеренно не зависит от остального кода: только стандартная библиотека.

trigger() ставит запрет на отправку, выключает агента в settings.json и оставляет отметку panic.flag.
Запрет снимает только сам пользователь, когда включает агента в программе.
Черновики к этому моменту уже на диске: очередь пишется при каждом изменении.
"""
from __future__ import annotations

import ctypes
import json
import os
import threading
import time
from pathlib import Path

DIR = Path(os.environ.get("APPDATA", Path.home())) / "TGAgentManager"
FLAG = DIR / "panic.flag"
_stop = threading.Event()
_ack = threading.Event()
_listeners: list = []
hard_exit = False            # в готовой программе: не ответила за 4 с, процесс завершается
exit_fn = os._exit           # в тестах подменяется


def active() -> bool:
    return _stop.is_set() or FLAG.exists()


def check():
    """Ворота перед любой отправкой от имени агента."""
    if active():
        raise RuntimeError("паника: отправка запрещена, пока вы не включите агента в программе")


def listen(fn):
    if fn not in _listeners:
        _listeners.append(fn)


def ack():
    _ack.set()


def _disable_in_settings():
    p = DIR / "settings.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    d["enabled"] = False
    tmp = p.with_name("settings.json.panic")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)


def _flag(reason: str):
    DIR.mkdir(parents=True, exist_ok=True)
    FLAG.write_text(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {reason}", encoding="utf-8")


def trigger(reason: str = ""):
    """Из любого потока. Ни одна ошибка ниже не мешает остальным шагам."""
    _stop.set()                                     # 1) с этой строки ничего не отправится
    _ack.clear()
    if hard_exit:                                   # сторож запускается раньше всего, что может сломаться
        threading.Thread(target=_watchdog, daemon=True).start()
    for step in (lambda: _flag(reason), _disable_in_settings):
        try:
            step()
        except Exception:
            pass
    for fn in list(_listeners):
        try:
            fn(reason)
        except Exception:
            pass


def _watchdog():
    if not _ack.wait(4) and _stop.is_set():
        try:
            _disable_in_settings()
        except Exception:
            pass
        exit_fn(3)


def clear():
    """Только по прямому включению агента пользователем."""
    _stop.clear()
    _ack.set()
    FLAG.unlink(missing_ok=True)


# ---------------------------------------------------------------- глобальная клавиша

KEYS = {"": ("нет", 0, 0), "ctrl+shift+f11": ("Ctrl+Shift+F11", 0x2 | 0x4, 0x7A), "ctrl+shift+f10": ("Ctrl+Shift+F10", 0x2 | 0x4, 0x79),
        "ctrl+shift+pause": ("Ctrl+Shift+Pause", 0x2 | 0x4, 0x13), "ctrl+alt+shift+x": ("Ctrl+Alt+Shift+X", 0x1 | 0x2 | 0x4, 0x58)}


class Hotkey(threading.Thread):
    """Свой поток и своя очередь сообщений Windows: работает, даже если окно программы зависло."""

    def __init__(self, combo: str):
        super().__init__(daemon=True, name="panic-hotkey")
        self.combo, self.ok, self.tid = combo, False, 0
        self.ready = threading.Event()

    def run(self):
        from ctypes import wintypes
        u = ctypes.windll.user32
        _, mod, vk = KEYS.get(self.combo, KEYS[""])
        self.tid = ctypes.windll.kernel32.GetCurrentThreadId()
        msg = wintypes.MSG()
        u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)     # создаёт очередь сообщений потока
        self.ok = bool(vk and u.RegisterHotKey(None, 1, mod | 0x4000, vk))
        self.ready.set()
        if not self.ok:
            return
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x0312:
                trigger("клавиша")
        u.UnregisterHotKey(None, 1)

    def close(self):
        if self.tid and self.is_alive():
            ctypes.windll.user32.PostThreadMessageW(self.tid, 0x0012, 0, 0)
            self.join(2)


_hotkey: Hotkey | None = None


def set_hotkey(combo: str) -> bool:
    """Меняет клавишу. False: она занята другой программой (или выбрано «нет»)."""
    global _hotkey
    if _hotkey:
        _hotkey.close()
        _hotkey = None
    if combo not in KEYS or not combo or os.name != "nt":
        return False
    _hotkey = Hotkey(combo)
    _hotkey.start()
    _hotkey.ready.wait(3)
    return _hotkey.ok


def hotkey_ok() -> bool:
    return bool(_hotkey and _hotkey.ok and _hotkey.is_alive())
