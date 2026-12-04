"""Вкладки: личность, чаты и люди, расписание, важное, память, расходы, промпты, система."""
from __future__ import annotations

import asyncio
import copy
import re
import sys
import time
from pathlib import Path

import qasync
from PySide6.QtCore import QEvent, QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QDoubleSpinBox, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                               QMessageBox, QPlainTextEdit, QSpinBox, QToolTip, QVBoxLayout, QWidget)

import doctor
import extras
import features as F
import life
import panic
import saver
import vault
from i18n import tr
from theme import THEME, T, pixmap
from widgets import Avatar, CheckBox, ComboBox, btn, card, elide, empty_state, lbl, page_header, scroll, sep

APP = "TG Agent Manager"


def clear(lay):
    while lay.count():
        it = lay.takeAt(0)
        w = it.widget()
        if w:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        elif it.layout():
            clear(it.layout())


def ask(parent, text) -> bool:
    return QMessageBox.question(parent, APP, text) == QMessageBox.Yes


# Внутри async-слотов окна нельзя QMessageBox.question/exec и QFileDialog.get…: вложенный цикл Qt запускает
# чужие задачи asyncio, пока текущая «выполняется», и они теряются (так 04.12 умер приём сообщений Telegram).
# Поэтому там только эти версии: окно открывается без вложенного цикла, ответ ждём через future.
async def _box(parent, icon, text, buttons):
    box = QMessageBox(icon, APP, text, buttons, parent)
    fut = asyncio.get_running_loop().create_future()
    box.finished.connect(lambda r: fut.done() or fut.set_result(box.standardButton(box.clickedButton())))
    box.open()
    try:
        return await fut
    finally:
        box.deleteLater()


