"""Вкладки версий 1.6+: имя и вызов, вложения, пульт, обучение, база знаний."""
from __future__ import annotations

import asyncio
import time
from pathlib import Path

import qasync
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QProgressBar,
                               QVBoxLayout, QWidget)

import calls as C
import extras
import features as F
import learn
import life
import media
import panic
from agent_core import __version__
from i18n import tr
from pages import APP, Note, Page, ask, ask_a, clear, info_a, open_file_a
from theme import T, pixmap
from widgets import Avatar, CheckBox, ComboBox, btn, card, elide, empty_state, lbl, sep

ON_OFF = [("", "Как обычно"), ("on", "Включено"), ("off", "Выключено")]


class CallPage(Page):
    def __init__(self, main):
        super().__init__(main, tr("Имя и вызов"), tr("Как агента зовут и чем его можно позвать"))
        d = self.d = self.f["call"]
        p = self.panel(tr("Имя"), tr("Агент представляется помощником Владельца с этим именем и не выдаёт себя за человека. Пусто: без имени."))
        e = self.row(p, tr("Имя агента"), self.line(d, "agent", tr("например, Кеша")))
        e.setMaxLength(24)
        e.textChanged.connect(self.check_name)
        self.bad = Note("error")
        p.addWidget(self.bad)
        self.row(p, tr("Прозвища"), self.line(d, "aliases", tr("кешаня, kesha")), tr("Через запятую. На них агент тоже откликается"))
        self.row(p, tr("Свои команды"), self.line(d, "commands", tr("/спроси, /бот")), tr("Равны команде /ask. Имя тоже работает как команда: /кеша"))
        p = self.panel(tr("Способы вызова"), tr("Работают в выбранной группе и в группах, где вы разрешили облако. Для остальных включите ниже."))
        for k, t in (("name", tr("По имени в начале или обращением: «Кеша, …», «эй Кеша», «…, Кеша?»")),
                     ("cmd", tr("Командами: /ask, /summary, /translate, /remind")),
                     ("reply", tr("Ответом на сообщение (общая настройка во вкладке «Настройки»)")),
                     ("tag", tr("Тегом (общая настройка во вкладке «Настройки»)"))):
            if k in ("name", "cmd"):
                self.check(p, d, k, t)
        self.row(p, tr("Сообщений для /summary"), self.spin(d, "summary_n", 10, 200), tr("Можно и прямо в команде: /summary 30"), False)
        p = self.panel(tr("По чатам"), tr("«Как обычно» значит по правилам выше."))
        h = QHBoxLayout()
        self.who = self._calm(ComboBox())
        b = btn(tr("Добавить чат"), None, "check", T.text, 14)
        b.clicked.connect(self.add)
        h.addWidget(self.who, 1)
        h.addWidget(b)
        p.addLayout(h)
        self.lay = QVBoxLayout()
        self.lay.setSpacing(8)
        p.addLayout(self.lay)
        p = self.panel(tr("Защита от выжигания лимита"), tr("Общий дневной лимит облака из «Настроек» остаётся. Вас квоты не касаются."))
        self.row(p, tr("Запросов на человека в сутки"), self.spin(d, "per_person", 0, 1000, "", tr("без квоты")), "", False)
        self.row(p, tr("Запросов на чат в сутки"), self.spin(d, "per_chat", 0, 5000, "", tr("без квоты")), "", False)
        self.check(p, d, "refuse", tr("Один раз сказать «на сегодня лимит вопросов», дальше молчать"), tr("Иначе молчит сразу"))
        p = self.panel(tr("Команды для вас"), tr("Пишите их со своего аккаунта в «Избранное» (или в любой чат): ответ придёт только в «Избранное». "
                                               "Такие же команды от других людей агент не замечает. Работают, пока агент включён."))
        t = lbl(C.HELP, "muted", wrap=True)
        t.setTextInteractionFlags(Qt.TextSelectableByMouse)
        p.addWidget(t)
        self.v.addStretch()
        self.check_name(d["agent"])
        self.fill()

    def shown(self):
        self.fill_who()

    def check_name(self, t):
        self.bad.setText(tr("Такое имя нельзя: нужно от двух букв и не имя владельца.") if t.strip() and not C.clean_name(t) else "")

    def titles(self):
        s, out = self.main.s, dict(self.agent.seen.chats)
        if s.group_id and s.group_title:
            out[str(s.group_id)] = s.group_title
        return out

    def fill_who(self):
        self.who.clear()
        for i, t in sorted(self.titles().items(), key=lambda x: x[1].lower()):
            if i not in self.d["chats"]:
                self.who.addItem(elide(t, 60), i)
        if not self.who.count():
            self.who.addItem(tr("список групп: «Чаты и люди» → «Загрузить»"), None)

    def add(self):
        if self.who.currentData():
            self.d["chats"][self.who.currentData()] = {w: "" for w in C.WAYS}
            self.kick()
            self.fill()

    def fill(self):
        clear(self.lay)
        names = self.titles()
        for cid, row in self.d["chats"].items():
            w = QWidget()
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 0, 0, 0)
            la = lbl(elide(names.get(cid, cid), 22))
            la.setFixedWidth(150)
            h.addWidget(la)
            for k, t in (("name", tr("имя")), ("cmd", tr("команды")), ("reply", tr("ответ")), ("tag", tr("тег"))):
                c = self.combo(row, k, ON_OFF if k in ("name", "cmd") else [x for x in ON_OFF if x[0] != "on"])
                c.setToolTip(t)
                c.setMinimumWidth(96)
                v = QVBoxLayout()
                v.setSpacing(2)
                v.addWidget(lbl(t, "small"))
                v.addWidget(c)
                h.addLayout(v, 1)
            x = btn("", "ghost", "trash", T.err, 14)
            x.clicked.connect(lambda _=0, cid=cid: QTimer.singleShot(0, lambda: self.drop(cid)))
            h.addWidget(x)
            self.lay.addWidget(w)
        if not self.d["chats"]:
            self.lay.addWidget(lbl(tr("Отдельных настроек нет."), "small"))
        self.fill_who()

    def drop(self, cid):
        self.d["chats"].pop(cid, None)
        self.kick()
        self.fill()


