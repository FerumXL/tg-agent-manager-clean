"""Вкладки версий 2.9+: «Двойник» (Агент пишет похоже на меня)."""
from __future__ import annotations

import asyncio
import time

import qasync
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QInputDialog, QListWidget, QListWidgetItem, QPlainTextEdit

import rehearse
import twin as T
from i18n import tr
from pages import Note, Page, ask, ask_a
from widgets import btn, lbl

EDITABLE = (("len_p90", "Длина не больше (знаков)"), ("lower", "Доля «с маленькой буквы» (0–1)"), ("end_dot", "Доля «точка в конце» (0–1)"),
            ("emoji", "Доля сообщений с эмодзи (0–1)"), ("slang", "Доля сленга (0–1)"))


class TwinPage(Page):
    """Профиль стиля, источники, слепой тест. Всё локально; ничего не читается без моего «да»."""

    def __init__(self, main):
        super().__init__(main, tr("Двойник"), tr("Агент пишет похоже на вас: длина, регистр, словечки. Правила честности не отменяются"))
        d = self.d = self.f["twin"]
        p = self.panel(tr("Включение"), tr("Выключено по умолчанию. Включённый стиль меняет только манеру, а не правила: агент не врёт о личном, "
                                           "не выдаёт себя за вас, деньги и встречи решаете вы."))
        self.check(p, d, "on", tr("Писать в моём стиле"))
        self.row(p, tr("Сила стиля"), self.spin(d, "strength", 0, 100, " %"), tr("0: только убрать штампы ИИ; 100: строго по профилю"), False)
        self.check(p, d, "post", tr("Подгонять готовый ответ: регистр, точка, эмодзи, штампы, длина"))
        self.check(p, d, "examples", tr("Показывать модели 3–6 моих похожих ответов (обезличенные: имена, номера, ссылки заменены)"))
        self.row(p, tr("Сколько образцов"), self.spin(d, "k", 2, 6), "", False)
        p.addWidget(lbl(tr("Чаты, где образцы НЕ показывать (снимите галочку):"), "small"))
        self.chats = QListWidget()
        self.chats.setMaximumHeight(140)
        self.chats.itemChanged.connect(self.chat_toggled)
        p.addWidget(self.chats)

        p = self.panel(tr("Источники"), tr("Берутся только ваши сообщения. Чужие тексты отбрасываются сразу при чтении и не сохраняются. "
                                           "Перед добавлением видно сколько и примеры, нужно ваше «да»."))
        self.buttons(p, (tr("Из моих оценок"), None, "thumbs_up", self.from_learn),
                     (tr("Изучить мой стиль из экспорта"), "primary", "book", self.from_export))
        self.days = self.spin({"d": 30}, "d", 1, 365, tr(" дн."))
        self.row(p, tr("Последние сообщения за"), self.days, "", False)
        p.addWidget(lbl(tr("Чаты для «последних сообщений» (отметьте сами):"), "small"))
        self.recent = QListWidget()
        self.recent.setMaximumHeight(140)
        p.addWidget(self.recent)
        self.buttons(p, (tr("Изучить мой стиль из моих последних сообщений"), None, "message", self.from_recent))
        self.src = Note("muted")
        p.addWidget(self.src)

        p = self.panel(tr("Профиль стиля"), tr("Посчитан по корпусу. Поля ниже можно поправить вручную; «Сбросить» вернёт посчитанное."))
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setMaximumHeight(200)
        p.addWidget(self.view)
        self.buttons(p, (tr("Поправить поле"), None, "settings", self.edit_field), (tr("Сбросить правки"), None, "refresh", self.reset_manual),
                     (tr("Очистить корпус"), "alert", "x", self.reset_all))

        p = self.panel(tr("Слепой тест"), tr("Два ответа на одно сообщение: ваш настоящий и от Агента. Угадайте, где ваш. "
                                             "Пара берётся из ваших правленых черновиков: ваш текст против того, что предлагал Агент."))
        self.q = lbl("", wrap=True)
        p.addWidget(self.q)
        self.a1, self.a2 = lbl("", wrap=True), lbl("", wrap=True)
        p.addWidget(self.a1)
        p.addWidget(self.a2)
        self.buttons(p, (tr("Новая пара"), "primary", "refresh", self.new_pair), (tr("Мой первый"), None, "check", lambda: self.pick(True)),
                     (tr("Мой второй"), None, "check", lambda: self.pick(False)))
        self.score = Note("muted")
        p.addWidget(self.score)
        self.v.addStretch()
        self.blind = T.Blind(self.agent.twin)
        self.pairs: list[tuple[str, str, str]] = []

    @property
    def corpus(self) -> T.Corpus:
        return self.agent.twin

    def shown(self):
        self.chats.blockSignals(True)
        self.chats.clear()
        self.recent.clear()
        for cid, title in list(self.agent.seen.chats.items())[-60:]:
            it = QListWidgetItem(title)
            it.setData(Qt.UserRole, cid)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Unchecked if self.d["chats"].get(cid) is False else Qt.Checked)
            self.chats.addItem(it)
            r = QListWidgetItem(title)
            r.setData(Qt.UserRole, cid)
            r.setFlags(r.flags() | Qt.ItemIsUserCheckable)
            r.setCheckState(Qt.Unchecked)                   # чтение чатов только по моей галочке
            self.recent.addItem(r)
        self.chats.blockSignals(False)
        self.refresh()

    def chat_toggled(self, it):
        cid = it.data(Qt.UserRole)
        if it.checkState() == Qt.Checked:
            self.d["chats"].pop(cid, None)
        else:
            self.d["chats"][cid] = False
        self.f.save()

    def refresh(self):
        self.view.setPlainText(T.describe(self.agent.twin_profile()))
        self.score.setText(self.blind.score() + (f". {tr('Что поправить')}: {self.blind.hint()}" if self.blind.hint() else ""))

    # ---------- источники
    def _confirm_add(self, items: list[dict], src: str) -> int:
        if not items:
            self.src.setText(tr("Ваших сообщений не нашлось."))
            return 0
        sample = "\n".join("• " + x["me"][:80] for x in items[:6])
        if not ask(self, tr("Найдено ваших сообщений: {n}. Примеры:\n{s}\n\nДобавить в корпус стиля? Чужие тексты не сохраняются.").format(n=len(items), s=sample)):
            self.src.setText(tr("Отменено, ничего не добавлено."))
            return 0
        n = self.corpus.add(items, src)
        self.src.setText(tr("Добавлено: {n} (повторы пропущены). Всего в корпусе: {t}").format(n=n, t=len(self.corpus.items)))
        self.refresh()
        return n

    def from_learn(self):
        self._confirm_add(T.from_learn(self.agent.learn.items), "learn")

    def from_export(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Экспорт Telegram (result.json)"), "", "JSON (*.json)")
        if not path:
            return
        try:
            chats = rehearse.load(path)
        except Exception as e:
            self.src.setText(str(e))
            return
        me = T.export_me(path) or self.agent.me_id
        people = T.export_people(chats)
        if not me or me not in {p[0] for p in people}:
            names = [f"{n} ({k})" for _, n, k in people[:30]]
            if not names:
                self.src.setText(tr("В экспорте нет сообщений людей."))
                return
            pick, ok = QInputDialog.getItem(self, tr("Кто вы в этом экспорте?"), tr("Выберите себя:"), names, 0, False)
            if not ok:
                return
            me = people[names.index(pick)][0]
        items = T.from_export(chats, me)
        chats.clear()                                        # чужие тексты из памяти выбрасываем сразу
        self._confirm_add(items, "export")

    @qasync.asyncSlot()
    async def from_recent(self):
        ids = [int(self.recent.item(i).data(Qt.UserRole)) for i in range(self.recent.count())
               if self.recent.item(i).checkState() == Qt.Checked]
        if not ids:
            self.src.setText(tr("Отметьте чаты, из которых брать ваши сообщения."))
            return
        if not await ask_a(self, tr("Прочитать ваши исходящие сообщения за {d} дн. в отмеченных чатах ({n})? Чужие сообщения не сохраняются.").format(
                d=self.days.value(), n=len(ids))):
            return
        try:
            items = await self.agent.twin_recent(ids, self.days.value())
        except Exception as e:
            self.src.setText(tr("Не получилось: {e}").format(e=e))
            return
        self._confirm_add(items, "recent")

    # ---------- профиль
    def edit_field(self):
        names = [tr(t) for _, t in EDITABLE]
        pick, ok = QInputDialog.getItem(self, tr("Поправить профиль"), tr("Поле:"), names, 0, False)
        if not ok:
            return
        key = EDITABLE[names.index(pick)][0]
        cur = self.agent.twin_profile().get(key, 0)
        val, ok = QInputDialog.getDouble(self, tr("Поправить профиль"), pick, float(cur or 0), 0, 2000, 2)
        if ok:
            self.corpus.manual[key] = int(val) if key == "len_p90" else round(val, 2)
            self.corpus.save()
            self.refresh()

    def reset_manual(self):
        self.corpus.reset("manual")
        self.refresh()

    def reset_all(self):
        if ask(self, tr("Удалить весь корпус стиля и ручные правки? Ваши настройки и оценки не тронутся.")):
            self.corpus.reset("all")
            self.refresh()

    # ---------- слепой тест
    def new_pair(self):
        if not self.pairs:
            self.pairs = [(i.get("q", ""), i["now"], i["was"]) for i in self.agent.learn.items
                          if i.get("kind") == "edit" and i.get("now") and i.get("was") and i["now"].strip() != i["was"].strip()]
            self.blind.rnd.shuffle(self.pairs)
        if not self.pairs:
            self.q.setText(tr("Пока нет пар: нужны черновики, которые вы правили перед отправкой."))
            return
        q, mine, agent_ans = self.pairs.pop()
        x, y = self.blind.pair(q, mine, agent_ans)
        self.q.setText(tr("Сообщение: «{q}»").format(q=q[:200]))
        self.a1.setText("1) " + x)
        self.a2.setText("2) " + y)

    def pick(self, first: bool):
        if not self.blind.cur:
            return
        ok = self.blind.answer(first)
        self.q.setText(tr("Верно, это ваш.") if ok else tr("Нет, ваш был другой."))
        self.a1.setText("")
        self.a2.setText("")
        self.refresh()


NL = " ¶ "                                                   # перенос строки внутри шаблона в однострочном виде


def templates_text(tp: dict) -> str:
    return "\n".join(f"{k} = {v.replace(chr(10), NL)}" for k, v in sorted(tp.items()))


def parse_templates(text: str) -> dict:
    out = {}
    for ln in (text or "").splitlines():
        k, eq, v = ln.partition("=")
        k = " ".join(k.lower().replace("ё", "е").split())
        if eq and k and v.strip() and len(k) <= 24 and " " not in k:
            out[k] = v.strip().replace(NL.strip(), "\n").replace(" \n ", "\n")[:2000]
    return out


class HelperPage(Page):
    """Этап D: игры, реакции, договорённости, шаблоны, задачи, слежение на телефон, экономия времени. Всё выключено по умолчанию."""

    def __init__(self, main):
        super().__init__(main, tr("Помощник"), tr("Мелочи, которые экономят время. Всё выключено, пока вы не включите"))
        f = self.f
        p = self.panel(tr("Я в игре"), tr("Если запущена игра из списка, агент не грузит видеокарту: голос распознаётся на процессоре, картинки не описываются, "
                                         "местная модель на паузе (важное ловится по словам). Облако работает как обычно. Проверка раз в полминуты, "
                                         "смотрятся только имена запущенных программ."))
        self.check(p, f["game"], "on", tr("Следить, запущена ли игра"))
        self.row(p, tr("Игры (имена программ через запятую)"), self.line(f["game"], "procs", "javaw.exe, cs2.exe"))
        self.check(p, f["game"], "later", tr("Писать в чат «отвечу позже», когда ко мне обращаются (раз в час на чат)"))
        self.row(p, tr("Текст"), self.line(f["game"], "text", "в игре, отвечу позже"))
        self.game_now = Note("muted")
        p.addWidget(self.game_now)

        p = self.panel(tr("Реакции вместо ответов"), tr("На «спасибо», «ок», «ахах» агент ставит реакцию (❤, 👍, 😁) вместо текста. "
                                                       "По правилам, без нейросети. Вложения, важное и вызовы по имени не трогает."))
        self.check(p, f["react"], "on", tr("Ставить реакции"))
        self.check(p, f["react"], "in_ask", tr("Ставить и в режиме «Спрашивать меня» (без вашего подтверждения)"))
        self.row(p, tr("Не больше в час"), self.spin(f["react"], "per_hour", 1, 60), "", False)

        p = self.panel(tr("Договорённости"), tr("Если в чате прозвучало «встретимся в пятницу в 18», агент присылает вам предложение поставить напоминание. "
                                               "Собеседнику ничего не отвечает и ничего не подтверждает."))
        self.check(p, f["agree"], "on", tr("Предлагать напоминания о договорённостях"))

        p = self.panel(tr("Шаблоны /t"), tr("Быстрые ответы: в чате пишете /t имя, и вместо команды уходит текст шаблона. "
                                           "Одна строка: имя = текст. Перенос строки внутри шаблона: ¶"))
        self.tpl = QPlainTextEdit(templates_text(f["templates"]))
        self.tpl.setFixedHeight(110)
        self.tpl.setPlaceholderText("адрес = ул. Ленина 1, подъезд 2\nмод = Скачать: example.invalid/mod")
        self.tpl.textChanged.connect(self.tpl_changed)
        p.addWidget(self.tpl)

        p = self.panel(tr("Задачи и напоминания"), tr("Из Telegram: /todo купить хлеб, /remind завтра в 18 позвонить. Напоминание приходит вам "
                                                     "в «Избранное» (или боту). Здесь только просмотр."))
        self.todo = QPlainTextEdit()
        self.todo.setReadOnly(True)
        self.todo.setFixedHeight(110)
        p.addWidget(self.todo)

        p = self.panel(tr("Слежение на телефон"), tr("Совпадения из вкладки «Слежение» приходят ещё и вашему боту (нужен бот на вкладке «Пульт и паника»)."))
        self.check(p, f["watch"], "bot", tr("Присылать совпадения слежения боту"))

        p = self.panel(tr("Экономия времени"), tr("Оценка: 30 секунд на каждый отправленный ответ, который не пришлось писать, 15 на правленый."))
        self.stats = lbl("", wrap=True)
        p.addWidget(self.stats)

        # ---------- 3.0
        p = self.panel(tr("Ответ на мои команды"), tr("Куда приходит результат команды из чата. «Кратко в этот чат» — короткая строка 🤖 "
                                                     "сама удаляется через N секунд, подробности в «Избранное» (второму аккаунту — в личку). "
                                                     "Если строку команды не удалять, на неё ставится реакция 👌 или 👎."))
        self.row(p, tr("Куда"), self.combo(f["control"], "feedback", (("here", "Кратко в этот чат + подробно в «Избранное»"),
                                                                       ("saved", "Только в «Избранное»"), ("both", "Полностью и туда, и туда"))))
        self.row(p, tr("Удалять через, с"), self.spin(f["control"], "feedback_sec", 3, 300), "", False)
        self.row(p, tr("/д со второго аккаунта"), self.combo(f["control"], "second_d", (("chat", "Как мой: по галочке сразу в чат"),
                                                                                         ("dm", "Текст ему в личку"), ("saved", "Черновик мне в «Избранное»"))))

        p = self.panel(tr("Облако и ночь"), tr("Чаты из списка никогда не уходят в облако (в Telegram: /nocloud в нужном чате). "
                                              "Личка перед облаком всегда без номеров, карт, почты, адресов и кодов."))
        self.nocloud = QPlainTextEdit("\n".join(str(x) for x in f["nocloud"]))
        self.nocloud.setFixedHeight(70)
        self.nocloud.setPlaceholderText(tr("id чатов, по одному в строке"))
        self.nocloud.textChanged.connect(self.nocloud_changed)
        p.addWidget(self.nocloud)
        self.check(p, f["night"], "on", tr("Ночью посторонним не отвечать самому, только черновик мне"))
        self.row(p, tr("С"), self.line(f["night"], "from", "23:00"), "", False)
        self.row(p, tr("До"), self.line(f["night"], "to", "08:00"), "", False)

        p = self.panel(tr("Надёжность"), tr("Если агент ответил N раз подряд в одном чате за M минут, это похоже на петлю с ботом: "
                                           "чат встаёт на паузу, вам приходит уведомление. После аварии программа поднимается сама."))
        self.check(p, f["streak"], "on", tr("Пауза при ответах подряд"))
        self.row(p, tr("Ответов подряд"), self.spin(f["streak"], "n", 3, 50), "", False)
        self.row(p, tr("За минут"), self.spin(f["streak"], "min", 1, 60), "", False)
        self.check(p, f["restart"], "on", tr("Перезапускать программу после аварии"))

        p = self.panel(tr("Обучение по оценкам"), tr("/good, /bad причина, /fix как надо — ответом на сообщение агента. Ещё сигналы: вы удалили ответ агента, "
                                                    "вы сразу написали сами. Всё хранится только на этом компьютере. Повторяющиеся «плохо» превращаются "
                                                    "в предложения правил, они применяются только после /rule ok N."))
        self.check(p, f["fb"], "auto", tr("Учитывать сигналы: удалил ответ, написал сам после агента"))
        self.check(p, f["report"], "weekly", tr("Отчёт за неделю в «Избранное» (понедельник, 10:00)"))
        self.fb = lbl("", wrap=True)
        p.addWidget(self.fb)
        b = btn(tr("Стереть оценки и сигналы"))
        b.clicked.connect(self.fb_reset)
        p.addWidget(b)
        self.v.addStretch()

    def nocloud_changed(self):
        self.f.d["nocloud"] = [x.strip() for x in self.nocloud.toPlainText().splitlines() if x.strip().lstrip("-").isdigit()]
        self.kick()

    def fb_reset(self):
        if not ask(self, tr("Стереть все оценки, правки и сигналы? Принятые правила останутся в промпте.")):
            return
        self.agent.learn.clear()
        self.f.d["fb"]["pending"] = []
        self.kick()
        self.shown()

    def tpl_changed(self):
        self.f.d["templates"] = parse_templates(self.tpl.toPlainText())
        self.kick()

    def shown(self):
        a, now = self.agent, time.time()
        self.todo.setPlainText(a.todo.text(now))
        self.game_now.setText(tr("Сейчас запущена: {g}").format(g=a.gaming) if a.gaming else "")
        try:
            self.stats.setText(a._stats_text())
        except Exception as e:
            self.stats.setText(str(e))
        it = a.learn.items
        k = {x: sum(1 for i in it if i["kind"] == x) for x in ("accept", "edit", "reject", "deleted", "after")}
        self.fb.setText(tr("Хорошо {a}, исправлено {e}, плохо {r}, удалено вами {d}, вы писали сами после агента {f}. "
                           "Ждут решения правил: {p}").format(a=k["accept"], e=k["edit"], r=k["reject"], d=k["deleted"], f=k["after"],
                                                             p=len(self.f["fb"].get("pending", []))))
