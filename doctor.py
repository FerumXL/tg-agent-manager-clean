"""Самодиагностика: что работает, что нет и что сделать. Сама ничего не чинит, не скачивает и не удаляет."""
from __future__ import annotations

import asyncio
import contextlib
import os
import re
import shutil
import sqlite3
import struct
import time
import zlib
from pathlib import Path

import features as F
import media
import panic
import vault
from i18n import tr

# один пункт: (имя, ok | warn | bad, что есть, что сделать, действие для кнопки)
OK, WARN, BAD = "ok", "warn", "bad"


def _png() -> bytes:
    """Белая картинка 64×32: проверить, что Windows OCR запускается."""
    raw = b"".join(b"\0" + b"\xff" * 64 for _ in range(32))
    part = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))   # noqa: E731
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", 64, 32, 8, 0, 0, 0, 0)) + part(b"IDAT", zlib.compress(raw)) + part(b"IEND", b"")


def version_of(name: str) -> tuple[str, float, float] | None:
    """qwen2.5:7b → (qwen, 2.5, 7)."""
    m = re.match(r"([a-z]+?)(\d+(?:\.\d+)?):(\d+(?:\.\d+)?)b", name)
    return (m[1], float(m[2]), float(m[3])) if m else None


def newer_model(current: str, installed: list[str], vram_gb: float = 6) -> str:
    """Скачанная более новая модель того же семейства. Размер не больше, чем влезает в видеокарту."""
    cur = version_of(current)
    if not cur:
        return ""
    best = ""
    for n in installed:
        v = version_of(n)
        if v and v[0] == cur[0] and v[1] > cur[1] and v[2] * 0.8 < vram_gb:
            if not best or (v[1], v[2]) > version_of(best)[1:]:
                best = n
    return best


def memory_mb() -> float:
    """Сколько памяти занимает программа (рабочий набор), МБ. 0: не удалось узнать."""
    try:
        import ctypes
        from ctypes import wintypes

        class PMC(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
                (n, ctypes.c_size_t) for n in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
                                               "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]
        c = PMC()
        c.cb = ctypes.sizeof(PMC)
        fn = ctypes.windll.psapi.GetProcessMemoryInfo
        fn.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
        if fn(wintypes.HANDLE(-1), ctypes.byref(c), c.cb):          # -1: текущий процесс
            return c.WorkingSetSize / 2 ** 20
    except Exception:
        pass
    return 0.0


def check_files() -> list[tuple]:
    out = []
    d = F.APP_DIR
    free = shutil.disk_usage(d).free / 2 ** 30
    out.append((tr("Место на диске"), OK if free > 2 else WARN if free > 0.5 else BAD, tr("{g:.1f} ГБ свободно").format(g=free),
                "" if free > 2 else tr("Освободите место: при нехватке настройки могут не сохраниться."), ""))
    logs = sum(p.stat().st_size for p in d.glob("*.log")) / 2 ** 20
    jr = (d / "journal.jsonl").stat().st_size / 2 ** 20 if (d / "journal.jsonl").exists() else 0.0
    out.append((tr("Журналы"), OK if logs + jr < 50 else WARN, tr("логи {a:.1f} МБ, журнал {b:.1f} МБ").format(a=logs, b=jr),
                "" if logs + jr < 50 else tr("Журнал чистится сам (30 дней, до 20 МБ)."), ""))
    rss = memory_mb()
    if rss:
        out.append((tr("Память программы"), OK if rss < 1500 else WARN, tr("{m:.0f} МБ").format(m=rss),
                    "" if rss < 1500 else tr("Много: перезапустите программу, если она тормозит."), ""))
    try:
        t = d / f".probe{os.getpid()}"
        t.write_text("x")
        t.unlink()
        out.append((tr("Папка данных"), OK, tr("запись работает"), "", "folder"))
    except OSError as e:
        out.append((tr("Папка данных"), BAD, tr("нет записи: {e}").format(e=type(e).__name__),
                    tr("Проверьте права на папку данных и не защищает ли её антивирус."), "folder"))
    broken = [p.name for p in d.glob("*.json") if not _json_ok(p)]
    out.append((tr("Файлы настроек"), BAD if broken else OK, tr("повреждены: {n}").format(n=", ".join(broken)) if broken else tr("целы"),
                tr("Вкладка «Система»: верните последнюю целую копию.") if broken else "", "system" if broken else ""))
    cps = F.list_backups()
    if not cps:
        out.append((tr("Резервные копии"), WARN, tr("копий нет"), tr("Нажмите «Сделать сейчас» на вкладке «Система»."), "system"))
    else:
        ok, why = F.verify_backup(cps[0])
        age = (time.time() - F.backup_time(cps[0])) / 86400
        out.append((tr("Резервные копии"), OK if ok and age < 3 else WARN, tr("последняя {d}, {s}").format(
            d=time.strftime("%d.%m %H:%M", time.localtime(F.backup_time(cps[0]))), s=tr("цела") if ok else why),
            "" if ok and age < 3 else tr("Сделайте новую копию на вкладке «Система»."), "" if ok and age < 3 else "system"))
    return out


def _json_ok(p: Path) -> bool:
    try:
        F.json.loads(p.read_text(encoding="utf-8"))
        return True
    except Exception:
        return False


def check_secrets(agent) -> list[tuple]:
    if not vault.available():
        return [(tr("Секреты"), BAD, tr("защита Windows (DPAPI) недоступна"),
                 tr("Ключи придётся вводить при каждом запуске. Проверьте, что вы вошли в Windows под своей учётной записью."), "")]
    lost = list(getattr(agent.s, "lost", {})) + (["token"] if agent.control.bot.lost else [])
    if lost:
        return [(tr("Секреты"), BAD, tr("не прочитаны: {n}").format(n=", ".join(lost)),
                 tr("Они зашифрованы другой учётной записью Windows. Введите их заново ниже на этой вкладке."), "")]
    if vault.plain(F.APP_DIR):
        return [(tr("Секреты"), WARN, tr("ключи лежат открытым текстом"), tr("Перезапустите программу: она их зашифрует и сделает копию."), "")]
    old = vault.plain_copies(F.BACKUP_DIR)
    if old:
        return [(tr("Секреты"), WARN, tr("под защитой Windows; открытым текстом только в старых копиях: {n}").format(n=len(old)),
                 tr("Можно зашифровать и там. Остальное в копиях не изменится."), "protect")]
    return [(tr("Секреты"), OK, tr("под защитой Windows"), "", "")]


def check_session(path: Path) -> tuple:
    """Файл входа: есть ли и читается ли. К Telegram не обращается, содержимое никуда не отдаёт."""
    name = tr("Вход в Telegram")
    if not path.exists():
        if path.with_name(path.name + ".dpapi").exists():
            return (name, OK, tr("файл входа зашифрован, откроется при запуске агента"), "", "")
        return (name, BAD, tr("файла входа нет"), tr("Войдите в Telegram в программе."), "")
    try:
        with contextlib.closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=2)) as q:
            n = q.execute("select count(*) from sessions where auth_key is not null and length(auth_key)>0").fetchone()[0]
        return (name, OK if n else BAD, tr("файл входа на месте") if n else tr("вход не выполнен"),
                "" if n else tr("Войдите в Telegram в программе."), "")
    except sqlite3.OperationalError as e:
        busy = "locked" in str(e)
        return (name, OK if busy else BAD, tr("файл входа занят программой (так и должно быть)") if busy else tr("файл входа не читается"),
                "" if busy else tr("Возможно, он повреждён: выйдите и войдите заново."), "")
    except sqlite3.DatabaseError:
        return (name, BAD, tr("файл входа повреждён"), tr("Выйдите и войдите в Telegram заново."), "")