# ================================================================ вложения

class MediaPage(Page):
    def __init__(self, main):
        super().__init__(main, tr("Вложения"), tr("Голосовые, картинки и файлы разбираются на этом компьютере, дальше идёт только короткий текст"))
        d = self.d = self.f["media"]
        p = self.panel(tr("Голосовые и кружки"), tr("Речь в текст переводит Whisper. Личные сообщения в облако не уходят ни в каком виде."))
        self.check(p, d, "voice", tr("Разбирать голосовые, кружки, аудио и видео со звуком"))
        c = self.combo(d, "model", [(k, f"{k}: {v[0]} МБ, ОЗУ {v[1]}, ≈ {v[2]} с на минуту речи") for k, v in media.WHISPER.items()], self.refresh)
        self.row(p, tr("Модель"), c, tr("small хватает для разговоров. medium точнее, но на четырёх ядрах медленная. Скорость примерная"))
        self.row(p, tr("Считать на"), self.combo(d, "device", [("cpu", "Процессоре"), ("gpu", "Видеокарте (если получится)")], self.refresh),
                 tr("Видеокарта занята Qwen, поэтому по умолчанию процессор. Если на видеокарте не получится, программа сама вернётся на процессор"))
        self.row(p, tr("Язык речи"), self.combo(d, "lang", [("ru", "Русский"), ("en", "Английский"), ("pl", "Польский"), ("", "Определять")]))
        self.check(p, d, "warm", tr("Прогревать модель при старте программы"),
                   tr("Короткое голосовое не ждёт загрузки модели (до 5-10 с). Модель всё время занимает память, для small около 1 ГБ"), self.rewarm)
        self.row(p, tr("Предупреждать о долгом разборе"), self.spin(d, "warn_sec", 0, 600, tr(" с"), tr("нет")),
                 tr("Запись в журнале, если разбор голосового займёт дольше"), False)
        self.est = lbl("", "small", wrap=True)
        p.addWidget(self.est)
        self.state = lbl("", wrap=True)
        p.addWidget(self.state)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.hide()
        p.addWidget(self.bar)
        self.b_get, self.b_del, self.b_try = self.buttons(
            p, (tr("Скачать модель"), None, "download", self.get), (tr("Удалить модель"), None, "trash", self.drop),
            (tr("Проверить на файле…"), None, "test", self.try_file))
        self.tn = Note("muted")
        p.addWidget(self.tn)
        p = self.panel(tr("Картинки"))
        self.check(p, d, "ocr", tr("Читать текст со скриншотов (средствами Windows, без скачивания)"))
        self.check(p, d, "vision", tr("Если текста почти нет, описывать картинку местной моделью через Ollama"),
                   tr("Берётся основная модель, если она понимает картинки (qwen3.5:4b понимает). Первый раз до 30 с"))
        self.row(p, tr("Модель для картинок"), self.line(d, "vision_model", tr("пусто: основная модель")))
        p = self.panel(tr("Файлы и стикеры"))
        self.check(p, d, "docs", tr("Читать txt, md, csv, json, код, pdf, docx, xlsx, pptx"), tr("Длинное сжимает местная Qwen"))
        self.check(p, d, "stickers", tr("Понимать стикеры по эмодзи и названию набора, гифки по факту"))
        p = self.panel(tr("Где и сколько"), tr("В группах: там же, где работает вызов по имени. Разбираются только сообщения, обращённые к агенту."))
        self.check(p, d, "dm", tr("Разбирать вложения в личных сообщениях (только на компьютере)"))
        self.row(p, tr("Файл не больше"), self.spin(d, "max_mb", 1, 200, tr(" МБ")), "", False)
        self.row(p, tr("Звук не длиннее"), self.spin(d, "max_sec", 5, 1800, tr(" с")), "", False)
        self.row(p, tr("Ждать не дольше"), self.spin(d, "timeout", 20, 900, tr(" с")), tr("Не успел: агент ответит по тексту без вложения"), False)
        self.row(p, tr("Текст не длиннее"), self.spin(d, "max_chars", 200, 6000, tr(" знаков")), tr("Длиннее сожмёт местная Qwen"), False)
        self.buttons(p, (tr("Стереть разобранное"), None, "trash", self.wipe))
        self.v.addStretch()
        self._stop = False
        self._busy = False
        self.refresh()

    def shown(self):
        self.refresh()

    def refresh(self):
        m, ready = self.d["model"], media.model_ready(self.d["model"])
        self.state.setText(tr("Модель {m} скачана.").format(m=m) if ready else tr(
            "Модель {m} не скачана: на голосовые агент отвечает, что не разобрал.").format(m=m))
        md = self.agent.media
        self.est.setText(tr("Самая длинная запись ({a} с) займёт примерно {b} с{c}. {w}").format(
            a=self.d["max_sec"], b=int(md.estimate(self.d["max_sec"])),
            c=tr(", это больше срока ожидания") if md.estimate(self.d["max_sec"]) > self.d["timeout"] else "",
            w=tr("Модель прогрета.") if md.warm.ready() else tr("Модель грузится…") if md.warm.alive() else tr("Прогрева нет.")))
        if not self._busy:
            self.b_get.setText(" " + tr("Скачать модель"))
            self.b_get.setEnabled(not ready)
        self.b_del.setEnabled(ready and not self._busy)

    @qasync.asyncSlot()
    async def get(self):
        if self._busy:
            self._stop = True
            return
        m = self.d["model"]
        if not await ask_a(self, tr("Скачать модель распознавания речи?\n\nНазвание: faster-whisper-{m}\nРазмер: около {s} МБ\n"
                            "Источник: huggingface.co, Systran/faster-whisper-{m}\nКуда: папка данных программы").format(m=m, s=media.WHISPER[m][0])):
            return
        self._busy, self._stop = True, False
        self.b_get.setText(" " + tr("Остановить"))
        self.bar.show()
        loop = asyncio.get_event_loop()

        def prog(have, total):
            loop.call_soon_threadsafe(lambda: self.bar.setValue(int(100 * have / total) if total else 0))
        try:
            await asyncio.to_thread(media.download_model, m, prog, lambda: self._stop)
            self.tn.setText(tr("Готово."))
            self.agent.log(tr("скачана модель речи {m}").format(m=m))
        except Exception as e:
            self.tn.setText(tr("Не скачалось: {e}").format(e=e))
        self._busy = False
        self.bar.hide()
        self.refresh()

    def rewarm(self, *_):
        self.agent.media.warm_up()
        QTimer.singleShot(300, self.refresh)
        QTimer.singleShot(12000, self.refresh)

    def drop(self):
        m = self.d["model"]
        if ask(self, tr("Удалить модель {m} с диска?").format(m=m)):
            self.agent.media.warm.stop()
            import shutil
            shutil.rmtree(media.model_dir(m), ignore_errors=True)
            self.refresh()

    @qasync.asyncSlot()
    async def try_file(self):
        path = await open_file_a(self, tr("Файл для проверки"), tr("Звук, картинки, документы (*.*)"))
        if path:
            await self.recognize(path)

    async def recognize(self, path):
        """Проверка на своём файле: в Telegram и облако ничего не уходит."""
        ext = Path(path).suffix.lower().lstrip(".")
        kind = "photo" if ext in media.IMG_EXT else "doc" if ext in media.TEXT_EXT | {"pdf", "docx", "xlsx", "pptx"} else "voice"
        self.b_try.setEnabled(False)
        self.tn.setText(tr("Разбираю…"))
        t = time.time()
        try:
            if kind == "voice" and not media.model_ready(self.d["model"]):
                raise RuntimeError(tr("сначала скачайте модель"))
            text = await asyncio.to_thread(self.agent.media._recognize, kind, path, ext)
            self.tn.setText(tr("За {s} с: {t}").format(s=f"{time.time() - t:.1f}", t=text or tr("ничего не найдено")))
        except Exception as e:
            self.tn.setText(tr("Не получилось: {e}").format(e=e))
        self.b_try.setEnabled(True)

    def wipe(self):
        self.agent.media.cache.clear()
        self.tn.setText(tr("Разобранный текст стёрт."))


