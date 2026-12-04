"""Вкладки версий 2.3+: репетиция, журнал решений, люди."""
from __future__ import annotations

import asyncio
import time
from pathlib import Path

import qasync
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QFileDialog, QHeaderView, QLineEdit, QMessageBox, QProgressBar, QTableWidget,
                               QTableWidgetItem)

import features as F
import life
import rehearse as R
import webpanel
from i18n import tr
from pages import APP, Note, Page, ask, ask_a, info_a
from theme import T
from widgets import ComboBox, lbl


def table(cols: list[tuple[str, int]], h: int = 380) -> QTableWidget:
    """Таблица только для чтения. Ширина 0: колонка тянется."""
    t = QTableWidget(0, len(cols))
    t.setHorizontalHeaderLabels([tr(c) for c, _ in cols])
    t.verticalHeader().hide()
    t.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setWordWrap(True)
    t.setShowGrid(False)
    t.setFixedHeight(h)
    t.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
    t.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
    for i, (_, w) in enumerate(cols):
        if w:
            t.setColumnWidth(i, w)
        else:
            t.horizontalHeader().setSectionResizeMode(i, QHeaderView.Stretch)
    return t


def fill(t: QTableWidget, rows: list[tuple], color=lambda i, r: None, limit: int = 1000):
    t.setRowCount(0)
    t.setRowCount(min(len(rows), limit))
    for i, r in enumerate(rows[:limit]):
        for j, x in enumerate(r):
            it = QTableWidgetItem(str(x))
            it.setToolTip(str(x))
            it.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            c = color(j, r)
            if c:
                it.setForeground(QColor(c))
            t.setItem(i, j, it)
    if len(rows) <= 400:                           # подгонка высоты строк на больших таблицах долгая
        t.resizeRowsToContents()


COLOR = {R.OWNER: "warn", R.ANSWER: "ok", R.BLOCK: "err", R.SKIPPED: "text2", R.SILENT: "text2"}


