"""Этап D: мои задачи и напоминания, договорённости, отложенная отправка, игры, реакции. Без Qt, Telegram и сети."""
from __future__ import annotations

import re
import subprocess
import sys
import time
from pathlib import Path

import features as F

# ---------------------------------------------------------------- время из обычной фразы

DAYS = {"пн": 0, "понедельник": 0, "вт": 1, "вторник": 1, "ср": 2, "среду": 2, "среда": 2, "чт": 3, "четверг": 3,
        "пт": 4, "пятницу": 4, "пятница": 4, "сб": 5, "субботу": 5, "суббота": 5, "вс": 6, "воскресенье": 6}
PARTS = {"утром": 9, "днем": 13, "днём": 13, "вечером": 19, "ночью": 23}
_REL = re.compile(r"(?:через\s+)(?:(\d{1,3})\s*(минут\w*|мин|м|час\w*|ч|дн\w*|день|д)|(полчаса|час))(?=\W|$)", re.I)
_DAY = r"(?<![а-яёa-z])(сегодня|завтра|послезавтра|(?:в|во)\s+(?:" + "|".join(sorted(DAYS, key=len, reverse=True)) + r"))(?![а-яёa-z])"
_AT = r"(?:(?:в|к)\s+)?(\d{1,2})(?:[:.](\d{2}))?(?:\s*час\w*)?"
_ABS = re.compile(rf"(?:{_DAY}\s*(?:(?:в|к)\s+(\d{{1,2}})(?:[:.](\d{{2}}))?|(утром|дн[её]м|вечером|ночью))?)|(?:(?<![а-яёa-z])(?:в|к)\s+(\d{{1,2}})(?:[:.](\d{{2}}))?(?=\W|$))|(?:(?<!\d)(\d{{1,2}}):(\d{{2}})(?!\d))", re.I)


def when(text: str, now: float) -> tuple[float, str]:
    """(момент, остаток фразы). Понимает «через 30 минут», «завтра в 18», «в пятницу вечером», «в 18:30», «18:30». 0: время не найдено."""
    t = text or ""
    m = re.search(r"(?<!\d)(\d{1,2})\.(\d{1,2})\s+(?:в\s+)?(\d{1,2}):(\d{2})(?!\d)", t)      # «05.12 17:00»
    if m and 1 <= int(m[2]) <= 12 and 1 <= int(m[1]) <= 31 and int(m[3]) < 24 and int(m[4]) < 60:
        lt = time.localtime(now)
        at = time.mktime((lt.tm_year, int(m[2]), int(m[1]), int(m[3]), int(m[4]), 0, 0, 0, -1))
        if at <= now - 86400:
            at = time.mktime((lt.tm_year + 1, int(m[2]), int(m[1]), int(m[3]), int(m[4]), 0, 0, 0, -1))
        if now < at <= now + 366 * 86400:
            return at, _cut(t, m)
    m = _REL.search(t)
    if m:
        if m[3]:
            sec = 1800 if m[3].lower() == "полчаса" else 3600
        else:
            u = m[2].lower()
            sec = int(m[1]) * (60 if u.startswith("м") else 3600 if u.startswith("ч") else 86400)
        if 60 <= sec <= 31 * 86400:
            return now + sec, _cut(t, m)
    for m in _ABS.finditer(t):
        day, h, mi, part = m[1], m[2] or m[5] or m[7], m[3] or m[6] or m[8], m[4]
        if not (day or h):
            continue
        h = int(h) if h else PARTS.get((part or "").lower().replace("ё", "е"), 9 if day else -1)
        mi = int(mi or 0)
        if not (0 <= h < 24 and 0 <= mi < 60):
            continue
        lt = time.localtime(now)
        add = 0
        d = (day or "").lower().split()[-1] if day else ""
        if d == "завтра":
            add = 1
        elif d == "послезавтра":
            add = 2
        elif d in DAYS:
            add = (DAYS[d] - lt.tm_wday) % 7 or 7
        if not day and h < 12 and m[5] and not m[6] and h + 12 < 24 and lt.tm_hour >= h:
            h += 12                                       # «в 6» днём это 18:00, если 6 утра уже прошло
        at = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + add, h, mi, 0, 0, 0, -1))
        if at <= now and not day:
            at += 86400
        if at <= now:
            continue
        return at, _cut(t, m)
    return 0.0, t.strip()


def _cut(t: str, m) -> str:
    return " ".join((t[:m.start()] + " " + t[m.end():]).split()).strip(" ,.-")


def what(rest: str) -> str:
    """Суть напоминания без «напомни мне»."""
    r = re.sub(r"(?i)^\s*(?:напомни(?:ть)?|напоминание)\s*(?:мне\s*)?(?:,|что|про|о|об)?\s*", "", rest or "")
    return " ".join(r.split())[:200] or "напоминание"


def hm(ts: float, now: float) -> str:
    lt, ln = time.localtime(ts), time.localtime(now)
    if (lt.tm_year, lt.tm_yday) == (ln.tm_year, ln.tm_yday):
        return time.strftime("%H:%M", lt)
    if ts - now < 2 * 86400 and time.localtime(now + 86400).tm_yday == lt.tm_yday:
        return "завтра " + time.strftime("%H:%M", lt)
    return time.strftime("%d.%m %H:%M", lt)


def day_hm(ts: float, now: float) -> str:
    """Дата и время в виде, который понимает when(): «05.12 17:00»."""
    return time.strftime("%d.%m %H:%M", time.localtime(max(ts, now + 120)))


