"""Сторож программы (3.0). Отдельный маленький процесс: ждёт, пока программа завершится.

Программа упала (нет штатного выхода) и не идёт обновление: запускает её снова, не больше трёх раз за 10 минут.
Штатный выход удаляет running.json; обновление кладёт no_restart. Ни Telegram, ни настроек сторож не трогает.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

DETACHED, NO_WINDOW = 0x00000008, 0x08000000


def app_dir() -> Path:
    return Path(os.environ.get("APPDATA", Path.home())) / "TGAgentManager"


def may_restart(d: Path, now: float) -> bool:
    f = d / "restarts.json"
    try:
        recent = [t for t in json.loads(f.read_text(encoding="utf-8")) if now - t < 600]
    except Exception:
        recent = []
    if len(recent) >= 3:
        return False
    try:
        f.write_text(json.dumps(recent + [now]), encoding="utf-8")
    except OSError:
        pass
    return True


def wait_pid(pid: int) -> None:
    import ctypes
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x00100000, False, pid)          # SYNCHRONIZE
    if not h:
        return
    k32.WaitForSingleObject(h, 0xFFFFFFFF)
    k32.CloseHandle(h)


def decide(d: Path, now: float) -> str:
    """Что делать после завершения: '' ничего, иначе причина перезапуска."""
    flag = d / "running.json"
    if not flag.exists() or (d / "no_restart").exists():
        return ""
    try:
        why = json.loads(flag.read_text(encoding="utf-8")).get("why", "")
    except Exception:
        why = ""
    return why or "программа закрылась аварийно"


def main(argv: list[str]) -> int:
    try:
        pid = int(argv[0])
    except (IndexError, ValueError):
        return 2
    exe = sys.executable
    wait_pid(pid)
    time.sleep(3)
    d = app_dir()
    why = decide(d, time.time())
    if not why or not may_restart(d, time.time()):
        return 0
    try:
        flag = d / "running.json"
        data = json.loads(flag.read_text(encoding="utf-8"))
        data["why"] = why
        flag.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
    subprocess.Popen([exe, "--restarted"], close_fds=True, creationflags=DETACHED | NO_WINDOW)
    return 0
