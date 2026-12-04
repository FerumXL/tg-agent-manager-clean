"""3.0: видимая обратная связь на команды, команды обычным языком, /ping, /nocloud, оценки /good /bad /fix,
предложения правил, сигналы «удалил ответ» и «написал сам после агента», серия ответов подряд, недельный отчёт.

Всё, что меняет поведение агента, исполняется только по моей команде или команде второго аккаунта.
Тексты переписки хранятся только локально (edits.json), в журнал и лог не пишутся.
"""
from __future__ import annotations

import asyncio
import re
import time

import calls as C
import features as F
import remote as R
from i18n import tr

OK_EMO, BAD_EMO = "👌", "👎"
_FAIL = re.compile(r"(?i)не получилось|не понял|неверный|не отправил|нет такого|уже нет|не найден|ошибка|не удалось|работает в чате|"
                   r"пишут ответом|работает только|^\W*пример:|напишите номер|^\W*черновика №?\d* нет|не отправилось")
FAR = 30 * 86400                                   # «пока не скажу»: месяц


class OpsMixin:
    _cloud_state = "ok"                              # на уровне класса: облегчённые копии агента (репетиция) без _oinit
    _cloud_told = 0.0
    def _oinit(self):
        self._self_deleted: set[tuple[int, int]] = set()     # удаляли мы сами (подтверждения команд): не сигнал «плохо»
        self._agent_msgs: dict[tuple[int, int], dict] = {}   # мои автоответы: что спросили и что ответили (для /good /bad /fix)
        self._last_agent: dict[int, dict] = {}               # последний ответ агента по чату
        self._streak: dict[int, list[float]] = {}            # время ответов агента по чату без людей между ними
        self._cloud_state = "ok"                             # ok / local / down: уведомляем один раз на смену
        self._cloud_told = 0.0

    # ---------- обратная связь на команду
    @staticmethod
    def ok_text(text: str) -> bool:
        return not _FAIL.search(((text or "").strip().splitlines() or [""])[0])

    async def react_to(self, chat_id: int, msg_id: int, emo: str) -> bool:
        try:
            from telethon.tl.functions.messages import SendReactionRequest
            from telethon.tl.types import ReactionEmoji
            await self.client(SendReactionRequest(peer=chat_id, msg_id=msg_id, reaction=[ReactionEmoji(emoticon=emo)]))
            return True
        except Exception:
            return False

    async def flash(self, chat_id: int, text: str, reply_to: int | None = None) -> int:
        """Короткое сообщение в чат, которое само удаляется через N секунд (настройка «Пульт»)."""
        from control import MARK
        sec = max(3, int(self.f["control"].get("feedback_sec", 15) or 15))
        m = await self.client.send_message(chat_id, MARK + text, reply_to=reply_to)
        mid = getattr(m, "id", 0)
        self._sent_ids[(chat_id, mid)] = None

        async def later():
            await asyncio.sleep(sec)
            self._self_deleted.add((chat_id, mid))
            try:
                await self.client.delete_messages(chat_id, [mid], revoke=True)
            except Exception:
                pass
        asyncio.ensure_future(later())
        return mid

    async def ack(self, event, text: str, here: int | None, dm: int = 0, natural: bool = False):
        """Ответ на мою команду так, чтобы было видно сразу.

        here: чат команды (None: «Избранное»). dm: id второго аккаунта (подробности ему в личку).
        feedback: here — кратко в этот чат, само удаляется, подробно в «Избранное» / личку; saved — только туда; both — и то и другое полностью."""
        cfg = self.f["control"]
        ok = self.ok_text(text)
        mode = cfg.get("feedback", "here")
        if natural and here:                         # фраза остаётся в чате: подтверждаем реакцией
            reacted = await self.react_to(event.chat_id, event.message.id, OK_EMO if ok else BAD_EMO)
            if reacted and len(text) <= 60 and not text.startswith(("жив", "тут")):
                return
        elif here and not cfg["delete_cmd"]:
            await self.react_to(event.chat_id, event.message.id, OK_EMO if ok else BAD_EMO)
        to_dm = bool(dm)
        if here is None or (to_dm and event.is_private):  # «Избранное» или личка второго аккаунта: целиком туда же
            await self._say_full(text, dm)
            return
        first = (text or "").strip().splitlines()[0] if (text or "").strip() else "готово"
        short = first[:110]
        cut = short != (text or "").strip()
        if mode in ("here", "both"):
            tail = (" (подробно в личке)" if to_dm else " (подробно в «Избранном»)") if cut and mode == "here" else ""
            try:
                await self.flash(here, ("" if ok else "❌ ") + (text if mode == "both" else short + tail)[:3500])
            except Exception as e:
                self.log(tr("подтверждение команды в чат не ушло: {e}").format(e=e), "WARN")
                cut = True
        if mode in ("saved", "both") or cut:
            await self._say_full(text, dm)

    async def _say_full(self, text: str, dm: int = 0):
        from control import MARK
        if dm:
            try:
                m = await self.client.send_message(dm, MARK + text[:4000])
                self._sent_ids[(dm, getattr(m, "id", 0))] = None
            except Exception as e:
                self.log(tr("ответ на команду второму аккаунту не ушёл: {e}").format(e=e), "WARN")
        else:
            try:
                await self.control.reply_owner(text)
            except Exception as e:
                self.log(tr("ответ на команду не ушёл: {e}").format(e=e), "ERROR")

    # ---------- /ping
    async def ping_text(self, event=None) -> str:
        from agent_core import __version__
        now = time.time()
        lag = 0.0
        d = getattr(getattr(event, "message", None), "date", None)
        if d is not None:
            try:
                lag = max(0.0, now - d.timestamp())
            except Exception:
                lag = 0.0
        sch = self.f["schedule"]
        mode = "спрашивать меня" if self.s.confirm_mode else "отвечать сам"
        busy = sum(1 for t in self.pending.values() if not t.done())
        cloud = {"ok": "облако", "local": "облако недоступно, отвечает местная", "down": "модели недоступны, молчу"}[self._cloud_state] \
            if self.s.cloud_on else "местная модель"
        parts = [f"жив, {__version__}", "работает" if self.running else "выключен", f"режим «{mode}»", cloud]
        if sch.get("mute_until", 0) > now:
            parts.append(f"молчу везде до {R.hm(sch['mute_until'], now)}")
        here = sch.get("chat_mute", {}).get(str(getattr(event, "chat_id", 0)), 0) if event else 0
        if here > now:
            parts.append("в этом чате молчу")
        parts.append(f"черновиков {len(self.drafts)}, в работе {busy}")
        parts.append(f"задержка {lag:.1f} с")
        return ", ".join(parts)

    # ---------- команды обычным языком
    def natural_of(self, text: str) -> tuple[str, str] | None:
        return R.natural(text, C.aliases(self.f["call"]))

    async def natural_command(self, event, what: str, rest: str, dm: int = 0):
        """«Агент стоп / замолчи / помолчи 10 минут / включись / статус / в этом чате молчи|отвечай». Режимы не меняет."""
        if not self._rate.ok(time.time()):
            return
        chat_id = event.chat_id
        here = None if chat_id == self.me_id else chat_id
        now, sch = time.time(), self.f["schedule"]
        cm = sch.setdefault("chat_mute", {})
        if what in ("stop", "chat_off") and here:
            for k, t in list(self.pending.items()):      # уже начатые ответы в этом чате тоже не уходят
                if k[0] == chat_id and not t.done():
                    t.cancel()
            cm[str(chat_id)] = now + FAR
            text = "Молчу в этом чате, пока не скажете «Агент, в этом чате отвечай». Важное присылаю"
        elif what == "chat_on" and here:
            cm.pop(str(chat_id), None)
            rule, _ = F.find_rules(self.f["rules"], chat_id, 0)
            if rule is not None and rule.get("mode") == "off":
                rule["mode"] = "default"
            text = "В этом чате снова отвечаю"
        elif what in ("stop", "mute", "chat_off"):
            for t in self.pending.values():
                if not t.done():
                    t.cancel()
            sch.update(mute_until=now + FAR, away_until=0.0)
            text = "Молчу везде, пока не скажете «Агент, включись». Важное присылаю"
        elif what == "pause":
            text = await self.remote_cmd("pause", rest, here)
        elif what in ("unmute", "chat_on"):
            if here:
                cm.pop(str(chat_id), None)
            text = await self.remote_cmd("unmute", "", here)
        elif what == "ping":
            text = await self.ping_text(event)
        else:
            return
        self.f.save()
        self.journal.add("cmd", chat_id=chat_id, who="вы (второй аккаунт)" if dm else "вы", quote=f"[фраза: {what}]",
                         reason="команда обычным языком")
        await self.ack(event, text, here, dm, natural=True)

    # ---------- /nocloud
    def nocloud(self, chat_id: int) -> bool:
        return str(chat_id) in {str(x) for x in self.f["nocloud"]}

    def nocloud_cmd(self, chat_id: int | None, title: str = "") -> str:
        lst = self.f["nocloud"]
        if not chat_id:
            names = self.seen.chats
            return ("Никогда в облако: " + ", ".join(str(names.get(str(x), x)) for x in lst)) if lst else \
                "Список «никогда в облако» пуст. Добавить: /nocloud в нужном чате"
        if self.nocloud(chat_id):
            lst[:] = [x for x in lst if str(x) != str(chat_id)]
            self.f.save()
            return "Этот чат снова может уходить в облако (если облако для него включено)"
        lst.append(str(chat_id))
        self.f.save()
        return "Этот чат больше никогда не уходит в облако: только местная модель"

    # ---------- оценки
    def remember_agent_msg(self, chat_id: int, mid: int, quote: str, text: str):
        self.__dict__.setdefault("_agent_msgs", {})
        self.__dict__.setdefault("_last_agent", {})
        self._agent_msgs[(chat_id, mid)] = {"q": (quote or "")[:300], "a": (text or "")[:500], "ts": time.time()}
        while len(self._agent_msgs) > 500:
            self._agent_msgs.pop(next(iter(self._agent_msgs)))
        self._last_agent[chat_id] = {"id": mid, "ts": time.time(), "q": (quote or "")[:300], "a": (text or "")[:500]}

    async def rate_cmd(self, event, cmd: str, rest: str) -> str:
        """/good, /bad причина, /fix как надо: ответом на сообщение агента."""
        target = None
        if getattr(event.message, "reply_to_msg_id", None):
            try:
                target = await event.get_reply_message()
            except Exception:
                target = None
        if target is None:
            return f"/{cmd} пишут ответом на сообщение агента"
        info = self._agent_msgs.get((event.chat_id, target.id))
        sig = self.s.signature or ""
        if info is None:
            if not (target.out or getattr(target, "sender_id", 0) == self.me_id) or not (
                    (event.chat_id, target.id) in self._sent_ids or (sig and sig in (target.text or ""))):
                return f"/{cmd} работает только для ответов агента"
            info = {"q": "", "a": (target.text or "").replace(sig, "").strip() if sig else (target.text or "")}
        chat = event.chat_id
        if cmd == "good":
            self.learn.add("accept", chat, info["q"], info["a"], "", "хорошо (/good)")
            return "Запомнил как хороший ответ"
        if cmd == "fix":
            if not rest.strip():
                return "Пример: /fix да, буду в 8 (ответом на сообщение агента)"
            self.learn.add("edit", chat, info["q"], info["a"], rest.strip()[:500], "/fix")
            return "Запомнил, как надо было ответить"
        why = (rest or "").strip()[:80] or "плохо"
        self.learn.add("reject", chat, info["q"], info["a"], "", why)
        sug = self.suggest_rule(why)
        return "Запомнил как плохой ответ" + (f"\n{sug}" if sug else "")

    def suggest_rule(self, why: str) -> str:
        """Одинаковая причина «плохо» N раз за 30 дней: предлагаю правило. Применяется только /rule ok N."""
        fb = self.f["fb"]
        key = R.norm(why)
        if key in ("", "плохо"):
            return ""
        cut = time.time() - 30 * 86400
        n = sum(1 for i in self.learn.items if i["kind"] in ("reject", "deleted") and i["ts"] > cut and R.norm(i.get("why", "")) == key)
        pend = fb.setdefault("pending", [])
        if n < int(fb.get("suggest_at", 3)) or any(R.norm(p) == key for p in pend + fb["rules"]):
            return ""
        pend.append(why)
        self.f.save()
        return f"Предлагаю правило №{len(pend)}: «Не делай так: {why}». Принять: /rule ok {len(pend)}, отклонить: /rule no {len(pend)}"

    def rule_cmd(self, rest: str) -> str:
        fb = self.f["fb"]
        pend = fb.setdefault("pending", [])
        m = re.match(r"(ok|ок|да|no|нет)\s*№?\s*(\d+)$", R.norm(rest))
        if not m:
            lines = [f"№{i + 1}: {p}" for i, p in enumerate(pend)]
            acc = [f"• {r}" for r in fb["rules"]]
            return "\n".join((["Предложенные правила:"] + lines if lines else ["Предложенных правил нет"])
                             + (["Принятые:"] + acc if acc else []))
        n = int(m[2])
        if not 1 <= n <= len(pend):
            return f"Правила №{n} нет. Список: /rule"
        why = pend.pop(n - 1)
        if m[1] in ("ok", "ок", "да"):
            fb["rules"].append(why)
            extra = self.f["prompt"].get("extra", "")
            self.f["prompt"]["extra"] = (extra + "\n" if extra else "") + f"Не делай так: {why}."
            self.f.save()
            return f"Правило принято: «Не делай так: {why}». Оно в «Доп. инструкциях» промпта, убрать можно там"
        self.f.save()
        return f"Правило «{why}» отклонено"

    # ---------- автоматические сигналы
    async def on_deleted(self, event):
        """Я удалил ответ агента: сигнал «плохо». Свои подтверждения команд не считаются."""
        if not self.f["fb"]["auto"]:
            return
        ids = getattr(event, "deleted_ids", None) or []
        cid = getattr(event, "chat_id", None)
        for mid in ids:
            for (chat, m), info in list(self._agent_msgs.items()):
                if m != mid or (cid is not None and chat != cid) or (chat, m) in self._self_deleted:
                    continue
                self.learn.add("deleted", chat, info["q"], info["a"], "", "удалён вами")
                self._agent_msgs.pop((chat, m), None)

    def owner_after(self, chat_id: int, text: str):
        """Я написал в чат сам сразу после агента (до 2 минут): пара «ответ агента → мой текст», слабый сигнал."""
        last = self._last_agent.get(chat_id)
        if not self.f["fb"]["auto"] or not last or time.time() - last["ts"] > 120 or not (text or "").strip():
            return
        self.learn.add("after", chat_id, last["q"], last["a"], text.strip()[:500], "написали сами после агента")
        self._last_agent.pop(chat_id, None)

    # ---------- серия ответов агента подряд в одном чате
    def streak_hit(self, chat_id: int) -> bool:
        """True: агент ответил в этом чате N раз за M минут без моих сообщений между ними. Чат встаёт на паузу."""
        st = self.f["streak"]
        if not st["on"]:
            return False
        now = time.time()
        sk = self.__dict__.setdefault("_streak", {})
        lst = [t for t in sk.get(chat_id, []) if now - t < st["min"] * 60] + [now]
        sk[chat_id] = lst
        if len(lst) < st["n"]:
            return False
        sk[chat_id] = []
        self.f["schedule"].setdefault("chat_mute", {})[str(chat_id)] = now + st["pause_min"] * 60
        return True

    def streak_reset(self, chat_id: int):
        self.__dict__.setdefault("_streak", {}).pop(chat_id, None)

    # ---------- «оглох»: связь числится, но ответы Telegram не доходят (04.12: умер приём после ошибки окна)
    DEAF_EVERY = 120                                       # с между проверками
    DEAF_WAIT = 20                                         # с на ответ Telegram
    DEAF_N = 2                                             # подряд без ответа → перезапуск программы
    _deaf = ""                                             # причина; окно видит и перезапускает программу

    async def deaf_probe(self):
        now = time.time()
        if now - self.__dict__.get("_deaf_last", 0) < self.DEAF_EVERY:
            return
        self._deaf_last = now
        from telethon.tl.functions.updates import GetStateRequest
        try:
            await asyncio.wait_for(self.client(GetStateRequest()), self.DEAF_WAIT)
            self._deaf_n = 0
        except asyncio.TimeoutError:
            self._deaf_n = self.__dict__.get("_deaf_n", 0) + 1
            self.log(tr("Telegram не ответил на проверку ({n} из {m})").format(n=self._deaf_n, m=self.DEAF_N), "WARN")
            if self._deaf_n >= self.DEAF_N:
                self._deaf = "агент перестал получать ответы Telegram"
        except Exception:
            pass                                           # сеть и прочее — обычный путь переподключения

    # ---------- облако недоступно: одно уведомление на смену состояния
    def cloud_state(self, state: str):
        if state == self._cloud_state:
            return
        old, self._cloud_state = self._cloud_state, state
        text = {"local": "⚠ Облако не отвечает: отвечает местная модель. Скажу, когда облако вернётся",
                "down": "⚠ Не отвечают ни облако, ни местная модель: агент молчит, важное присылаю",
                "ok": "Облако снова отвечает"}[state]
        self.log(text, "WARN" if state != "ok" else "INFO")
        if state == "ok" and old == "ok":
            return
        loop = getattr(self, "_loop", None)
        if loop is not None and self.client is not None:
            try:
                asyncio.run_coroutine_threadsafe(self.control.reply_owner(text), loop)
            except Exception:
                pass

    # ---------- недельный отчёт
    def week_report(self, now: float | None = None) -> str:
        now = now or time.time()
        week0 = now - 7 * 86400
        try:
            rows = self.journal.read(week0)
        except Exception:
            rows = []
        sent = [r for r in rows if r.get("kind") == "replied"]
        lat = sorted(r["lat"] for r in sent if isinstance(r.get("lat"), (int, float)))
        k = {x: 0 for x in ("accept", "edit", "reject", "deleted", "after", "more")}
        for i in self.learn.items:
            if i["ts"] >= week0 and i["kind"] in k:
                k[i["kind"]] += 1
        rated = k["accept"] + k["edit"] + k["reject"] + k["deleted"]
        n_cloud = sum(1 for r in rows if r.get("cloud"))
        lines = [f"Неделя агента: ответов {len(sent)}, черновиков {sum(1 for r in rows if r.get('kind') == 'draft')}, "
                 f"пропущено {sum(1 for r in rows if r.get('kind') == 'skip')}, заблокировано защитой {sum(1 for r in rows if r.get('kind') == 'blocked')}",
                 f"Оценки: хорошо {k['accept']}, исправлено {k['edit']}, плохо {k['reject']}, удалено вами {k['deleted']}, "
                 f"вы писали сами сразу после агента {k['after']}",
                 (f"Без исправлений: {round(100 * k['accept'] / rated)}% из оценённых" if rated else "Оценок пока нет: /good, /bad, /fix ответом на сообщение агента"),
                 (f"Время ответа: медиана {lat[len(lat) // 2]:.0f} с, 90% быстрее {lat[int(len(lat) * 0.9)]:.0f} с" if lat else ""),
                 f"В облако ушло ответов: {n_cloud}. Облако за сегодня: {self.cloud.usage()[0]} запросов"]
        pend = self.f["fb"].get("pending", [])
        if pend:
            lines.append(f"Ждут решения правил: {len(pend)} (/rule)")
        return "\n".join(x for x in lines if x)

    async def report_tick(self):
        r = self.f["report"]
        if not r["weekly"]:
            return
        lt = time.localtime()
        today = time.strftime("%Y-%m-%d")
        if lt.tm_wday != int(r["day"]) or r.get("last") == today or time.strftime("%H:%M") < (r["time"] or "10:00"):
            return
        r["last"] = today
        self.f.save()
        await self.control.reply_owner(self.week_report())