class RehearsePage(Page):
    def __init__(self, main):
        super().__init__(main, tr("Репетиция"), tr("Что делал бы агент в настоящем чате. В Telegram ничего не уходит, к аккаунту программа не обращается"))
        self.d = self.f["rehearse"]
        self.chats, self.res, self._stop, self.busy = [], None, False, False
        p = self.panel(tr("Файл"), tr("Telegram Desktop: откройте чат, меню «⋮», «Экспорт истории чата», формат «Машиночитаемый JSON», без фото и файлов. "
                                    "Файл остаётся на вашем компьютере, программа его не копирует."))
        self.b_load, = self.buttons(p, (tr("Выбрать result.json"), None, "download", self.choose))
        self.fn = lbl(tr("Файл не выбран."), "small", wrap=True)
        p.addWidget(self.fn)
        self.chat = self._calm(ComboBox())
        self.chat.currentIndexChanged.connect(self.who_list)
        self.row(p, tr("Чат"), self.chat)
        self.me = self._calm(ComboBox())
        self.row(p, tr("Вы в этом чате"), self.me, tr("Ваши сообщения агент не разбирает, по ним он понимает, что вы ответили сами"))
        self.row(p, tr("Ваш @ник"), self.line(self.d, "nick", tr("необязательно: чтобы узнавать упоминания")),
                 tr("В экспорте ников нет. Пусто: берётся ник вашего аккаунта, если агент уже подключался"))
        p = self.panel(tr("Как прогонять"))
        self.mode = self.combo(self.d, "mode", [("cloud", "Облако, не больше заданного числа запросов"),
                                                ("local", "Только локально, без облака (Ollama)"),
                                                ("rules", "Только правила, без нейросетей")])
        self.row(p, tr("Нейросеть"), self.mode)
        self.row(p, tr("Максимум запросов"), self.spin(self.d, "max", 0, 300), tr("Остальные сообщения проходят предфильтр и правила. Выборка берётся равномерно по всему отрезку"), False)
        self.row(p, tr("Последних сообщений"), self.spin(self.d, "last", 0, 5000, "", tr("все")), "", False)
        self.home = self.check(p, {}, "x", tr("Считать эту группу разрешённой для облака"),
                               tr("Только на эту репетицию. Личные чаты в облако не уходят никогда, как и в жизни"))
        self.b_go, self.b_stop, self.b_save = self.buttons(p, (tr("Начать репетицию"), "primary", "test", self.start),
                                                           (tr("Остановить"), None, "x", self.halt), (tr("Сохранить таблицу"), None, "download", self.export))
        self.b_stop.setEnabled(False)
        self.b_save.setEnabled(False)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.hide()
        p.addWidget(self.bar)
        self.note = Note()
        p.addWidget(self.note)
        p = self.panel(tr("Результат"))
        self.sum = lbl(tr("Прогона ещё не было."), wrap=True)
        p.addWidget(self.sum)
        self.flt = self._calm(ComboBox())
        for v, n in (("", "Все решения"), (R.OWNER, "ВЛАДЕЛЕЦ: позвал вас"), (R.ANSWER, "ОТВЕТ: ответил бы"), (R.SILENT, "МОЛЧУ"),
                     (R.SKIPPED, "НЕ СПРОШЕНО"), (R.BLOCK, "ЗАБЛОКИРОВАНО защитой")):
            self.flt.addItem(tr(n), v)
        self.flt.currentIndexChanged.connect(self.show_rows)
        self.find = QLineEdit()
        self.find.setPlaceholderText(tr("Поиск по сообщениям и ответам"))
        self.find.textChanged.connect(self.show_rows)
        self.row(p, tr("Показать"), self.flt)
        p.addWidget(self.find)
        self.t = table([("Время", 96), ("Кто", 100), ("Сообщение", 0), ("Решение", 134), ("Что бы ответил", 0), ("Причина", 170)])
        p.addWidget(self.t)
        self.v.addStretch()

    # ---------- файл
    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Экспорт чата"), "", "JSON (*.json)")
        if path:
            self.load(path)

    @qasync.asyncSlot()
    async def load(self, path):
        self.fn.setText(tr("Читаю…"))
        self.b_load.setEnabled(False)
        try:
            self.chats = await asyncio.to_thread(R.load, path)
            self.fn.setText(tr("{f}: чатов {n}").format(f=Path(path).name, n=len(self.chats)))
        except Exception as e:
            self.chats = []
            self.fn.setText(tr("Не получилось: {e}").format(e=e))
        self.b_load.setEnabled(True)
        self.res = None
        self.chat.blockSignals(True)
        self.chat.clear()
        for i, c in enumerate(self.chats):
            self.chat.addItem(f"{c['name']} ({len(c['messages'])})", i)
        self.chat.blockSignals(False)
        self.who_list()

    def cur(self):
        i = self.chat.currentData()
        return self.chats[i] if isinstance(i, int) and i < len(self.chats) else None

    def who_list(self, *_):
        self.me.clear()
        c = self.cur()
        self.home.setEnabled(bool(c and c["type"] != "private"))
        if not c:
            return
        for pid, name, n in R.people(c):
            self.me.addItem(f"{name} ({n})", pid)
        if c["type"] == "private":                       # в личке собеседник известен по номеру чата
            for i in range(self.me.count()):
                if self.me.itemData(i) != c["id"]:
                    self.me.setCurrentIndex(i)
        if self.agent.me_id and self.me.findData(self.agent.me_id) >= 0:
            self.me.setCurrentIndex(self.me.findData(self.agent.me_id))

    # ---------- прогон
    def halt(self):
        self._stop = True

    @qasync.asyncSlot()
    async def start(self):
        c, me = self.cur(), self.me.currentData()
        if not c or me is None:
            await info_a(self, tr("Сначала выберите файл и себя в списке."))
            return
        self.main.flush()
        s, d = self.main.s, self.d
        cfg = {"mode": d["mode"], "max": d["max"], "last": d["last"], "nick": d["nick"].strip(), "home": self.home.isChecked() and c["type"] != "private"}
        if cfg["mode"] == "cloud":
            open_ = c["type"] != "private" and (cfg["home"] or c["id"] == s.group_id or R.F.apply_rules(self.f["rules"], c["id"], 0)["cloud"])
            left = s.cloud_day_limit - self.agent.cloud.usage()[0]
            if not (s.cloud_on and self.agent.cloud.ready()):
                cfg["mode"] = "local"
                self.note.setText(tr("Облако выключено: прогон локальной моделью."))
            elif not open_:
                self.note.setText(tr("В облако этот чат не уходит: личный или не разрешён. Будут только правила, как и в жизни."))
            else:
                cfg["max"] = min(cfg["max"], max(left, 0))
                if cfg["max"] and not await ask_a(self, tr("До {n} запросов к облаку с текстом этого чата, имена скрываются. Сегодня осталось {l}. Начать?").format(
                        n=cfg["max"], l=left)):
                    return
                self.note.setText("")
        await self.run(c, me, cfg)

    async def run(self, c, me, cfg):
        self._stop, self.busy = False, True
        self.b_go.setEnabled(False)
        self.b_stop.setEnabled(True)
        self.bar.show()

        def progress(i, n):
            self.bar.setRange(0, max(n, 1))
            self.bar.setValue(i)
        try:
            self.res = await R.full(self.agent, c, me, cfg, progress, lambda: self._stop)
            self.sum.setText(R.text_summary(self.res) + (" " + tr("Остановлено, показано то, что успели.") if self._stop else ""))
        except Exception as e:
            self.sum.setText(tr("Не получилось: {e}").format(e=e))
        self.busy = False
        self.bar.hide()
        self.b_go.setEnabled(True)
        self.b_stop.setEnabled(False)
        self.b_save.setEnabled(bool(self.res))
        self.show_rows()

    def show_rows(self, *_):
        want, q = self.flt.currentData(), self.find.text().strip().lower()
        rows = [r for r in (self.res or {}).get("rows", []) if (not want or r["decision"] == want)
                and (not q or q in f"{r['who']} {r['text']} {r['answer']} {r['reason']}".lower())]
        fill(self.t, [(time.strftime("%d.%m %H:%M", time.localtime(r["time"])), r["who"], r["text"], r["decision"], r["answer"], r["reason"])
                      for r in rows], lambda j, r: getattr(T, COLOR[r[3]], None) if j == 3 and r[3] in COLOR else None)

    def export(self):
        if not self.res:
            return
        path, _ = QFileDialog.getSaveFileName(self, tr("Сохранить таблицу"), "repeticiya.csv", "CSV (*.csv)")
        if path:
            try:
                Path(path).write_text(R.to_csv(self.res), encoding="utf-8-sig", newline="")
                self.note.setText(tr("Сохранено. В файле имена и тексты из чата: никому его не отправляйте."))
            except OSError as e:
                QMessageBox.warning(self, APP, tr("Не получилось: {e}").format(e=e))