# ================================================================ пульт и паника

class ControlPage(Page):
    def __init__(self, main):
        super().__init__(main, tr("Пульт и паника"), tr("Одобрение черновиков из Telegram и мгновенное выключение"))
        d = self.d = self.f["control"]
        p = self.panel(tr("Паника"), tr("Сразу запрещает отправку, выключает агента и сохраняет черновики. Срабатывает, даже если окно зависло. "
                                       "Снова включить агента можно только здесь, в программе."))
        c = self.combo(d, "hotkey", [(k, v[0]) for k, v in panic.KEYS.items()], self.rekey)
        self.row(p, tr("Клавиша в любом окне"), c)
        self.keys = Note()
        p.addWidget(self.keys)
        self.buttons(p, (tr("Выключить агента сейчас"), None, "alert", lambda: panic.trigger("кнопка")))
        p.addWidget(lbl(tr("Ещё способы: /panic с вашего аккаунта в любой чат, меню в трее."), "small", wrap=True))
        p = self.panel(tr("Черновики в «Избранном»"), tr("Аккаунт обычного человека не может ставить кнопки, поэтому на черновик отвечают: "
                                                       "+ отправить, ? другой вариант, - отклонить, =текст отправить свой. Пока вы не ответили, в чат ничего не уходит."))
        self.check(p, d, "saved", tr("Присылать черновики в «Избранное»"))
        p = self.panel(tr("Команды из Telegram"), tr(
            "Пишите команды со своего аккаунта в любом чате: /status, /off, /chat off, /mute чат 30м, /queue и другие (полный список: /help). "
            "Ответ придёт только вам. Чужие команды агент не замечает, пересланные тоже. «Отвечать сам» из Telegram не включается."))
        self.check(p, d, "delete_cmd", tr("Удалять мою команду из чата, чтобы собеседники её не видели"))
        self.check(p, d, "remote_on", tr("Принимать команды, когда агент выключен (/on с кодом). Программа должна быть открыта"),
                   after=self.rearm)
        p = self.panel(tr("Вызов /д в чате"), tr(
            "Напишите в чате /д (или .д, /agent, /агент), можно с подсказкой: «/д согласись, но я занят до пятницы», или ответом на сообщение. "
            "Агент напишет ответ по этому чату вашими словами и пришлёт вам черновик. Ещё: /д коротко, /д 3 варианта, /д шутка, "
            "/д вежливо отказать, /д перепиши (ответом на своё сообщение). Деньги, встречи и личное он сам не решает. Личка в облако не уходит."))
        self.check(p, d, "d_send", tr("По моей команде /д отправлять сразу в чат (моя команда и есть одобрение)"))
        self.check(p, d, "d_sign", tr("Добавлять подпись агента к ответам по /д"))
        p = self.panel(tr("Личный бот с кнопками"), tr(
            "1. В Telegram откройте @BotFather, отправьте /newbot, придумайте название и имя.\n2. Скопируйте токен, вставьте сюда, нажмите «Сохранить».\n"
            "3. Откройте своего бота, нажмите «Старт» и включите галочку ниже.\nБот слушает только ваш аккаунт. Токен хранится на этом компьютере, "
            "в экспорт настроек не попадает."))
        h = QHBoxLayout()
        self.tok = QLineEdit()
        self.tok.setEchoMode(QLineEdit.Password)
        h.addWidget(self.tok, 1)
        for t, fn in ((tr("Сохранить"), self.save_token), (tr("Проверить"), self.check_bot)):
            b = btn(t, None)
            b.clicked.connect(fn)
            h.addWidget(b)
        p.addLayout(h)
        self.check(p, d, "bot", tr("Присылать черновики боту и принимать его кнопки"), after=self.rebot)
        self.bn = Note("muted")
        p.addWidget(self.bn)
        self.v.addStretch()
        self.shown()

    def shown(self):
        self.tok.setPlaceholderText(tr("токен сохранён, вставьте новый, чтобы заменить") if self.agent.control.bot.token else tr("токен от BotFather"))
        self.keys.setText("" if not self.d["hotkey"] or self.main.demo else tr("Клавиша работает.") if panic.hotkey_ok()
                          else tr("Клавиша не включилась: занята другой программой. Выберите другую."))

    def rekey(self):
        if not self.main.demo:
            panic.set_hotkey(self.d["hotkey"])
        self.shown()

    def save_token(self):
        try:
            self.agent.control.bot.set_token(self.tok.text())
            self.tok.clear()
            self.bn.setText(tr("Токен сохранён.") if self.agent.control.bot.token else tr("Токен стёрт."))
            self.rebot()
        except ValueError as e:
            self.bn.setText(str(e))
        self.shown()

    def rearm(self, *_):
        a = self.agent
        if self.main.demo:
            return
        if self.d["remote_on"]:
            asyncio.ensure_future(self._arm(a))
        else:
            a.disarm_remote()

    @staticmethod
    async def _arm(a):
        try:
            await a.arm_remote()
        except Exception as e:
            a.log(str(e), "WARN")

    def rebot(self):
        c = self.agent.control
        c.stop()
        if self.agent.running:
            c.start()

    @qasync.asyncSlot()
    async def check_bot(self):
        if not self.agent.control.bot.token:
            self.bn.setText(tr("Сначала сохраните токен."))
            return
        try:
            self.bn.setText(tr("Бот @{n} отвечает.").format(n=await self.agent.control.check_bot()))
        except Exception as e:
            self.bn.setText(str(e))


