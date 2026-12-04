"""Команды из моего аккаунта в любом чате (этап A, 2.7.0). Ответ приходит только мне: в «Избранное» или личному боту.

Правила: команда выполняется, только если это моё исходящее сообщение (или мой личный бот), не пересланное и не через бота.
«Отвечать сам» отсюда не включается никак. Включение (/on) только кодом и только в «Спрашивать меня», после паники нельзя.
"""
from __future__ import annotations

import asyncio
import re
import time

import calls as C
import features as F
import guard
import life
import owner_tools as O
import panic
import remote as R
from i18n import tr

AUTO_WORDS = ("сам", "auto", "авто", "отвечать")
OWNER_PROMPT = ("Ты помогаешь Владельцу написать его собственное сообщение в чат. Он прочитает его и отправит сам, поэтому пиши от первого лица, "
                "как пишет Владелец: {style}. Без «Конечно!», «Рад помочь», списков и заголовков. Не выдумывай факты о Владельце: о деньгах, встречах, "
                "планах и личном не обещай и не соглашайся за него, если этого нет в его подсказке. Ты и есть Владелец: не обращайся к Владельцу по имени и не пиши о нём в третьем лице. Ответь только текстом сообщения.")


class RemoteMixin:
    gaming = ""                                   # имя запущенной игры; на уровне класса, чтобы облегчённые копии агента (репетиция) не падали
    def _rinit(self):
        self._rate = R.Rate(12, 60)
        self._codes = R.Codes(120)
        self._rate_warned = 0.0
        self._standby = None
        self.on_remote = None                     # программа подставляет своё включение/выключение (синхронно с окном)
        self.todo = O.Todo()
        self.gaming = ""                          # имя запущенной игры: «Я в игре»
        self._game_told: dict[int, float] = {}
        self._agree_told: dict[int, float] = {}
        self._reacted: list[float] = []

    # ---------- вход
    async def owner_command(self, event, cmd: str, rest: str) -> bool:
        """Моя команда из чата. True: это была команда (дальше как обычное сообщение не идёт)."""
        msg = event.message
        if getattr(msg, "fwd_from", None) or getattr(msg, "via_bot_id", None):
            return False                          # пересланное или через бота: не команда
        now = time.time()
        if not self._rate.ok(now):
            if now - self._rate_warned > 60:
                self._rate_warned = now
                self.log(tr("слишком много команд подряд: лишние не выполняю"), "WARN")
            return True
        chat_id = event.chat_id
        here = None if chat_id == self.me_id else chat_id
        text = await self._run_cmd(event, cmd, rest, here)
        if here and self.f["control"]["delete_cmd"]:
            try:                                  # собеседники не видят командную строку (подтверждение придёт отдельно)
                await self.client.delete_messages(chat_id, [msg.id], revoke=True)
                self._self_deleted.add((chat_id, msg.id))
            except Exception as e:
                self.log(tr("команду из чата удалить не получилось: {e}").format(e=e), "WARN")
        self.journal.add("cmd", chat_id=chat_id, who="вы", quote="/" + cmd, reason="команда из Telegram")
        await self.ack(event, text, here)
        return True

    async def _run_cmd(self, event, cmd: str, rest: str, here: int | None) -> str:
        """Выполнить команду (мою или второго аккаунта). Команды, которым нужно само сообщение, разбираются здесь."""
        title = ""
        if here:
            try:
                title = getattr(await event.get_chat(), "title", "") or ""
            except Exception:
                pass
        try:
            if cmd == "ping":
                return await self.ping_text(event)
            if cmd in ("good", "bad", "fix"):
                return await self.rate_cmd(event, cmd, rest)
            if cmd == "nocloud":
                return self.nocloud_cmd(here, title)
            if cmd == "rule":
                return self.rule_cmd(rest)
            return await self.remote_cmd(cmd, rest, here, title)
        except Exception as e:
            return f"не получилось: {e}"

    def is_second_owner(self, uid) -> bool:
        return bool(uid) and str(uid) in {str(x) for x in self.f["control"].get("owners", [])}

    async def second_owner_command(self, event, cmd: str, rest: str):
        """Команда с моего второго аккаунта: выполняется как моя, ответ приходит ему в личку. «Отвечать сам» отсюда тоже нельзя."""
        if cmd == "d":
            await self.owner_d(event, rest, second=self.f["control"].get("second_d", "chat"))
            return
        chat_id = event.chat_id
        here = None if event.is_private else chat_id
        if cmd == "panic":
            panic.trigger("команда со второго аккаунта")
            text = "Агент выключен. Включить можно только в программе"
        else:
            if not self._rate.ok(time.time()):
                return
            text = await self._run_cmd(event, cmd, rest, here)
            if self.f["control"]["delete_cmd"]:
                try:
                    await self.client.delete_messages(chat_id, [event.message.id], revoke=True)
                    self._self_deleted.add((chat_id, event.message.id))
                except Exception:
                    pass
            self.journal.add("cmd", chat_id=chat_id, who="вы (второй аккаунт)", quote="/" + cmd, reason="команда со второго аккаунта")
        await self.ack(event, text, chat_id, dm=event.sender_id)

    async def _on_standby(self, event):
        """Программа открыта, агент выключен: слушаем только мои команды. Когда агент работает, ими занят основной обработчик."""
        if self.running or not self.f["control"]["remote_on"]:
            return
        r = R.parse(event.raw_text, self.me_username)
        if not r or r[0] == "d":
            return
        if r[0] == "panic":
            panic.trigger("команда в Telegram")
            await self.control.reply_owner("Агент выключен. Включить можно только в программе")
            return
        await asyncio.sleep(1)
        if (event.chat_id, event.message.id) not in self._sent_ids:
            await self.owner_command(event, *r)

    async def arm_remote(self) -> bool:
        """Режим ожидания команд. Только если включена галочка и Telegram уже авторизован. Вход не трогаем."""
        if not self.f["control"]["remote_on"] or self._standby:
            return bool(self._standby)
        from telethon import events
        if not await self.connect():
            return False
        if not self.me_id:
            me = await self.client.get_me()
            self.me_id, self.me_username = me.id, getattr(me, "username", "") or ""
        self._standby = self._on_standby
        self.client.add_event_handler(self._standby, events.NewMessage(outgoing=True))
        return True

    def disarm_remote(self):
        if self._standby and self.client:
            try:
                self.client.remove_event_handler(self._standby)
            except Exception:
                pass
        self._standby = None

    async def _switch(self, on: bool):
        if self.on_remote:
            await self.on_remote(on)
        elif on:
            await self.start()
        else:
            await self.stop()

    # ---------- команды
    async def remote_cmd(self, cmd: str, rest: str, chat_id: int | None, title: str = "") -> str:
        now, sch = time.time(), self.f["schedule"]
        low = R.norm(rest)
        if cmd in R.NEED_CHAT and not chat_id:
            return f"/{cmd} работает в чате: напишите команду в нужном чате, ответ придёт сюда"
        if cmd == "on":
            if any(w in low for w in AUTO_WORDS):
                return "«Отвечать сам» из Telegram не включается. Только вручную в программе"
            if panic.active():
                return "После паники включить можно только в программе"
            if self.running:
                return f"Агент уже работает, режим: {'спрашивать меня' if self.s.confirm_mode else 'отвечать сам'}"
            if not low:
                code = self._codes.issue("on", now)
                return f"Включить в режиме «Спрашивать меня»? Пришлите /on {code} в течение 2 минут"
            if not self._codes.check("on", low, now):
                return "Код неверный или устарел. /on — новый код"
            if not self.s.confirm_mode:           # только в безопасную сторону
                self.s.confirm_mode = True
                self.s.save()
                self.emit("mode", {"ask": True})
            await self._switch(True)
            self.log(tr("агент включён командой из Telegram, режим «Спрашивать меня»"))
            return "Включаю в режиме «Спрашивать меня»: ответы приходят вам черновиками"
        if cmd == "off":
            if not self.running:
                return "Агент уже выключен"
            await self._switch(False)
            self.log(tr("агент выключен командой из Telegram"))
            return "Агент выключен" + (". /on — включить снова (с кодом)" if self.f["control"]["remote_on"] else
                                       ". Включить снова: в программе")
        if cmd == "mode":
            if any(w in low for w in AUTO_WORDS):
                return "«Отвечать сам» включается только в программе"
            return await self.control_cmd("mode", rest)
        if cmd == "chat":
            return self._chat_cmd(chat_id, low, title)
        if cmd == "mute":
            if low.startswith(("чат", "chat", "тут", "здесь")):
                if not chat_id:
                    return "Чтобы заглушить один чат, напишите /mute чат 30м в этом чате"
                until, _ = R.duration(rest.split(None, 1)[1] if " " in rest.strip() else "", now, 60)
                sch.setdefault("chat_mute", {})[str(chat_id)] = until
                return self._quick(f"В этом чате молчу до {R.hm(until, now)}, важное присылаю")
            until, _ = R.duration(rest, now, 60)
            sch.update(mute_until=until, away_until=0.0)
            return self._quick(f"Молчу везде до {R.hm(until, now)}, важное присылаю")
        if cmd == "unmute":
            cm = sch.setdefault("chat_mute", {})
            if chat_id and str(chat_id) in cm:
                cm.pop(str(chat_id), None)
                return self._quick("В этом чате снова отвечаю")
            cm.clear()
            sch.update(mute_until=0.0, sleep=False)
            return self._quick("Снова отвечаю везде")
        if cmd == "who":
            return self._who()
        if cmd == "pause":
            until, _ = R.duration(rest, now, 60)
            sch.update(mute_until=until, away_until=0.0)
            return self._quick(f"Молчу до {R.hm(until, now)}, важное присылаю")
        if cmd == "resume":
            sch.update(sleep=False, chat_mute={})
            return await self.control_cmd("resume")
        if cmd == "away":
            until, note = R.duration(rest, now, 60)
            sch.update(away_until=until, mute_until=0.0, away_note=note[:120])
            return self._quick(f"Вы отошли до {R.hm(until, now)}" + (f" ({note[:120]})" if note else "") + ": отвечаю вместо вас")
        if cmd == "sleep":
            wake, _ = R.duration(self.f["morning"]["time"] or "08:00", now)
            sch.update(mute_until=wake, away_until=0.0, sleep=True)
            return self._quick(f"Сплю до {R.hm(wake, now)}: не отвечаю, важное присылаю. /wake — проснуться")
        if cmd == "wake":
            sch.update(mute_until=0.0, sleep=False)
            return self._quick("Доброе утро, снова отвечаю")
        if cmd == "status":
            return await self._status_text()
        if cmd == "cost":
            return self._cost_text(now)
        if cmd == "stats":
            return self._stats_text()
        if cmd == "queue":
            return await self.control.command("drafts", "")
        if cmd == "ver":
            from agent_core import __version__
            return f"TG Agent Manager {__version__}"
        if cmd == "help":
            return R.HELP
        if cmd in ("ok", "no", "edit", "redo"):
            return await self._draft_cmd(cmd, rest)
        if cmd == "todo":
            return self._todo_cmd(rest, now)
        if cmd == "remind":
            at, r = O.when(rest, now)
            if not at:
                return "Не понял когда. Пример: /remind завтра в 18 позвонить маме, /remind через 30 минут чай"
            i = self.todo.add(O.what(r), at)
            return f"Напомню {O.hm(at, now)}: {i['text']} (№{i['id']}, отменить: /todo удали {i['id']})"
        if cmd == "t":
            return await self._tpl_cmd(rest, chat_id, title)
        if cmd == "send":
            return self._send_later_cmd(rest, now)
        if cmd == "name":
            n = C.clean_name(rest)
            if not n:
                return "Имя: 2–24 буквы или цифры, не ваше. Пример: /name Агент"
            self.f["call"]["agent"] = n
            return self._quick(f"Теперь меня зовут {n}")
        if cmd == "style":
            return self._style_cmd(low)
        if cmd == "tone":
            return self._tone_cmd(chat_id, low)
        if cmd == "rude":
            on = R.onoff(low)
            if on is None:
                return "/rude вкл или /rude выкл (для этого чата)"
            r = self._chat_rule(chat_id, title)
            r["tone"] = "rough" if on else ""
            return self._quick("В этом чате тон грубоватый, без оскорблений" if on else "В этом чате тон обычный")
        return await self.control_cmd(cmd, rest)

    # ---------- части
    def _chat_rule(self, chat_id: int, title: str = "") -> dict:
        chat, _ = F.find_rules(self.f["rules"], chat_id, 0)
        if chat is None:
            chat = {"kind": "chat", "id": chat_id, "name": title or self.seen.chats.get(str(chat_id), ""), "mode": "default"}
            self.f["rules"].append(chat)
        return chat

    def _chat_cmd(self, chat_id: int, low: str, title: str) -> str:
        if low in ("off", "выкл"):
            self._chat_rule(chat_id, title)["mode"] = "off"
            return self._quick("В этом чате агент молчит (/chat on — вернуть)")
        if low in ("on", "вкл"):
            r = self._chat_rule(chat_id, title)
            if r.get("mode") in ("off", "notify"):
                r["mode"] = "default"
            return self._quick("В этом чате агент снова работает" + ("" if self._allowed(chat_id, F.apply_rules(self.f["rules"], chat_id, 0), chat_id > 0)
                                                                      else ", но этот чат не выбран в настройках «Где отвечать»"))
        rule = F.apply_rules(self.f["rules"], chat_id, 0)
        cm = self.f["schedule"].get("chat_mute", {}).get(str(chat_id), 0)
        modes = dict(F.RULE_MODES)
        return "\n".join(x for x in (
            f"Чат: {title or self.seen.chats.get(str(chat_id), '') or chat_id}",
            f"Правило: {modes.get(rule['mode'], rule['mode'])}",
            "Агент здесь " + ("разрешён" if self._allowed(chat_id, rule, chat_id > 0) else "не отвечает (не выбран)"),
            f"Молчу до {R.hm(cm)}" if cm > time.time() else "",
            "Облако: можно" if rule["cloud"] or chat_id == self.s.group_id else "Облако: нет, только местная модель",
            f"Тон: {rule['tone']}" if rule.get("tone") else "", f"Характер: {rule['persona']}" if rule["persona"] else "") if x)

    def _who(self) -> str:
        names = self.seen.chats
        out = ["Где агент: " + ("личка и все группы" if self.s.secretary and self.s.all_chats else f"только группа «{self.s.group_title}»"),
               "Сейчас: " + ("работает" if self.running else "выключен")]
        modes = dict(F.RULE_MODES)
        for r in self.f["rules"]:
            if r.get("kind") == "chat" and (r.get("mode", "default") != "default" or r.get("cloud") or r.get("tone")):
                out.append(f"• {r.get('name') or names.get(str(r['id']), r['id'])}: {modes.get(r.get('mode', 'default'), '')}"
                           + (", облако" if r.get("cloud") else "") + (f", тон {r['tone']}" if r.get("tone") else ""))
        now = time.time()
        for cid, t in self.f["schedule"].get("chat_mute", {}).items():
            if t > now:
                out.append(f"• {names.get(cid, cid)}: молчу до {R.hm(t, now)}")
        return "\n".join(out)

    async def _status_text(self) -> str:
        from agent_core import __version__
        base = await self.control_cmd("status")
        n, _ = self.cloud.usage()
        return f"{base}\nВ очереди: {len(self.drafts)}\nВерсия {__version__}" + ("" if self.s.cloud_on else f"\nОблако: выкл, сегодня {n}")

    def _cost_text(self, now: float) -> str:
        n, tok = self.cloud.usage()
        d = self.cloud.log.day()
        today = time.strftime("%Y-%m-%d")
        h = time.localtime(now)
        fc = life.forecast(self.cloud.log.days, today, h.tm_hour + h.tm_min / 60, n)
        names = self.seen.chats
        top = sorted(d.get("chats", {}).items(), key=lambda x: -x[1])[:5]
        return "\n".join([f"Облако сегодня: {n} из {self.s.cloud_day_limit}, {tok / 1000:.0f}k токенов",
                          f"Прогноз к концу дня: ~{fc}", f"Сэкономлено без облака: {d.get('saved', 0)}"]
                         + ([("По чатам: " + ", ".join(f"{names.get(k, k)} {v}" for k, v in top))] if top else []))

    def _stats_text(self) -> str:
        st = self.stats
        now = time.time()
        day0, week0 = F.day_start(now), F.day_start(now) - 6 * 86400
        k = {x: 0 for x in ("accept", "edit", "reject", "more")}
        kw = dict(k)
        for r in getattr(self.learn, "items", []) or []:
            if r.get("kind") in k and r.get("ts", 0) >= week0:
                kw[r["kind"]] += 1
                if r.get("ts", 0) >= day0:
                    k[r["kind"]] += 1
        try:
            rows = self.journal.read(week0)
        except Exception:
            rows = []
        prep = sum(1 for r in rows if r.get("kind") in ("draft", "replied"))
        sent = sum(1 for r in rows if r.get("kind") == "replied")
        mins = O.saved_minutes(sent, kw["edit"])
        return (f"Сегодня: ответов {st.replied}, срочных {st.urgent}, пропущено {st.skipped}\n"
                f"Черновики: без правок {k['accept']}, правлено {k['edit']}, отклонено {k['reject']}, другой вариант {k['more']}\n"
                f"За 7 дней: подготовлено ответов {prep}, отправлено {sent}, принято без правок {kw['accept']}, правлено {kw['edit']}, "
                f"сэкономлено примерно {mins} мин (считаю 30 с на ответ, который не пришлось писать, и 15 с на правленый)")

    # ---------- этап D: задачи, шаблоны, отложенная отправка
    def _todo_cmd(self, rest: str, now: float) -> str:
        low = R.norm(rest)
        if not low or low in ("list", "список"):
            return self.todo.text(now)
        m = re.match(r"(готово|сделано|done|удали|удалить|del|-)\s*№?\s*(\d+)$", low)
        if m:
            n = int(m[2])
            ok = self.todo.drop(n) if m[1] in ("удали", "удалить", "del", "-") else self.todo.done(n)
            return (f"Задача {n}: " + ("удалена" if m[1] in ("удали", "удалить", "del", "-") else "готово")) if ok else f"Задачи {n} нет"
        at, r = O.when(rest, now)
        i = self.todo.add(" ".join((r if at else rest).split()), at)
        return f"Записал задачу №{i['id']}: {i['text']}" + (f", напомню {O.hm(at, now)}" if at else "")

    async def _tpl_cmd(self, rest: str, chat_id: int | None, title: str) -> str:
        tp = self.f["templates"]
        r = (rest or "").strip()
        if not r:
            return ("Шаблоны: " + ", ".join(sorted(tp))) if tp else "Шаблонов нет. Сохранить: /t адрес = ул. Ленина 1"
        m = re.match(r"^([\wё-]{1,24})\s*=\s*(.+)$", r, re.S)
        if m:
            if guard.leaks_secret(m[2]):
                return "Похоже на ключ или токен: такой шаблон не сохраняю"
            tp[R.norm(m[1])] = m[2].strip()[:2000]
            return self._quick(f"Шаблон «{R.norm(m[1])}» сохранён. Вставить: /t {R.norm(m[1])}")
        m = re.match(r"^(?:-|удали(?:ть)?|del)\s*(.+)$", r, re.I)
        if m:
            ok = tp.pop(R.norm(m[1]), None) is not None
            self.f.save()
            return f"Шаблон «{R.norm(m[1])}» удалён" if ok else "Такого шаблона нет"
        text = tp.get(R.norm(r))
        if text is None:
            return f"Шаблона «{R.norm(r)}» нет. Список: /t"
        if not chat_id:
            return f"Шаблон «{R.norm(r)}»:\n{text}"
        await self._send(chat_id, None, text, f"{title or 'чат'} (ваш шаблон)", f"/t {R.norm(r)}", sign=False)
        self.journal.add("replied", chat_id=chat_id, chat=title, who="вы", quote=f"/t {R.norm(r)}", answer=text[:300],
                         by="ваш шаблон /t", reason="шаблон по вашей команде")
        return f"Шаблон «{R.norm(r)}» отправлен в {title or 'чат'}"

    def _send_later_cmd(self, rest: str, now: float) -> str:
        num, tail = R.num_rest(rest)
        if not num:
            return "Пример: /send 5 22:00, /send 5 через 30м, /send 5 отмена (номера покажет /queue)"
        if R.norm(tail) in ("отмена", "cancel", "нет", "стоп"):
            i = self.todo.for_draft(num)
            return f"Отложенная отправка черновика №{num} отменена" if i and self.todo.drop(i["id"]) else f"Черновик №{num} не был отложен"
        d = self.drafts.get(num)
        if not d:
            return f"Черновика №{num} нет. Список: /queue"
        if guard.BLOCKED in d.text:
            return f"Черновик №{num} заблокирован защитой, его не отправить"
        at, _ = O.when(tail if re.match(r"\s*(?:через|в|к|завтра|сегодня|\d)", tail or "") else "", now)
        if not at:
            until, _r = R.duration(tail, now)
            at = until
        if not at:
            return "Не понял время. Пример: /send 5 22:00 или /send 5 через 30м"
        old = self.todo.for_draft(num)
        if old:
            self.todo.drop(old["id"])
        self.todo.add(f"черновик №{num}", at, "send", draft=num)
        return f"Черновик №{num} уйдёт {O.hm(at, now)}. Отменить: /send {num} отмена или /no {num}"

    # ---------- «Я в игре», договорённости, реакции
    async def game_tick(self):
        """Раз в полминуты смотрим имена запущенных программ. Только имена, ничего больше."""
        g = self.f["game"]
        names = await asyncio.to_thread(O.running_names) if g["on"] else set()
        hit = O.game_on(g, names)
        if hit != self.gaming:
            self.gaming = hit
            self.log(tr("вы в игре ({g}): видеокарту не трогаю, местная модель на паузе").format(g=hit) if hit else tr("игра закрыта: работаю как обычно"))
            self.emit("game", {"name": hit})

    async def _game_later(self, event, chat_id, who, quote, sender_id, call, rule):
        """«в игре, отвечу позже» в чат: только если включено, только тому, кто обращается ко мне, раз в час на чат."""
        g, now = self.f["game"], time.time()
        if not g["later"] or rule["mode"] in ("off", "notify"):
            return
        if not (event.is_private or getattr(event.message, "mentioned", False) or call):
            return
        if now - self._game_told.get(chat_id, 0) < 3600:
            return
        self._game_told[chat_id] = now
        await self._deliver(chat_id, event.id, who, quote, (g["text"] or "в игре, отвечу позже")[:200], sender_id, {}, event, strict=True)

    async def _agree(self, event, rule):
        """«встретимся в пятницу в 18»: предлагаю мне напоминание. Собеседнику ничего не отвечаю и ничего не подтверждаю."""
        if not self.f["agree"]["on"] or rule["mode"] == "off":
            return
        now = time.time()
        hit = O.agreement(event.raw_text or "", now)
        if not hit or now - self._agree_told.get(event.chat_id, 0) < 600:
            return
        self._agree_told[event.chat_id] = now
        at, about = hit
        who = await self._name(event)
        await self.control.reply_owner(f"Похоже на договорённость ({who}): «{(event.raw_text or '')[:200]}»\n"
                                       f"Поставить напоминание? Пришлите: /remind {O.day_hm(at - 3600, now)} {about[:80]}\n"
                                       "(за час до встречи; собеседнику я ничего не отвечал)")

    async def try_react(self, event, quote: str, rule: dict) -> bool:
        """Реакция вместо текста на «спасибо», «ок», «ахах». True: поставили, отвечать текстом не нужно."""
        r = self.f["react"]
        if not r["on"] or rule["mode"] in ("off", "notify", "vip") or (self.asking() and not r.get("in_ask")):
            return False
        emo = O.reaction(quote)
        now = time.time()
        self._reacted = [t for t in self._reacted if now - t < 3600]
        if not emo or len(self._reacted) >= max(1, int(r["per_hour"])):
            return False
        panic.check()
        from telethon.tl.functions.messages import SendReactionRequest
        from telethon.tl.types import ReactionEmoji
        try:
            await self.client(SendReactionRequest(peer=event.chat_id, msg_id=event.id, reaction=[ReactionEmoji(emoticon=emo)]))
        except Exception as e:
            self.log(tr("реакция не поставилась: {e}").format(e=e), "WARN")
            return False
        self._reacted.append(now)
        self.journal.add("replied", chat_id=event.chat_id, who=await self._name(event), quote=quote[:300], answer=emo, by="реакция",
                         reason="ответ не нужен: реакция вместо текста")
        return True

    async def owner_tick(self):
        """Мои напоминания и отложенные черновики. Опоздавшие отложенные (программа была закрыта) не отправляем."""
        now = time.time()
        for i in self.todo.due(now):
            late = now - i["at"] > 600
            if i["kind"] == "send":
                d = self.drafts.get(i.get("draft", 0))
                if not d:
                    await self.control.reply_owner(f"Черновик №{i.get('draft')} уже не в очереди: отложенную отправку пропускаю")
                elif late:
                    await self.control.reply_owner(f"Черновик №{d.id} не отправил: время прошло, пока программа была закрыта. /ok {d.id} — отправить")
                else:
                    try:
                        await self.send_draft(d.id)
                        await self.control.reply_owner(f"Отложенный черновик №{d.id} отправлен")
                    except Exception as e:
                        await self.control.reply_owner(f"Отложенный черновик №{d.id} не отправился: {e}. Он в очереди")
            else:
                await self.control.reply_owner(f"⏰ Напоминание{' (с опозданием)' if late else ''}: {i['text']} (готово: /todo готово {i['id']})")

    async def _draft_cmd(self, cmd: str, rest: str) -> str:
        num, tail = R.num_rest(rest)
        if not num:
            return f"Напишите номер: /{cmd} 5 (номера покажет /queue)"
        if cmd == "ok":
            return await self.control.command("ok", f"{num} {tail}".strip())
        if cmd == "no":
            return await self.control.command("no", f"{num} {tail}".strip())
        if cmd == "edit":
            if not tail:
                return "Пример: /edit 5 свой текст"
            return await self.control.command("ok", f"{num} {tail}")
        hint = R.redo_hint(tail)
        if tail and not hint:
            return "После номера можно: короче, длиннее, грубее, мягче, серьёзнее"
        if num not in self.drafts:
            return "этого черновика уже нет"
        ans = await self.regenerate(num, hint)
        if not ans:
            return f"№{num}: другого варианта не получилось"
        self.emit("draft_text", {"id": num, "text": ans})
        return f"№{num}: вот другой вариант\n→ {ans}"

    def _style_cmd(self, low: str) -> str:
        tw = self.f["twin"]
        on = R.onoff(low)
        if on is not None:
            tw["on"] = on
            return self._quick("Пишу в вашем стиле" if on else "Стиль «двойника» выключен")
        import re
        m = re.match(r"(?:сила|strength)?\s*(\d{1,3})\s*%?$", low)
        if m:
            tw["strength"] = max(0, min(100, int(m[1])))
            return self._quick(f"Сила стиля: {tw['strength']}")
        return f"Стиль: {'вкл' if tw['on'] else 'выкл'}, сила {tw['strength']}. /style вкл|выкл|сила 0-100"

    def _tone_cmd(self, chat_id: int, low: str) -> str:
        r = self._chat_rule(chat_id)
        if low in R.TONES:
            r["tone"] = R.TONES[low]
            if not r["tone"]:
                r["persona"] = ""
            return self._quick(f"Тон в этом чате: {low}")
        names = list(self.f.personas())
        hit = next((n for n in names if R.norm(n).startswith(low)), None) if low else None
        if not hit:
            return "Тоны: " + ", ".join(R.TONES) + ". Характеры: " + ", ".join(names)
        r["persona"] = "" if hit == "Мой стиль" else hit
        return self._quick(f"В этом чате характер: {hit}")

    # ---------- этап B: /д от меня в чате
    async def owner_d(self, event, rest: str, second: str = ""):
        """Ответ по контексту этого чата моими словами. По умолчанию черновик мне; сразу в чат только по галочке.

        second: /д со второго аккаунта: chat — как мой (по галочке сразу в чат), dm — текст ему в личку, saved — черновик мне."""
        msg, chat_id, now = event.message, event.chat_id, time.time()
        if getattr(msg, "fwd_from", None) or getattr(msg, "via_bot_id", None) or not self._rate.ok(now):
            return
        if chat_id == self.me_id:
            await self.control.reply_owner("/д пишут в нужном чате, черновик придёт сюда")
            return
        if self.f["control"]["delete_cmd"]:
            try:
                await self.client.delete_messages(chat_id, [msg.id], revoke=True)
            except Exception as e:
                self.log(tr("команду из чата удалить не получилось: {e}").format(e=e), "WARN")
        rule = F.apply_rules(self.f["rules"], chat_id, 0)
        if rule["mode"] == "off":
            await self.control.reply_owner("В этом чате агент выключен (/chat on — включить)")
            return
        later = re.search(r"(?i)(?:^|\s)через\s+(\d{1,3})\s*(м|мин\w*|ч|час\w*)\s*$", rest or "")
        if later:
            rest = rest[:later.start()].strip()
        kind, hint = R.d_kind(rest)
        target = None
        if getattr(msg, "reply_to_msg_id", None):
            try:
                target = await event.get_reply_message()
            except Exception:
                target = None
        if target is None and kind != "rewrite":
            async for m in self.client.iter_messages(chat_id, limit=30):
                if not m.out and m.sender_id != self.me_id and (m.text or getattr(m, "media", None)):
                    target = m
                    break
        if kind == "rewrite" and not (target is not None and (target.out or target.sender_id == self.me_id) and target.text):
            await self.control.reply_owner("«/д перепиши» отправляют ответом на своё сообщение")
            return
        try:
            title = getattr(await event.get_chat(), "title", "") or ""
        except Exception:
            title = ""
        who = "вы, /д"
        if target is not None and kind != "rewrite":
            try:
                snd = await target.get_sender()
                who = f"{getattr(snd, 'first_name', None) or getattr(snd, 'title', None) or 'кто-то'} (вы, /д)"
            except Exception:
                pass
        quote = (getattr(target, "text", "") or "") if target is not None else ""
        if target is not None and not quote and getattr(target, "media", None):
            quote = await self._media_of(target) or "[вложение]"
        p = {"chat_id": chat_id, "kind": kind, "hint": hint[:400], "quote": quote[:1500], "title": title,
             "msg_id": getattr(target, "id", None) or msg.id, "private": event.is_private,
             "edit": target.id if kind == "rewrite" else 0, "sender_id": getattr(target, "sender_id", 0) or 0}
        p["context"] = await self.chat_lines(chat_id, 20) if kind != "rewrite" else ""
        texts = await self._owner_gen(p, [])
        if not texts:
            await self.control.reply_owner("Не получилось написать ответ: модель промолчала или не ответила")
            return
        imp = F.important_reason(quote, self.f["important"]) if quote else ""
        note = f"⚠ {imp}: решаете вы, сам не отправлю" if imp else ""
        self._CUR_set(chat_id, title)
        for t in texts:
            why = self.guard_check(t, {"allowed": "\n".join((p["context"], p["hint"], quote))}, quote, p["sender_id"], chat_id)
            if why:
                self.log(tr("ответ по /д не показан: {y}").format(y=why), "WARN")
                continue
            if second == "dm":                        # второй аккаунт попросил текст себе в личку: в чат и мне ничего
                await self._say_full(f"/д: {t}" + (f" ({note})" if note else ""), event.sender_id)
                continue
            self._add_draft(chat_id, p["msg_id"], who, quote or f"/д {hint}".strip(), t, time.strftime("%H:%M"), p["sender_id"],
                            {"owner": p, "allowed": p["context"]}, note)
            d = self.drafts[self._draft_seq]
            if later and kind != "three":
                if imp:
                    await self.control.reply_owner(f"Черновик №{d.id}: {imp}, сам позже не отправлю, решайте")
                else:
                    at = now + int(later[1]) * (3600 if later[2].lower().startswith("ч") else 60)
                    self.todo.add(f"черновик №{d.id}", at, "send", draft=d.id)
                    await self.control.reply_owner(f"Черновик №{d.id} уйдёт {O.hm(at, now)}. Отменить: /no {d.id}")
                continue
            if self.f["control"]["d_send"] and not imp and kind != "three" and second != "saved":
                try:
                    await self.send_draft(d.id)          # запись в журнал делает сама отправка
                except Exception as e:
                    await self.control.reply_owner(f"Не отправилось: {e}. Черновик остался")

    def _CUR_set(self, chat_id: int, title: str):
        from agent_core import _CUR
        _CUR.set({"chat_id": chat_id, "chat": title, "by": "ваша команда /д"})

    async def _owner_gen(self, p: dict, avoid: list[str]) -> list[str]:
        """Текст(ы) моего сообщения. Личка только местной моделью: в облако не уходит."""
        cloud = not self.nocloud(p["chat_id"]) and (p["private"] and self.f["cloud_dm"]) or not self.nocloud(p["chat_id"]) and (not p["private"] and (p["chat_id"] == self.s.group_id or F.apply_rules(self.f["rules"], p["chat_id"], 0)["cloud"]))
        style = (self.s.style or "").strip()
        tw = self.twin_block(p["quote"] or p["hint"], p["chat_id"], cloud)
        if p["kind"] == "rewrite":
            system = ("Перепиши сообщение Владельца: исправь опечатки, ошибки и тон, смысл и факты не меняй, длина примерно та же. "
                      f"Его манера: {style}. Ответь только новым текстом, без кавычек и пояснений.")
            data = p["quote"]
        else:
            task = [R.D_HINT.get(p["kind"], "")]
            if p["kind"] == "three":
                task.append("Напиши три разных коротких варианта, каждый с новой строки, начиная с «1)», «2)», «3)».")
            if p["hint"]:
                task.append(f"Подсказка Владельца, что ответить (это его решение, следуй ему): {p['hint']}")
            if F.important_reason(p["quote"], self.f["important"]) and not p["hint"]:
                task.append("Тут деньги, встреча или личное: ни на что не соглашайся и ничего не обещай, скажи, что ответишь позже, или откажи.")
            if avoid:
                task.append("Не повторяй эти варианты: " + " | ".join(a[:120] for a in avoid[-3:]))
            system = (OWNER_PROMPT.format(style=style or "коротко, по делу")
                      + (f"\n{tw}" if tw else "")
                      + "\n" + guard.RULE + "\n\nЗАДАЧА: ответь именно на сообщение из строки «Нужно ответить» в данных, а не на более старые. "
                      + " ".join(x for x in task if x))
            data = (f"Переписка:\n{p['context']}\n\n" if p["context"] else "") + (
                f"Нужно ответить на сообщение: «{guard.line(p['quote'])}»" if p["quote"] else "Напиши следующее сообщение Владельца в этот чат")
        out = await asyncio.to_thread(self.task_model, system, data, cloud, p["chat_id"], 0, 500)
        out = guard.clean(out or "").strip()
        out = re.sub(r"(?i)(^|(?<=[\s,.!?]))(владелец|кирюх\w*|кирюш\w*|owner)(?!\w)\s*[,!]?\s*", "", out).strip(" ,") if p["kind"] != "rewrite" else out
        if not out or out.upper().startswith("СРОЧНО"):
            return []
        if p["kind"] == "three":
            parts = [x.strip().strip(" -").strip() for x in re.split(r"(?m)^\s*[1-3][).]\s*", out) if x.strip()]
            return [self.twin_post(x, p["chat_id"]) for x in parts[:3]]
        return [self.twin_post(out, p["chat_id"])]

    # ---------- этап C: «двойник»
    def twin_profile(self) -> dict:
        import twin as T
        c = self.twin
        if getattr(self, "_twin_key", None) != (c.updated, len(c.items), json_key(c.manual)):
            self._twin_key = (c.updated, len(c.items), json_key(c.manual))
            self._twin_prof = T.merged(T.profile(c.texts(), c.items), c.manual)
        return self._twin_prof

    def twin_examples(self, text: str, chat_id: int, cloud: bool) -> str:
        """Мои похожие ответы, обезличенные. Только если включено и не запрещено в этом чате."""
        tw = self.f["twin"]
        if not tw["on"] or not tw["examples"] or tw["chats"].get(str(chat_id)) is False or not self.twin.items:
            return ""
        kind = "private" if chat_id > 0 else "group"
        return self.twin.examples(text, max(2, min(6, int(tw["k"]))), kind)

    def twin_block(self, text: str, chat_id: int, cloud: bool) -> str:
        import twin as T
        if not self.f["twin"]["on"]:
            return ""
        hint = T.prompt_hint(self.twin_profile()) if self.f["twin"]["strength"] >= 20 else ""
        ex = self.twin_examples(text, chat_id, cloud)
        return "\n".join(x for x in (hint, f"Так Владелец отвечал похожим (манеру повторяй, слова не копируй, факты отсюда не бери):\n{ex}" if ex else "") if x)

    def twin_post(self, text: str, chat_id: int = 0) -> str:
        import twin as T
        tw = self.f["twin"]
        if not tw["on"] or not tw["post"] or not text or text.upper().startswith("СРОЧНО"):
            return text
        out = T.post(text, self.twin_profile(), int(tw["strength"])) or text
        if out != text:                                       # защита проверит и то, что написала модель до подгонки
            raw = self.__dict__.setdefault("_twin_raw", {})
            raw[out] = raw[guard.clean(out).strip()] = text
            while len(raw) > 100:
                raw.pop(next(iter(raw)))
        return out


def json_key(d) -> str:
    import json
    return json.dumps(d, sort_keys=True, ensure_ascii=False)


async def _twin_recent(self, chat_ids: list[int], days: int) -> list[dict]:
    """Мои исходящие за N дней в отмеченных мной чатах. Чужие сообщения не читаются (from_user=me), ответы агента и команды пропускаются."""
    if not await self.connect():
        raise RuntimeError(tr("Telegram не авторизован"))
    since, out = time.time() - days * 86400, []
    sig = self.s.signature
    for cid in chat_ids[:30]:
        async for m in self.client.iter_messages(cid, from_user="me", limit=1500):
            ts = m.date.timestamp() if getattr(m, "date", None) else 0
            if ts and ts < since:
                break
            t = (m.text or "").strip()
            if not t or (cid, m.id) in self._sent_ids or (sig and sig in t) or R.parse(t, self.me_username) or getattr(m, "fwd_from", None):
                continue
            out.append({"me": t, "ts": ts, "kind": "private" if cid > 0 else "group"})
    return out


RemoteMixin.twin_recent = _twin_recent
