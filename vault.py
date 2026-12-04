"""Секреты на диске под защитой Windows (DPAPI): прочитать их может только эта учётная запись на этом компьютере."""
from __future__ import annotations

import base64
import ctypes
import json
import os
import re
import shutil
import time
from pathlib import Path

PREFIX = "dpapi:"
FIELDS = {"settings.json": ("cloud_key", "api_hash"), "bot.json": ("token",)}
_ENTROPY = b"TGAgentManager/1"
_cache: dict[str, str] = {}             # значение → уже зашифрованное: файл не меняется без причины


class _Blob(ctypes.Structure):
    _fields_ = [("n", ctypes.c_uint32), ("p", ctypes.POINTER(ctypes.c_char))]


def _crypt(data: bytes, enc: bool) -> bytes:
    """Вызов Windows. OSError, если защита недоступна или данные чужие."""
    c32, k32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    b1, b2 = ctypes.create_string_buffer(data, len(data)), ctypes.create_string_buffer(_ENTROPY, len(_ENTROPY))
    i = _Blob(len(data), ctypes.cast(b1, ctypes.POINTER(ctypes.c_char)))
    e = _Blob(len(_ENTROPY), ctypes.cast(b2, ctypes.POINTER(ctypes.c_char)))
    o = _Blob()
    f = c32.CryptProtectData if enc else c32.CryptUnprotectData
    if not f(ctypes.byref(i), None, ctypes.byref(e), None, None, 1, ctypes.byref(o)):      # 1: без окон
        raise OSError("DPAPI")
    try:
        return ctypes.string_at(o.p, o.n)
    finally:
        k32.LocalFree(ctypes.cast(o.p, ctypes.c_void_p))


def is_sealed(v) -> bool:
    return isinstance(v, str) and v.startswith(PREFIX)


def seal(value: str) -> str:
    """Зашифровать и сразу проверить, что расшифровывается."""
    if not value or is_sealed(value):
        return value
    if value not in _cache:
        raw = _crypt(value.encode(), True)
        if _crypt(raw, False) != value.encode():
            raise OSError("DPAPI")
        _cache[value] = PREFIX + base64.b64encode(raw).decode()
    return _cache[value]


def unseal(value: str) -> str | None:
    """Исходное значение. None: другая учётная запись или компьютер, нужно ввести заново."""
    if not is_sealed(value):
        return value
    try:
        v = _crypt(base64.b64decode(value[len(PREFIX):]), False).decode()
    except Exception:
        return None
    _cache[v] = value
    return v


def open_dict(d: dict, fields: tuple[str, ...]) -> dict[str, str]:
    """Расшифровывает поля на месте. Возвращает то, что не открылось: {поле: шифр}; сами поля станут пустыми."""
    lost = {}
    for k in fields:
        if is_sealed(d.get(k)):
            v = unseal(d[k])
            if v is None:
                lost[k] = d[k]
                v = ""
            d[k] = v
    return lost


def close_dict(d: dict, fields: tuple[str, ...], lost: dict[str, str] | None = None) -> dict:
    """Копия словаря для записи на диск. Непрочитанный чужой шифр сохраняем, пока не введено новое."""
    d = dict(d)
    for k in fields:
        v = d.get(k)
        if v:
            try:
                d[k] = seal(v)
            except Exception:
                d[k] = ""                     # открытым текстом не пишем: спросим в следующий раз
        elif lost and lost.get(k):
            d[k] = lost[k]
    return d


def available() -> bool:
    try:
        return unseal(PREFIX + base64.b64encode(_crypt(b"probe", True)).decode()) == "probe"
    except Exception:
        return False


def plain(folder: Path) -> list[Path]:
    """Файлы, где секрет лежит открытым текстом."""
    out = []
    for name, fields in FIELDS.items():
        p = folder / name
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(d, dict) and any(isinstance(d.get(k), str) and d[k] and not is_sealed(d[k]) for k in fields):
            out.append(p)
    return out


def _seal_file(p: Path):
    """Переписывает файл с зашифрованными полями. Остальные поля не меняются; при любой ошибке файл остаётся прежним."""
    old = p.read_bytes()
    d = json.loads(old.decode("utf-8"))
    fields = FIELDS[p.name]
    new = dict(d)
    for k in fields:
        if new.get(k):
            new[k] = seal(new[k])
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(new, ensure_ascii=False, indent=2), encoding="utf-8")
    back = json.loads(tmp.read_text(encoding="utf-8"))
    if open_dict(back, fields) or back != {**d, **{k: unseal(d[k]) for k in fields if d.get(k)}}:
        tmp.unlink(missing_ok=True)
        raise OSError("проверка не прошла")
    os.replace(tmp, p)


def migrate(folder: Path, backups: Path) -> str:
    """Первый запуск новой версии: копия до изменений, потом шифрование. «» если нечего; иначе что сделано."""
    files = plain(folder)
    if not files:
        return ""
    if not available():
        return "защита Windows недоступна, секреты остались как были"
    dst = backups / f"before_dpapi_{time.strftime('%Y-%m-%d_%H-%M-%S')}"
    dst.mkdir(parents=True, exist_ok=True)
    for p in [*folder.glob("*.json"), *folder.glob("*.jsonl")]:
        shutil.copy2(p, dst / p.name)
    for p in plain(dst):                        # копия полная, но секреты в ней тоже под защитой
        _seal_file(p)
    for p in files:
        _seal_file(p)
    return "ключи теперь хранятся под защитой Windows, копия: " + dst.name


def plain_copies(backups: Path) -> list[Path]:
    return [p for d in sorted(backups.glob("*")) if d.is_dir() for p in plain(d)]


def protect_copies(backups: Path) -> int:
    """По кнопке: шифрует секреты в старых копиях, остальное в них не трогает."""
    n = 0
    for p in plain_copies(backups):
        st = p.stat()
        _seal_file(p)
        os.utime(p, (st.st_atime, st.st_mtime))
        n += 1
    return n


# ---------------------------------------------------------------- файл входа в Telegram (по желанию)

def lock_session(path: Path) -> bool:
    """Программа закрыта: файл входа лежит зашифрованным. Исходный удаляется только после проверки шифра."""
    if not path.exists():
        return False
    raw = path.read_bytes()
    enc = _crypt(raw, True)
    if _crypt(enc, False) != raw:
        return False
    dst = path.with_name(path.name + ".dpapi")
    tmp = dst.with_name(dst.name + ".tmp")
    tmp.write_bytes(enc)
    if _crypt(tmp.read_bytes(), False) != raw:
        tmp.unlink(missing_ok=True)
        return False
    os.replace(tmp, dst)
    path.unlink()
    return True


def unlock_session(path: Path) -> bool:
    """Перед подключением. Обычный файл главнее: он новее шифра, если программа закрылась аварийно."""
    src = path.with_name(path.name + ".dpapi")
    if path.exists() or not src.exists():
        return False
    raw = _crypt(src.read_bytes(), False)
    if not re.match(rb"SQLite format 3", raw):
        raise OSError("файл входа повреждён")
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(raw)
    os.replace(tmp, path)
    return True