def _cloud(agent) -> tuple:
    s, name = agent.s, tr("Облако")
    if not s.cloud_on:
        return (name, OK, tr("выключено, отвечает локальная модель"), "", "")
    if not s.cloud_key:
        return (name, BAD, tr("нет ключа"), tr("Вставьте ключ: «Настройки», раздел облака."), "settings")
    try:
        ids = agent.cloud.models()
    except Exception as e:
        return (name, BAD, str(e), tr("Проверьте адрес, ключ и баланс у посредника."), "settings")
    n, _ = agent.cloud.usage()
    left = s.cloud_day_limit - n
    if ids and s.cloud_model not in ids:
        return (name, WARN, tr("отвечает, но модели {m} в списке нет").format(m=s.cloud_model), tr("Выберите модель из списка в «Настройках»."), "settings")
    return (name, OK if left > 0 else WARN, tr("отвечает, сегодня осталось запросов: {n}").format(n=max(left, 0)),
            "" if left > 0 else tr("Дневной лимит исчерпан: до полуночи отвечает локальная модель."), "")


def _ollama(agent) -> list[tuple]:
    s, out = agent.s, []
    need = not s.cloud_on or s.cloud_fallback
    v = agent.ollama.version()
    if not v:
        return [("Ollama", BAD if need else WARN, tr("не запущена"),
                 tr("Запустите Ollama: без неё нет запасной модели, чтения фото и команды /missed."), "")]
    have = agent.ollama.models()
    out.append(("Ollama", OK, tr("версия {v}").format(v=v), "", ""))
    ok = s.model in have
    out.append((tr("Запасная модель") if s.cloud_on else tr("Модель"), OK if ok else (BAD if need else WARN),
                s.model + ("" if ok else tr(": не скачана")), "" if ok else tr("Выберите скачанную модель в «Настройках»."), "" if ok else "settings"))
    new = newer_model(s.model, have)
    if new:
        out.append((tr("Модель новее"), WARN, tr("у вас скачана более новая модель: {m}").format(m=new), tr("Переключить запасную модель на неё?"), "model:" + new))
    vis = agent.media.vision_model()
    out.append((tr("Зрение"), OK if vis else WARN, vis or tr("модели со зрением нет"),
                "" if vis else tr("Фото без текста читаться не будут."), ""))
    if not any(m.startswith("bge-m3") for m in have):
        out.append((tr("Память стиля"), WARN, tr("модели bge-m3 нет"), tr("Примеры вашей речи для локальной модели не подбираются."), ""))
    return out


