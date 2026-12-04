"""Часть агента: вызов по имени и командам, команды владельца, напоминания."""
from __future__ import annotations

import asyncio
import re
import time

import calls as C
import doctor
import features as F
import guard
import life
import panic
from i18n import tr


class CallsMixin:
    # ---------- разбор вызова
    def _allowed(self, chat_id: int, rule: dict, private: bool) -> bool:
        """Где вызов по имени и командам включён сам: выбранная группа и группы с разрешённым облаком."""
        return not private and (chat_id == self.s.group_id or bool(rule["cloud"]))

    def find_call(self, chat_id: int, text: str, rule: dict, private: bool) -> dict | None:
        cfg, ok = self.f["call"], self._allowed(chat_id, rule, private)
        cmd = C.by_command(text, cfg, self.me_username)
        if cmd:
            if cmd[0] in C.CONTROL:
                return {"way": "control", "cmd": cmd[0], "rest": cmd[1]}
            if C.way_on(cfg, chat_id, "cmd", ok):
                return {"way": "cmd", "cmd": cmd[0], "rest": cmd[1]}
            return None
        if not private and C.way_on(cfg, chat_id, "name", ok):
            rest = C.by_name(text, C.aliases(cfg))
            if rest is not None:
                return {"way": "name", "cmd": "", "rest": rest}
        return None

    def way_off(self, chat_id: int, way: str) -> bool:
        """Тег или ответ явно выключен для этого чата."""
        return (self.f["call"]["chats"].get(str(chat_id)) or {}).get(way) == "off"

    async def _replied_text(self, event) -> str:
        """Текст сообщения, на которое отвечают (только этот же чат)."""
        if not event.message.is_reply:
            return ""
        try:
            r = await event.get_reply_message()
        except Exception:
            return ""
        if r is None or getattr(r, "chat_id", event.chat_id) != event.chat_id:
            return ""
        t = getattr(r, "raw_text", None) or getattr(r, "text", "") or ""
        if not t:
            t = await self._media_of(r) or ""
        return " ".join(t.split())[:1500]

    # ---------- нейросеть для служебных задач
    def task_model(self, system: str, text: str, cloud: bool, chat_id: int = 0, limit: int = 0, max_tokens: int = 700) -> str:
        """Итог и перевод. Облако только там, где оно разрешено, иначе Ollama."""
        if self.s.cloud_on and cloud and self.cloud.ready():
            masked, names = self.anonymize_map(text)
            if chat_id > 0:                          # личка: карты, почта, адреса и коды в облако не уходят
                masked = guard.mask_private(masked)
            try:
                return C.unmask(self.cloud.chat(system, guard.box(self._redact(masked), guard.nonce()).rsplit("\n", 1)[0], "", chat_id, limit or self.f["cost"]["chat_limit"],
                                                max_tokens), names)
            except Exception as e:
                self.log(tr("облако не ответило: {e}").format(e=e), "WARN")
                if not self.s.cloud_fallback:          # 3.0: сеть или лимит — запасная местная модель, если она разрешена
                    return ""
        try:
            return self.ollama.chat(system, text, temperature=0.2, num_predict=400)
        except Exception as e:
            self.log(tr("ошибка нейросети: {e}").format(e=e), "ERROR")
            return ""

    async def chat_lines(self, chat_id: int, limit: int) -> str:
        lines, size = [], 0
        async for m in self.client.iter_messages(chat_id, limit=limit):
            t = " ".join((m.text or "").split())[:300]
            if not t or t.startswith("/"):
                continue
            if m.out or m.sender_id == self.me_id:
                agent = (chat_id, m.id) in self._sent_ids or (self.s.signature and self.s.signature in t)
                name = "Агент" if agent else "Владелец"
            else:
                snd = await m.get_sender()
                name = guard.person(getattr(snd, "first_name", None) or getattr(snd, "title", None) or "кто-то")
            t = guard.line(t)
            size += len(t)
            if size > 7000:
                break
            lines.append(f"{name}: {t}")
        return "\n".join(reversed(lines))

    # ---------- команды для всех
    async def _handle_cmd(self, event, call: dict, owner: bool = False):
        """/summary, /translate, /remind. Идут через те же правила: расписание, темп, квоты, очередь одобрения."""
        await asyncio.sleep(min(self.s.debounce_sec, 3))
        chat_id, sender_id, now = event.chat_id, event.sender_id, time.time()
        who = await self._name(event)
        quote = event.raw_text or ""
        rule, allowed = F.apply_rules(self.f["rules"], chat_id, sender_id), ""
        if not owner:
            go, why = life.decide(self.f["schedule"], now, self.last_owner, self.last_owner_chat.get(chat_id, 0))
            if go != "go" or rule["mode"] in ("notify", "off") or self.paused_until.get(sender_id, 0) > now:
                self._skip(who, why or tr("по правилу: только важное"), quote)
                return
            if rule["mode"] == "vip":
                await self._urgent(event, who, quote, self.chat_username, "VIP", ack=False)
                return
            if await self._over_quota(event, who, quote):
                return
        slow = self.pace.check(chat_id, sender_id, now, self.f["pace"]["per_min"], self.f["pace"]["gap_sec"])
        if slow:
            self._skip(who, slow, quote)
            return
        cloud = not event.is_private and (chat_id == self.s.group_id or rule["cloud"])
        gen: dict = {}
        if call["cmd"] == "remind":
            answer, gen = self._make_reminder(event, who, call["rest"], now)
            if answer == "СРОЧНО":
                await self._urgent(event, who, quote, self.chat_username, tr("просьба напомнить вам"))
                return
        elif call["cmd"] == "summary":
            n = re.match(r"\d{1,3}", call["rest"])
            n = min(max(int(n[0]), 5), 200) if n else self.f["call"]["summary_n"]
            text = await self.chat_lines(chat_id, n)
            allowed = text
            answer = await asyncio.to_thread(self.task_model, C.SUMMARY_PROMPT, text, cloud, chat_id, rule["limit"]) if text else ""
            answer = f"коротко: {answer}" if answer else ""
            if not owner:
                self.quota.use(chat_id, sender_id)
        else:
            lang, text = C.parse_translate(call["rest"])
            text = text or await self._replied_text(event)
            answer = ""
            allowed = text
            if text:
                sysp = C.TRANSLATE_PROMPT.format(lang=C.pick_lang(lang, text))
                answer = await asyncio.to_thread(self.task_model, sysp, text[:1500], cloud, chat_id, rule["limit"], 900)
                answer = f"перевод: {answer}" if answer else ""
                if not owner:
                    self.quota.use(chat_id, sender_id)
        answer = self._redact(answer or "").strip()[:2000]
        if not answer:
            self._skip(who, tr("Нейросеть решила, что отвечать нечего"), quote)
            return
        gen["allowed"] = allowed
        await self._deliver(chat_id, event.id, who, quote, answer, sender_id, gen, event=None if owner else event, strict=True)

    def _make_reminder(self, event, who: str, rest: str, now: float) -> tuple[str, dict]:
        if re.match(r"(владельцу|хозяину|владельцу)\b", C.norm(rest)):
            return "СРОЧНО", {}
        p = C.parse_remind(rest, now)
        if not p:
            return "не понял время. напиши так: /remind 20м чай или /remind 18:30 чай", {}
        rid = self.reminders.add(at=p[0], text=p[1], chat_id=event.chat_id, msg_id=event.id, sender_id=event.sender_id, who=who)
        if not rid:
            return "у тебя уже пять напоминаний, больше не запомню", {}
        t = time.strftime("%H:%M" if p[0] - now < 20 * 3600 else "%d.%m %H:%M", time.localtime(p[0]))
        return f"ок, напомню в {t}", {"remind": rid}

    async def tick(self):
        """Раз в полминуты: напоминания. Через очередь одобрения, если режим «Спрашивать меня»."""
        if not self.running:
            return
        for job in (self.owner_tick, self.game_tick, self.report_tick):
            try:
                await job()
            except Exception as e:
                self.log(f"{job.__name__}: {e}", "WARN")
        await self._morning()
        for i in self.reminders.due(time.time()):
            if F.apply_rules(self.f["rules"], i["chat_id"], i["sender_id"])["mode"] in ("off", "notify"):
                continue
            await self._deliver(i["chat_id"], i["msg_id"], i["who"], f"/remind {i['text']}", f"напоминаю: {i['text']}",
                                i["sender_id"], {}, strict=True)

    # ---------- квоты
    async def _over_quota(self, event, who: str, quote: str) -> bool:
        c = self.f["call"]
        if event.is_private or not self.quota.left(event.chat_id, event.sender_id, c["per_person"], c["per_chat"]):
            return False
        if c["refuse"] and self.quota.tell_once(event.chat_id, event.sender_id):
            await self._deliver(event.chat_id, event.id, who, quote, "на сегодня лимит вопросов, давай завтра",
                                event.sender_id, {}, event=event, strict=True)
        else:
            self._skip(who, tr("квота запросов на сегодня исчерпана"), quote)
        return True

    # ---------- команды владельца
    @staticmethod
    def _mins(rest: str, default: int) -> int:
        m = re.match(r"\s*(\d{1,4})", rest or "")
        return min(max(int(m[1]), 1), 1440) if m else default

    async def control_cmd(self, cmd: str, rest: str = "") -> str:
        """Ответ виден только владельцу («Избранное» или личный бот)."""
        sch, now = self.f["schedule"], time.time()
        hm = lambda t: time.strftime("%H:%M", time.localtime(t))   # noqa: E731
        if cmd == "away":
            m = self._mins(rest, 60)
            sch.update(away_until=now + m * 60, mute_until=0.0)
            return self._quick(f"Вы отошли до {hm(now + m * 60)}: отвечаю вместо вас")
        if cmd == "pause":
            m = self._mins(rest, 60)
            sch.update(mute_until=now + m * 60, away_until=0.0)
            return self._quick(f"Молчу до {hm(now + m * 60)}, важное присылаю")
        if cmd == "resume":
            sch.update(mute_until=0.0, away_until=0.0)
            self.paused_until.clear()
            self.replies.clear()
            return self._quick("Обычный режим")
        if cmd == "mode":
            if C.norm(rest) in ("ask", "спрашивать", "спрашивать меня"):
                self.s.confirm_mode = True
                self.s.save()
                self.emit("mode", {"ask": True})
                return "Режим: спрашивать меня"
            cur = "спрашивать меня" if self.s.confirm_mode else "отвечать сам"
            return f"Режим: {cur}.\n/mode ask — спрашивать меня. «Отвечать сам» включается только в программе"
        if cmd == "status":
            n, tok = self.cloud.usage()
            go, why = life.decide(sch, now, self.last_owner, 0)
            plan = life.plan_note(sch.get("plan"), now)
            return "\n".join([
                f"Агент {'работает' if self.running else 'выключен'}" + (f", молчит: {why}" if go != "go" else ""),
                f"Режим: {'спрашивать меня' if self.s.confirm_mode else 'отвечать сам'}" + (f"; план дня: {plan}" if plan else ""),
                f"Личность: {self.f['persona']['active']}" + (f", имя {self.f.agent_name()}" if self.f.agent_name() else ""),
                f"Черновиков: {len(self.drafts)}, важного ждёт: {len(self.inbox.waiting())}, напоминаний: {len(self.reminders.items)}",
                f"Сегодня: ответов {self.stats.replied}, срочных {self.stats.urgent}, пропущено {self.stats.skipped}",
                (f"Облако: {n} из {self.s.cloud_day_limit} запросов, {tok / 1000:.0f}k токенов" if self.s.cloud_on
                 else f"Модель: {self.s.model}")])
        if cmd == "memory":
            q = C.norm(rest).lstrip("@")
            rows = [(p["name"] or k, k, p) for k, p in self.memory.people.items()]
            if not q:
                return "Помню людей: " + (", ".join(n for n, _, _ in rows[:40]) or "никого") + "\n/memory имя — что помню о человеке"
            hit = next(((n, p) for n, k, p in rows if q in C.norm(n)), None)
            if not hit:
                return "Такого человека не помню"
            return f"{hit[0]}\n" + (self.memory.notes_for(int(next(k for n, k, p in rows if p is hit[1]))) or "Заметок нет") + \
                f"\nРазговоров в памяти: {len(hit[1].get('log', []))}"
        if cmd == "help":
            return C.HELP
        return await self._control_more(cmd, rest)

    def _quick(self, text: str) -> str:
        self.f.save()
        self.log(text)
        self.emit("quick", {})
        return text

    async def _control_more(self, cmd: str, rest: str) -> str:
        if cmd in ("drafts", "ok", "more", "no"):
            return await self.control.command(cmd, rest)
        if cmd == "missed":
            return await self.missed()
        if cmd == "unanswered":
            return life.unanswered_text(*await self.unanswered())
        if cmd == "doctor":
            return doctor.text(await doctor.run(self))
        return "Не знаю такую команду. /help"

    async def unanswered(self) -> tuple[list[dict], list[dict]]:
        """Личные переписки, где кто-то давно ждёт. Только чтение списка чатов: ничего не отправляется и не помечается прочитанным."""
        rows = []
        async for d in self.client.iter_dialogs(limit=200):
            if not getattr(d, "is_user", False) or getattr(d.entity, "bot", False) or d.id in (self.me_id, 777000) or getattr(d, "archived", False):
                continue
            m = getattr(d, "message", None)
            if m is not None and getattr(m, "date", None):
                rows.append({"name": d.name or "без имени", "id": d.id, "ts": m.date.timestamp(), "out": bool(m.out), "text": getattr(m, "message", "") or ""})
        return life.unanswered(rows, self.f["unanswered"], time.time())

    async def _morning(self):
        """Утренняя сводка себе в «Избранное», если включена. Один раз за день."""
        c, now = self.f["morning"], time.time()
        t, day = time.localtime(now), time.strftime("%Y-%m-%d", time.localtime(now))
        at = F._minutes(c["time"], 9 * 60)
        if not c["on"] or getattr(self, "_morning_day", "") == day or not at <= t.tm_hour * 60 + t.tm_min < at + 180:
            return
        self._morning_day = day
        start = F.day_start(now)
        if any(r["kind"] == "morning" for r in self.journal.read(start)) or not (self.client and self.client.is_connected()):
            return
        self.journal.add("morning")
        try:
            people = await self.unanswered() if c["people"] else ((), ())
        except Exception as e:
            people = ((), ())
            self.log(str(e), "WARN")
        since = start - 86400 + at * 60
        n, _ = self.cloud.usage()
        use = f"Облако сегодня: {n} из {self.s.cloud_day_limit}" if self.s.cloud_on else ""
        text = life.morning(self.journal.read(since), self.inbox.waiting(), list(self.drafts.values()), now, since, people, use)
        try:
            panic.check()
            await self.control.to_owner(self._redact(text)[:3900])
        except Exception as e:
            self.log(tr("утренняя сводка: {e}").format(e=e), "WARN")

    async def missed(self) -> str:
        """Непрочитанное по чатам. Итог групп пишет местная Qwen: в облако чужие чаты не уходят. Личку не читаем, только счёт."""
        groups, people = [], []
        async for d in self.client.iter_dialogs(limit=80):
            if not d.unread_count or getattr(d, "archived", False):
                continue
            if d.is_group:
                groups.append(d)
            elif getattr(d, "is_user", False) and not getattr(d.entity, "bot", False) and d.id not in (self.me_id, 777000):
                people.append(f"{d.name} ({d.unread_count})")
        groups.sort(key=lambda d: (-(getattr(d, "unread_mentions_count", 0) or 0), -d.unread_count))
        out = []
        for n, d in enumerate(groups[:8]):
            m = getattr(d, "unread_mentions_count", 0) or 0
            head = f"{d.name}: {d.unread_count}" + (f", вас упомянули {m}" if m else "")
            if n < 4:
                text = await self.chat_lines(d.id, min(d.unread_count, 60))
                s = await asyncio.to_thread(self.task_model, C.SUMMARY_PROMPT, text, False) if text else ""
                bad = self._flag(text)
                head += (f"\n{s.strip()[:600]}" if s else "") + (f"\n{bad}" if bad else "")
            out.append(head)
        if people:
            out.append("Личка: " + ", ".join(people[:15]))
        w = self.inbox.waiting()
        if w:
            out.append("Важное ждёт:\n" + "\n".join(f"• {i.get('who', '')}: «{i.get('quote', '')[:80]}»" for i in w[-5:]))
        return self._redact("\n\n".join(out)) or "Непрочитанного нет"

    async def _media_of(self, msg) -> str:
        """Вложение в сообщении, на которое отвечают. Только там, где вложения разбираются."""
        ok, text = await self.media.read(msg)
        return text if ok else ""