class DecisionsPage(Page):
    """Почему ответил, промолчал, позвал."""

    def __init__(self, main):
        super().__init__(main, tr("Журнал решений"), tr("Почему агент ответил, промолчал или позвал вас. Хранится на компьютере"))
        j = self.f["journal"]
        p = self.panel("", tr("Записываются только сообщения к вам. Длинное обрезается до 300 знаков, номера и ключи закрываются."))
        self.days = self._calm(ComboBox())
        for n, t in ((1, "Сегодня"), (7, "7 дней"), (30, "30 дней")):
            self.days.addItem(tr(t), n)
        self.chat = self._calm(ComboBox())
        self.kind = self._calm(ComboBox())
        self.kind.addItem(tr("Все решения"), "")
        for k, t in life.KINDS.items():
            self.kind.addItem(tr(t), k)
        for w in (self.days, self.chat, self.kind):
            w.currentIndexChanged.connect(self.fill)
        self.row(p, tr("Срок"), self.days)
        self.row(p, tr("Чат"), self.chat)
        self.row(p, tr("Решение"), self.kind)
        self.find = QLineEdit()
        self.find.setPlaceholderText(tr("Поиск: имя, слово, причина"))
        self.find.textChanged.connect(self.fill)
        p.addWidget(self.find)
        self.n = lbl("", "small")
        p.addWidget(self.n)
        self.t = table([("Время", 92), ("Чат", 110), ("Кто", 100), ("Решение", 128), ("Почему", 190), ("Сообщение", 0), ("Ответ", 0)], 420)
        p.addWidget(self.t)
        p = self.panel(tr("Что хранить"))
        self.check(p, j, "text", tr("Хранить тексты сообщений и ответов"), tr("Без галочки остаются время, чат, человек, решение и причина"),
                   after=lambda: setattr(self.agent.journal, "text", j["text"]))
        self.row(p, tr("Хранить дней"), self.spin(j, "days", 1, 90), "", False)
        self.buttons(p, (tr("Очистить журнал"), None, "trash", self.wipe))
        self.v.addStretch()

    def shown(self):
        names = self.agent.seen.chats
        cur = self.chat.currentData() or ""
        ids = sorted({str(r.get("chat_id")) for r in self.agent.journal.read(time.time() - 30 * 86400) if r.get("chat_id") and r.get("kind") in life.KINDS})
        self.chat.blockSignals(True)
        self.chat.clear()
        self.chat.addItem(tr("Все чаты"), "")
        for i in ids:
            self.chat.addItem(names.get(i) or (tr("личка: ") + self.agent.seen.people.get(i, i) if not i.startswith("-") else self.main.s.group_title if i == str(self.main.s.group_id) else i), i)
        self.chat.setCurrentIndex(max(self.chat.findData(cur), 0))
        self.chat.blockSignals(False)
        self.fill()

    def fill(self, *_):
        now, d = time.time(), self.days.currentData() or 1
        since = F.day_start(now) if d == 1 else now - d * 86400
        names = {**self.agent.seen.chats, str(self.main.s.group_id): self.main.s.group_title}
        rows = life.decisions(self.agent.journal.read(since), self.chat.currentData() or "", self.kind.currentData() or "", self.find.text(), names)
        self.n.setText(tr("Записей: {n}").format(n=len(rows)) + (tr(", показаны последние 500") if len(rows) > 500 else ""))
        col = {"ОТВЕТИЛ": T.ok, "ПОЗВАЛ ВАС": T.warn, "ЗАБЛОКИРОВАЛ": T.err, "ЧЕРНОВИК": T.accent}
        why = lambda x: "; ".join(t for t in (x["by"], x["reason"]) if t)   # noqa: E731
        fill(self.t, [(time.strftime("%d.%m %H:%M", time.localtime(x["ts"])), x["chat"], x["who"], life.KINDS[x["kind"]], why(x), x["quote"], x["answer"])
                      for x in rows], lambda j, r: col.get(r[3]) if j == 3 else None, 500)

    def wipe(self):
        if ask(self, tr("Стереть журнал решений? Сводки за прошлые дни тоже станут пустыми.")):
            F.atomic_write(self.agent.journal.path, "")
            self.shown()