# ================================================================ обучение на правках

class LearnPage(Page):
    def __init__(self, main):
        super().__init__(main, tr("Обучение"), tr("Что вы правите и отклоняете. Хранится на этом компьютере, 90 дней"))
        d = self.f["learn"]
        p = self.panel(tr("Настройки"))
        self.check(p, d, "on", tr("Запоминать мои правки и отклонения и учиться на них"), after=self.shown)
        self.row(p, tr("Образцов в запрос"), self.spin(d, "examples", 0, 5, "", tr("не добавлять")),
                 tr("В облако уходят только короткие образцы из разрешённых групп: без ссылок, ников, чисел и имён знакомых. Каждый около 30 токенов"), False)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.tiles = {}
        for k in ("accept", "edit", "reject"):
            c, v = card(margins=(16, 10, 16, 12), spacing=2)
            n = lbl("0", "num")
            v.addWidget(lbl(tr("За неделю: ") + tr(learn.KINDS[k]), "small"))
            v.addWidget(n)
            s = lbl("", "small")
            v.addWidget(s)
            self.tiles[k] = (n, s)
            row.addWidget(c, 1)
        self.v.addLayout(row)
        p = self.panel(tr("Что поправить"))
        self.adv = lbl("", wrap=True)
        p.addWidget(self.adv)
        self.by = Note("muted")
        p.addWidget(self.by)
        p = self.panel(tr("Последние решения"))
        self.lay = QVBoxLayout()
        self.lay.setSpacing(8)
        p.addLayout(self.lay)
        self.buttons(p, (tr("Стереть всё"), None, "trash", self.wipe))
        self.v.addStretch()
        self.shown()

    def shown(self):
        L = self.agent.learn
        st = L.stats()
        total = max(sum(st["all"][k] for k in self.tiles), 1)
        for k, (n, s) in self.tiles.items():
            n.setText(str(st["all"][k]))
            s.setText(f"{round(100 * st['all'][k] / total)}%")
        self.adv.setText(learn.advice(st))
        names = {**self.agent.seen.chats, str(self.main.s.group_id): self.main.s.group_title}
        rows = [f"{elide(names.get(str(c), tr('личка или другой чат')), 30)}: {x['accept']} / {x['edit']} / {x['reject']}" for c, x in st["chats"].items()]
        why = ", ".join(f"{w} ({n})" for w, n in st["why"])
        self.by.setText((tr("По чатам (без правок / правлено / отклонено):") + "\n" + "\n".join(rows) if rows else "") +
                        (("\n" + tr("Причины: ") + why) if why else ""))
        clear(self.lay)
        for i in L.items[-15:][::-1]:
            w = QWidget()
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 0, 0, 0)
            t = f"«{elide(i['q'], 60)}» → «{elide(i['was'], 70)}»"
            t += f" → «{elide(i['now'], 70)}»" if i["now"] else f" ({i['why']})" if i["why"] else ""
            k = lbl(tr(learn.KINDS[i["kind"]]), "small")
            k.setFixedWidth(110)
            h.addWidget(k)
            h.addWidget(lbl(t, "muted", wrap=True), 1)
            x = btn("", "ghost", "trash", T.err, 14)
            x.clicked.connect(lambda _=0, i=i: (L.drop(i), QTimer.singleShot(0, self.shown)))
            h.addWidget(x)
            self.lay.addWidget(w)
        if not L.items:
            self.lay.addWidget(lbl(tr("Пока пусто. Правки появятся, когда вы начнёте одобрять черновики."), "small"))

    def wipe(self):
        if ask(self, tr("Стереть все запомненные правки?")):
            self.agent.learn.clear()
            self.shown()


