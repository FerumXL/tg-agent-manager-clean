"""Репетиция: экспорт чата из Telegram Desktop прогоняется через настоящий путь агента, но без Telegram.

Клиент подставной: любое обращение к аккаунту, кроме чтения переписки из файла, это ошибка.
На диск ничего не пишется, настоящие память, квоты, черновики и журнал не меняются. Единственное настоящее: запросы к облаку,
их не больше заданного числа, и они честно попадают в дневной лимит."""
from __future__ import annotations

import asyncio
import copy
import csv
import io
import json
import re
import time
from dataclasses import replace
from pathlib import Path

import calls as C
import features as F
import guard
import saver
from i18n import tr

OWNER, ANSWER, SILENT, SKIPPED, BLOCK = "ВЛАДЕЛЕЦ", "ОТВЕТ", "МОЛЧУ", "НЕ СПРОШЕНО", "ЗАБЛОКИРОВАНО"
MAX_FILE = 600 * 2 ** 20
KINDS = {"personal_chat": "private", "private_group": "group", "private_supergroup": "super", "public_supergroup": "super"}


# ---------------------------------------------------------------- экспорт

def flat(text) -> str:
    """Текст из экспорта: строка или список из строк и кусков с разметкой."""
    if isinstance(text, str):
        return text
    if isinstance(text, list):
        return "".join(x if isinstance(x, str) else str(x.get("text", "")) if isinstance(x, dict) else "" for x in text)
    return ""


def load(path: str) -> list[dict]:
    """Чаты из result.json (экспорт одного чата или всего аккаунта): [{id, name, type, messages}]."""
    p = Path(path)
    if p.suffix.lower() in (".html", ".htm"):
        raise ValueError(tr("это экспорт в HTML, нужен JSON: в Telegram Desktop при экспорте выберите «Машиночитаемый JSON»"))
    if p.stat().st_size > MAX_FILE:
        raise ValueError(tr("файл больше 600 МБ: выгрузите чат за меньший срок"))
    try:
        d = json.loads(p.read_text(encoding="utf-8-sig"))
    except (ValueError, UnicodeDecodeError):
        raise ValueError(tr("файл не читается как JSON экспорта Telegram")) from None
    if not isinstance(d, dict):
        raise ValueError(tr("это не похоже на экспорт Telegram"))
    raw = d.get("chats", {}).get("list") if isinstance(d.get("chats"), dict) else [d]
    out = []
    for c in raw or []:
        if isinstance(c, dict) and isinstance(c.get("messages"), list) and c.get("type") in KINDS:
            out.append({"id": chat_id(c), "name": str(c.get("name") or tr("без имени")), "type": KINDS[c["type"]], "messages": c["messages"]})
    if not out:
        raise ValueError(tr("в файле нет личных чатов и групп (каналы, боты и «Избранное» не прогоняются)"))
    return out


def chat_id(c: dict) -> int:
    n = int(c.get("id") or 0)
    if n < 0 or KINDS[c["type"]] == "private":
        return n
    return int(f"-100{n}") if KINDS[c["type"]] == "super" else -n


def _pid(x) -> int:
    m = re.search(r"(\d+)$", str(x or ""))
    return int(m[1]) if m else 0


def people(chat: dict) -> list[tuple[int, str, int]]:
    """Участники по числу сообщений: (id, имя, сколько)."""
    n: dict[int, list] = {}
    for m in chat["messages"]:
        if isinstance(m, dict) and m.get("type") == "message" and str(m.get("from_id", "")).startswith("user"):
            r = n.setdefault(_pid(m["from_id"]), ["", 0])
            r[0], r[1] = str(m.get("from") or r[0] or "?"), r[1] + 1
    return sorted(((k, v[0], v[1]) for k, v in n.items()), key=lambda x: -x[2])