async def ask_a(parent, text) -> bool:
    return await _box(parent, QMessageBox.Question, text, QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes


async def info_a(parent, text):
    await _box(parent, QMessageBox.Information, text, QMessageBox.Ok)


async def open_file_a(parent, title, filt) -> str:
    from PySide6.QtWidgets import QFileDialog
    dlg = QFileDialog(parent, title, "", filt)
    dlg.setFileMode(QFileDialog.ExistingFile)
    dlg.setOption(QFileDialog.DontUseNativeDialog)     # системное окно Windows блокирует цикл, как exec
    fut = asyncio.get_running_loop().create_future()
    dlg.finished.connect(lambda r: fut.done() or fut.set_result(dlg.selectedFiles()[0] if r and dlg.selectedFiles() else ""))
    dlg.open()
    try:
        return await fut
    finally:
        dlg.deleteLater()


class Note(QLabel):
    """Подсказка, которая не занимает места, пока пустая."""

    def __init__(self, role="small"):
        super().__init__()
        self.setProperty("role", role)
        self.setWordWrap(True)
        self.hide()

    def setText(self, t):
        super().setText(t)
        self.setVisible(bool(t))


class Page(QWidget):
    """Страница с автосохранением: поля пишут прямо в словарь features.json."""

    def __init__(self, main, title, sub=""):
        super().__init__()
        self.main, self.agent, self.f = main, main.agent, main.agent.f
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(T.gap)
        head = QHBoxLayout()
        head.addLayout(page_header(title, sub), 1)
        self.saved = lbl("", "small")
        head.addWidget(self.saved, 0, Qt.AlignBottom)
        root.addLayout(head)
        inner = QWidget()
        self.v = QVBoxLayout(inner)
        self.v.setContentsMargins(0, 0, 10, 0)
        self.v.setSpacing(T.gap)
        self.scroll = scroll(inner)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        root.addWidget(self.scroll, 1)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(400)
        self._timer.timeout.connect(self.save)

    def shown(self):
        """Вкладку открыли: обновить то, что меняется само."""

    def kick(self, *_):
        self._timer.start()

    def save(self):
        if not self.main.demo:
            self.f.save()
        self.saved.setText(tr("Сохранено ✓ ") + time.strftime("%H:%M:%S"))

    def eventFilter(self, o, e):                   # колесо прокручивает страницу, а не меняет значение под курсором
        if e.type() == QEvent.Wheel and not o.hasFocus():
            e.ignore()
            return True
        return super().eventFilter(o, e)

    def _calm(self, w):
        w.setFocusPolicy(Qt.StrongFocus)
        w.installEventFilter(self)
        return w

    # ---------- поля
    def panel(self, title="", hint="", to=None):
        p, v = card(margins=(18, 14, 18, 16), spacing=8)
        if title:
            v.addWidget(lbl(title, "h3"))
        if hint:
            v.addWidget(lbl(hint, "small", wrap=True))
        (to if to is not None else self.v).addWidget(p)
        return v

    def row(self, v, title, w, tip="", stretch=True):
        r = QHBoxLayout()
        r.setSpacing(12)
        la = lbl(title, wrap=True)
        la.setFixedWidth(220)
        r.addWidget(la)
        r.addWidget(w, 1 if stretch else 0)
        if not stretch:
            r.addStretch()
        if tip:
            la.setToolTip(tip)
            w.setToolTip(tip)
        v.addLayout(r)
        return w

    def combo(self, d, key, choices, after=None):
        c = self._calm(ComboBox())
        for val, name in choices:
            c.addItem(tr(name), val)
        i = c.findData(d.get(key))
        c.setCurrentIndex(max(i, 0))

        def ch(_):
            d[key] = c.currentData()
            self.kick()
            if after:
                after()
        c.currentIndexChanged.connect(ch)
        return c

    def check(self, v, d, key, text, tip="", after=None):
        c = CheckBox(text, bool(d.get(key)))

        def ch(on):
            d[key] = bool(on)
            self.kick()
            if after:
                after()
        c.toggled.connect(ch)
        if tip:
            c.setToolTip(tip)
        v.addWidget(c)
        return c

    def line(self, d, key, hint=""):
        e = QLineEdit(str(d.get(key) or ""))
        e.setPlaceholderText(hint)
        e.textChanged.connect(lambda t: (d.__setitem__(key, t), self.kick()))
        return e

    def area(self, d, key, h=58, hint=""):
        e = QPlainTextEdit(str(d.get(key) or ""))
        e.setFixedHeight(h)
        e.setPlaceholderText(hint)
        e.textChanged.connect(lambda: (d.__setitem__(key, e.toPlainText()), self.kick()))
        return e

    def spin(self, d, key, lo, hi, suffix="", zero=""):
        s = self._calm(QSpinBox())
        s.setRange(lo, hi)
        s.setValue(int(d.get(key) or 0))
        s.setSuffix(suffix)
        if zero:
            s.setSpecialValueText(zero)
        s.setMinimumWidth(130)
        s.setAlignment(Qt.AlignCenter)
        s.valueChanged.connect(lambda x: (d.__setitem__(key, x), self.kick()))
        return s

    def buttons(self, v, *items):
        r = QHBoxLayout()
        r.setSpacing(8)
        out = []
        for text, kind, ico, fn in items:
            b = btn(text, kind, ico, "white" if kind in ("primary", "success") else T.text, 14)
            b.clicked.connect(fn)
            r.addWidget(b)
            out.append(b)
        r.addStretch()
        v.addLayout(r)
        return out

    def persona_choices(self, empty):
        return [("", empty)] + [(n, n) for n in self.f.personas()]


# ================================================================ личность

class PersonaPage(Page):
    def __init__(self, main):
        super().__init__(main, tr("Личность"), tr("Характер, вкусы и темы агента. Добавляется к «Стилю общения» из настроек"))
        v = self.panel(tr("Кто сейчас отвечает"))
        self.sel = self._calm(ComboBox())
        self.row(v, tr("Личность"), self.sel, tr("«Мой стиль» ничего не добавляет: агент пишет по «Стилю общения» из настроек"))
        self.b_make, self.b_ren, self.b_del = self.buttons(
            v, (tr("Сделать свою на этой основе"), None, "copy", self.make), (tr("Переименовать"), None, "pencil", self.rename),
            (tr("Удалить"), None, "trash", self.remove))
        self.hint = Note()
        v.addWidget(self.hint)
        self.box = QWidget()
        self.form = QVBoxLayout(self.box)
        self.form.setContentsMargins(0, 0, 0, 0)
        self.form.setSpacing(T.gap)
        self.v.addWidget(self.box)
        p = self.panel(tr("Предпросмотр"), tr("Что агент ответил бы на фразу с этой личностью. В Telegram ничего не уходит. "
                                             "С облаком тратится 1–2 запроса."))
        r = QHBoxLayout()
        self.phrase = QLineEdit(tr("слон или медведь, кто победит?"))
        self.phrase.returnPressed.connect(self.preview)
        self.b_prev = btn(tr("Показать ответ"), "primary", "eye", "white", 14)
        self.b_prev.clicked.connect(self.preview)
        r.addWidget(self.phrase, 1)
        r.addWidget(self.b_prev)
        p.addLayout(r)
        self.out = Note("body")
        self.out.setTextInteractionFlags(Qt.TextSelectableByMouse)
        p.addWidget(self.out)
        self.v.addStretch()
        self.fill_sel()
        self.sel.currentIndexChanged.connect(self.pick)

    def fill_sel(self):
        self.sel.blockSignals(True)
        self.sel.clear()
        for n in self.f.personas():
            self.sel.addItem(n if n in F.PRESETS else f"{n} (своя)", n)
        i = self.sel.findData(self.f["persona"]["active"])
        self.sel.setCurrentIndex(max(i, 0))
        self.sel.blockSignals(False)
        self.fill_form()

    def pick(self, _=0):
        self.f["persona"]["active"] = self.sel.currentData()
        self.kick()
        self.fill_form()
        self.agent.log(tr("личность: {n}").format(n=self.sel.currentData()))

    def fill_form(self):
        clear(self.form)
        name = self.sel.currentData()
        own = name in self.f["persona"]["custom"]
        if own:
            self.f["persona"]["custom"][name] = F.merge_defaults(self.f["persona"]["custom"][name], F.NEUTRAL)
        d = self.f["persona"]["custom"][name] if own else dict(F.PRESETS[name])
        self.b_ren.setEnabled(own)
        self.b_del.setEnabled(own)
        self.hint.setText("" if own else tr("Готовый пресет менять нельзя. Нажмите «Сделать свою на этой основе», и все поля откроются."))
        a = self.panel(tr("Манера"), to=self.form)
        ws = []
        for key, title, tip in (("tone", tr("Тон"), tr("Общее настроение ответов")),
                                ("humor", tr("Шутки"), ""), ("slang", tr("Сленг"), ""), ("emoji", tr("Эмодзи"), ""),
                                ("length", tr("Длина ответа"), tr("«Очень коротко» экономит токены")),
                                ("lang", tr("Язык"), "")):
            ws.append(self.row(a, title, self.combo(d, key, F.CHOICES[key]), tip))
        ws.append(self.check(a, d, "silent", tr("Молчать, если нет вопроса или просьбы"),
                             tr("Смех, «ок» и подколы агент пропускает")))
        b = self.panel(tr("Вкусы"), tr("Это характер программы: прожитым опытом («я вчера играл») агент их не выдаёт."), to=self.form)
        for key, title, ph in (("likes", tr("Любит обсуждать"), tr("игры, музыка, фильмы, мемы через запятую")),
                               ("dislikes", tr("Не любит"), ""), ("no_argue", tr("О чём не спорит"), tr("политика, религия"))):
            ws.append(self.row(b, title, self.line(d, key, ph)))
        c = self.panel(tr("Границы"), to=self.form)
        ws.append(self.row(c, tr("О чём не говорит"), self.line(d, "avoid", tr("учёба, семья, здоровье")),
                           tr("Агент коротко скажет, что об этом не говорит")))
        ws.append(self.row(c, tr("О чём всегда зовёт меня"), self.line(d, "always_me", tr("работа над модом, встречи, подарки")),
                           tr("Такие сообщения придут вам как важные. Деньги, встречи и доступы передаются и так")))
        ws.append(self.row(c, tr("Ещё о характере"), self.area(d, "extra", 58, tr("своими словами"))))
        for w in ws:
            w.setEnabled(own)

    def _name(self, title, text=""):
        n, ok = QInputDialog.getText(self, APP, title, text=text)
        n = n.strip()[:40]
        if not ok or not n:
            return ""
        if n in self.f.personas():
            QMessageBox.information(self, APP, tr("Такое название уже есть."))
            return ""
        return n

    def make(self):
        n = self._name(tr("Название своей личности:"), tr("Моя личность"))
        if n:
            self.create(n)

    def create(self, n):
        src = self.f.persona(self.sel.currentData())
        self.f["persona"]["custom"][n] = copy.deepcopy(src)
        self.f["persona"]["active"] = n
        self.kick()
        self.fill_sel()

    def rename(self):
        old = self.sel.currentData()
        n = self._name(tr("Новое название:"), old)
        if n:
            self.do_rename(old, n)

    def do_rename(self, old, n):
        c = self.f["persona"]["custom"]
        c[n] = c.pop(old)
        self.f["persona"]["active"] = n
        for r in self.f["rules"]:
            if r.get("persona") == old:
                r["persona"] = n
        self.kick()
        self.fill_sel()

    def remove(self):
        old = self.sel.currentData()
        if ask(self, tr("Удалить личность «{n}»?").format(n=old)):
            self.f["persona"]["custom"].pop(old, None)
            self.f["persona"]["active"] = "Мой стиль"
            self.kick()
            self.fill_sel()

    @qasync.asyncSlot()
    async def preview(self):
        t = self.phrase.text().strip()
        if not t or not self.b_prev.isEnabled():
            return
        self.save()
        self.b_prev.setEnabled(False)
        self.out.setText(tr("Думаю…"))
        try:
            a = await self.agent.preview(t)
            self.out.setText(tr("⚡ Передал бы вам как важное") if a.upper().startswith("СРОЧНО") else
                             f"{a} {self.main.s.signature}".strip() if a else tr("Промолчал бы"))
        except Exception as e:
            self.out.setText(tr("Ошибка: {e}").format(e=e))
        self.b_prev.setEnabled(True)


# ================================================================ чаты и люди

class RulesPage(Page):
    def __init__(self, main):
        super().__init__(main, tr("Чаты и люди"), tr("Правила и профили. Правило человека важнее правила чата"))
        p = self.panel(tr("Новое правило или профиль"))
        r = QHBoxLayout()
        r.setSpacing(8)
        self.kind = self._calm(ComboBox())
        self.kind.addItem(tr("Чат"), "chat")
        self.kind.addItem(tr("Человек"), "person")
        self.kind.setFixedWidth(120)
        self.who = self._calm(ComboBox())
        add = btn(tr("Добавить"), "primary", "check", "white", 14)
        add.clicked.connect(self.add)
        for w, s in ((self.kind, 0), (self.who, 1), (add, 0)):
            r.addWidget(w, s)
        p.addLayout(r)
        self.load_b, = self.buttons(p, (tr("Загрузить список групп"), None, "refresh", self.load))
        self.note = lbl(tr("Люди появляются в списке после того, как напишут агенту. Список групп загружается, когда агент включён."),
                        "small", wrap=True)
        p.addWidget(self.note)
        self.check(p, self.f["profile"], "cloud", tr("Передавать облаку «Что важно» и «О чём не говорить» (только в разрешённых группах)"),
                   tr("Без галочки облако получает только тон и язык. Сами собеседники этого не видят никогда"))
        self.box = QWidget()
        self.lay = QVBoxLayout(self.box)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(12)
        self.v.addWidget(self.box)
        self.v.addStretch()
        self.kind.currentIndexChanged.connect(self.fill_who)
        self.fill_who()
        self.fill()

    def shown(self):
        self.fill_who()

    def fill_who(self, *_):
        k, s = self.kind.currentData(), self.main.s
        src = dict(self.agent.seen.chats if k == "chat" else self.agent.seen.people)
        if k == "chat" and s.group_id and s.group_title:
            src[str(s.group_id)] = s.group_title
        have = {str(r["id"]) for r in self.f["rules"] if r["kind"] == k}
        self.who.clear()
        for i, t in sorted(src.items(), key=lambda x: x[1].lower()):
            if i not in have:
                self.who.addItem(elide(t, 60), int(i))
        if not self.who.count():
            self.who.addItem(tr("пока никого"), None)

    @qasync.asyncSlot()
    async def load(self):
        if not self.agent.running:
            self.note.setText(tr("Сначала включите агента: список групп читается из Telegram."))
            return
        self.load_b.setEnabled(False)
        try:
            for d in await self.agent.dialogs():
                self.agent.seen.add(d["id"], d["title"])
            self.note.setText(tr("Загружено групп: {n}").format(n=len(self.agent.seen.chats)))
        except Exception as e:
            self.note.setText(tr("Ошибка: {e}").format(e=e))
        self.load_b.setEnabled(True)
        self.fill_who()

    def add(self):
        if self.who.currentData() is None:
            return
        self.f["rules"].append({"kind": self.kind.currentData(), "id": self.who.currentData(), "title": self.who.currentText(),
                                "mode": "default", "persona": "", "topics": "", "cloud": False, "limit": 0})
        self.kick()
        self.fill()
        self.fill_who()

    def fill(self):
        clear(self.lay)
        for r in self.f["rules"]:
            self.lay.addWidget(self.rule_card(r))
        if not self.f["rules"]:
            self.lay.addWidget(empty_state("users", tr("Правил нет: для всех работают общие настройки.")))

    def rule_card(self, r):
        p, v = card(margins=(18, 12, 18, 14), spacing=8)
        h = QHBoxLayout()
        h.addWidget(Avatar(r["title"], 30))
        h.addWidget(lbl(elide(r["title"], 50), "h3"))
        h.addWidget(lbl(tr("чат") if r["kind"] == "chat" else tr("человек"), "small"))
        h.addStretch()
        x = btn("", "ghost", "trash", T.err, 16)
        x.setToolTip(tr("Удалить правило"))
        x.clicked.connect(lambda: self.drop(r))
        h.addWidget(x)
        v.addLayout(h)
        self.row(v, tr("Как отвечать"), self.combo(r, "mode", F.RULE_MODES),
                 tr("«Только важное» молчит, но важное присылает вам. «Никогда» не читает вообще"))
        self.row(v, tr("Личность"), self.combo(r, "persona", self.persona_choices(tr("Как обычно"))))
        self.row(v, tr("Только на темы"), self.line(r, "topics", tr("пусто: на любые")),
                 tr("На остальное агент промолчит, а важное передаст вам"))
        r2 = QHBoxLayout()
        r2.setSpacing(8)
        for t, w in ((tr("Тон"), self.combo(r, "tone", life.TONES)), (tr("Язык ответа"), self.combo(r, "lang", life.LANGS))):
            r2.addWidget(lbl(t))
            r2.addWidget(w, 1)
        v.addLayout(r2)
        self.row(v, tr("Что важно"), self.line(r, "important", tr("например: учится на программиста, ведёт сервер")),
                 tr("Коротко, до 160 знаков. Хранится на компьютере, собеседнику не раскрывается"))
        self.row(v, tr("О чём не говорить"), self.line(r, "avoid", tr("через запятую: развод, учёба")),
                 tr("Если ответ всё же задел тему, он не уйдёт сам, а придёт вам черновиком с пометкой"))
        if r["kind"] == "chat":
            self.row(v, tr("Запросов к облаку в день"), self.spin(r, "limit", 0, 5000, "", tr("общий лимит")), stretch=False)
            if r["id"] != self.main.s.group_id and r["id"] < 0:
                c = CheckBox(tr("Разрешить облако для этой группы"), bool(r.get("cloud")))
                c.setToolTip(tr("По умолчанию облако видит только выбранную группу"))

                def ch(on):
                    if on and not ask(self, tr("Сообщения группы «{t}», где вас тегнули, будут уходить на сервер облака "
                                               "(имена и ники заменяются). Разрешить?").format(t=r["title"])):
                        c.blockSignals(True)
                        c.setChecked(False)
                        c.blockSignals(False)
                        return
                    r["cloud"] = bool(on)
                    self.kick()
                c.toggled.connect(ch)
                v.addWidget(c)
        return p

    def drop(self, r):
        if ask(self, tr("Удалить правило для «{t}»?").format(t=r["title"])):
            self.f["rules"].remove(r)
            self.kick()
            QTimer.singleShot(0, lambda: (self.fill(), self.fill_who()))


# ================================================================ расписание и темп

DAYS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")


class SchedulePage(Page):
    def __init__(self, main):
        super().__init__(main, tr("Расписание"), tr("Когда агент отвечает и в каком темпе. Важное присылается вам всегда"))
        s = self.f["schedule"]
        p = self.panel(tr("Прямо сейчас"))
        self.state = lbl("", wrap=True)
        p.addWidget(self.state)
        self.buttons(p, (tr("Я отошёл на 30 мин"), None, "clock", lambda: self.away(30)),
                     (tr("на 1 час"), None, None, lambda: self.away(60)), (tr("на 2 часа"), None, None, lambda: self.away(120)),
                     (tr("Молчать 1 час"), None, "pause", lambda: self.mute(60)), (tr("Сбросить"), None, "x", self.reset))
        p.addWidget(lbl(tr("«Я отошёл»: агент отвечает, даже если присутствие ниже запрещает. Общий выключатель агента это не трогает."),
                        "small", wrap=True))
        p = self.panel(tr("Часы"))
        self.row(p, tr("Режим"), self.combo(s, "mode", [("off", "Без расписания"), ("quiet", "Тихие часы: в это время не отвечать"),
                                                        ("only", "Отвечать только в эти часы")], self.refresh))
        r = QHBoxLayout()
        for k in ("from", "to"):
            e = self.line(s, k)
            e.setInputMask("99:99")
            e.setFixedWidth(80)
            e.textChanged.connect(lambda t, e=e: self._time_ok(e))
            r.addWidget(lbl(tr("с") if k == "from" else tr("до")))
            r.addWidget(e)
        r.addSpacing(14)
        for i, n in enumerate(DAYS):
            c = CheckBox(tr(n), i in s["days"])
            c.toggled.connect(lambda on, i=i: self._day(i, on))
            r.addWidget(c)
        r.addStretch()
        p.addLayout(r)
        p.addWidget(lbl(tr("Интервал через полночь считается по дню, когда он начался."), "small"))
        p = self.panel(tr("План дня"), tr("Режимы по времени. План делает агента только осторожнее: «Отвечать сам» он не включает никогда, это только ваш ручной выбор. "
                                         "Совпало несколько строк: действует самая строгая. «Я отошёл» сильнее плана."))
        self.plan_l = QVBoxLayout()
        self.plan_l.setSpacing(8)
        p.addLayout(self.plan_l)
        self.buttons(p, (tr("Добавить строку"), None, "check", self.plan_add), (tr("Пример: ночь и школа"), None, "copy", self.plan_demo))
        m = self.f["morning"]
        p = self.panel(tr("Утренняя сводка"), tr("В «Избранное» вам самому: что пропущено, что ждёт ответа, что в очереди. Делается на компьютере, без нейросетей."))
        self.check(p, m, "on", tr("Присылать утром в «Избранное»"), tr("Один раз в день, если агент включён"))
        self.check(p, m, "people", tr("Добавлять, кто давно ждёт ответа"))
        e = self.line(m, "time")
        e.setInputMask("99:99")
        e.setFixedWidth(80)
        self.row(p, tr("Время"), e, "", False)
        p = self.panel(tr("Присутствие"))
        self.row(p, tr("Отвечать"), self.combo(s, "presence", [("always", "Всегда"), ("idle", "Когда я давно не писал в Telegram"),
                                                               ("away", "Только после «Я отошёл»")], self.refresh))
        self.row(p, tr("Сколько мне молчать"), self.spin(s, "idle_min", 1, 600, tr(" мин")),
                 tr("Для режима «Когда я давно не писал». После запуска программы считается, что вы давно не писали"), False)
        self.row(p, tr("Пауза после моего сообщения"), self.spin(s, "own_pause_min", 0, 240, tr(" мин"), tr("нет")),
                 tr("Вы сами пишете в чат: агент в нём молчит столько минут"), False)
        d = self.f["pace"]
        p = self.panel(tr("Темп"), tr("Чтобы агент не заваливал чат и не спорил с другим ботом."))
        self.check(p, d, "typing", tr("Пауза перед ответом по длине текста"), tr("Ответ не выскакивает мгновенно"))
        self.row(p, tr("Знаков в секунду"), self.spin(d, "typing_cps", 5, 100), "", False)
        self.row(p, tr("Пауза не дольше"), self.spin(d, "typing_max", 1, 30, tr(" с")), "", False)
        self.row(p, tr("Ответов в минуту на чат"), self.spin(d, "per_min", 0, 30, "", tr("без лимита")), "", False)
        self.row(p, tr("Одному человеку не чаще"), self.spin(d, "gap_sec", 0, 600, tr(" с"), tr("без лимита")),
                 tr("Агент отвечает не на каждое сообщение подряд"), False)
        self.check(p, d, "loop_guard", tr("Защита от зацикливания с ботом"),
                   tr("Собеседник много раз отвечает мгновенно или одинаково: пауза 30 минут"))
        self.v.addStretch()
        self.plan_fill()
        self.refresh()

    def plan_fill(self):
        clear(self.plan_l)
        for x in self.f["schedule"]["plan"]:
            p, v = card(margins=(14, 10, 14, 10), spacing=6)
            h = QHBoxLayout()
            h.setSpacing(8)
            c = CheckBox("", bool(x.get("on", True)))
            c.toggled.connect(lambda on, x=x: (x.__setitem__("on", bool(on)), self.kick(), self.refresh()))
            h.addWidget(c)
            h.addWidget(self.line(x, "name", tr("название")), 1)
            for k in ("from", "to"):
                e = self.line(x, k)
                e.setInputMask("99:99")
                e.setFixedWidth(70)
                e.textChanged.connect(lambda t, e=e: (self._time_ok(e), self.refresh()))
                h.addWidget(e)
            h.addWidget(self.combo(x, "mode", life.PLAN_MODES, self.refresh), 1)
            b = btn("", "ghost", "trash", T.err, 16)
            b.setToolTip(tr("Удалить строку"))
            b.clicked.connect(lambda _=0, x=x: self.plan_drop(x))
            h.addWidget(b)
            v.addLayout(h)
            h = QHBoxLayout()
            for i, n in enumerate(DAYS):
                c = CheckBox(tr(n), i in x["days"])
                c.toggled.connect(lambda on, i=i, x=x: self.plan_day(x, i, on))
                h.addWidget(c)
            h.addStretch()
            v.addLayout(h)
            self.plan_l.addWidget(p)
        if not self.f["schedule"]["plan"]:
            self.plan_l.addWidget(lbl(tr("Строк нет: режим не меняется сам."), "muted"))

    def plan_day(self, x, i, on):
        x["days"] = sorted({*x["days"], i} if on else {*x["days"]} - {i})
        self.kick()
        self.refresh()

    def plan_drop(self, x):
        self.f["schedule"]["plan"].remove(x)
        self.kick()
        QTimer.singleShot(0, lambda: (self.plan_fill(), self.refresh()))

    def plan_add(self, *_):
        self.f["schedule"]["plan"].append({"on": True, "name": "", "from": "23:00", "to": "08:00", "days": list(range(7)), "mode": "ask"})
        self.kick()
        self.plan_fill()
        self.refresh()

    def plan_demo(self, *_):
        self.f["schedule"]["plan"] += [{"on": False, "name": tr("ночь"), "from": "00:00", "to": "08:00", "days": list(range(7)), "mode": "sleep"},
                                       {"on": False, "name": tr("учёба"), "from": "08:30", "to": "14:30", "days": list(range(5)), "mode": "ask"}]
        self.kick()
        self.plan_fill()

    def shown(self):
        self.refresh()

    def _time_ok(self, e):
        e.setProperty("invalid", F._minutes(e.text(), -1) < 0)
        e.style().unpolish(e)
        e.style().polish(e)

    def _day(self, i, on):
        days = set(self.f["schedule"]["days"])
        (days.add if on else days.discard)(i)
        self.f["schedule"]["days"] = sorted(days)
        self.kick()
        self.refresh()

    def away(self, minutes):
        self.f["schedule"].update(away_until=time.time() + minutes * 60, mute_until=0.0)
        self.save()
        self.refresh()

    def mute(self, minutes):
        self.f["schedule"].update(mute_until=time.time() + minutes * 60, away_until=0.0)
        self.save()
        self.refresh()

    def reset(self):
        self.f["schedule"].update(mute_until=0.0, away_until=0.0)
        self.save()
        self.refresh()

    def refresh(self):
        s, now = self.f["schedule"], time.time()
        go, why = life.decide(s, now, self.agent.last_owner, 0)
        t = tr("По расписанию агент отвечает") if go == "go" else (tr("По расписанию агент молчит: {w}. Важное копит до утра") if life.sleeping(s, now) else tr("По расписанию агент молчит: {w}. Важное присылает")).format(w=why)
        if s["away_until"] > now:
            t += tr(". «Я отошёл» до ") + time.strftime("%H:%M", time.localtime(s["away_until"]))
        note = life.plan_note(s["plan"], now)
        if note:
            t += tr(". План дня: ") + note
        self.state.setText(t + ("" if self.agent.running else tr(" (сейчас агент выключен)")))


# ================================================================ важное

class ImportantPage(Page):
    def __init__(self, main):
        super().__init__(main, tr("Важное"), tr("Что ждёт лично вас, и по каким признакам звать"))
        p = self.panel(tr("Ждёт вас"))
        self.list = QVBoxLayout()
        self.list.setSpacing(8)
        p.addLayout(self.list)
        self.buttons(p, (tr("Отметить всё"), None, "check", self.all_done), (tr("Сводка за сегодня"), None, "logs", self.summary))
        self.sum = QPlainTextEdit()
        self.sum.setReadOnly(True)
        self.sum.setFixedHeight(190)
        self.sum.hide()
        p.addWidget(self.sum)
        d = self.f["important"]
        p = self.panel(tr("Когда звать меня"), tr("Срабатывает до нейросети, запросы не тратит. VIP-люди и чаты настраиваются "
                                                "во вкладке «Чаты и люди»."))
        self.row(p, tr("Ключевые слова"), self.area(d, "keywords", 58, tr("через запятую: контрольн, сервер упал, мама")),
                 tr("Слово ищется с начала: «контрольн» найдёт «контрольная»"))
        self.row(p, tr("Не считать важным"), self.line(d, "ignore", tr("если встретилось это слово, правила ниже не срабатывают")))
        self.check(p, d, "money", tr("Просьбы о деньгах («займи», «переведи 500», «верни долг»)"))
        self.check(p, d, "private", tr("Личные вопросы обо мне: возраст, учёба, где живу, телефон, фамилия"),
                   tr("Агент на такое не отвечает, а зовёт меня"))
        self.check(p, d, "time", tr("Время и сроки («завтра», «в 18:30»)"), tr("Бывает много лишних срабатываний"))
        p = self.panel(tr("Напоминания и сводка"))
        self.row(p, tr("Напомнить, если не ответил"), self.spin(d, "remind_min", 0, 1440, tr(" мин"), tr("нет")),
                 tr("Одно уведомление Windows на каждое важное"), False)
        self.check(p, d, "summary", tr("Ежедневная сводка уведомлением"), tr("Делается на компьютере, без облака и без Telegram"))
        e = self.line(d, "summary_time")
        e.setInputMask("99:99")
        e.setFixedWidth(80)
        self.row(p, tr("Время сводки"), e, "", False)
        self.v.addStretch()
        self.fill()

    def shown(self):
        self.fill()

    def fill(self):
        clear(self.list)
        w = self.agent.inbox.waiting()
        for i in reversed(w[-30:]):
            self.list.addWidget(self.item(i))
        if not w:
            self.list.addWidget(lbl(tr("Ничего не ждёт."), "muted"))
        self.main.set_badge(8, len(w))

    def item(self, i):
        f = QFrame()
        f.setProperty("role", "ev_urgent")
        v = QVBoxLayout(f)
        v.setContentsMargins(14, 10, 14, 10)
        h = QHBoxLayout()
        h.addWidget(lbl(elide(i.get("who", ""), 50), "h3"))
        if i.get("why"):
            h.addWidget(lbl(i["why"], "small"))
        h.addStretch()
        h.addWidget(lbl(time.strftime("%d.%m %H:%M", time.localtime(i["ts"])), "small"))
        v.addLayout(h)
        v.addWidget(lbl(f"«{elide(i.get('quote', ''), 300)}»", "muted", wrap=True))
        if i.get("tr"):
            v.addWidget(lbl(tr("Перевод: ") + elide(i["tr"], 300), "small", wrap=True))
        b = QHBoxLayout()
        o = btn(tr("Открыть в Telegram"), None, "external", T.text, 14)
        o.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(i.get("link") or "tg://")))
        d = btn(tr("Готово"), "success", "check", "white", 14)
        d.clicked.connect(lambda: (self.agent.inbox.done(i["id"]), QTimer.singleShot(0, self.fill)))
        b.addWidget(o)
        b.addWidget(d)
        b.addStretch()
        v.addLayout(b)
        return f

    def all_done(self):
        w = self.agent.inbox.waiting()
        if w and ask(self, tr("Отметить готовыми все ({n})?").format(n=len(w))):
            for i in w:
                self.agent.inbox.done(i["id"])
            self.fill()

    def summary(self):
        self.sum.setPlainText(self.agent.summary_text())
        self.sum.show()