# ================================================================ база знаний

class KnowledgePage(Page):
    def __init__(self, main):
        super().__init__(main, tr("База знаний"), tr("Ссылки, описание мода, частые вопросы. Агент отвечает оттуда, остальное «Обо мне» тоже работает"))
        p = self.panel(tr("Запись"), tr("К вопросу добавляются до трёх подходящих записей, они уходят в облако вместе с ним. "
                                      "Не пишите сюда пароли, адрес и то, чего нельзя говорить друзьям."))
        self.t, self.k, self.x, self.wh, self.sy = QLineEdit(), QLineEdit(), QPlainTextEdit(), QLineEdit(), QLineEdit()
        self.wh.setPlaceholderText(tr("загрузчик модов для Minecraft, это не игра"))
        self.sy.setPlaceholderText(tr("фабрик, фабрика, fabric loader"))
        self.t.setPlaceholderText(tr("например, Мод Cold Hearth"))
        self.k.setPlaceholderText(tr("мод, скачать, версия, форж"))
        self.x.setPlaceholderText(tr("Ответ своими словами: что это, где скачать, на какой версии работает"))
        self.x.setFixedHeight(96)
        self.row(p, tr("Тема"), self.t)
        self.row(p, tr("Что это такое"), self.wh, tr("Одна короткая строка, чтобы модель не спутала с похожим"))
        self.row(p, tr("Слова вопроса"), self.k, tr("По ним запись находится. Темы и текста обычно достаточно"))
        self.row(p, tr("Синонимы"), self.sy, tr("Как ещё это называют. Частые пары (forge и форж, майн и minecraft) программа уже знает"))
        p.addWidget(self.x)
        self.b_add, self.b_new, self.b_ex = self.buttons(p, (tr("Сохранить"), "primary", "check", self.store), (tr("Новая"), None, "x", self.blank),
                                                         (tr("Показать пример"), None, "book", self.example))
        self.note = Note("muted")
        p.addWidget(self.note)
        p = self.panel(tr("Проверка"), tr("Что агент возьмёт для такого вопроса. Запросов к облаку нет."))
        self.q = QLineEdit()
        self.q.setPlaceholderText(tr("где скачать мод?"))
        self.q.textChanged.connect(self.probe)
        p.addWidget(self.q)
        self.found = lbl("", "muted", wrap=True)
        p.addWidget(self.found)
        p = self.panel(tr("Записи"))
        self.lay = QVBoxLayout()
        self.lay.setSpacing(8)
        p.addLayout(self.lay)
        self.v.addStretch()
        self.cur = None
        self.shown()

    @property
    def kb(self):
        return self.agent.kb

    def shown(self):
        clear(self.lay)
        for i in self.kb.items:
            w = QWidget()
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 0, 0, 0)
            h.addWidget(lbl(elide(i["title"], 30), "h3"))
            h.addWidget(lbl(elide(i["text"].replace("\n", " "), 70), "muted"), 1)
            e, x = btn("", "ghost", "pencil", T.text, 14), btn("", "ghost", "trash", T.err, 14)
            e.clicked.connect(lambda _=0, i=i: self.load(i))
            x.clicked.connect(lambda _=0, i=i: self.drop(i))
            h.addWidget(e)
            h.addWidget(x)
            self.lay.addWidget(w)
        if not self.kb.items:
            self.lay.addWidget(lbl(tr("Пока пусто: агент отвечает как раньше, по «Обо мне»."), "small"))
        self.probe()

    def probe(self, *_):
        q = self.q.text().strip()
        self.found.setText((self.kb.pick(q) or tr("Ничего не подходит.")) if q else "")

    def blank(self):
        self.cur = None
        for w in (self.t, self.k, self.x, self.wh, self.sy):
            w.clear()
        self.note.setText("")

    def example(self):
        """Заготовка в поля формы: сама ничего не сохраняет, а запись с такой темой агент не использует."""
        self.blank()
        self.t.setText(extras.SAMPLE + " Fabric")
        self.wh.setText(tr("загрузчик модов для Minecraft, это не игра Factorio"))
        self.k.setText(tr("мод, загрузчик, версия"))
        self.sy.setText(tr("фабрик, fabric loader"))
        self.x.setPlainText(tr("Здесь ваш ответ своими словами: на какой версии работает, где скачать, чего не хватает."))
        self.note.setText(tr("Это только пример. Уберите слово «ПРИМЕР:» из темы и впишите своё, иначе агент такую запись не возьмёт."))

    def load(self, i):
        self.cur = i["id"]
        self.wh.setText(i.get("what", ""))
        self.sy.setText(i.get("syn", ""))
        self.t.setText(i["title"])
        self.k.setText(i["keys"])
        self.x.setPlainText(i["text"])

    def store(self):
        t, x = self.t.text().strip(), self.x.toPlainText().strip()
        if not t or not x:
            self.note.setText(tr("Нужны тема и текст."))
            return
        old = next((i for i in self.kb.items if i["id"] == self.cur), None)
        if old:
            old.update(title=t[:80], text=x[:4000], keys=self.k.text().strip()[:300], what=" ".join(self.wh.text().split())[:200],
                       syn=self.sy.text().strip()[:300])
            self.kb.save()
        else:
            self.kb.add(t, x, self.k.text(), self.wh.text(), self.sy.text())
        self.blank()
        self.note.setText(tr("Сохранено."))
        QTimer.singleShot(0, self.shown)

    def drop(self, i):
        if ask(self, tr("Удалить запись «{t}»?").format(t=i["title"])):
            self.kb.drop(i["id"])
            QTimer.singleShot(0, self.shown)


