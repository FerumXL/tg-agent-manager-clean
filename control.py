"""Пульт в Telegram: черновики в «Избранное» и в личного бота, действия только из аккаунта владельца."""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

import calls as C
import features as F
import guard
import panic
import remote as R
import vault
from i18n import tr

BOT_FILE = F.APP_DIR / "bot.json"
API = "https://api.telegram.org"
MARK = "🤖 "                        # все сообщения агента владельцу начинаются так: их нельзя спутать с командой

SEND = {"+", "ок", "ok", "да", "отправить", "отправь", "send", "👍", "✅"}
MORE = {"?", "еще", "другой", "другой вариант", "еще вариант", "more", "🔄"}
NO = {"-", "нет", "отклонить", "отклони", "не отвечать", "no", "👎", "❌"}


def parse_reply(text: str) -> tuple[str, str]:
    """(send | more | no | edit | "", свой текст)."""
    t = (text or "").strip()
    if t.startswith("=") and t[1:].strip():
        return "edit", t[1:].strip()
    m = re.match(r"-\s*([^\W\d].*)$", t, re.S)
    if m:                                           # «- грубо»: отклонить и запомнить причину
        return "no", m[1].strip()[:80]
    k = C.norm(t) if len(t) < 2 else C.norm(t).strip(" .!")
    for what, words in (("send", SEND), ("more", MORE), ("no", NO)):
        if k in words:
            return what, ""
    return "", ""


def draft_key(d) -> str:
    """Кнопка подтверждает именно этот текст: сменился текст или номер достался другому черновику, кнопка не сработает."""
    h = hashlib.sha1(f"{d.created}|{d.chat_id}|{d.text}".encode()).hexdigest()[:8]
    return f"{d.id}.{h}"


def draft_text(d) -> str:
    return f"{MARK}Черновик №{d.id}\n{d.sender}: «{d.quote[:500]}»" + (f"\nПеревод: {d.tr}" if getattr(d, "tr", "") else "") + f"\n\nОтвет:\n{d.text}" + (f"\n\n{d.note}" if d.note else "")


HOWTO = "\n\nОтветьте на это сообщение: + отправить, ? другой вариант, - отклонить (можно с причиной: - грубо), =текст отправить свой"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


class BotApi:
    """Личный бот владельца. Токен вставляет сам владелец, хранится в bot.json, в экспорт не попадает."""

    def __init__(self, path: Path | None = None, base: str = API):
        self.path, self.base = path or BOT_FILE, base
        self.d = F.load_json(self.path, {"token": ""})
        self.lost = vault.open_dict(self.d, ("token",))
        guard.secret(self.d.get("token", ""))

    @property
    def token(self) -> str:
        return self.d.get("token", "")

    def set_token(self, t: str):
        t = t.strip()
        if t and not re.fullmatch(r"\d{5,15}:[\w-]{30,60}", t):
            raise ValueError(tr("это не похоже на токен бота"))
        self.d, self.lost = {"token": t}, {}
        guard.secret(t)
        F.save_json(self.path, vault.close_dict(self.d, ("token",)))

    def call(self, method: str, wait: float = 15, **params):
        req = urllib.request.Request(f"{self.base}/bot{self.token}/{method}", json.dumps(params).encode(),
                                     {"Content-Type": "application/json", "User-Agent": "TGAgentManager"})
        try:
            with urllib.request.build_opener(_NoRedirect).open(req, timeout=wait) as r:
                d = json.loads(r.read())
        except urllib.error.HTTPError as e:
            try:
                why = json.loads(e.read()).get("description", "")
            except Exception:
                why = ""
            raise RuntimeError(f"бот: HTTP {e.code} {why}".strip()) from None      # адрес с токеном в текст не попадает
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise RuntimeError(f"бот: нет связи ({type(getattr(e, 'reason', e)).__name__})") from None
        if not d.get("ok"):
            raise RuntimeError("бот: " + str(d.get("description", "ошибка")))
        return d["result"]