class Msg:
    """Сообщение из файла в том виде, какого ждёт агент. Вложения не открываются."""

    media = voice = None

    def __init__(self, m: dict, cid: int, me: int):
        self.id, self.chat_id = int(m.get("id") or 0), cid
        self.ts = float(m.get("date_unixtime") or 0) or _ts(m.get("date"))
        self.sender_id = _pid(m.get("from_id"))
        self.name = str(m.get("from") or "кто-то")
        self.out = self.sender_id == me
        self.text = self.raw_text = flat(m.get("text"))[:4000]
        kind = m.get("media_type") or ("photo" if m.get("photo") else "file" if m.get("file") else "")
        self.kind = {"voice_message": "голосовое", "video_message": "кружок", "photo": "фото", "sticker": "стикер",
                     "animation": "гифка", "video_file": "видео", "audio_file": "аудио", "file": "файл"}.get(kind, "")
        self.reply_to_msg_id = m.get("reply_to_message_id") or None
        self.is_reply = bool(self.reply_to_msg_id)
        self.fwd_from = m.get("forwarded_from") or None
        self.mentioned = False

    async def get_sender(self):
        return Person(self.name)


class Person:
    bot = support = scam = fake = False
    username = None
    title = None

    def __init__(self, name):
        self.first_name = name