# ---------------------------------------------------------------- задачи, напоминания, отложенные черновики

class Todo:
    """todo.json: {id, kind: todo|send, text, at, done, fired, ts, draft}. Только мои записи, в чаты не уходят."""
    MAX = 200

    def __init__(self, path: Path | None = None):
        self.path = path or F.APP_DIR / "todo.json"
        self.items: list[dict] = F.load_json(self.path, [])

    def save(self):
        self.items = [i for i in self.items if not i.get("done")][-self.MAX:] + [i for i in self.items if i.get("done")][-30:]
        F.save_json(self.path, self.items)

    def add(self, text: str, at: float = 0.0, kind: str = "todo", **kw) -> dict:
        i = {"id": max([x["id"] for x in self.items], default=0) + 1, "kind": kind, "text": text[:300], "at": at, "done": False,
             "fired": False, "ts": time.time(), **kw}
        self.items.append(i)
        self.save()
        return i

    def get(self, iid: int) -> dict | None:
        return next((i for i in self.items if i["id"] == iid), None)

    def done(self, iid: int) -> bool:
        i = self.get(iid)
        if not i or i["done"]:
            return False
        i["done"] = True
        self.save()
        return True

    def drop(self, iid: int) -> bool:
        n = len(self.items)
        self.items = [i for i in self.items if i["id"] != iid]
        self.save()
        return len(self.items) != n

    def for_draft(self, draft_id: int) -> dict | None:
        return next((i for i in self.items if i["kind"] == "send" and i.get("draft") == draft_id and not i["done"]), None)

    def due(self, now: float) -> list[dict]:
        out = [i for i in self.items if i["at"] and not i["fired"] and not i["done"] and i["at"] <= now]
        for i in out:
            i["fired"] = True
            if i["kind"] == "send":
                i["done"] = True
        if out:
            self.save()
        return out

    def open(self) -> list[dict]:
        return [i for i in self.items if i["kind"] == "todo" and not i["done"]]

    def text(self, now: float) -> str:
        xs = self.open()
        if not xs:
            return "Задач нет. Добавить: /todo купить хлеб, /remind завтра в 18 позвонить"
        rows = [f"{i['id']}. {i['text']}" + (f" (⏰ {hm(i['at'], now)})" if i["at"] and not i["fired"] else "") for i in xs[-30:]]
        later = [i for i in self.items if i["kind"] == "send" and not i["done"]]
        tail = [f"Отложено: черновик №{i['draft']} в {hm(i['at'], now)}" for i in later]
        return "\n".join(["Задачи:"] + rows + tail + ["Готово: /todo готово 3. Удалить: /todo удали 3"])


def saved_minutes(sent: int, edited: int) -> int:
    """Оценка: 30 с на каждый отправленный ответ, который не пришлось писать, и 15 с на правленый."""
    e = min(edited, sent)                                  # правленый ответ тоже отправлен: больше, чем отправлено, не бывает
    return int((sent - e) * 0.5 + e * 0.25 + 0.5)


# ---------------------------------------------------------------- договорённости в чатах

_MEET = re.compile(r"(?i)\b(встрет\w*|встреч\w*|увидимся|созвон\w*|забились|договорились|го|погнали|приходи|приду|буду|зайду|заеду|"
                   r"соберемся|соберёмся|пересечемся|пересечёмся|подъеду|подойду)\b")


def agreement(text: str, now: float) -> tuple[float, str] | None:
    """«встретимся в пятницу в 18» → (когда, о чём). Только предложение напоминания мне, собеседнику ничего."""
    t = " ".join((text or "").split())
    if not t or len(t) > 300 or not _MEET.search(t):
        return None
    at, rest = when(t, now)
    if not at or at - now > 31 * 86400:
        return None
    return at, rest[:120] or t[:120]


# ---------------------------------------------------------------- «Я в игре»

GAMES = "javaw.exe, Minecraft.Windows.exe, cs2.exe, dota2.exe, RobloxPlayerBeta.exe, Barotrauma.exe, GTA5.exe, VALORANT-Win64-Shipping.exe"


def game_list(text: str) -> set[str]:
    return {x.strip().lower() for x in re.split(r"[,\n;]+", text or "") if x.strip()}


def running_names() -> set[str]:
    """Имена запущенных программ (Windows: tasklist). Ничего, кроме имён, не читается."""
    if sys.platform != "win32":
        return set()
    try:
        out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=10,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except Exception:
        return set()
    return {ln.split('","')[0].strip('"').lower() for ln in out.splitlines() if ln.startswith('"')}


def game_on(cfg: dict, names: set[str]) -> str:
    """Имя найденной игры или пусто."""
    if not cfg.get("on"):
        return ""
    hit = sorted(game_list(cfg.get("procs", "")) & names)
    return hit[0] if hit else ""


# ---------------------------------------------------------------- реакции вместо ответов

REACT = ((r"^(?:спс|спасибо|спасиб|благодарю|thx|thanks)\W*$", "❤"), (r"^(?:а?ха(?:ха)+|лол|lol|ржу|ору|кек|😂+|🤣+)\W*$", "😁"),
         (r"^(?:ок|окей|ok|ладно|понял|поняла|принял|договорились|норм|ага|угу|\+)\W*$", "👍"))


def reaction(text: str) -> str:
    """Эмодзи для сообщения, на которое ответ не нужен. Пусто: реакция не подходит."""
    t = " ".join((text or "").lower().split())
    if not t or len(t) > 25:
        return ""
    for rx, emo in REACT:
        if re.match(rx, t):
            return emo
    return ""