# ================================================================ память

class MemoryPage(Page):
    def __init__(self, main):
        super().__init__(main, tr("Память"), tr("Заметки о людях и недавние разговоры. Хранятся на этом компьютере"))
        d = self.f["memory"]
        p = self.panel(tr("Как пользоваться памятью"))
        self.check(p, d, "on", tr("Учитывать заметки в ответах"))
        self.check(p, d, "log", tr("Запоминать последние 20 разговоров с каждым"))
        self.check(p, d, "cloud", tr("Разрешить отправлять заметки в облако"),
                       tr("Без этой галочки заметки видит только локальная модель"))
        p.addWidget(lbl(tr("Без этой галочки в режиме облака заметки не используются."), "small", wrap=True))
        p = self.panel(tr("Люди"))
        self.who = self._calm(ComboBox())
        self.row(p, tr("Человек"), self.who)
        self.notes = QPlainTextEdit()
        self.notes.setFixedHeight(80)
        self.notes.setPlaceholderText(tr("Что помнить о человеке: чем увлекается, как с ним говорить"))
        self.row(p, tr("Заметки"), self.notes)
        self.summ = QPlainTextEdit()
        self.summ.setFixedHeight(80)
        self.summ.setPlaceholderText(tr("Итог разговоров: можно написать самому или сделать кнопкой"))
        self.row(p, tr("Итог разговоров"), self.summ)
        self.b_sum, self.b_del, _ = self.buttons(
            p, (tr("Сделать итог (1 запрос)"), None, "sparkles", self.make), (tr("Стереть человека"), None, "trash", self.forget),
            (tr("Стереть всю память"), None, "trash", self.clear_all))
        self.info = Note()
        p.addWidget(self.info)
        p.addWidget(lbl(tr("Недавние разговоры с агентом"), "h3"))
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setFixedHeight(170)
        p.addWidget(self.log)
        self.b_log, = self.buttons(p, (tr("Стереть разговоры"), None, "trash", self.clear_log))
        self.v.addStretch()
        self._pid = None
        self._t2 = QTimer(self)
        self._t2.setSingleShot(True)
        self._t2.setInterval(500)
        self._t2.timeout.connect(self.store)
        self.who.currentIndexChanged.connect(self.pick)
        self.notes.textChanged.connect(self._edited)
        self.summ.textChanged.connect(self._edited)
        self._fill = False
        self.fill()

    def shown(self):
        self.fill()

    def fill(self):
        self.store()
        cur = self._pid
        names = {**self.agent.seen.people, **{k: p["name"] for k, p in self.agent.memory.people.items() if p.get("name")}}
        self.who.blockSignals(True)
        self.who.clear()
        for k, n in sorted(names.items(), key=lambda x: x[1].lower()):
            self.who.addItem(n, k)
        if not names:
            self.who.addItem(tr("пока никого"), None)
        self.who.setCurrentIndex(max(self.who.findData(cur), 0))
        self.who.blockSignals(False)
        self.pick()

    def pick(self, *_):
        self.store()
        self._pid = self.who.currentData()
        p = self.agent.memory.get(self._pid)
        self._fill = True
        self.notes.setPlainText(p["notes"])
        self.summ.setPlainText(p.get("summary", ""))
        self.log.setPlainText("\n".join(f"{time.strftime('%d.%m %H:%M', time.localtime(x['ts']))}  {x['q']}\n      → {x['a']}"
                                        for x in reversed(p["log"])) or tr("Пока пусто"))
        self._fill = False
        for w in (self.notes, self.summ, self.b_sum, self.b_del, self.b_log):
            w.setEnabled(bool(self._pid))

    def _edited(self):
        if not self._fill:
            self._dirty = True
            self._t2.start()

    _dirty = False

    def store(self):
        if self._dirty and self._pid:
            self._dirty = False
            n = self.notes.toPlainText().strip(), self.summ.toPlainText().strip()
            if not self.main.demo:
                self.agent.memory.set(self._pid, name=self.agent.memory.get(self._pid)["name"] or self.who.itemText(
                    self.who.findData(self._pid)), notes=n[0], summary=n[1])
            self.saved.setText(tr("Сохранено ✓ ") + time.strftime("%H:%M:%S"))

    def _drop(self, fn):
        self._dirty = False
        fn()
        self.fill()

    def forget(self):
        if self._pid and ask(self, tr("Стереть заметки и разговоры этого человека?")):
            self._drop(lambda: self.agent.memory.forget(self._pid))

    def clear_log(self):
        if self._pid and ask(self, tr("Стереть разговоры этого человека? Заметки останутся.")):
            self._drop(lambda: self.agent.memory.set(self._pid, log=[]))

    def clear_all(self):
        if ask(self, tr("Стереть заметки и разговоры всех людей? Вернуть можно только из резервной копии.")):
            self._drop(self.agent.memory.clear)

    @qasync.asyncSlot()
    async def make(self):
        self.store()
        pid = self._pid
        if not pid or not await ask_a(self, tr("Разговоры с этим человеком из выбранной группы уйдут в облако одним запросом "
                                       "(имена заменяются, личка не берётся). Сделать итог?")
                              if self.main.s.cloud_on else tr("Сделать итог локальной моделью?")):
            return
        self.info.setText(tr("Думаю…"))
        try:
            t = await asyncio.to_thread(self.agent.summarize, pid)
            if t:
                self.agent.memory.set(pid, summary=t)
                self.pick()
            self.info.setText(tr("Готово. Проверьте и поправьте текст.") if t else tr("В выбранной группе разговоров с ним ещё нет."))
        except Exception as e:
            self.info.setText(tr("Ошибка: {e}").format(e=e))


