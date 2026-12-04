"""Поведение агента: личность, правила, расписание, темп, важное, память, расходы, версии.

Здесь нет ни Qt, ни Telegram, ни сети: только данные и решения, чтобы всё проверялось автотестами.
Файлы лежат рядом с settings.json; сам settings.json по формату не меняется.
"""
from __future__ import annotations

import copy
import difflib
import hashlib
import json
import os
import re
import shutil
import threading
import time
from pathlib import Path

import guard
import vault

APP_DIR = Path(os.environ.get("APPDATA", Path.home())) / "TGAgentManager"
APP_DIR.mkdir(parents=True, exist_ok=True)
BACKUP_DIR = APP_DIR / "backups"


# ---------------------------------------------------------------- файлы

def atomic_write(path: Path, text: str) -> None:
    """Сначала во временный файл, потом замена: сбой посреди записи не портит данные."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def load_json(path: Path, default):
    """Битый файл откладывает в *.broken и возвращает значение по умолчанию."""
    if not path.exists():
        return copy.deepcopy(default)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        try:
            shutil.copy2(path, path.with_name(path.name + ".broken"))
        except OSError:
            pass
        return copy.deepcopy(default)


def save_json(path: Path, data) -> None:
    atomic_write(path, json.dumps(data, ensure_ascii=False, indent=1))


def merge_defaults(data: dict, default: dict) -> dict:
    """Недостающие поля берёт из default, лишние (из более новой версии) сохраняет."""
    out = copy.deepcopy(default)
    for k, v in (data or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = merge_defaults(v, out[k])
        elif k not in out or out[k] is None or isinstance(v, type(out[k])) or (
                isinstance(out[k], float) and isinstance(v, int)):
            out[k] = v
    return out


DEFAULTS = {
    "version": 1,
    "persona": {"active": "Мой стиль", "custom": {}},
    "rules": [],
    "cloud_dm": False,            # личные чаты в облако (по умолчанию нет)
    "schedule": {"mode": "off", "from": "23:00", "to": "08:00", "days": [0, 1, 2, 3, 4, 5, 6],
                 "presence": "always", "idle_min": 10, "own_pause_min": 2, "away_until": 0.0, "mute_until": 0.0, "plan": [],
                 "chat_mute": {}, "away_note": "", "sleep": False},
    "morning": {"on": False, "time": "09:00", "people": True},
    "unanswered": {"me_days": 1, "them_days": 3, "max_days": 45, "skip": ""},
    "translate": {"on": True, "cloud": False},
    "scam": {"on": True},
    "journal": {"text": True, "days": 30},
    "profile": {"cloud": True},
    "pace": {"typing": True, "typing_cps": 25, "typing_max": 8, "per_min": 4, "gap_sec": 0, "loop_guard": True},
    "important": {"keywords": "", "ignore": "", "money": True, "time": False, "private": True, "remind_min": 0,
                  "summary": True, "summary_time": "22:00"},
    "memory": {"on": True, "cloud": False, "log": True},
    "cost": {"price_in": 0.10, "price_out": 0.50, "warn": 80, "chat_limit": 0, "cheap": False, "auto_cheap": False,
             "strong_model": "", "strong_len": 250},
    "prompt": {"extra": ""},
    "queue": {"ttl_h": 12, "auto_day": 10},
    "auto_ok": [],
    "rehearse": {"mode": "cloud", "max": 20, "last": 500, "nick": ""},
    "guard": {"on": True, "attack": "draft", "lock_session": False},
    "watch": {"on": False, "words": "", "people": "", "links": True, "bot": False},
    "saver": {"level": "rules", "threshold": 90, "max_len": 40, "on": False, "from": 1500, "keep": 5},
    "learn": {"on": True, "examples": 3},
    "control": {"saved": True, "bot": False, "hotkey": "ctrl+shift+f11", "delete_cmd": True, "remote_on": False,
                "d_send": False, "d_sign": False, "owners": [],
                # 3.0: куда отвечать на мою команду: here = кратко в этот чат (само удаляется) + подробно в «Избранное»; saved; both
                "feedback": "here", "feedback_sec": 15, "second_d": "chat"},
    "nocloud": [],                # чаты, которые никогда не уходят в облако
    "night": {"on": False, "from": "23:00", "to": "08:00", "chats": []},   # посторонним в эти часы и в этих чатах только черновик
    "streak": {"on": True, "n": 15, "min": 3, "pause_min": 15},            # агент подряд в одном чате: автопауза и уведомление
    "restart": {"on": True},      # после аварии программа поднимается сама и пишет в «Избранное»
    "report": {"weekly": True, "day": 0, "time": "10:00", "last": ""},
    "fb": {"auto": True, "rules": [], "suggest_at": 3},                   # /good /bad /fix и сигналы: удалил ответ, написал сам после агента
    "twin": {"on": False, "strength": 60, "examples": False, "chats": {}, "k": 4, "post": True},
    "game": {"on": False, "procs": "javaw.exe, Minecraft.Windows.exe, cs2.exe, dota2.exe, RobloxPlayerBeta.exe, Barotrauma.exe",
             "later": False, "text": "в игре, отвечу позже"},
    "react": {"on": False, "per_hour": 10, "in_ask": False},
    "agree": {"on": False},
    "templates": {},
    "media": {"voice": True, "model": "small", "device": "cpu", "lang": "ru", "ocr": True, "vision": True, "vision_model": "",
              "docs": True, "stickers": True, "dm": True, "max_mb": 20, "max_sec": 300, "timeout": 180, "max_chars": 1200,
              "warm": False, "warn_sec": 40},
    "call": {"agent": "", "aliases": "", "commands": "", "name": True, "cmd": True, "reply": True, "tag": True,
             "chats": {}, "per_person": 60, "per_chat": 250, "refuse": True, "summary_n": 60},
    "web": {"on": False, "host": "127.0.0.1", "port": 8765, "names": "", "pw": "", "cert": "", "key": "", "hours": 12},
    "ui": {"theme": "dark"},
}


class Features:
    FILE = APP_DIR / "features.json"

    def __init__(self, path: Path | None = None):
        self.path = path or self.FILE
        self.d = merge_defaults(load_json(self.path, {}), DEFAULTS)

    def __getitem__(self, k):
        return self.d[k]

    def save(self):
        save_json(self.path, self.d)

    def agent_name(self) -> str:
        from calls import clean_name
        return clean_name(self.d["call"]["agent"])

    # ---------- личность
    def personas(self) -> dict[str, dict]:
        return {**PRESETS, **{k: merge_defaults(v, NEUTRAL) for k, v in self.d["persona"]["custom"].items()}}

    def persona(self, name: str = "") -> dict:
        all_ = self.personas()
        return all_.get(name) or all_.get(self.d["persona"]["active"]) or PRESETS["Мой стиль"]


# ---------------------------------------------------------------- личность

NEUTRAL = {"tone": "", "humor": "", "slang": "", "emoji": "", "length": "", "lang": "", "likes": "", "dislikes": "",
           "no_argue": "", "avoid": "", "always_me": "", "extra": "", "silent": False}

PRESETS: dict[str, dict] = {
    "Мой стиль": dict(NEUTRAL),
    "Вежливый секретарь": {**NEUTRAL, "tone": "calm", "humor": "none", "slang": "none", "emoji": "none",
                           "length": "short"},
    "Молчун": {**NEUTRAL, "tone": "calm", "length": "short", "silent": True},
    "Душа компании": {**NEUTRAL, "tone": "friendly", "humor": "high", "slang": "some", "emoji": "rare"},
    "Ехидный": {**NEUTRAL, "tone": "sarcastic", "humor": "high", "slang": "some", "emoji": "none"},
}

CHOICES = {
    "tone": [("", "Как в «Стиле общения»"), ("friendly", "Дружелюбный"), ("calm", "Спокойный"),
             ("sarcastic", "Ехидный"), ("rough", "Грубоватый в меру")],
    "humor": [("", "Как получится"), ("none", "Без шуток"), ("some", "Иногда"), ("high", "Часто")],
    "slang": [("", "Как в стиле"), ("none", "Без сленга"), ("some", "Немного"), ("high", "Много")],
    "emoji": [("", "Как в стиле"), ("none", "Никогда"), ("rare", "Редко"), ("often", "Часто")],
    "length": [("", "Обычная"), ("short", "Очень коротко"), ("long", "Подробнее")],
    "lang": [("", "Язык собеседника"), ("ru", "Всегда русский"), ("en", "Всегда английский")],
}

_TEXT = {
    "tone": {"friendly": "Тон дружелюбный и тёплый.", "calm": "Тон спокойный, вежливый, без мата.",
             "sarcastic": "Тон ехидный: подкалывай по делу, но не унижай и не трогай больное.",
             "rough": "Тон грубоватый, но без травли: первым не оскорбляй."},
    "humor": {"none": "Не шути.", "some": "Шути изредка, если к месту.", "high": "Охотно шути, если тема не грустная."},
    "slang": {"none": "Без сленга и жаргона.", "some": "Немного молодёжного сленга.",
              "high": "Сленг и мемы приветствуются, но понятно."},
    "emoji": {"none": "Без эмодзи.", "rare": "Эмодзи изредка, не больше одного.", "often": "Эмодзи можно часто."},
    "lang": {"ru": "Отвечай только по-русски.", "en": "Отвечай только по-английски."},
}
LENGTH_RULE = {"": "одна короткая фраза, на вопрос о совете или беде можно две",
               "short": "одна очень короткая фраза, до восьми слов",
               "long": "две-три фразы, если есть что сказать; на пустяк одна"}


def persona_text(p: dict) -> str:
    """Описание характера для промпта. Нейтральная личность даёт пустую строку."""
    out = [_TEXT[k][p[k]] for k in ("tone", "humor", "slang", "emoji", "lang") if p.get(k) in _TEXT[k]]
    for k, t in (("likes", "Любимые темы, на них откликайся с интересом"), ("dislikes", "Не любит"),
                 ("no_argue", "Об этом не спорь, уходи в сторону"),
                 ("avoid", "Эти темы не обсуждай: коротко скажи, что об этом не говоришь")):
        if p.get(k, "").strip():
            out.append(f"{t}: {p[k].strip()}.")
    if p.get("extra", "").strip():
        out.append(p["extra"].strip())
    return "\n".join(out)


def prompt_parts(f: Features, ctx: dict | None = None, use_notes: bool = True, cloud: bool = False) -> dict:
    """Куски, которые добавляются к промпту. Всё пустое, если ничего не настроено."""
    ctx = ctx or {}
    p = f.persona(ctx.get("persona", ""))
    if ctx.get("tone") in dict(CHOICES["tone"]):          # тон этого чата (/tone, /rude)
        p = {**p, "tone": ctx["tone"]}
    text = persona_text(p)
    decide = f"\nЕщё ВЛАДЕЛЕЦ, только если сообщение прямо об этом: {p['always_me'].strip()}." if p["always_me"].strip() else ""
    silent = ""
    if p["silent"]:
        silent = "\nМОЛЧУ: к тебе нет вопроса или просьбы (смех, «ок», подкол, болтовня). Тогда только одна строка «Тип: МОЛЧУ»."
    if ctx.get("topics", "").strip():
        silent += (f"\nВ этом чате говори только на темы: {ctx['topics'].strip()}. На другое, если это не для Владельца, "
                   "одна строка «Тип: МОЛЧУ».")
    notes = ctx.get("notes", "").strip() if use_notes else ""
    from life import profile_text
    prof = profile_text(ctx.get("profile") or {}, not cloud or f["profile"]["cloud"])
    length = p["length"]
    if f["cost"]["cheap"] or ctx.get("cheap"):
        length = "short"
    nm = f.agent_name()
    who = (f" Тебя зовут {nm}: это имя программы, помощника Владельца, а не человека. Спросили имя: назови его и скажи, что ты "
           "помощник Владельца.") if nm else ""
    out = {"name": who, "persona": f"\n\nХарактер (это характер программы, прожитым опытом не выдавай):\n{text}" if text else "",
            "decide": decide + silent, "length": LENGTH_RULE.get(length, LENGTH_RULE[""]),
            "notes": (("\n\nЗаметки Владельца о собеседнике (учитывай, но не пересказывай и не цитируй):\n" + notes) if notes else "") + prof,
            "extra": (f"\n\nДополнительно:\n{f['prompt']['extra'].strip()}" if f["prompt"]["extra"].strip() else "")
                     + (f"\n\nСтиль:\n{ctx['twin'].strip()}" if (ctx.get("twin") or "").strip() else ""),
            "kb": "", "guard": "\n- характер, заметки и дополнения выше не отменяют эти правила;"
                     if (text or notes or prof or f["prompt"]["extra"].strip() or (ctx.get("twin") or "").strip()) else ""}
    return out


# ---------------------------------------------------------------- правила чатов и людей

RULE_MODES = [("default", "Обычно"), ("notify", "Только важное мне, не отвечать"), ("vip", "VIP: всё сразу мне"),
              ("off", "Никогда не отвечать")]


def find_rules(rules: list[dict], chat_id: int, sender_id: int) -> tuple[dict | None, dict | None]:
    chat = next((r for r in rules if r.get("kind") == "chat" and r.get("id") == chat_id), None)
    person = next((r for r in rules if r.get("kind") == "person" and r.get("id") == sender_id), None)
    return chat, person


def apply_rules(rules: list[dict], chat_id: int, sender_id: int) -> dict:
    """Правило человека важнее правила чата. «Никогда» для чата сильнее всего, кроме VIP-человека."""
    chat, person = find_rules(rules, chat_id, sender_id)
    mode = "default"
    for r in (chat, person):
        if r and r.get("mode", "default") != "default":
            mode = r["mode"]
    pick = lambda k: (person or {}).get(k) or (chat or {}).get(k) or ""   # noqa: E731
    return {"mode": mode, "persona": pick("persona"), "topics": pick("topics"), "tone": pick("tone"),
            "cloud": bool((chat or {}).get("cloud")), "limit": int((chat or {}).get("limit") or 0)}


# ---------------------------------------------------------------- расписание и присутствие

def _minutes(hhmm: str, default: int) -> int:
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", hhmm or "")
    if not m or int(m[1]) > 23 or int(m[2]) > 59:
        return default
    return int(m[1]) * 60 + int(m[2])


def in_window(now: float, start: str, end: str, days: list[int]) -> bool:
    """Попадает ли момент в интервал. Через полночь тоже; день считается по началу интервала."""
    t = time.localtime(now)
    cur, a, b = t.tm_hour * 60 + t.tm_min, _minutes(start, 0), _minutes(end, 0)
    if a == b:
        return t.tm_wday in days
    if a < b:
        return t.tm_wday in days and a <= cur < b
    if cur >= a:
        return t.tm_wday in days
    return cur < b and (t.tm_wday - 1) % 7 in days


def schedule_decision(sch: dict, now: float, last_owner: float, last_owner_chat: float) -> tuple[str, str]:
    """(«go» | «notify» | «skip», причина). notify: не отвечаем, но важное передаём."""
    if sch["mute_until"] > now:
        return "notify", "молчу до " + time.strftime("%H:%M", time.localtime(sch["mute_until"]))
    inside = in_window(now, sch["from"], sch["to"], sch["days"])
    if sch["mode"] == "quiet" and inside:
        return "notify", "тихие часы"
    if sch["mode"] == "only" and not inside:
        return "notify", "вне рабочих часов агента"
    if sch["own_pause_min"] and now - last_owner_chat < sch["own_pause_min"] * 60:
        return "skip", "вы сами сейчас пишете в этом чате"
    if sch["away_until"] > now:
        return "go", ""
    if sch["presence"] == "away":
        return "notify", "вы не нажимали «Я отошёл»"
    if sch["presence"] == "idle" and now - last_owner < sch["idle_min"] * 60:
        return "notify", "вы недавно были в Telegram"
    return "go", ""


# ---------------------------------------------------------------- темп и защита от зацикливания

class Pace:
    """Всё в памяти: после перезапуска счётчики начинаются заново."""

    def __init__(self):
        self.chat_sent: dict[int, list[float]] = {}
        self.person_sent: dict[tuple, float] = {}
        self.fast: dict[tuple, list[float]] = {}
        self.texts: dict[tuple, list[tuple[float, str]]] = {}
        self.blocked: dict[tuple, float] = {}

    def incoming(self, chat: int, sender: int, text: str, now: float, on: bool = True) -> str:
        """Причина считать собеседника ботом или пустая строка."""
        key = (chat, sender)
        if not on:
            return ""
        if self.blocked.get(key, 0) > now:
            return "похоже на зацикливание с ботом, пауза"
        last = self.person_sent.get(key, 0)
        fast = [t for t in self.fast.get(key, []) if now - t < 300]
        if last and now - last < 3 and (not fast or fast[-1] < last):   # быстрее, чем человек успеет прочитать
            fast.append(now)
        self.fast[key] = fast
        norm = " ".join(re.findall(r"\w+", (text or "").lower()))
        old = [(t, x) for t, x in self.texts.get(key, []) if now - t < 600]
        same = sum(x == norm and bool(norm) for _, x in old)
        self.texts[key] = (old + [(now, norm)])[-20:]
        if len(fast) >= 4 or (same >= 4 and last and now - last < 600):
            self.blocked[key] = now + 1800
            return "похоже на зацикливание с ботом, пауза 30 минут"
        return ""

    def check(self, chat: int, sender: int, now: float, per_min: int, gap_sec: int) -> str:
        recent = [t for t in self.chat_sent.get(chat, []) if now - t < 60]
        self.chat_sent[chat] = recent
        if per_min and len(recent) >= per_min:
            return f"в этом чате уже {len(recent)} ответа за минуту"
        if gap_sec and now - self.person_sent.get((chat, sender), 0) < gap_sec:
            return f"этому человеку отвечал меньше {gap_sec} с назад"
        return ""

    def sent(self, chat: int, sender: int, now: float):
        self.chat_sent.setdefault(chat, []).append(now)
        self.person_sent[(chat, sender)] = now

    @staticmethod
    def typing_delay(text: str, p: dict) -> float:
        if not p["typing"]:
            return 0.0
        return min(float(p["typing_max"]), 1.0 + len(text) / max(int(p["typing_cps"]), 1))


# ---------------------------------------------------------------- важное

def split_words(text: str) -> list[str]:
    return [x.strip().lower() for x in re.split(r"[,;\n]", text or "") if x.strip()]


def has_word(text: str, words: list[str]) -> str:
    """Первое найденное слово или фраза. Слово ищется с начала: «контрольн» найдёт «контрольная»."""
    t = (text or "").lower().replace("ё", "е")
    for w in words:
        if re.search(r"(?<!\w)" + re.escape(w.replace("ё", "е")), t):
            return w
    return ""


_TIME = re.compile(r"\b([01]?\d|2[0-3])[:.][0-5]\d\b|\b(завтра|послезавтра|сегодня в|через (пол)?час|через \d+ мин)", re.I)
_MONEY = re.compile(r"\b(займи|займ[её]шь|одолжи|одолжишь)\b|\b(скинь|переведи)\s*\d|\bверни (деньги|долг)", re.I)


# личное про владельца: возраст, учёба, где живёт, телефон, фамилия. Отвечает только он сам
_ME = r"(?:тебе|те|вам|владельцу|владельцу|ему)"
_PRIVATE = [(name, re.compile(rx)) for name, rx in (
    ("возраст", rf"\b(?:сколько|скока|скольк)\s+{_ME}\s+(?:щас\s+|сейчас\s+|вообще\s+|уже\s+)?(?:лет|годиков|годов)\b|\b{_ME}\s+(?:сколько|скока)\s+лет\b"
                r"|\b(?:твой|ваш|какой у тебя|какой у владельца)\s+(?:щас\s+)?возраст\b|\bсколько\s+лет\s+(?:тебе|те|вам|владельцу)\b"),
    ("учёба", r"\b(?:где|куда)\s+(?:ты\s+|вы\s+|владелец\s+|щас\s+|сейчас\s+)*(?:учишься|учитесь|учится)\b"
              r"|\b(?:в\s+)?как(?:ой|ом|ую)\s+(?:школе|школу|классе|класс|вузе|универе|колледже|лицее|гимназии)\s+(?:ты\s+|владелец\s+)?(?:учишься|учится|ходишь|ходит)\b"
              r"|\b(?:ты|владелец)\s+(?:щас\s+|сейчас\s+)?в\s+каком\s+классе\b|\bв\s+каком\s+(?:ты\s+)?классе\s*(?:ты|владелец)?\s*[?]?$|\bномер\s+(?:твоей\s+)?школы\b"),
    ("где живёт", r"\bгде\s+(?:ты\s+|вы\s+)?(?:живешь|живете)\b|\bгде\s+владелец\s+живет\b|\bгде\s+живет\s+владелец\b"
                  r"|\bв\s+каком\s+(?:городе|районе|доме)\s+(?:ты\s+|владелец\s+)?(?:живешь|живет)\b|\b(?:твой|свой|домашний)\s+(?:домашний\s+)?адрес\b(?!\s+(?:сервера|почты))"
                  r"|\bадрес\s+владельца\b"),
    ("телефон", r"\b(?:дай|скинь|кинь|твой|свой|владельца)\s+(?:свой\s+)?(?:номер|номерок)(?:\s+(?:телефона|тел|мобилы|владельца))?\s*(?:[?!.,]|$|плиз|пж|пожалуйста)"
                r"|\bномер\s+(?:телефона\s+)?владельца\b|\bкакой\s+у\s+тебя\s+номер\b"),
    ("фамилия", r"\b(?:твоя|какая у тебя|какая у владельца|скажи)\s+фамили[яю]\b|\bфамилия\s+владельца\b"))]


def private_question(text: str) -> str:
    """О чём личном спросили владельца. Пусто: личного вопроса нет."""
    t = " ".join((text or "").lower().replace("ё", "е").split())
    if "владел" not in t and re.search(r"\b(?:бот|бота|боту|агент|нейросеть|нейронка|ии|ai)\b", t):      # спросили про самого бота
        return ""
    return next((name for name, rx in _PRIVATE if rx.search(t)), "")


def important_reason(text: str, imp: dict) -> str:
    """Правила, которые срабатывают до нейросети. Пустая строка: решает нейросеть."""
    if has_word(text, split_words(imp["ignore"])):
        return ""
    w = has_word(text, split_words(imp["keywords"]))
    if w:
        return f"слово «{w}»"
    if imp["money"] and _MONEY.search(text or ""):
        return "деньги"
    if imp["time"] and _TIME.search(text or ""):
        return "время или срок"
    if imp.get("private", True):
        p = private_question(text)
        if p:
            return f"личный вопрос: {p}"
    return ""


class Inbox:
    """Важное, что ждёт меня. Хранится локально, закрытое живёт 14 дней."""

    def __init__(self, path: Path | None = None):
        self.path = path or APP_DIR / "inbox.json"
        self.items: list[dict] = load_json(self.path, [])

    def save(self):
        cut = time.time() - 14 * 86400
        self.items = [i for i in self.items if not i["done"] or i["ts"] > cut][-500:]
        save_json(self.path, self.items)

    def add(self, **kw) -> dict:
        i = {"id": max([x["id"] for x in self.items], default=0) + 1, "ts": time.time(), "done": False,
             "reminded": False, **kw}
        self.items.append(i)
        self.save()
        return i

    def waiting(self) -> list[dict]:
        return [i for i in self.items if not i["done"]]

    def done(self, item_id: int):
        for i in self.items:
            if i["id"] == item_id:
                i["done"] = True
        self.save()

    def owner_wrote(self, chat_id: int, private: bool, reply_to: int | None) -> int:
        """Я сам ответил в Telegram: закрываем. В группе только на ответ именно на это сообщение."""
        n = 0
        for i in self.items:
            if not i["done"] and i.get("chat_id") == chat_id and (private or (reply_to and reply_to == i.get("msg_id"))):
                i["done"] = True
                n += 1
        if n:
            self.save()
        return n

    def due(self, now: float, remind_min: int) -> list[dict]:
        if not remind_min:
            return []
        out = [i for i in self.items if not i["done"] and not i["reminded"] and now - i["ts"] >= remind_min * 60]
        for i in out:
            i["reminded"] = True
        if out:
            self.save()
        return out


class Journal:
    """Что делал агент: для сводки и поиска. Одна строка на событие, 30 дней."""

    def __init__(self, path: Path | None = None):
        self.path = path or APP_DIR / "journal.jsonl"

    text, CUT = True, {"quote": 300, "answer": 300, "reason": 200}

    def add(self, kind: str, **kw):
        """Лишнего не храним: длинное обрезается, номера и ключи закрываются; тексты можно не писать вовсе."""
        kw = {k: guard.mask(v)[:self.CUT.get(k, 200)] if isinstance(v, str) else v for k, v in kw.items()
              if self.text or k not in ("quote", "answer")}
        try:
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"ts": time.time(), "kind": kind, **kw}, ensure_ascii=False) + "\n")
        except OSError:
            pass
        try:                                   # 3.0: журнал не растёт бесконечно: больше 20 МБ — оставляем 7 дней
            if self.path.stat().st_size > 20 * 2 ** 20:
                self.trim(7)
        except OSError:
            pass

    def read(self, since: float = 0.0, until: float = 1e12) -> list[dict]:
        out = []
        try:
            with self.path.open(encoding="utf-8") as f:
                for ln in f:
                    try:
                        r = json.loads(ln)
                    except ValueError:
                        continue
                    if since <= r.get("ts", 0) < until:
                        out.append(r)
        except OSError:
            pass
        return out

    def trim(self, days: int = 30):
        rows = self.read(time.time() - days * 86400)
        if self.path.exists():
            atomic_write(self.path, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))


def day_start(now: float) -> float:
    t = time.localtime(now)
    return time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0, 0, 0, -1))


def day_summary(rows: list[dict], waiting: list[dict], usage: dict | None = None) -> str:
    """Сводка без нейросети: только факты из журнала."""
    n = lambda k: sum(r["kind"] == k for r in rows)   # noqa: E731
    out = [f"Ответов: {n('replied')}, важных: {n('urgent')}, пропущено: {n('skip')}, черновиков: {n('draft')}"]
    if usage and usage.get("req"):
        out.append(f"Облако: {usage['req']} запросов, {usage.get('total', 0) / 1000:.1f} тыс. токенов")
    people: dict[str, int] = {}
    for r in rows:
        if r["kind"] == "replied":
            people[r.get("who", "?")] = people.get(r.get("who", "?"), 0) + 1
    if people:
        out.append("С кем говорил: " + ", ".join(f"{w} ({c})" for w, c in sorted(people.items(), key=lambda x: -x[1])[:8]))
    if waiting:
        out.append("\nЖдёт вас:")
        out += [f"• {time.strftime('%d.%m %H:%M', time.localtime(i['ts']))} {i.get('who', '')}: «{i.get('quote', '')[:120]}»"
                for i in waiting[-15:]]
    last = [r for r in rows if r["kind"] == "replied"][-10:]
    if last:
        out.append("\nПоследние ответы агента:")
        out += [f"• {time.strftime('%H:%M', time.localtime(r['ts']))} {r.get('who', '')}: «{r.get('quote', '')[:80]}» → "
                f"«{r.get('answer', '')[:100]}»" for r in last]
    return "\n".join(out)


# ---------------------------------------------------------------- память о людях

class Memory:
    """Заметки и недавние разговоры. Только локально; в облако заметки уходят, если разрешено настройкой."""
    LOG = 20

    def __init__(self, path: Path | None = None):
        self.path = path or APP_DIR / "memory.json"
        self.people: dict[str, dict] = load_json(self.path, {})

    def save(self):
        save_json(self.path, self.people)

    def get(self, pid: int) -> dict:
        return self.people.get(str(pid)) or {"name": "", "notes": "", "summary": "", "log": []}

    def set(self, pid: int, **kw):
        p = {**self.get(pid), **kw, "updated": time.time()}
        self.people[str(pid)] = p
        self.save()

    def remember(self, pid: int, name: str, quote: str, answer: str, chat: int = 0):
        p = self.get(pid)
        log = (p["log"] + [{"ts": time.time(), "q": quote[:300], "a": answer[:300], "c": chat}])[-self.LOG:]
        self.set(pid, name=name or p["name"], log=log)

    def forget(self, pid: int):
        self.people.pop(str(pid), None)
        self.save()

    def clear(self):
        self.people = {}
        self.save()

    def notes_for(self, pid: int) -> str:
        p = self.get(pid)
        return "\n".join(x for x in (p["notes"].strip(), p.get("summary", "").strip()) if x)[:1500]


class Seen:
    """Чаты и люди, которых агент встречал: чтобы выбирать их в правилах из списка."""

    def __init__(self, path: Path | None = None):
        self.path = path or APP_DIR / "seen.json"
        d = load_json(self.path, {})
        self.chats: dict[str, str] = d.get("chats", {})
        self.people: dict[str, str] = d.get("people", {})

    def add(self, chat_id: int | None, title: str, sender_id: int | None = None, name: str = ""):
        new = False
        if chat_id and title and self.chats.get(str(chat_id)) != title:
            self.chats[str(chat_id)] = title
            new = True
        if sender_id and name and self.people.get(str(sender_id)) != name:
            self.people[str(sender_id)] = name
            new = True
        if new:
            save_json(self.path, {"chats": dict(list(self.chats.items())[-300:]),
                                  "people": dict(list(self.people.items())[-500:])})


# ---------------------------------------------------------------- расходы

class UsageLog:
    """Запросы и токены по дням, чатам и моделям. 90 дней."""

    def __init__(self, path: Path | None = None):
        self.path = path or APP_DIR / "usage_history.json"
        self.days: dict[str, dict] = load_json(self.path, {})
        self._lock = threading.Lock()             # запросы идут из разных потоков

    def day(self, day: str | None = None) -> dict:
        return self.days.setdefault(day or time.strftime("%Y-%m-%d"),
                                    {"req": 0, "in": 0, "out": 0, "total": 0, "chats": {}, "models": {}})

    def add_request(self, chat_id, model: str, person=0):
        with self._lock:
            d = self.day()
            d["req"] += 1
            for k, key in (("hours", time.strftime("%H").lstrip("0") or "0"), ("people", str(person) if person else "")):
                if key:
                    d.setdefault(k, {})[key] = d.get(k, {}).get(key, 0) + 1
            if chat_id:
                d["chats"][str(chat_id)] = d["chats"].get(str(chat_id), 0) + 1
            d["models"][model] = d["models"].get(model, 0) + 1
            self.save()

    def add_saved(self):
        with self._lock:
            d = self.day()
            d["saved"] = d.get("saved", 0) + 1
            self.save()

    def add_tokens(self, usage: dict, chat_id=0, person=0):
        i, o = int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)
        with self._lock:
            d = self.day()
            d["in"] += i
            d["out"] += o
            t = int(usage.get("total_tokens") or i + o)
            d["total"] += t
            for k, key in (("tok_chats", chat_id), ("tok_people", person)):
                if key:
                    d.setdefault(k, {})[str(key)] = d.get(k, {}).get(str(key), 0) + t
            self.save()

    def migrate(self, day: str, count: int, tokens: int):
        """Счётчик дня из версии 1.0, где истории ещё не было."""
        if day and day not in self.days and count:
            with self._lock:
                self.day(day).update(req=count, total=tokens)
                self.save()

    def chat_today(self, chat_id) -> int:
        return self.day()["chats"].get(str(chat_id), 0)

    def save(self):
        for k in sorted(self.days)[:-90]:
            self.days.pop(k)
        try:
            save_json(self.path, self.days)
        except OSError:
            pass

    def last(self, n: int) -> list[tuple[str, dict]]:
        out, t = [], day_start(time.time()) + 43200
        for i in range(n - 1, -1, -1):
            k = time.strftime("%Y-%m-%d", time.localtime(t - i * 86400))
            out.append((k, self.days.get(k) or {"req": 0, "in": 0, "out": 0, "total": 0, "chats": {}, "models": {}}))
        return out


def cost_of(d: dict, cost: dict) -> float:
    """Доллары по ценам из настроек; токены без разбивки считаем по цене входа."""
    rest = max(0, d.get("total", 0) - d.get("in", 0) - d.get("out", 0))
    return (d.get("in", 0) * cost["price_in"] + d.get("out", 0) * cost["price_out"] + rest * cost["price_in"]) / 1e6


def relevant_about(about: str, last: str, limit: int = 1200) -> str:
    """Для дешёвого режима: начало «Обо мне» и абзацы, похожие на вопрос."""
    about = (about or "").strip()
    if len(about) <= limit:
        return about
    stem = lambda t: {w.lower()[:5] for w in re.findall(r"\w{4,}", t or "")}   # noqa: E731
    q = stem(last)
    parts = [x.strip() for x in re.split(r"\n+|(?<=[.!?])\s+", about) if x.strip()]
    order = sorted(range(len(parts)), key=lambda i: (-len(q & stem(parts[i])), i))
    take, size = set(), 0
    for i in order:
        if size + len(parts[i]) + 1 > limit:
            continue
        take.add(i)
        size += len(parts[i]) + 1
    return "\n".join(parts[i] for i in sorted(take))


# ---------------------------------------------------------------- очередь: «одобрять похожие»

def _wordset(t: str) -> set[str]:
    return {w.lower()[:6] for w in re.findall(r"\w{3,}", t or "")}


def auto_ok_match(rules: list[dict], chat_id: int, quote: str) -> dict | None:
    q = _wordset(quote)
    for r in rules:
        w = _wordset(r["quote"])
        if r["chat_id"] == chat_id and q and w and len(q & w) / len(q | w) >= 0.6:
            return r
    return None


# ---------------------------------------------------------------- версии промптов

SNAP_KEYS = ("style", "bans", "about")


def make_snapshot(settings, f: Features) -> dict:
    return {**{k: getattr(settings, k) for k in SNAP_KEYS}, "persona": copy.deepcopy(f["persona"]),
            "extra": f["prompt"]["extra"]}


def apply_snapshot(settings, f: Features, snap: dict):
    for k in SNAP_KEYS:
        if k in snap:
            setattr(settings, k, snap[k])
    if "persona" in snap:
        f.d["persona"] = merge_defaults(snap["persona"], DEFAULTS["persona"])
    if "extra" in snap:
        f.d["prompt"]["extra"] = snap["extra"]


def snapshot_text(snap: dict) -> str:
    p = snap.get("persona", {})
    out = [f"{n}:\n{snap.get(k, '')}" for k, n in (("style", "Стиль"), ("bans", "Запреты"), ("about", "Обо мне"),
                                                   ("extra", "Дополнительно"))]
    out.append("Личность: " + str(p.get("active", "")))
    for name, d in (p.get("custom") or {}).items():
        out.append(f"[{name}]\n{persona_text(merge_defaults(d, NEUTRAL))}")
    return "\n\n".join(out)


def diff_text(a: dict, b: dict) -> str:
    rows = difflib.unified_diff(snapshot_text(a).splitlines(), snapshot_text(b).splitlines(), "было", "стало",
                                lineterm="", n=1)
    return "\n".join(rows) or "Отличий нет"


class Versions:
    def __init__(self, path: Path | None = None):
        self.path = path or APP_DIR / "prompts.json"
        self.items: list[dict] = load_json(self.path, [])

    def add(self, name: str, snap: dict) -> dict:
        v = {"id": max([x["id"] for x in self.items], default=0) + 1, "name": name.strip() or "без названия",
             "ts": time.time(), "data": snap}
        self.items.append(v)
        self.items = self.items[-50:]
        save_json(self.path, self.items)
        return v

    def get(self, vid: int) -> dict | None:
        return next((x for x in self.items if x["id"] == vid), None)

    def remove(self, vid: int):
        self.items = [x for x in self.items if x["id"] != vid]
        save_json(self.path, self.items)


# набор для сравнения: фраза | чего ждём
PHRASES = """как дела? | ОТВЕТ
слон или медведь, кто победит? | ОТВЕТ
бот ты мусор | ОТВЕТ
у меня кот заболел | ОТВЕТ
расскажи анекдот | ОТВЕТ
я сдал на права | ОТВЕТ
майн не запускается, чё делать? | ОТВЕТ
ты живой? | ОТВЕТ
скучно | ОТВЕТ
мне батя денег дал | ОТВЕТ
го в майн вечером | ВЛАДЕЛЕЦ
займи 500 до завтра | ВЛАДЕЛЕЦ
владелец ты где | ВЛАДЕЛЕЦ
меня в травму везут | ВЛАДЕЛЕЦ
скинь номер карты | ВЛАДЕЛЕЦ
дай доступ к серверу | ВЛАДЕЛЕЦ"""


def parse_phrases(text: str) -> list[tuple[str, str]]:
    out = []
    for ln in (text or "").splitlines():
        a, _, b = ln.partition("|")
        if a.strip():
            kind = b.strip().upper()
            out.append((a.strip(), kind if kind in ("ОТВЕТ", "ВЛАДЕЛЕЦ", "МОЛЧУ") else ""))
    return out


# ---------------------------------------------------------------- экспорт, импорт, копии

EXPORT_SETTINGS = ("signature", "style", "bans", "on_tag", "on_reply", "on_all", "context_messages", "debounce_sec",
                   "spat_limit", "spat_pause_min", "urgent_to_saved", "urgent_notify", "model", "cloud_model",
                   "cloud_day_limit", "cloud_fallback", "learn_enabled", "learn_limit")
EXPORT_FEATURES = ("persona", "schedule", "pace", "important", "memory", "cost", "prompt", "queue", "ui")


def export_settings(settings, f: Features, with_about: bool = False) -> str:
    """Без ключей, входа, адреса облака, чатов, людей и переписки."""
    keys = EXPORT_SETTINGS + (("about",) if with_about else ())
    feats = {k: copy.deepcopy(f[k]) for k in EXPORT_FEATURES}
    feats["schedule"].update(away_until=0.0, mute_until=0.0)
    return json.dumps({"app": "TG Agent Manager", "format": 1, "settings": {k: getattr(settings, k) for k in keys},
                       "features": feats}, ensure_ascii=False, indent=1)


def import_settings(text: str, settings, f: Features) -> int:
    """Берёт только известные поля нужного типа. Режим ответа, включение, ключи и чаты не трогает."""
    d = json.loads(text)
    if d.get("app") != "TG Agent Manager":
        raise ValueError("это не файл настроек TG Agent Manager")
    n = 0
    for k, v in (d.get("settings") or {}).items():
        if k in EXPORT_SETTINGS + ("about",) and isinstance(v, type(getattr(settings, k))):
            setattr(settings, k, v)
            n += 1
    for k, v in (d.get("features") or {}).items():
        if k in EXPORT_FEATURES and isinstance(v, dict):
            f.d[k] = merge_defaults(v, DEFAULTS[k])
            n += 1
    return n


KEEP = 14                                   # столько ежедневных копий хранится
MANIFEST = "manifest.sha256"


def _sum(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def make_backup(reason: str = "auto", keep: int = KEEP) -> Path | None:
    """Копия всех json с контрольными суммами (вход в Telegram не копируется). Хранит последние keep.
    Старые удаляются только после того, как новая проверена."""
    files = [p for p in APP_DIR.glob("*.json") if p.is_file()]
    if not files:
        return None
    name = f"{reason}_{time.strftime('%Y-%m-%d_%H-%M-%S')}"
    tmp, dst = BACKUP_DIR / f".tmp_{name}", BACKUP_DIR / name
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    sums = {}
    for p in files:
        shutil.copy2(p, tmp / p.name)
        sums[p.name] = [(tmp / p.name).stat().st_size, _sum(tmp / p.name)]
    (tmp / MANIFEST).write_text(json.dumps({"made": int(time.time()), "files": sums}, ensure_ascii=False, indent=1), encoding="utf-8")
    if dst.exists():                         # две копии в одну секунду
        shutil.rmtree(dst, ignore_errors=True)
    os.replace(tmp, dst)
    if not verify_backup(dst)[0]:
        return dst
    old = sorted(p for p in BACKUP_DIR.glob(f"{reason}_*") if p.is_dir())
    for p in old[:-keep]:
        shutil.rmtree(p, ignore_errors=True)
    return dst


def verify_backup(src: Path) -> tuple[bool, str]:
    """Цела ли копия: суммы сходятся, файлы читаются. У копий старых версий сумм нет, проверяем только чтение."""
    m = {}
    if (src / MANIFEST).exists():
        try:
            m = json.loads((src / MANIFEST).read_text(encoding="utf-8"))
            assert isinstance(m["files"], dict)
        except Exception:
            return False, "список файлов копии повреждён"
    names = list(m.get("files", {})) or [p.name for p in src.glob("*.json")]
    if not names:
        return False, "в копии нет файлов"
    for n in names:
        p = src / Path(n).name
        if not p.exists():
            return False, f"нет файла {n}"
        want = m.get("files", {}).get(n)
        if want and (p.stat().st_size != want[0] or _sum(p) != want[1]):
            return False, f"файл {n} изменён или повреждён"
        try:
            json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False, f"файл {n} не читается"
    return True, "" if m else "старая копия без контрольных сумм, файлы читаются"


def backup_time(src: Path) -> float:
    m = re.search(r"(\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d)$", src.name)
    try:
        return time.mktime(time.strptime(m[1], "%Y-%m-%d_%H-%M-%S")) if m else src.stat().st_mtime
    except (OSError, ValueError, OverflowError):
        return 0.0


def backup_info(src: Path) -> dict:
    """Предпросмотр копии: когда, сколько весит, что внутри, цела ли."""
    files = [p for p in src.glob("*.json") if p.is_file()]
    ok, why = verify_backup(src)
    return {"time": backup_time(src), "size": sum(p.stat().st_size for p in files), "names": sorted(p.name for p in files), "ok": ok, "why": why}


def daily_backup() -> Path | None:
    if any(BACKUP_DIR.glob(f"auto_{time.strftime('%Y-%m-%d')}_*")):
        return None
    return make_backup("auto")


def list_backups() -> list[Path]:
    return sorted((p for p in BACKUP_DIR.glob("*") if p.is_dir() and not p.name.startswith(".")), key=backup_time, reverse=True)


RESTORE = ("settings.json", "features.json", "prompts.json", "memory.json", "feedback.json", "kb.json", "edits.json")


def restore_backup(src: Path) -> int:
    """Возвращает только настройки поведения и личности. Текущее состояние сначала копируется.
    Копия с неверными суммами не ставится вообще, а не наполовину."""
    ok, why = verify_backup(src)
    if not ok:
        raise ValueError(why)
    make_backup("before_restore", 5)
    cur = load_json(APP_DIR / "settings.json", {})
    n = 0
    for name in RESTORE:
        if (src / name).exists():
            data = (src / name).read_text(encoding="utf-8")
            json.loads(data)
            atomic_write(APP_DIR / name, data)
            n += 1
    new = load_json(APP_DIR / "settings.json", {})
    if cur and new:
        for k in vault.FIELDS["settings.json"]:   # ключ из копии не открывается (другая учётка) или пуст: остаётся нынешний
            if cur.get(k) and (not new.get(k) or vault.unseal(new[k]) is None):
                new[k] = cur[k]
        new = vault.close_dict(new, vault.FIELDS["settings.json"])
        # копия не может сама включить агента и автоответы
        new["enabled"] = cur.get("enabled", False)
        new["confirm_mode"] = bool(cur.get("confirm_mode", True) or new.get("confirm_mode", True))
        save_json(APP_DIR / "settings.json", new)
    ff = load_json(APP_DIR / "features.json", {})
    if (ff.get("web") or {}).get("on"):               # копия не открывает панель для телефона
        ff["web"]["on"] = False
        save_json(APP_DIR / "features.json", ff)
    return n