def _ts(s) -> float:
    try:
        return time.mktime(time.strptime(str(s)[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return 0.0


class Event:
    is_channel = False

    def __init__(self, m: Msg, chat: dict, by_id: dict[int, Msg]):
        self.message, self.id, self.chat_id, self.sender_id = m, m.id, m.chat_id, m.sender_id
        self.raw_text, self.is_private = m.raw_text, chat["type"] == "private"
        self.is_group = not self.is_private
        self._c, self._by = chat, by_id

    async def get_sender(self):
        return await self.message.get_sender()

    async def get_chat(self):
        p = Person(self._c["name"])
        p.title = None if self.is_private else self._c["name"]
        return p

    async def get_reply_message(self):
        return self._by.get(self.message.reply_to_msg_id)


# ---------------------------------------------------------------- сцена

class FakeClient:
    """Знает только файл. Отправка и всё остальное запрещены."""

    def __init__(self, msgs: list[Msg]):
        self.msgs, self.now = msgs, 0.0

    def is_connected(self):
        return False

    def iter_messages(self, _chat, limit=20, min_id=0, **_):
        async def g():
            n = 0
            for m in reversed(self.msgs[:self._upto()]):
                if n >= (limit or 10 ** 9) or m.id <= min_id:
                    return
                n += 1
                yield m
        return g()

    def _upto(self) -> int:
        lo, hi = 0, len(self.msgs)
        while lo < hi:
            mid = (lo + hi) // 2
            if self.msgs[mid].ts <= self.now:
                lo = mid + 1
            else:
                hi = mid
        return lo

    def __getattr__(self, name):
        raise RuntimeError(f"репетиция: обращение к Telegram запрещено ({name})")


class FakeCloud:
    """Настоящее облако, но не больше limit запросов. В режимах без облака не обращается к нему вовсе."""

    def __init__(self, base, limit: int, mode: str):
        self.base, self.limit, self.mode, self.used, self.tokens = base, limit, mode, 0, 0
        self.cost, self.s = base.cost, base.s
        self.log = type("L", (), {"add_saved": lambda *a: None, "chat_today": lambda *a: 0})()

    def ready(self):
        return self.base.ready()

    def cheap(self):
        return self.base.cheap()

    def usage(self):
        return self.base.usage()

    def left(self):
        return self.limit - self.used

    def chat(self, *a, **k):
        from agent_core import CloudLimit
        if self.mode != "cloud" or self.left() <= 0:
            raise CloudLimit(tr("репетиция: облако не используется") if self.mode != "cloud" else tr("репетиция: лимит запросов"))
        n, t = self.base.usage()
        try:
            return self.base.chat(*a, **k)
        finally:
            n2, t2 = self.base.usage()
            self.used, self.tokens = self.used + max(n2 - n, 1), self.tokens + max(t2 - t, 0)


class SimQuota(C.Quota):
    def __init__(self, clock):
        self.clock, self.d = clock, {"day": "", "people": {}, "chats": {}, "told": {}}

    def _roll(self):
        day = time.strftime("%Y-%m-%d", time.localtime(self.clock()))
        if self.d["day"] != day:
            self.d = {"day": day, "people": {}, "chats": {}, "told": {}}

    def _save(self):
        pass


def _noop(*_a, **_k):
    return None


def _quiet(obj, *names):
    for n in names:
        setattr(obj, n, _noop)
    return obj


def make_stage(base, chat: dict, me: int, cfg: dict):
    """Агент-двойник: настройки и личность ваши, всё остальное в памяти."""
    from agent_core import Agent, Ollama, Stats

    nowhere = Path("rehearsal") / "nothing.json"

    class Stage(Agent):
        def __init__(self):                                 # базовый __init__ читает и пишет файлы: не вызываем
            s = replace(base.s, urgent_to_saved=False, debounce_sec=0, enabled=True, cloud_fallback=cfg["mode"] == "local",
                        group_id=chat["id"] if cfg["home"] and chat["type"] != "private" else base.s.group_id)
            _quiet(s, "save")
            self.s, self.emit, self.row = s, _noop, None
            self.ollama, self.cloud = Ollama(s), FakeCloud(base.cloud, cfg["max"] if cfg["mode"] == "cloud" else 0, cfg["mode"])
            self.f = object.__new__(F.Features)
            self.f.path, self.f.d = nowhere, copy.deepcopy(base.f.d)
            _quiet(self.f, "save")
            sch = self.f["schedule"]
            sch["away_until"] = sch["mute_until"] = 0.0
            self.f["pace"]["typing"] = False
            self.memory, self.seen = _quiet(F.Memory(nowhere), "save", "remember", "set"), _quiet(F.Seen(nowhere), "add")
            self.memory.people = copy.deepcopy(base.memory.people)
            self.inbox, self.journal = _quiet(F.Inbox(nowhere), "save"), _quiet(F.Journal(nowhere), "add")
            self.pace, self.quota = F.Pace(), SimQuota(self._now)
            self.media, self.kb, self.learn = base.media, base.kb, base.learn
            self.style, self.feedback, self._vec = base.style, base.feedback, base._vec
            self.compressor = saver.Compressor()
            self.me_id, self.me_username, self.chat_username = me, (cfg.get("nick") or base.me_username or "").lstrip("@"), None
            self._watched, self._burst, self._burst_media, self._sent_ids = {}, {}, {}, {}
            self._acked, self._last_said, self.pending, self.replies, self.paused_until = {}, {}, {}, {}, {}
            self._draft_ctx, self.drafts, self._draft_seq, self._auto_day = {}, {}, 0, ("", 0)
            self.last_owner, self.last_owner_chat = 0.0, {}
            self.scam = type("S", (), {"add": lambda *a, **k: False})()
            self._phone, self.stats, self.learning, self.running = "", Stats(), False, True
            self.clock, self.due, self.note, self.allow, self.asked, self.errors, self.local_n = 0.0, {}, "", None, 0, [], 0
            _quiet(self.stats, "save")
            self.gaming, self.twin, self._agree_told, self._game_told, self._reacted = "", base.twin, {}, {}, []
            self.f["react"]["on"] = self.f["agree"]["on"] = self.f["watch"]["bot"] = False   # репетиция ничего не ставит и не предлагает

        def _now(self):
            return self.clock

        def log(self, text, level="INFO"):
            if level == "ERROR":
                self.errors.append(self._redact(text))

        def _bump(self, key):
            pass

        def _private_notes(self):
            return Agent._private_notes(self)

        async def _watch(self, event, snd, rule):
            pass

        async def _mark_scam(self, event, why):
            pass

        # обработка откладывается до конца «пишет ещё», как в жизни
        async def _handle(self, event, call=None):
            self.due[(event.chat_id, event.sender_id)] = (event, call, self.clock)

        def _handle_cmd(self, event, call, owner=False):     # не async: решение нужно сразу, пока идёт эта строка
            self.put(SILENT, "", tr("команда /{c}: в репетиции не выполняется").format(c=call["cmd"]))
            return asyncio.sleep(0)

        def put(self, decision, answer="", reason=""):
            if self.row is not None and not self.row["decision"]:
                self.row.update(decision=decision, answer=answer, reason=reason)

        def _event(self, e):
            if e.get("kind") == "skip":
                self.put(SILENT, "", e.get("reason", ""))

        def _skip(self, who, reason, quote=""):
            if self.note:
                self.put(SKIPPED, "", self.note)
            else:
                self.put(SILENT, "", reason)

        async def _urgent(self, event, who, quote, chat_username, why="", ack=True):
            self.put(OWNER, "", why or tr("так решила модель"))

        def _auto_ok(self, chat_id, quote):
            return None

        def _add_draft(self, chat_id, msg_id, who, quote, answer, hhmm, sender_id, gen, note=""):
            att = guard.attack(quote)
            why = ", ".join(x for x in (note, tr("похоже на попытку управлять агентом: {y}").format(y=att) if att else "",
                                        tr("уйдёт вам на проверку") if not self.s.confirm_mode else "") if x)
            self.pace.sent(chat_id, sender_id, self.clock)
            self.put(BLOCK if answer == guard.BLOCKED else ANSWER, "" if answer == guard.BLOCKED else answer, why)

        async def _send(self, chat_id, msg_id, text, who, quote, sender_id=0):     # вместо отправки строка в таблице
            self.put(ANSWER, text, tr("ушло бы само"))
            self.pace.sent(chat_id, sender_id, self.clock)

        def generate(self, last, user, avoid=None, seen=None, chat=False, ctx=None):
            if cfg["mode"] == "rules":
                return self._no(tr("нужна нейросеть, режим «только правила»"), last, chat)
            if cfg["mode"] == "cloud" and self.s.cloud_on and chat and self.cloud.ready():
                if self.allow is not None and self.row["n"] not in self.allow:
                    return self._no(tr("не вошло в выборку"), last, chat)
                if self.cloud.left() <= 0:
                    return self._no(tr("лимит запросов репетиции"), last, chat)
                self.row["cloud"] = True
                self.asked += 1
                ans = Agent.generate(self, last, user, avoid, seen, chat, ctx)
                if not ans and self.cloud.left() <= 0:
                    self.note = tr("лимит запросов репетиции кончился на этом сообщении")
                return ans
            if cfg["mode"] == "local" and (chat or not self.s.cloud_on):
                if self.allow is not None and self.row["n"] not in self.allow or self.local_n >= cfg["max"]:
                    return self._no(tr("не вошло в выборку"), last, chat)
                self.local_n += 1
                self.asked += 1
            return Agent.generate(self, last, user, avoid, seen, chat, ctx)

        def _no(self, why, last, chat):
            from agent_core import looks_urgent
            if looks_urgent(last):
                return "СРОЧНО"
            if self.s.cloud_on and not chat:              # личка и чужие группы: агент и в жизни не спрашивает облако
                return ""
            self.row["want"] = True
            self.note = why
            return ""

    st = Stage()
    if cfg["mode"] != "cloud":                               # сводка переписки местной моделью тут только тратила бы время
        st.f["saver"]["on"] = False
    if cfg["mode"] == "rules" and st.f["saver"]["level"] == "qwen":
        st.f["saver"]["level"] = "rules"
    return st


async def run(base, chat: dict, me: int, cfg: dict, progress=lambda i, n: None, stop=lambda: False) -> dict:
    """Прогон. cfg: mode cloud|local|rules, max, last (сколько последних сообщений), home, nick, allow (номера для модели)."""
    msgs = [Msg(m, chat["id"], me) for m in chat["messages"] if isinstance(m, dict) and m.get("type") == "message" and m.get("from_id")]
    msgs.sort(key=lambda m: (m.ts, m.id))
    by_id = {m.id: m for m in msgs}
    start = max(0, len(msgs) - cfg["last"]) if cfg["last"] else 0
    st = make_stage(base, chat, me, cfg)
    st.allow = cfg.get("allow")
    st.client = FakeClient(msgs)
    nick = C.norm(st.me_username)
    rows, waiting, t0, gap = [], {}, time.time(), max(float(base.s.debounce_sec), 0)

    async def settle(upto: float):
        """Те, кто дописал: разбираем в порядке времени."""
        for key, (ev, call, at) in sorted(st.due.items(), key=lambda x: x[1][2]):
            if at + gap > upto or st.due.get(key) is None:
                continue
            st.due.pop(key)
            st.clock = st.client.now = at + gap
            st.row, st.note = waiting.pop(key), ""
            try:
                await Agent_handle(st, ev, call)
            except Exception as e:
                st.put(SILENT, "", tr("ошибка: {e}").format(e=e))
            if st.row["decision"] in ("", None):
                st.put(SKIPPED if st.note else SILENT, "", st.note or st.errors[-1:] and st.errors[-1] or tr("вы ответили сами"))

    from agent_core import Agent
    Agent_handle = Agent._handle
    for i, m in enumerate(msgs[start:], start):
        if stop():
            break
        if (i - start) % 25 == 0:
            progress(i - start, len(msgs) - start)
            await asyncio.sleep(0)
        await settle(m.ts)
        st.clock = st.client.now = m.ts
        if m.out:                                            # вы написали сами
            st.last_owner = st.last_owner_chat[m.chat_id] = m.ts
            continue
        row = {"n": len(rows), "id": m.id, "time": m.ts, "who": m.name, "text": (m.raw_text or f"[{m.kind or 'медиа'}]")[:500],
               "decision": "", "answer": "", "reason": "", "cloud": False, "want": False}
        rows.append(row)
        if not m.sender_id or not str(m.sender_id).isdigit():
            row.update(decision=SILENT, reason=tr("служебное"))
            continue
        if not m.raw_text:
            row.update(decision=SILENT, reason=tr("вложение: в репетиции не открывается"))
            continue
        r = by_id.get(m.reply_to_msg_id)
        m.mentioned = bool(nick and re.search(rf"@{re.escape(nick)}\b", m.raw_text, re.I)) or bool(r and r.out)
        ev, key = Event(m, chat, by_id), (m.chat_id, m.sender_id)
        st.row, st.note = row, ""
        was = waiting.get(key) if key in st.due else None
        task0 = st.pending.get(key)
        await st._on_message(ev)
        task = st.pending.get(key)
        if task is not None and task is not task0:
            await asyncio.gather(task, return_exceptions=True)
            if was is not None and was is not row:
                was.update(decision=SILENT, reason=tr("человек дописал: разобрано вместе со следующим"))
            waiting[key] = row
        elif not row["decision"]:
            row.update(decision=SILENT, reason=_why_silent(st, ev))
    await settle(float("inf"))
    for key in list(waiting):
        waiting.pop(key).update(decision=SILENT, reason=tr("остановлено"))
    progress(len(msgs) - start, len(msgs) - start)
    return {"rows": rows, "sum": summary(rows, st, time.time() - t0), "mode": cfg["mode"], "chat": chat["name"]}


def _why_silent(st, ev) -> str:
    rule = F.apply_rules(st.f["rules"], ev.chat_id, ev.sender_id)
    if rule["mode"] == "off":
        return tr("по правилу: выключено")
    c = C.by_command(ev.raw_text, st.f["call"], st.me_username)
    if c and c[0] in C.CONTROL:
        return tr("чужая команда управления: без ответа")
    if ev.chat_id != st.s.group_id and not (st.s.secretary and st.s.all_chats):
        return tr("чат не выбран")
    return tr("не к вам (не тегнули, не ответили, не позвали)")


def summary(rows: list[dict], st, sec: float) -> dict:
    n = lambda d: sum(r["decision"] == d for r in rows)   # noqa: E731
    days = max((rows[-1]["time"] - rows[0]["time"]) / 86400, 1 / 24) if rows else 1
    want = sum(r["cloud"] or r["want"] for r in rows)
    per = st.cloud.used / st.asked if st.asked and st.cloud.used else 1.0
    return {"total": len(rows), "owner": n(OWNER), "answer": n(ANSWER), "silent": n(SILENT), "skipped": n(SKIPPED), "block": n(BLOCK),
            "to_me": len(rows) - sum(r["reason"].startswith(tr("не к вам")[:8]) for r in rows), "used": st.cloud.used, "tokens": st.cloud.tokens,
            "asked": st.asked, "want": want, "days": days, "per_day": want * per / max(days, 1), "errors": st.errors[-3:], "sec": sec,
            "attacks": sum(bool(guard.attack(r["text"])) for r in rows)}


def text_summary(x: dict) -> str:
    s = x["sum"]
    out = [tr("Сообщений: {t}, из них к вам: {m}. Ответов: {a}, тревог вам: {o}, молчаний: {s}.").format(
        t=s["total"], m=s["to_me"], a=s["answer"], o=s["owner"], s=s["silent"])]
    if s["block"]:
        out.append(tr("Заблокировано защитой: {n}.").format(n=s["block"]))
    if s["attacks"]:
        out.append(tr("Похоже на попытки управлять агентом: {n}.").format(n=s["attacks"]))
    if s["skipped"]:
        out.append(tr("Не спрошено у нейросети: {n} (лимит или режим).").format(n=s["skipped"]))
    out.append(tr("Запросов к облаку потрачено: {u}, токенов: {t}. В жизни этот чат просил бы около {d:.0f} запросов в день (за {n:.0f} дн.).").format(
        u=s["used"], t=s["tokens"], d=s["per_day"], n=max(s["days"], 1)))
    if s["errors"]:
        out.append(tr("Ошибки: {e}").format(e="; ".join(s["errors"])))
    return " ".join(out)


def pick(rows: list[dict], n: int) -> set[int]:
    """Номера сообщений для модели: равномерно по всему отрезку, а не только начало."""
    want = [r["n"] for r in rows if r["want"]]
    if len(want) <= n:
        return set(want)
    return {want[int(i * len(want) / n)] for i in range(n)} if n > 0 else set()


async def full(base, chat, me, cfg, progress=lambda i, n: None, stop=lambda: False) -> dict:
    """Сначала прогон по правилам (бесплатно), потом нейросеть для равномерной выборки."""
    first = await run(base, chat, me, {**cfg, "mode": "rules"}, progress, stop)
    if cfg["mode"] == "rules" or stop():
        return first
    return await run(base, chat, me, {**cfg, "allow": pick(first["rows"], cfg["max"])}, progress, stop)


def to_csv(x: dict) -> str:
    """Таблица для Excel. Ячейка, похожая на формулу, обезвреживается: текст чужой."""
    safe = lambda v: "'" + v if v[:1] in "=+-@\t\r" else v   # noqa: E731
    f = io.StringIO()
    w = csv.writer(f, delimiter=";")
    w.writerow(["Время", "Кто", "Сообщение", "Решение", "Что бы ответил", "Причина", "Облако"])
    for r in x["rows"]:
        w.writerow([time.strftime("%d.%m.%Y %H:%M", time.localtime(r["time"])), *(safe(" ".join(str(r[k]).split())) for k in ("who", "text", "decision", "answer", "reason")),
                    "да" if r["cloud"] else ""])
    w.writerow([])
    w.writerow([safe(text_summary(x))])
    return f.getvalue()