# ================================================================ слежение и проверка промптов

class WatchPage(Page):
    def __init__(self, main):
        super().__init__(main, tr("Слежение и проверка"), tr("Слова, люди, ссылки, пропущенное и проверка промптов"))
        d = self.f["watch"]
        p = self.panel(tr("Слежение"), tr("Уведомление и запись в «Важное», в чат ничего не пишется. Работает в выбранной группе, "
                                        "а при включённом «Во всех чатах» и в остальных. Не чаще раза в минуту на чат."))
        self.check(p, d, "on", tr("Следить за словами и людьми в группах"))
        self.row(p, tr("Слова"), self.line(d, "words", tr("мод, сервер, cold hearth")), tr("Через запятую"))
        self.row(p, tr("Люди"), self.line(d, "people", tr("@ник или имя")), tr("Через запятую: ник или имя, как в Telegram"))
        self.check(p, d, "links", tr("Помечать подозрительные ссылки в важном и в черновиках"),
                   tr("Подделки адресов, короткие ссылки, файлы программ. Ссылки никуда не отправляются и не открываются"))
        p = self.panel(tr("Что я пропустил"), tr("То же делает /missed. Итоги групп пишет местная модель, в облако чужие чаты не уходят. Личку не читаем, только счёт. "
                                               "Сообщения остаются непрочитанными."))
        self.b_m = self.buttons(p, (tr("Показать"), None, "inbox", self.missed))[0]
        self.out = QPlainTextEdit()
        self.out.setReadOnly(True)
        self.out.setFixedHeight(220)
        self.out.hide()
        p.addWidget(self.out)
        u = self.f["unanswered"]
        p = self.panel(tr("Неотвеченное"), tr("Личные переписки, где кто-то давно ждёт. То же делает /unanswered. Только показ: агент никому ничего не напоминает и не помечает прочитанным. "
                                            "«Ок», «спасибо» и прощания ответа не ждут."))
        self.row(p, tr("Вы не ответили дольше"), self.spin(u, "me_days", 0, 60, tr(" дн."), tr("не показывать")), "", False)
        self.row(p, tr("Вам не ответили дольше"), self.spin(u, "them_days", 0, 60, tr(" дн."), tr("не показывать")), "", False)
        self.row(p, tr("Не старше"), self.spin(u, "max_days", 2, 365, tr(" дн.")), "", False)
        self.row(p, tr("Кроме"), self.line(u, "skip", tr("имена через запятую")))
        self.b_u, = self.buttons(p, (tr("Показать"), None, "clock", self.unanswered))
        self.uo = Note("muted")
        p.addWidget(self.uo)
        p = self.panel(tr("Подозрительные сообщения"), tr("Похожие на обман и спам. Только пометка: агент никого не банит, не удаляет и не жалуется. "
                                                        "Ответ на такое сам не уходит, а ждёт вас черновиком."))
        self.check(p, self.f["scam"], "on", tr("Помечать"))
        self.sc_l = QVBoxLayout()
        self.sc_l.setSpacing(6)
        p.addLayout(self.sc_l)
        self.sc_t = QPlainTextEdit()
        self.sc_t.setReadOnly(True)
        self.sc_t.setFixedHeight(190)
        self.sc_t.hide()
        p.addWidget(self.sc_t)
        p = self.panel(tr("Перевод"), tr("Сообщение на другом языке показывается вам с переводом, ответ предлагается на языке собеседника. Переводит местная модель."))
        self.check(p, self.f["translate"], "on", tr("Переводить для меня"))
        self.check(p, self.f["translate"], "cloud", tr("Если местная модель не отвечает, переводить облаком (только разрешённые группы)"))
        p = self.panel(tr("Проверка промптов"), tr("Постоянный набор фраз с ожидаемым решением. Результат сравнивается с прошлым прогоном: видно, стало ли хуже. "
                                                 "Один запрос к облаку на фразу, в Telegram ничего не уходит."))
        self.b_r, self.b_s = self.buttons(p, (tr("Прогнать"), None, "test", self.regress), (tr("Остановить"), None, "x", self.halt))
        self.b_s.setEnabled(False)
        self.rn = lbl("", wrap=True)
        p.addWidget(self.rn)
        self.v.addStretch()
        self._stop = False
        self.shown()

    def scam_fill(self):
        clear(self.sc_l)
        rows = self.agent.scam.items
        for n in range(len(rows) - 1, max(-1, len(rows) - 11), -1):
            x, h = rows[n], QHBoxLayout()
            h.addWidget(lbl(f"{time.strftime('%d.%m %H:%M', time.localtime(x['ts']))}  {elide(x.get('who', ''), 24)}: «{elide(x.get('quote', ''), 70)}». {x.get('why', '')}", "small", wrap=True), 1)
            for t, fn in ((tr("Черновик жалобы"), lambda _=0, x=x: self.complain(x)), (tr("Это не обман"), lambda _=0, n=n: self.scam_drop(n))):
                b = btn(t, None, None, T.text, 13)
                b.clicked.connect(fn)
                h.addWidget(b)
            self.sc_l.addLayout(h)
        if not rows:
            self.sc_l.addWidget(lbl(tr("Пока ничего подозрительного."), "muted"))

    def complain(self, x):
        self.sc_t.setPlainText(life.complaint(x) + "\n\n" + tr("Скопировано. Отправлять или нет, решаете вы: в Telegram «⋮» у сообщения, «Пожаловаться», или бот @notoscam."))
        self.sc_t.show()
        QGuiApplication.clipboard().setText(life.complaint(x))

    def scam_drop(self, n):
        self.agent.scam.drop(n)
        QTimer.singleShot(0, self.scam_fill)

    @qasync.asyncSlot()
    async def unanswered(self):
        if not (self.agent.client and self.agent.client.is_connected()):
            self.uo.setText(tr("Нет связи с Telegram."))
            return
        self.b_u.setEnabled(False)
        self.uo.setText(tr("Смотрю…"))
        try:
            self.uo.setText(life.unanswered_text(*await self.agent.unanswered()))
        except Exception as e:
            self.uo.setText(tr("Не получилось: {e}").format(e=e))
        self.b_u.setEnabled(True)

    def shown(self):
        self.scam_fill()
        if self.b_s.isEnabled():
            return
        runs = self.agent.regress.runs[-4:][::-1]
        self.rn.setText("\n".join(tr("{d}, {v}: лишних тревог {a}, пропусков {m}, промолчал {q} из {n}, {s} с").format(
            d=time.strftime("%d.%m %H:%M", time.localtime(r["ts"])), v=r["version"], a=len(r["score"]["alarms"]), m=len(r["score"]["missed"]),
            q=len(r["score"]["quiet"]), n=r["score"]["n"], s=r["score"]["sec"]) for r in runs) or tr("Прогонов ещё не было."))

    def halt(self):
        self._stop = True

    @qasync.asyncSlot()
    async def missed(self):
        self.out.show()
        if not (self.agent.client and self.agent.client.is_connected()):
            self.out.setPlainText(tr("Нет связи с Telegram."))
            return
        self.b_m.setEnabled(False)
        self.out.setPlainText(tr("Смотрю…"))
        try:
            self.out.setPlainText(await self.agent.missed())
        except Exception as e:
            self.out.setPlainText(tr("Не получилось: {e}").format(e=e))
        self.b_m.setEnabled(True)

    @qasync.asyncSlot()
    async def regress(self):
        self.main.flush()
        rows = F.parse_phrases(extras.REGRESS)
        if not self.agent.cloud.ready() or not self.main.s.cloud_on:
            await info_a(self, tr("Нужно включённое облако."))
            return
        left = self.main.s.cloud_day_limit - self.agent.cloud.usage()[0]
        if not await ask_a(self, tr("Будет до {n} запросов к облаку, сегодня осталось {l}. Начать?").format(n=len(rows), l=left)):
            return
        await self.run_set(rows)

    async def run_set(self, rows):
        self._stop, got, snap = False, [], F.make_snapshot(self.main.s, self.f)
        self.b_r.setEnabled(False)
        self.b_s.setEnabled(True)
        try:
            for text, want in rows:
                if self._stop:
                    self.rn.setText(tr("остановлено"))
                    return
                t = time.time()
                kind, ans = await asyncio.to_thread(self.agent.try_snapshot, snap, text)
                got.append({"phrase": text, "want": want, "got": kind, "ans": ans, "sec": round(time.time() - t, 1)})
                self.rn.setText(f"{len(got)} / {len(rows)}")
            s, why = self.agent.regress.add(__version__, self.main.s.cloud_model, got)
            self.b_s.setEnabled(False)
            self.shown()
            bad = [tr("лишняя тревога: ") + x for x in s["alarms"]] + [tr("пропуск: ") + x for x in s["missed"]]
            self.rn.setText((tr("Хуже прошлого: {w}").format(w=why) if why else tr("Не хуже прошлого.")) + "\n" +
                            ("\n".join(bad) + "\n" if bad else "") + "\n" + self.rn.text())
        except Exception as e:
            self.rn.setText(tr("Остановлено: {e}").format(e=e))
        finally:
            self.b_r.setEnabled(True)
            self.b_s.setEnabled(False)