class Control:
    def __init__(self, agent):
        self.a = agent
        self.bot = BotApi()
        self.saved: dict[int, str] = {}                  # id сообщения в «Избранном» → ключ черновика
        self.where: dict[int, dict] = {}                 # номер черновика → {"saved": id, "bot": id}
        self._busy: set[int] = set()
        self._task: asyncio.Task | None = None
        self.bot_name = ""

    @property
    def cfg(self) -> dict:
        return self.a.f["control"]

    # ---------- сообщения владельцу
    async def to_owner(self, text: str) -> int:
        """Ответ только в «Избранное»."""
        m = await self.a.client.send_message("me", text if text.startswith(MARK) else MARK + text)
        mid = getattr(m, "id", 0)
        self.a._sent_ids[(self.a.me_id, mid)] = None
        return mid

    async def reply_owner(self, text: str):
        """Результат моей команды: в «Избранное», а если оно выключено и есть бот, боту."""
        if not self.cfg["saved"] and self.bot_on():
            await self._say(MARK + text)
        else:
            await self.to_owner(text)

    def bot_on(self) -> bool:
        return bool(self.cfg["bot"] and self.bot.token and self.a.me_id)

    @staticmethod
    def buttons(d) -> dict:
        k = draft_key(d)
        return {"inline_keyboard": [[{"text": "Отправить", "callback_data": f"send|{k}"},
                                     {"text": "Другой вариант", "callback_data": f"more|{k}"}],
                                    [{"text": "Править", "callback_data": f"fix|{k}"},
                                     {"text": "Отклонить", "callback_data": f"no|{k}"}]]}

    async def on_draft(self, d):
        """Новый черновик: копия владельцу. Ошибка не мешает очереди."""
        w = self.where.setdefault(d.id, {})
        if self.cfg["saved"]:
            try:
                w["saved"] = await self.to_owner(draft_text(d) + HOWTO)
                self.saved[w["saved"]] = draft_key(d)
            except Exception as e:
                self.a.log(tr("черновик не продублирован в «Избранное»: {e}").format(e=e), "WARN")
        if self.bot_on():
            try:
                r = await asyncio.to_thread(self.bot.call, "sendMessage", chat_id=self.a.me_id, text=draft_text(d)[:4000],
                                            reply_markup=self.buttons(d))
                w["bot"] = r["message_id"]
            except Exception as e:
                self.a.log(str(e), "WARN")

    async def on_change(self, d):
        """Текст черновика сменился: старые кнопки больше не действуют."""
        await self._edit(d.id, draft_text(d), self.buttons(d), HOWTO, draft_key(d))

    async def on_done(self, draft_id: int, what: str):
        await self._edit(draft_id, f"{MARK}Черновик №{draft_id}: {what}", None, "", "")
        self.where.pop(draft_id, None)

    async def _edit(self, draft_id: int, text: str, markup, tail: str, key: str):
        w = self.where.get(draft_id) or {}
        if w.get("saved"):
            if key:
                self.saved[w["saved"]] = key
            else:
                self.saved.pop(w["saved"], None)
            try:
                await self.a.client.edit_message("me", w["saved"], text + tail)
            except Exception:
                pass
        if w.get("bot") and self.bot_on():
            try:
                await asyncio.to_thread(self.bot.call, "editMessageText", chat_id=self.a.me_id, message_id=w["bot"], text=text[:4000],
                                        **({"reply_markup": markup} if markup else {}))
            except Exception:
                pass

    # ---------- действия
    async def act(self, what: str, key: str, text: str = "", strict: bool = True) -> str:
        """Единственное место, где решение из Telegram применяется к черновику."""
        panic.check()
        num = int(key.split(".")[0]) if key.split(".")[0].isdigit() else 0
        d = self.a.drafts.get(num)
        if d is None:
            return "этого черновика уже нет"
        if strict and key != draft_key(d):
            return "черновик изменился, смотрите новый текст"
        if num in self._busy or num in self.a._sending:
            return "уже делаю"
        self._busy.add(num)
        try:
            if what in ("send", "edit"):
                await self.a.send_draft(num, text or None)
                self.a.emit("draft_gone", {"id": num})
                return "отправлено"
            if what == "no":
                self.a.reject_draft(num, text)
                self.a.emit("draft_gone", {"id": num})
                return "отклонено"
            if what == "more":
                if not await self.a.regenerate(num):
                    return "другого варианта не получилось"
                self.a.emit("draft_text", {"id": num, "text": d.text})
                return "вот другой вариант"
            return "не понял"
        finally:
            self._busy.discard(num)

    async def on_saved(self, event) -> bool:
        """Мой ответ в «Избранном» на черновик. True: это было решение по черновику."""
        key = self.saved.get(getattr(event.message, "reply_to_msg_id", None) or 0)
        if not key or getattr(event.message, "fwd_from", None):
            return False
        what, text = parse_reply(event.raw_text)
        if not what:
            await self.to_owner("не понял. " + HOWTO.strip())
            return True
        try:
            res = await self.act(what, key, text)
        except Exception as e:
            res = f"не получилось: {e}"
        if res not in ("отправлено", "отклонено", "вот другой вариант"):
            await self.to_owner(res)
        return True

    async def command(self, cmd: str, rest: str) -> str:
        if cmd == "drafts":
            return "\n\n".join(f"№{d.id} {d.sender}: «{d.quote[:120]}»\n→ {d.text[:300]}" for d in self.a.drafts.values()) or "Черновиков нет"
        m = re.match(r"\D{0,2}(\d+)\s*(.*)", rest, re.S)
        if not m:
            return f"Напишите номер: /{cmd} 5 (номера покажет /drafts)"
        what = {"ok": "edit" if m[2].strip() else "send", "more": "more", "no": "no"}[cmd]
        res = await self.act(what, m[1], m[2].strip(), strict=False)
        d = self.a.drafts.get(int(m[1]))
        return f"№{m[1]}: {res}" + (f"\n→ {d.text}" if d and cmd == "more" else "")

    # ---------- бот
    async def check_bot(self) -> str:
        r = await asyncio.to_thread(self.bot.call, "getMe")
        self.bot_name = r.get("username", "")
        return self.bot_name

    def start(self):
        if self.bot_on() and (self._task is None or self._task.done()):
            self._task = asyncio.ensure_future(self._poll())

    def stop(self):
        if self._task:
            self._task.cancel()
            self._task = None

    async def _poll(self):
        """Опрос бота, пока агент включён. Старые нажатия, накопленные без нас, пропускаем."""
        offset, wait, fresh = 0, 5, True
        while self.a.running and self.bot_on():
            try:
                if fresh:
                    old = await asyncio.to_thread(self.bot.call, "getUpdates", 15, offset=-1, timeout=0)
                    offset, fresh = (old[-1]["update_id"] + 1 if old else 0), False
                ups = await asyncio.to_thread(self.bot.call, "getUpdates", 35, offset=offset, timeout=25,
                                              allowed_updates=["message", "callback_query"])
                wait = 5
                for u in ups:
                    offset = u["update_id"] + 1
                    await self.on_update(u)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.a.log(str(e), "WARN")
                await asyncio.sleep(wait)
                wait = min(wait * 2, 300)

    async def say_watch(self, text: str):
        """Уведомление слежения: только мне через моего бота."""
        if self.bot_on():
            await self._say(MARK + text)

    async def _say(self, text: str):
        await asyncio.to_thread(self.bot.call, "sendMessage", chat_id=self.a.me_id, text=text[:4000])

    async def on_update(self, u: dict):
        """Чужие нажатия и сообщения не замечаем: сверяем номер аккаунта владельца."""
        q, m = u.get("callback_query"), u.get("message")
        src = q or m or {}
        if not self.a.me_id or (src.get("from") or {}).get("id") != self.a.me_id or not self.a.running:
            return
        if q:
            what, _, key = str(q.get("data", "")).partition("|")
            try:
                res = ("Пришлите свой текст: в «Избранном» ответьте на черновик =ваш текст, или /edit "
                       f"{key.split('.')[0]} ваш текст") if what == "fix" else await self.act(what, key)
            except Exception as e:
                res = f"не получилось: {e}"
            await asyncio.to_thread(self.bot.call, "answerCallbackQuery", callback_query_id=q["id"], text=res[:190])
            return
        if (m.get("chat") or {}).get("type") != "private" or any(k in m for k in ("forward_origin", "forward_date", "via_bot")):
            return
        cmd = R.parse(m.get("text", ""), self.bot_name)
        if not cmd or cmd[0] == "d" or cmd[0] in R.NEED_CHAT:
            txt = R.HELP
        elif cmd[0] == "panic":
            panic.trigger("бот")                         # сначала запрет, потом ответ
            await self._say("Агент выключен. Включить можно только в программе")
            return
        elif not self.a._rate.ok(time.time()):
            return
        else:
            try:
                txt = await self.a.remote_cmd(cmd[0], cmd[1], None)
            except Exception as e:
                txt = f"не получилось: {e}"
            self.a.journal.add("cmd", chat_id=self.a.me_id, chat="бот", who="вы", quote="/" + cmd[0], reason="команда боту")
        await self._say(txt)