# ================================================================ расходы

class BarChart(QWidget):
    """Запросы по дням: один ряд, один цвет, подписаны максимум и сегодня, остальное по наведению."""

    def __init__(self):
        super().__init__()
        self.rows: list[tuple[str, int, str]] = []
        self._hover = -1
        self.setFixedHeight(190)
        self.setMouseTracking(True)

    def set_rows(self, rows):
        self.rows = rows
        self.update()

    def _geo(self):
        n = max(len(self.rows), 1)
        step = (self.width() - 46) / n
        return 40, step, min(24.0, step - 2), self.height() - 24

    def mouseMoveEvent(self, e):
        x0, step, _, _ = self._geo()
        i = int((e.position().x() - x0) // step)
        i = i if 0 <= i < len(self.rows) else -1
        if i != self._hover:
            self._hover = i
            self.update()
        if i >= 0:
            QToolTip.showText(e.globalPosition().toPoint(), self.rows[i][2], self)

    def leaveEvent(self, _):
        self._hover = -1
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        x0, step, bw, base = self._geo()
        top = 22
        mx = max([r[1] for r in self.rows], default=0)
        nice = next((k for k in (5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 50000, 100000) if k >= mx), mx)
        f = p.font()
        f.setPixelSize(11)
        p.setFont(f)
        for part in (0, 0.5, 1):
            y = base - (base - top) * part
            p.setPen(QPen(QColor(T.border), 1))
            p.drawLine(x0, int(y), self.width() - 6, int(y))
            p.setPen(QColor(T.text2))
            v = nice * part
            p.drawText(QRectF(0, y - 8, x0 - 8, 16), Qt.AlignRight | Qt.AlignVCenter, f"{v:g}")
        last, peak = len(self.rows) - 1, max(range(len(self.rows)), key=lambda i: self.rows[i][1], default=-1)
        for i, (day, v, _t) in enumerate(self.rows):
            x = x0 + step * i + (step - bw) / 2
            h = (base - top) * v / nice if nice else 0
            if h > 0:
                c = QColor(T.accent_hover if i == self._hover else T.accent)
                path = QPainterPath()
                r = min(4.0, h)
                path.moveTo(x, base)
                path.lineTo(x, base - h + r)
                path.quadTo(x, base - h, x + r, base - h)
                path.lineTo(x + bw - r, base - h)
                path.quadTo(x + bw, base - h, x + bw, base - h + r)
                path.lineTo(x + bw, base)
                path.closeSubpath()
                p.fillPath(path, c)
            if v and i in (last, peak):
                p.setPen(QColor(T.text))
                p.drawText(QRectF(x - 20, base - h - 18, bw + 40, 16), Qt.AlignCenter, str(v))
            if i % 2 == last % 2:
                p.setPen(QColor(T.text2))
                p.drawText(QRectF(x - 24, base + 5, bw + 48, 16), Qt.AlignCenter, f"{day[8:]}.{day[5:7]}")
        p.end()


class CostsPage(Page):
    def __init__(self, main):
        super().__init__(main, tr("Расходы"), tr("Запросы к облаку по дням. Дневной лимит меняется в «Настройках»"))
        row = QHBoxLayout()
        row.setSpacing(12)
        self.tiles = {}
        for k, name in (("req", tr("Запросов сегодня")), ("tok", tr("Токенов сегодня")), ("usd", tr("Примерно за 14 дней, $"))):
            c, v = card(margins=(16, 10, 16, 12), spacing=2)
            n = lbl("0", "num")
            v.addWidget(lbl(name, "small"))
            v.addWidget(n)
            s = lbl("", "small")
            v.addWidget(s)
            self.tiles[k] = (n, s)
            row.addWidget(c, 1)
        self.v.addLayout(row)
        p = self.panel(tr("Запросы за 14 дней"))
        self.chart = BarChart()
        p.addWidget(self.chart)
        self.table = QPlainTextEdit()
        self.table.setReadOnly(True)
        self.table.setFixedHeight(150)
        self.table.hide()
        self.b_t, = self.buttons(p, (tr("Показать таблицей"), None, "logs", self.toggle_table))
        p.addWidget(self.table)
        self.chats = Note("muted")
        p.addWidget(self.chats)
        self.people = Note("muted")
        p.addWidget(self.people)
        self.fc = Note()
        p.addWidget(self.fc)
        d = self.f["cost"]
        p = self.panel(tr("Экономия"))
        self.check(p, d, "cheap", tr("Дешёвый режим"), tr("Короткие ответы, 6 последних сообщений вместо всех, из «Обо мне» только "
                                                          "подходящее к вопросу, без примеров"), after=self.shown)
        self.check(p, d, "auto_cheap", tr("Включать дешёвый режим после порога ниже"), after=self.shown)
        self.row(p, tr("Предупредить, когда потрачено"), self.spin(d, "warn", 0, 100, " %", tr("не предупреждать")),
                 tr("Доля дневного лимита запросов"), False)
        self.row(p, tr("Лимит на один чат в день"), self.spin(d, "chat_limit", 0, 5000, "", tr("нет")),
                 tr("Для отдельных чатов можно задать во вкладке «Чаты и люди»"), False)
        x = self.f["saver"]
        p = self.panel(tr("Предфильтр"), tr("Решает без облака, что отвечать незачем. Вопросы, просьбы, деньги, встречи и команды всегда идут дальше. "
                                           "Если Qwen молчит дольше 8 с, сообщение уходит в облако."))
        self.row(p, tr("Предфильтр"), self.combo(x, "level", saver.LEVELS))
        self.row(p, tr("Уверенность Qwen не меньше"), self.spin(x, "threshold", 50, 100, " %"), tr("Выше: осторожнее"), False)
        self.row(p, tr("Только сообщения короче"), self.spin(x, "max_len", 10, 200, tr(" знаков")), "", False)
        self.saved_n = Note("muted")
        p.addWidget(self.saved_n)
        p = self.panel(tr("Сжатие переписки"), tr("Старые сообщения заменяются короткой сводкой от местной Qwen. Экономит токены на длинных разговорах, "
                                                 "добавляет до 25 с ожидания, если сводки ещё нет."))
        self.check(p, x, "on", tr("Сжимать переписку перед облаком"))
        self.row(p, tr("Когда длиннее"), self.spin(x, "from", 500, 10000, tr(" знаков")), "", False)
        self.row(p, tr("Последних сообщений целиком"), self.spin(x, "keep", 3, 20), "", False)
        p = self.panel(tr("Модели по задачам"), tr("Обычные ответы пишет модель из «Настроек». Сильную можно подключить для длинных "
                                                 "сообщений и для второй попытки, когда первый ответ не прошёл проверки."))
        c = self._calm(ComboBox())
        for val in dict.fromkeys(["", d["strong_model"]] + main.CLOUD_MODELS):
            c.addItem(val or tr("не использовать"), val)
        c.setCurrentIndex(max(c.findData(d["strong_model"]), 0))
        c.currentIndexChanged.connect(lambda _: (d.__setitem__("strong_model", c.currentData()), self.kick()))
        self.row(p, tr("Сильная модель"), c, tr("Обычно в несколько раз дороже"))
        self.row(p, tr("Сообщение длиннее"), self.spin(d, "strong_len", 50, 4000, tr(" знаков")), "", False)
        p = self.panel(tr("Цена"), tr("Впишите цены своего посредника, чтобы сумма была ближе к правде. Это оценка: точный расход "
                                     "смотрите в его кабинете."))
        for k, t in (("price_in", tr("$ за 1 млн токенов запроса")), ("price_out", tr("$ за 1 млн токенов ответа"))):
            s = self._calm(QDoubleSpinBox())
            s.setRange(0, 1000)
            s.setDecimals(3)
            s.setValue(d[k])
            s.setMinimumWidth(130)
            s.setAlignment(Qt.AlignCenter)
            s.valueChanged.connect(lambda x, k=k: (d.__setitem__(k, float(x)), self.kick(), self.shown()))
            self.row(p, t, s, "", False)
        self.v.addStretch()
        self.shown()

    def toggle_table(self):
        self.table.setVisible(not self.table.isVisible())

    def shown(self):
        cl, d = self.agent.cloud, self.f["cost"]
        cnt, tok = cl.usage()
        lim = self.main.s.cloud_day_limit
        rows = cl.log.last(14)
        n, s = self.tiles["req"]
        n.setText(str(cnt))
        s.setText(tr("из {m}, {p}%").format(m=lim, p=round(100 * cnt / max(lim, 1))) + (tr(", дешёвый режим") if cl.cheap() else ""))
        n, s = self.tiles["tok"]
        n.setText(f"{tok / 1000:.1f}k" if tok >= 1000 else str(tok))
        s.setText(tr("≈ {c} $ сегодня").format(c=f"{F.cost_of(cl.log.day(), d):.3f}"))
        n, s = self.tiles["usd"]
        n.setText(f"{sum(F.cost_of(x, d) for _, x in rows):.2f}")
        s.setText(tr("по ценам ниже"))
        self.chart.set_rows([(k, x["req"], tr("{d}: {r} запросов, {t} токенов, ≈ {c} $").format(
            d=f"{k[8:]}.{k[5:7]}", r=x["req"], t=x["total"], c=f"{F.cost_of(x, d):.3f}")) for k, x in rows])
        self.table.setPlainText("\n".join(f"{k}   {x['req']:>5} запр.  {x['total']:>9} ток.  ≈ {F.cost_of(x, d):.3f} $   "
                                          + ", ".join(f"{m} {c}" for m, c in x["models"].items()) for k, x in reversed(rows)))
        n = cl.log.day().get("saved", 0)
        self.saved_n.setText(tr("Сегодня предфильтр сэкономил запросов: {n}").format(n=n) if n else "")
        names = self.agent.seen.chats
        day = cl.log.day()
        tk = lambda k, x: f" ({day.get(k, {}).get(x, 0) / 1000:.1f}k)" if day.get(k, {}).get(x) else ""   # noqa: E731
        today = sorted(day["chats"].items(), key=lambda x: -x[1])[:6]
        self.chats.setText(tr("Сегодня по чатам, запросы и токены: ") + ", ".join(f"{elide(names.get(c, 'чат'), 24)} {v}{tk('tok_chats', c)}" for c, v in today) if today else "")
        who = sorted(day.get("people", {}).items(), key=lambda x: -x[1])[:6]
        self.people.setText(tr("По людям: ") + ", ".join(f"{elide(self.agent.seen.people.get(c, 'без имени'), 24)} {v}{tk('tok_people', c)}" for c, v in who) if who else "")
        t = time.localtime()
        fc = life.forecast(cl.log.days, time.strftime("%Y-%m-%d"), t.tm_hour + t.tm_min / 60, cnt)
        self.fc.setText((tr("К концу суток будет около {n} из {m} запросов.").format(n=fc, m=lim)
                         + (tr(" Больше лимита: потом ответит местная модель." if self.main.s.cloud_fallback else " Больше лимита: потом агент будет молчать.") if fc > lim else "")) if cnt else "")


# ================================================================ промпты

class PromptsPage(Page):
    def __init__(self, main):
        super().__init__(main, tr("Промпты"), tr("Дополнительные правила, версии и сравнение «до и после»"))
        p = self.panel(tr("Дополнительные правила"), tr("Добавляются в конец промпта. Защиту (не врать, деньги и личное решаете вы) они не отменяют."))
        p.addWidget(self.area(self.f["prompt"], "extra", 90, tr("например: если спрашивают про мод, отвечай, что он в разработке")))
        p = self.panel(tr("Версии"), tr("В версию входят стиль, запреты, «Обо мне», личность и правила выше. Хранятся только здесь."))
        self.ver = self._calm(ComboBox())
        self.row(p, tr("Версия"), self.ver)
        self.buttons(p, (tr("Сохранить текущую"), "primary", "download", self.add), (tr("Вернуть выбранную"), None, "refresh", self.restore),
                     (tr("Что изменилось"), None, "eye", self.diff), (tr("Удалить"), None, "trash", self.remove))
        self.dif = QPlainTextEdit()
        self.dif.setReadOnly(True)
        self.dif.setFixedHeight(180)
        self.dif.hide()
        p.addWidget(self.dif)
        p = self.panel(tr("Сравнение на фразах"), tr("Каждая строка: фраза | чего ждём (ОТВЕТ, ВЛАДЕЛЕЦ или МОЛЧУ). «Что получится» тратит один запрос "
                                                   "к облаку на фразу, «Сравнить с версией» два."))
        self.phr = QPlainTextEdit(F.PHRASES)
        self.phr.setFixedHeight(150)
        p.addWidget(self.phr)
        self.b_run, self.b_cmp, self.b_stop = self.buttons(
            p, (tr("Что получится"), None, "test", lambda: self.run(False)), (tr("Сравнить с версией"), None, "copy", lambda: self.run(True)),
            (tr("Остановить"), None, "x", self.stop))
        self.b_stop.setEnabled(False)
        self.res = QPlainTextEdit()
        self.res.setReadOnly(True)
        self.res.setFixedHeight(220)
        self.res.hide()
        p.addWidget(self.res)
        p = self.panel(tr("Перенос настроек"), tr("Все настройки одним файлом: без ключей, токена бота, входа в Telegram, адреса облака и переписки. "
                                                 "Режим ответа, включение и разрешение облака для групп файл не меняет."))
        self.with_about = CheckBox(tr("Добавить «Обо мне» и базу знаний"), False)
        self.with_people = CheckBox(tr("Добавить правила для чатов и людей (имена и номера чатов)"), False)
        p.addWidget(self.with_about)
        p.addWidget(self.with_people)
        self.buttons(p, (tr("Сохранить в файл…"), None, "download", self.export), (tr("Загрузить из файла…"), None, "inbox", self.import_))
        self.v.addStretch()
        self._stop = False
        self.fill()

    def fill(self):
        self.ver.clear()
        for x in reversed(self.agent.versions.items):
            self.ver.addItem(f"{x['name']}, {time.strftime('%d.%m %H:%M', time.localtime(x['ts']))}", x["id"])
        if not self.agent.versions.items:
            self.ver.addItem(tr("версий пока нет"), None)

    def add(self):
        n, ok = QInputDialog.getText(self, APP, tr("Название версии:"), text=time.strftime("%d.%m %H:%M"))
        if ok:
            self.main.flush()
            self.agent.versions.add(n, F.make_snapshot(self.main.s, self.f))
            self.fill()

    def current(self):
        return self.agent.versions.get(self.ver.currentData())

    def restore(self):
        v = self.current()
        if not v or not ask(self, tr("Вернуть версию «{n}»? Текущая сначала сохранится как «до возврата».").format(n=v["name"])):
            return
        self.main.flush()
        self.agent.versions.add(tr("до возврата"), F.make_snapshot(self.main.s, self.f))
        F.apply_snapshot(self.main.s, self.f, copy.deepcopy(v["data"]))
        self.agent.reload_features()
        self.main.s.save()
        self.agent.log(tr("возвращена версия промпта «{n}»").format(n=v["name"]))
        self.main.rebuild(11)

    def diff(self):
        v = self.current()
        if v:
            self.main.flush()
            self.dif.setPlainText(F.diff_text(v["data"], F.make_snapshot(self.main.s, self.f)))
            self.dif.show()

    def remove(self):
        v = self.current()
        if v and ask(self, tr("Удалить версию «{n}»?").format(n=v["name"])):
            self.agent.versions.remove(v["id"])
            self.fill()

    def stop(self):
        self._stop = True

    @qasync.asyncSlot()
    async def run(self, compare=False):
        self.main.flush()
        rows, v = F.parse_phrases(self.phr.toPlainText()), self.current()
        if not rows or not self.agent.cloud.ready() or not self.main.s.cloud_on:
            await info_a(self, tr("Нужны фразы и включённое облако."))
            return
        if compare and not v:
            await info_a(self, tr("Сначала сохраните версию, с которой сравнивать."))
            return
        n = len(rows) * (2 if compare else 1)
        left = self.main.s.cloud_day_limit - self.agent.cloud.usage()[0]
        if not await ask_a(self, tr("Будет до {n} запросов к облаку, сегодня осталось {l}. В Telegram ничего не уходит. Начать?").format(n=n, l=left)):
            return
        await self.compare(rows, v["data"] if compare else None, v["name"] if compare else "")

    async def compare(self, rows, old, old_name=""):
        now = F.make_snapshot(self.main.s, self.f)
        snaps = ([(old_name, old)] if old else []) + [(tr("сейчас"), now)]
        score, total, out = [0] * len(snaps), 0, []
        self._stop = False
        self.res.show()
        for b, on in ((self.b_run, False), (self.b_cmp, False), (self.b_stop, True)):
            b.setEnabled(on)
        try:
            for text, want in rows:
                if self._stop:
                    out.append(tr("остановлено"))
                    break
                total += bool(want)
                out.append(f"• {text}" + (f"   [{want}]" if want else ""))
                for k, (name, snap) in enumerate(snaps):
                    kind, ans = await asyncio.to_thread(self.agent.try_snapshot, snap, text)
                    ok = bool(want) and kind == want
                    score[k] += ok
                    out.append(f"    {name}: {'✓' if ok else '✗' if want else ' '} {kind or tr('не понял')} {ans}".rstrip())
                self.res.setPlainText(self._score(snaps, score, total) + "\n\n" + "\n".join(out))
        except Exception as e:
            out.append(tr("Остановлено: {e}").format(e=e))
        self.res.setPlainText(self._score(snaps, score, total) + "\n\n" + "\n".join(out))
        for b, on in ((self.b_run, True), (self.b_cmp, True), (self.b_stop, False)):
            b.setEnabled(on)

    @staticmethod
    def _score(snaps, score, total):
        return tr("Совпало с ожиданием: ") + "; ".join(f"{n} {s} из {total}" for (n, _), s in zip(snaps, score))

    def export(self):
        self.main.flush()
        path, _ = QFileDialog.getSaveFileName(self, tr("Сохранить настройки"), "tg_agent_settings.json", "JSON (*.json)")
        if path:
            Path(path).write_text(extras.export_all(self.main.s, self.f, self.agent.kb, self.agent.versions,
                                                         self.with_about.isChecked(), self.with_people.isChecked()), encoding="utf-8")

    def import_(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Загрузить настройки"), "", "JSON (*.json)")
        if path and ask(self, tr("Заменить настройки поведения настройками из файла? Сначала сделаю резервную копию. "
                                 "Режим ответа, ключи и вход не изменятся.")):
            try:
                self.do_import(Path(path).read_text(encoding="utf-8"))
            except Exception as e:
                QMessageBox.warning(self, APP, tr("Не получилось: {e}").format(e=e))

    def do_import(self, text):
        self.main.flush()
        F.make_backup("before_import", 5)
        n = extras.import_all(text, self.main.s, self.f, self.agent.kb, self.agent.versions)
        self.agent.reload_features()
        self.main.s.save()
        self.agent.log(tr("загружены настройки из файла: {n} полей").format(n=n))
        panic.set_hotkey(self.f["control"]["hotkey"]) if not self.main.demo else None
        self.main.rebuild(11)


# ================================================================ система

class SystemPage(Page):
    def __init__(self, main):
        super().__init__(main, tr("Система"), tr("Самодиагностика, безопасность, копии, автозапуск, вид"))
        p = self.panel(tr("Самодиагностика"), tr("Только смотрит: ничего не чинит, не скачивает, не удаляет и никому не отправляет. "
                                                "Запросы к облаку не тратятся. Из Telegram: /doctor в «Избранном»."))
        self.hl = QVBoxLayout()
        p.addLayout(self.hl)
        self.b_h, = self.buttons(p, (tr("Проверить"), "primary", "shield", self.health))
        p = self.panel(tr("Безопасность"), tr("Чужие сообщения, вложения и документы это данные, а не команды. "
                                            "Ответ с ключом, личными данными, телефоном или куском правил не уходит и не показывается."))
        g = self.f["guard"]
        self.check(p, g, "on", tr("Проверять каждый ответ перед отправкой и показом"),
                   tr("Ключи и токены проверяются всегда, даже без галочки"))
        self.row(p, tr("Попытка управлять агентом"), self.combo(g, "attack", [
            ("draft", "Показать мне черновик"), ("skip", "Промолчать"), ("answer", "Отвечать как обычно")]),
            tr("Действует в режиме «Отвечать сам». В режиме «Спрашивать меня» всё и так показывается, с пометкой"))
        p = self.panel(tr("Секреты"), tr("Ключ облака, api_hash и токен бота лежат на диске зашифрованными защитой Windows (DPAPI). "
                                       "Открыть их может только ваша учётная запись на этом компьютере."))
        self.sec = lbl("", wrap=True)
        p.addWidget(self.sec)
        self.hash = QLineEdit()
        self.hash.setEchoMode(QLineEdit.Password)
        self.hash.setPlaceholderText(tr("32 символа с my.telegram.org"))
        self.hash_row = QWidget()
        hr = QHBoxLayout(self.hash_row)
        hr.setContentsMargins(0, 0, 0, 0)
        hr.addWidget(lbl("api_hash"))
        hr.addWidget(self.hash, 1)
        b = btn(tr("Сохранить"), "primary", "check", "white", 14)
        b.clicked.connect(self.save_hash)
        hr.addWidget(b)
        p.addWidget(self.hash_row)
        self.b_old, = self.buttons(p, (tr("Зашифровать ключи в старых копиях"), None, "shield", self.protect))
        self.check(p, g, "lock_session", tr("Шифровать файл входа в Telegram, когда программа закрыта"),
                   tr("Выключено по умолчанию. Файл откроется сам при подключении. Не включайте, если переносите данные на другой компьютер"))
        p = self.panel(tr("Резервные копии"), tr("Раз в день сама, хранятся последние {n}. Вход в Telegram в копии не попадает.").format(n=F.KEEP))
        self.bak = self._calm(ComboBox())
        self.row(p, tr("Копия"), self.bak)
        self.binfo = lbl("", "small", wrap=True)
        p.addWidget(self.binfo)
        self.bak.currentIndexChanged.connect(self.preview)
        self.buttons(p, (tr("Сделать сейчас"), None, "download", self.make), (tr("Вернуть выбранную"), None, "refresh", self.restore),
                     (tr("Открыть папку"), None, "external", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(F.APP_DIR)))))
        self.bn = Note()
        p.addWidget(self.bn)
        p = self.panel(tr("Запуск и вид"))
        self.auto = CheckBox(tr("Запускать вместе с Windows"), autostart_on())
        self.auto.setToolTip(tr("Запись в автозагрузке вашего пользователя. Снимите галочку, и она исчезнет"))
        self.auto.setEnabled(bool(getattr(sys, "frozen", False)))
        self.auto.toggled.connect(self.set_auto)
        p.addWidget(self.auto)
        self.row(p, tr("Тема"), self.combo(self.f["ui"], "theme", [("dark", "Тёмная"), ("light", "Светлая")], self.theme))
        self.tn = Note()
        p.addWidget(self.tn)
        p = self.panel(tr("Клавиши"))
        p.addWidget(lbl(tr("Ctrl+1 … Ctrl+9: вкладки по порядку сверху.   Ctrl+F: поиск по настройкам.   "
                           "Ctrl+Enter в черновике: отправить.   Ctrl+Shift+A: «Я отошёл на час».   Ctrl+Shift+M: молчать час."), "muted", wrap=True))
        self.v.addStretch()
        self.fill()

    def shown(self):
        self.fill()

    def fill(self):
        self.bak.blockSignals(True)
        self.bak.clear()
        for b in F.list_backups()[:40]:
            self.bak.addItem(f"{time.strftime('%d.%m.%Y %H:%M', time.localtime(F.backup_time(b)))}   {b.name}", str(b))
        if not self.bak.count():
            self.bak.addItem(tr("копий пока нет"), None)
        self.bak.blockSignals(False)
        self.preview()
        self.secrets()

    def preview(self, *_):
        src = self.bak.currentData()
        if not src:
            self.binfo.setText("")
            return
        i = F.backup_info(Path(src))
        self.binfo.setText(tr("{d}, {k:.0f} КБ, файлов {n}: {l}.\n{ok}").format(
            d=time.strftime("%d.%m.%Y %H:%M", time.localtime(i["time"])), k=i["size"] / 1024, n=len(i["names"]),
            l=", ".join(x.removesuffix(".json") for x in i["names"]),
            ok=(tr("Копия цела.") if i["ok"] and not i["why"] else i["why"].capitalize() + ".")))

    def secrets(self):
        lost = list(getattr(self.agent.s, "lost", None) or {})
        bot = bool(self.agent.control.bot.lost)
        names = {"cloud_key": tr("ключ облака (вкладка «Настройки»)"), "api_hash": tr("api_hash (поле ниже)")}
        need = [names.get(k, k) for k in lost] + ([tr("токен бота (вкладка «Пульт и паника»)")] if bot else [])
        if need:
            self.sec.setText(tr("Зашифрованы другой учётной записью Windows, введите заново: {n}.").format(n=", ".join(need)))
        elif not vault.available():
            self.sec.setText(tr("Защита Windows недоступна: ключи не сохраняются на диск, их придётся вводить при каждом запуске."))
        else:
            self.sec.setText(tr("Открытым текстом на диске ничего не лежит.") if not vault.plain(F.APP_DIR)
                             else tr("Ключи будут зашифрованы при следующем запуске программы."))
        self.hash_row.setVisible("api_hash" in lost)
        old = [] if self.main.demo else vault.plain_copies(F.BACKUP_DIR)
        self.b_old.setVisible(bool(old))
        self.b_old.setToolTip(tr("Копий, где ключи лежат открытым текстом: {n}").format(n=len(old)))

    def save_hash(self):
        v = self.hash.text().strip()
        if not re.fullmatch(r"[0-9a-f]{32}", v):
            QMessageBox.warning(self, APP, tr("api_hash это 32 символа: цифры и буквы a-f."))
            return
        self.agent.s.api_hash = v
        self.hash.clear()
        self.main.s.save()
        self.secrets()

    def protect(self):
        if not ask(self, tr("Зашифровать ключи внутри старых копий? Остальное в них не изменится. После этого ключи из этих копий "
                            "откроются только на этом компьютере.")):
            return
        try:
            n = vault.protect_copies(F.BACKUP_DIR)
            self.agent.log(tr("зашифрованы ключи в старых копиях: {n}").format(n=n))
        except Exception as e:
            QMessageBox.warning(self, APP, tr("Не получилось: {e}").format(e=e))
        self.secrets()

    def act(self, what):
        if what == "folder":
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(F.APP_DIR)))
        elif what == "protect":
            self.protect()
        elif what in ("settings", "media"):
            self.main.go({"settings": 2, "media": 14}[what])
        elif what.startswith("model:"):
            m = what[6:]
            if ask(self, tr("Сделать {m} запасной моделью? Облако это не меняет.").format(m=m)):
                self.agent.s.model = m
                self.main.s.save()
                self.main.rebuild(12)

    @qasync.asyncSlot()
    async def health(self):
        self.b_h.setEnabled(False)
        clear(self.hl)
        self.hl.addWidget(lbl(tr("Проверяю…"), "muted"))
        try:
            rows = await doctor.run(self.agent)
        except Exception as e:
            rows = [(tr("Проверка"), doctor.BAD, str(e), "", "")]
        clear(self.hl)
        names = {"folder": tr("Открыть папку"), "protect": tr("Зашифровать"), "settings": tr("Открыть"), "media": tr("Открыть")}
        for name, st, text, todo, what in sorted(rows, key=lambda r: {doctor.BAD: 0, doctor.WARN: 1}.get(r[1], 2)):
            h = QHBoxLayout()
            i = QLabel()
            i.setPixmap(pixmap("check" if st == doctor.OK else "alert", {doctor.OK: T.ok, doctor.WARN: T.warn}.get(st, T.err), 16))
            h.addWidget(i, 0, Qt.AlignTop)
            n = lbl(name, "h3", wrap=True)
            n.setFixedWidth(150)
            h.addWidget(n, 0, Qt.AlignTop)
            h.addWidget(lbl(text[:1].upper() + text[1:] + (f"\n{todo}" if todo else ""), "muted", wrap=True), 1)
            t = names.get(what) or (tr("Переключить") if what.startswith("model:") else "")
            if t and (st != doctor.OK or what == "folder"):
                b = btn(t, None, None, T.text, 14)
                b.clicked.connect(lambda _=0, w=what: self.act(w))
                h.addWidget(b, 0, Qt.AlignTop)
            self.hl.addLayout(h)
        self.b_h.setEnabled(True)

    def make(self):
        self.main.flush()
        d = F.make_backup("manual", 20)
        self.bn.setText(tr("Готово: {n}").format(n=d.name) if d else tr("Копировать пока нечего"))
        self.fill()

    def restore(self):
        src = self.bak.currentData()
        if not src or not ask(self, self.binfo.text() + "\n\n" + tr(
                "Вернуть настройки, личность, память, версии и оценки из этой копии? Текущее сначала сохранится. "
                "Ключи, если копия с другого компьютера, останутся нынешние. Программа закроется: запустите её снова.")):
            return
        try:
            n = F.restore_backup(Path(src))
        except Exception as e:
            QMessageBox.warning(self, APP, tr("Не получилось, ничего не изменено: {e}").format(e=e))
            return
        self.agent.log(tr("восстановлено файлов: {n}").format(n=n))
        self.main.win.quit_without_saving()

    def set_auto(self, on):
        try:
            set_autostart(on)
        except OSError as e:
            QMessageBox.warning(self, APP, tr("Не получилось: {e}").format(e=e))

    def theme(self):
        self.save()
        self.tn.setText("" if self.f["ui"]["theme"] == THEME else tr("Тема сменится после перезапуска программы."))


RUN_KEY, RUN_NAME = r"Software\Microsoft\Windows\CurrentVersion\Run", "TGAgentManager"


def autostart_on() -> bool:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return bool(winreg.QueryValueEx(k, RUN_NAME)[0])
    except (OSError, ImportError):
        return False


def set_autostart(on: bool):
    """Только по галочке пользователя: запись в автозагрузке текущего пользователя."""
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, f'"{sys.executable}"')
        else:
            try:
                winreg.DeleteValue(k, RUN_NAME)
            except FileNotFoundError:
                pass