class WebPage(Page):
    """Панель для телефона. По умолчанию выключена и видна только с этого компьютера."""

    def __init__(self, main):
        super().__init__(main, tr("Панель для телефона"), tr("Черновики, статус, пауза и /panic в браузере. По умолчанию выключена"))
        d = self.d = self.f["web"]
        p = self.panel(tr("Работа"), tr("Через панель нельзя включить агента, снять панику, сменить режим или прочитать переписку. "
                                       "Каждый ответ проверяется так же, как кнопки бота."))
        self.check(p, d, "on", tr("Включить панель"), after=self.apply)
        self.state = lbl("", wrap=True)
        p.addWidget(self.state)
        self.b_code, self.b_kick = self.buttons(p, (tr("Показать код входа"), "primary", "shield", self.code), (tr("Выгнать всех"), None, "x", self.kick))
        self.codel = lbl("", "h2")
        p.addWidget(self.codel)
        self.who = lbl("", "small", wrap=True)
        p.addWidget(self.who)
        p = self.panel(tr("Адрес и пароль"), tr("127.0.0.1: только этот компьютер. Адрес Tailscale (100.…): нужен пароль. Домашняя сеть: пароль и сертификат HTTPS. "
                                               "Все адреса сразу и открытый интернет запрещены."))
        self.row(p, tr("Адрес"), self.line(d, "host", "127.0.0.1"))
        self.row(p, tr("Порт"), self.spin(d, "port", 1024, 65535), "", False)
        self.row(p, tr("Имя компьютера"), self.line(d, "names", tr("необязательно, имя в Tailscale")))
        self.row(p, tr("Не спрашивать вход"), self.spin(d, "hours", 1, 168, tr(" ч")), "", False)
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.Password)
        self.row(p, tr("Пароль"), self.pw, tr("Не короче 10 знаков. Хранится только его отпечаток"))
        self.row(p, tr("Сертификат (файл)"), self.line(d, "cert", tr("только для домашней сети")))
        self.row(p, tr("Ключ сертификата (файл)"), self.line(d, "key", ""))
        self.buttons(p, (tr("Сохранить пароль"), None, "check", self.save_pw), (tr("Применить"), None, "refresh", self.apply))
        self.note = Note("muted")
        p.addWidget(self.note)
        p = self.panel(tr("Как открыть с телефона"))
        p.addWidget(lbl(tr(webpanel.HELP), "muted", wrap=True))
        self.v.addStretch()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.refresh()

    @property
    def web(self):
        return self.agent.web

    def shown(self):
        self.timer.start(1000)
        self.refresh()

    def refresh(self):
        w = self.web
        if not self.isVisible():
            self.timer.stop()
        self.state.setText(tr("Работает: {u}").format(u=w.url()) if w.running() else tr("Не запущена: {e}").format(e=w.error) if self.d["on"] and w.error
                           else tr("Выключена"))
        self.b_code.setEnabled(w.running())
        left = w.auth.left()
        self.codel.setText(tr("Код: {c}   ещё {s} с").format(c=w.auth.code[:4] + "-" + w.auth.code[4:], s=left) if left else "")
        self.who.setText(tr("Вошли: ") + ", ".join(f"{s['ip']} ({time.strftime('%H:%M', time.localtime(s['at']))})" for s in list(w.auth.sessions.values()))
                         if w.auth.sessions else "")
        self.pw.setPlaceholderText(tr("пароль задан, впишите новый, чтобы сменить") if self.d["pw"] else tr("не задан"))

    def apply(self):
        if self.main.demo:
            self.web.error = tr("в демо не запускается")
        elif self.d["on"]:
            self.web.start()
        else:
            self.web.stop()
        self.refresh()

    def code(self):
        self.web.auth.new_code()
        self.refresh()

    def kick(self):
        self.web.auth.kick_all()
        self.refresh()

    def save_pw(self):
        t = self.pw.text()
        if t and len(t) < webpanel.MIN_PASSWORD:
            self.note.setText(tr("Пароль короче 10 знаков."))
            return
        self.d["pw"] = webpanel.hash_password(t) if t else ""
        self.pw.clear()
        self.kick_save()
        self.note.setText(tr("Пароль сохранён.") if t else tr("Пароль убран."))
        self.apply()

    def kick_save(self):
        self.web.auth.kick_all()
        self.f.save()