def _media(agent) -> list[tuple]:
    out, c = [], agent.f["media"]
    if c["voice"]:
        ready = media.model_ready(c["model"])
        p = media.run_worker({"kind": "probe"}, 60)
        ok = ready and bool(p.get("whisper"))
        out.append((tr("Голосовые"), OK if ok else BAD, tr("модель {m} готова").format(m=c["model"]) if ok else
                    tr("модель {m} не скачана").format(m=c["model"]) if not ready else tr("библиотека не загрузилась"),
                    "" if ok else tr("Вкладка «Вложения»: там кнопка скачивания и выбор модели."), "" if ok else "media"))
        if ok and c["device"] == "gpu" and not p.get("cuda"):
            out.append((tr("Видеокарта"), WARN, tr("не видна, речь считает процессор"), tr("Выберите процессор на вкладке «Вложения» или обновите драйвер сами."), "media"))
    if c["ocr"]:
        t = media.TMP / "probe.png"
        try:
            media.TMP.mkdir(parents=True, exist_ok=True)
            t.write_bytes(_png())
            r = media.run_worker({"kind": "ocr", "path": str(t)}, 60)
        except Exception as e:
            r = {"ok": False, "error": str(e)}
        finally:
            t.unlink(missing_ok=True)
        out.append((tr("Текст с картинок"), OK if r.get("ok") else BAD, tr("работает") if r.get("ok") else tr("Windows OCR не ответил"),
                    "" if r.get("ok") else tr("Параметры Windows, «Язык»: добавьте русский с распознаванием текста."), ""))
    return out


async def run(agent) -> list[tuple]:
    """Все проверки. Запросов к нейросетям, сообщений и входов нет."""
    from agent_core import SESSION_FILE
    out = []
    if panic.active():
        out.append((tr("Паника"), BAD, tr("отправка запрещена"), tr("Включите агента в программе, когда будете готовы."), ""))
    mode = tr("спрашивать меня") if agent.s.confirm_mode else tr("отвечать сам: ответы уходят без вопроса")
    out.append((tr("Режим"), OK if agent.s.confirm_mode else WARN, mode, "" if agent.s.confirm_mode else tr("Это ваш выбор. Переключить можно на вкладке «Подтверждение»."), ""))
    conn = bool(agent.client and agent.client.is_connected())
    out.append(check_session(Path(SESSION_FILE + ".session")))
    out.append((tr("Связь с Telegram"), OK if conn or not agent.running else BAD, tr("подключён") if conn else tr("не подключён (агент выключен)"),
                "" if conn or not agent.running else tr("Проверьте интернет; программа переподключится сама."), ""))
    for fn, name in ((_cloud, tr("Облако")), (_ollama, "Ollama"), (_media, tr("Вложения")), (check_secrets, tr("Секреты"))):
        try:
            r = await asyncio.to_thread(fn, agent)
            out += [r] if isinstance(r, tuple) else r
        except Exception as e:
            out.append((name, BAD, tr("проверка не удалась: {e}").format(e=e), "", ""))
    w = agent.web
    if agent.f["web"]["on"]:                               # выключенную панель не упоминаем
        out.append((tr("Панель для телефона"), OK, tr("работает: {u}").format(u=w.url()), "", "") if w.running() else
                   (tr("Панель для телефона"), WARN, tr("включена, но не запущена"), w.error or tr("Перезапустите программу."), ""))
    try:
        out += await asyncio.to_thread(check_files)
    except Exception as e:
        out.append((tr("Файлы"), BAD, str(e), "", ""))
    return out


def text(rows: list[tuple]) -> str:
    """Для ответа в «Избранное»: сначала проблемы."""
    mark = {OK: "✅", WARN: "⚠", BAD: "❌"}
    rows = sorted(rows, key=lambda r: {BAD: 0, WARN: 1, OK: 2}[r[1]])
    bad = sum(r[1] != OK for r in rows)
    return (tr("Проблем нет") if not bad else tr("Обратить внимание: {n}").format(n=bad)) + "\n" + "\n".join(
        f"{mark[k]} {n}: {t}" + (f"\n   → {todo}" if todo else "") for n, k, t, todo, _ in rows)
