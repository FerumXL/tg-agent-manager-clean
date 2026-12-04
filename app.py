"""TG Agent Manager — десктоп-приложение (PySide6 + qasync)."""
from __future__ import annotations

import asyncio
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

if "--media-worker" in sys.argv:               # отдельный процесс распознавания: без окна, Telegram и настроек
    import media_worker
    sys.exit(media_worker.main(sys.argv[sys.argv.index("--media-worker") + 1:]))

if "--watchdog" in sys.argv:                   # сторож: перезапуск после аварии (3.0)
    import agent_watchdog as watchdog
    sys.exit(watchdog.main(sys.argv[sys.argv.index("--watchdog") + 1:]))

if "--demo" in sys.argv:                       # демо не видит настоящих настроек, памяти и журнала
    os.environ["APPDATA"] = tempfile.mkdtemp(prefix="tgam_demo_")

import qasync
from PySide6.QtCore import QEvent, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QCompleter, QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu, QMessageBox,
    QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QSizePolicy, QSlider, QSpinBox,
    QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget, QWidgetAction, QLineEdit,
)

import features as F
import learn
import pages
import pages2
import pages3
import pages4
import panic
import vault
from agent_core import SESSION_FILE, Agent, Settings, __version__
from i18n import tr, set_lang, LANGS
from theme import STATUS, T, icon, logo_icon, pixmap, qss, rgba
from widgets import (Avatar, CheckBox, ComboBox, CountBadge, Dot, EdgeResizer, Field, IconCircle, IconTile,
                     Radio, StatusBadge, Stepper, TitleBar, Toggle, btn, card, elide, empty_state, lbl, page_header,
                     repolish, scroll, sep)

APP_NAME = "TG Agent Manager"
DEMO = "--demo" in sys.argv


def code_error_text(e: Exception) -> str:
    """Понятная причина, почему Telegram не отправил код."""
    n = type(e).__name__
    if n == "FloodWaitError":
        mins = max(1, int(getattr(e, "seconds", 60)) // 60)
        return tr("Слишком много попыток. Telegram разрешит снова через {m} мин").format(m=mins)
    return {
        "PhoneNumberInvalidError": tr("Неверный номер. Введите полностью, с кодом страны: +79001234567"),
        "PhoneNumberBannedError": tr("Этот номер заблокирован в Telegram"),
        "PhoneNumberFloodError": tr("Слишком много попыток с этим номером. Попробуйте позже"),
        "ApiIdInvalidError": tr("Неверные api_id / api_hash. Вернитесь на шаг 1"),
        "ApiIdPublishedFloodError": tr("Этот api_id заблокирован Telegram. Создайте новый на my.telegram.org"),
        "SendCodeUnavailableError": tr("Все способы отправки кода уже использованы. Подождите и попробуйте позже"),
        "PhoneCodeExpiredError": tr("Код устарел. Запросите новый"),
    }.get(n, tr("Не удалось отправить код ({n}). Проверьте номер и интернет/VPN").format(n=n))


def lang_combo(current: str, on_change) -> "ComboBox":
    """Выбор языка интерфейса: Русский / English."""
    c = ComboBox()
    for code, name in LANGS:
        c.addItem(name, code)
    c.setCurrentIndex([code for code, _ in LANGS].index(current if current in dict(LANGS) else "ru"))
    # пересборка интерфейса — после выхода из обработчика сигнала
    c.currentIndexChanged.connect(lambda i: QTimer.singleShot(0, lambda: on_change(c.itemData(i))))
    return c


# ================================================================ мастер первого запуска

class QRView(QWidget):
    """QR-код для входа (рисуется сам, без картинок)."""

    def __init__(self, size=170):
        super().__init__()
        self.setFixedSize(size, size)
        self.matrix = None

    def set_data(self, data: str | None):
        if data:
            import qrcode
            q = qrcode.QRCode(border=2, error_correction=qrcode.constants.ERROR_CORRECT_M)
            q.add_data(data)
            q.make(fit=True)
            self.matrix = q.get_matrix()
        else:
            self.matrix = None
        self.update()

    def paintEvent(self, _):
        from PySide6.QtGui import QColor, QPainter
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("white"))
        p.drawRoundedRect(self.rect(), 10, 10)
        if not self.matrix:
            p.setPen(QColor(T.text2))
            p.drawText(self.rect(), Qt.AlignCenter, "…")
            return
        n = len(self.matrix)
        cell = (self.width() - 8) / n
        off = (self.width() - cell * n) / 2
        p.setBrush(QColor("#0E1621"))
        for y, row in enumerate(self.matrix):
            for x, on in enumerate(row):
                if on:
                    p.drawRect(int(off + x * cell), int(off + y * cell), int(cell + 1), int(cell + 1))


class GroupRow(QFrame):
    clicked = Signal(object)

    def __init__(self, gid, title, members):
        super().__init__()
        self.gid, self.title = gid, title
        self.setCursor(Qt.PointingHandCursor)
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 7, 12, 7)
        h.setSpacing(10)
        self.avatar = Avatar(title, 32)
        h.addWidget(self.avatar)
        v = QVBoxLayout()
        v.setSpacing(0)
        name = lbl(elide(title, 48), "h3")
        name.setToolTip(title)
        v.addWidget(name)
        if members:
            v.addWidget(lbl(tr("{n} участников").format(n=members), "small"))
        h.addLayout(v, 1)
        self.radio = Radio()
        h.addWidget(self.radio)
        self.set_selected(False)

    def set_selected(self, on):
        self.radio.set_checked(on)
        self.setStyleSheet(
            f"GroupRow {{ background:{rgba(T.accent, 0.13)}; border:1px solid {T.accent}; border-radius:8px; }}" if on
            else f"GroupRow {{ background:transparent; border:1px solid transparent; border-radius:8px; }}"
                 f"GroupRow:hover {{ background:{T.surface}; }}")

    def mousePressEvent(self, e):
        self.clicked.emit(self)


class Wizard(QWidget):
    finished = Signal()
    cancelled = Signal()

    def __init__(self, agent: Agent, settings: Settings):
        super().__init__()
        self.agent, self.s = agent, settings
        self.setObjectName("page")
        self._authorized = False
        self._code_sent = False
        self._busy = False
        self._group = None
        self._pulling = False
        self._qr_mode = False
        self._qr_running = False
        self._qr_need_pass = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 16, 26, 18)
        lay.setSpacing(0)
        self.stepper = Stepper()
        lay.addWidget(self.stepper)
        lay.addSpacing(14)
        self.lang = lang_combo(self.s.language, lambda code: self.window().apply_language(code))
        self.lang.setFixedWidth(120)
        self.stack = QStackedWidget()
        lay.addWidget(self.stack, 1)
        self.err = lbl("", "error", wrap=True)
        self.err.hide()
        lay.addWidget(self.err)
        lay.addSpacing(10)
        nav = QHBoxLayout()
        self.back = btn(tr("Отмена"), None, "arrow_left", T.text, 15)
        self.next = btn(tr("Дальше "), "primary", "arrow_right", "white", 15)
        self.next.setLayoutDirection(Qt.RightToLeft)
        self.next.setMinimumWidth(112)
        nav.addWidget(self.back)
        nav.addStretch()
        nav.addWidget(self.next)
        lay.addLayout(nav)
        self.back.clicked.connect(self.go_back)
        self.next.clicked.connect(self.go_next)
        self._pages()
        self.show_step(0)

    # ---------- страницы
    def _page(self, title, sub, right=None):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        if right is None:
            v.addLayout(page_header(title, sub))
        else:
            h = QHBoxLayout()
            h.addLayout(page_header(title, sub))
            h.addStretch()
            h.addWidget(right, 0, Qt.AlignTop)
            v.addLayout(h)
        v.addSpacing(16)
        self.stack.addWidget(w)
        return v

    def _row(self, grid: QGridLayout, r, text, widget):
        l = lbl(text)
        l.setFixedWidth(118)
        l.setWordWrap(True)
        grid.addWidget(l, r, 0, Qt.AlignTop)
        l.setContentsMargins(0, 8, 0, 0)
        grid.addWidget(widget, r, 1)

    def _pages(self):
        # 1 — API
        v = self._page(tr("Подключение Telegram"), tr("Укажите данные от Telegram API"), self.lang)
        g = QGridLayout()
        g.setVerticalSpacing(8)
        g.setHorizontalSpacing(12)
        self.f_id = Field(tr("Например, 1234567"))
        self.f_hash = Field(tr("32 символа"))
        self.f_id.set_text(str(self.s.api_id or ""))
        self.f_hash.set_text(self.s.api_hash)
        self._row(g, 0, "api_id", self.f_id)
        self._row(g, 1, "api_hash", self.f_hash)
        v.addLayout(g)
        v.addSpacing(10)
        link = btn(tr("Где взять api_id и api_hash? (my.telegram.org)"), "link", "external", T.accent, 14)
        link.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://my.telegram.org/apps")))
        v.addWidget(link, 0, Qt.AlignLeft)
        v.addStretch()
        self.f_id.changed.connect(self._validate)
        self.f_hash.changed.connect(self._validate)

        # 2 — вход
        v = self._page(tr("Вход в аккаунт"), tr("Войдите в свой Telegram"))
        self.phone_panel = QWidget()
        pv = QVBoxLayout(self.phone_panel)
        pv.setContentsMargins(0, 0, 0, 0)
        pv.setSpacing(0)
        g = QGridLayout()
        g.setVerticalSpacing(8)
        g.setHorizontalSpacing(12)
        self.f_phone = Field("+7 900 000-00-00")
        self.f_code = Field(tr("Код придёт в Telegram"))
        self.f_pass = Field("", password=True)
        self._row(g, 0, tr("Номер телефона"), self.f_phone)
        self._row(g, 1, tr("Код из Telegram"), self.f_code)
        self._row(g, 2, tr("Облачный пароль (если есть)"), self.f_pass)
        pv.addLayout(g)
        self.login_info = lbl("", "muted", wrap=True)
        pv.addSpacing(6)
        pv.addWidget(self.login_info)
        v.addWidget(self.phone_panel)
        # --- вход по QR-коду
        self.qr_panel = QWidget()
        qh = QHBoxLayout(self.qr_panel)
        qh.setContentsMargins(0, 0, 0, 0)
        qh.setSpacing(16)
        self.qr = QRView()
        qh.addWidget(self.qr, 0, Qt.AlignTop)
        qv = QVBoxLayout()
        qv.setSpacing(6)
        qv.addWidget(lbl(tr("Войдите по QR-коду"), "h3"))
        qv.addWidget(lbl(tr("1. Откройте Telegram на телефоне\n2. Настройки → Устройства → Подключить устройство\n"
                            "3. Наведите камеру на этот код"), "muted", wrap=True))
        self.qr_status = lbl("", "small", wrap=True)
        qv.addWidget(self.qr_status)
        self.f_qr_pass = Field(tr("Облачный пароль"), password=True)
        self.f_qr_pass.hide()
        qv.addWidget(self.f_qr_pass)
        qv.addStretch()
        qh.addLayout(qv, 1)
        self.qr_panel.hide()
        v.addWidget(self.qr_panel)
        self.f_qr_pass.changed.connect(self._validate)
        rr = QHBoxLayout()
        self.mode_link = btn(tr("Войти по QR-коду"), "link", "window", T.accent, 14)
        self.mode_link.clicked.connect(self.toggle_qr)
        rr.addWidget(self.mode_link)
        rr.addSpacing(14)
        self.resend = btn(tr("Не пришёл код? Отправить ещё раз"), "link", "refresh", T.accent, 14)
        self.resend.clicked.connect(self.on_resend)
        self.resend.hide()
        self.resend_wait = lbl("", "small")
        self.resend_wait.hide()
        rr.addWidget(self.resend)
        rr.addSpacing(8)
        rr.addWidget(self.resend_wait)
        rr.addStretch()
        v.addLayout(rr)
        v.addStretch()
        self.f_phone.changed.connect(self._phone_changed)
        for f in (self.f_phone, self.f_code, self.f_pass):
            f.changed.connect(self._validate)

        # 3 — группа
        v = self._page(tr("Выбор группы"), tr("Выберите группу, за которой будет следить агент"))
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Поиск по чатам..."))
        self.search.addAction(icon("search", T.text2, 16), QLineEdit.LeadingPosition)
        v.addWidget(self.search)
        v.addSpacing(8)
        self.groups_box = QWidget()
        self.groups_lay = QVBoxLayout(self.groups_box)
        self.groups_lay.setContentsMargins(0, 0, 4, 0)
        self.groups_lay.setSpacing(4)
        self.groups_lay.addStretch()
        v.addWidget(scroll(self.groups_box), 1)
        self.group_rows: list[GroupRow] = []
        self.groups_empty = lbl(tr("Группы не найдены"), "muted")
        self.groups_empty.setAlignment(Qt.AlignCenter)
        self.groups_empty.hide()
        v.addWidget(self.groups_empty)
        self.search.textChanged.connect(self._filter)

        # 4 — Ollama
        v = self._page(tr("Настройка нейросети"), tr("Локальная нейросеть через Ollama"))
        self.plate_ok, pl = card("plate_ok", (14, 10, 12, 10))
        h = QHBoxLayout()
        h.setSpacing(12)
        h.addWidget(IconCircle("check", T.ok, 28, solid=True))
        c = QVBoxLayout()
        c.setSpacing(0)
        c.addWidget(lbl(tr("Ollama найдена"), "h3"))
        self.ol_ver = lbl("", "small")
        c.addWidget(self.ol_ver)
        h.addLayout(c, 1)
        pl.addLayout(h)
        v.addWidget(self.plate_ok)
        self.plate_err, pl = card("plate_err", (14, 10, 12, 10))
        h = QHBoxLayout()
        h.setSpacing(12)
        h.addWidget(IconCircle("x", T.err, 28, solid=True))
        c = QVBoxLayout()
        c.setSpacing(0)
        c.addWidget(lbl(tr("Ollama не найдена"), "h3"))
        c.addWidget(lbl(tr("Установите и запустите Ollama, затем проверьте снова"), "small", wrap=True))
        h.addLayout(c, 1)
        rb = btn("", None, "refresh", T.text, 15)
        rb.setToolTip(tr("Проверить снова"))
        rb.clicked.connect(self.check_ollama)
        dl = btn(tr("Скачать Ollama"), None, "download", T.text, 15)
        dl.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://ollama.com/download/windows")))
        h.addWidget(rb)
        h.addWidget(dl)
        pl.addLayout(h)
        v.addWidget(self.plate_err)
        v.addSpacing(14)
        mr = QHBoxLayout()
        ml = lbl(tr("Модель"))
        ml.setFixedWidth(118)
        mr.setSpacing(12)
        mr.addWidget(ml)
        self.model = ComboBox()
        self.model.setEditable(False)
        self.model.addItems(["qwen3.5:4b", "qwen2.5:7b", "qwen2.5:3b"])
        self.model.setCurrentText(self.s.model)
        mr.addWidget(self.model, 1)
        v.addLayout(mr)
        v.addSpacing(16)
        pr = QHBoxLayout()
        self.pull_lbl = lbl("", "muted")
        self.pull_pct = lbl("", "muted")
        pr.addWidget(self.pull_lbl)
        pr.addStretch()
        pr.addWidget(self.pull_pct)
        v.addLayout(pr)
        v.addSpacing(6)
        self.pull_bar = QProgressBar()
        self.pull_bar.setTextVisible(False)
        v.addWidget(self.pull_bar)
        v.addSpacing(14)
        self.skip_btn = btn(tr("У меня облако (API), пропустить"), "link", "arrow_right", T.accent, 14)
        self.skip_btn.clicked.connect(self.use_cloud)
        v.addWidget(self.skip_btn, 0, Qt.AlignLeft)
        v.addStretch()
        self.model.currentTextChanged.connect(lambda _: self.check_ollama())

    # ---------- проверка готовности
    def _validate(self, *_):
        i = self.stack.currentIndex()
        ok = False
        if i == 0:
            ok = self.f_id.text().isdigit() and bool(re.fullmatch(r"[0-9a-fA-F]{32}", self.f_hash.text()))
        elif i == 1:
            if self._authorized:
                ok = True
            elif self._qr_mode:
                ok = self._qr_need_pass and bool(self.f_qr_pass.edit.text())
            elif not self._code_sent:
                ok = len(re.sub(r"\D", "", self.f_phone.text())) >= 10
            else:
                ok = len(self.f_code.text()) >= 4
        elif i == 2:
            ok = self._group is not None
        elif i == 3:
            ok = self._ollama_ready
        self.next.setEnabled(ok and not self._busy)

    def _set_busy(self, on, text=None):
        self._busy = on
        self.back.setEnabled(not on)
        if on:
            self.next.setEnabled(False)
            self.next.setText(text or tr("Подождите…"))
            QApplication.setOverrideCursor(Qt.WaitCursor)
        else:
            QApplication.restoreOverrideCursor()
            self._label_next()
            self._validate()

    def _label_next(self):
        i = self.stack.currentIndex()
        if i == 3:
            self.next.setText(tr("Завершить настройку "))
            self.next.setIcon(icon("check", "white", 15))
        elif i == 1 and not self._authorized and not self._code_sent and not self._qr_mode:
            self.next.setText(tr("Получить код "))
            self.next.setIcon(icon("arrow_right", "white", 15))
        else:
            self.next.setText(tr("Дальше "))
            self.next.setIcon(icon("arrow_right", "white", 15))

    def show_step(self, i):
        self._show_err("")
        self.stack.setCurrentIndex(i)
        self.stepper.set(i)
        self.back.setText(tr(" Отмена") if i == 0 else tr(" Назад"))
        self.back.setIcon(icon("arrow_left", T.text, 15) if i else icon("x", T.text, 15))
        self._ollama_ready = False
        self._label_next()
        if i == 3:
            self.check_ollama()
        self._validate()

    def _show_err(self, msg):
        self.err.setText(msg)
        self.err.setVisible(bool(msg))

    def go_back(self):
        i = self.stack.currentIndex()
        if i == 0:
            self.cancelled.emit()
        else:
            self.show_step(i - 1)

    @qasync.asyncSlot()
    async def go_next(self):
        i = self.stack.currentIndex()
        self._show_err("")
        if i == 0:
            self.s.api_id = int(self.f_id.text())
            self.s.api_hash = self.f_hash.text()
            self.s.save()
            self.agent.client = None
            self._set_busy(True, tr("Подключаюсь…"))
            try:
                self._authorized = await self.agent.connect()
                if self._authorized:
                    self.login_info.setText(tr("Вы уже вошли в Telegram на этом компьютере — жмите «Дальше»."))
                self.show_step(1)
            except Exception as e:
                self.f_hash.set_error(tr("Не удалось подключиться: проверьте api_id и api_hash"))
                self.agent.log(tr("ошибка подключения: {e}").format(e=e), "ERROR")
            finally:
                self._set_busy(False)
        elif i == 1:
            if self._authorized:
                await self._to_groups()
                return
            if self._qr_mode:
                self._set_busy(True, tr("Вхожу…"))
                try:
                    await self.agent.sign_in_password(self.f_qr_pass.edit.text())
                    self._authorized = True
                except Exception as e:
                    self.f_qr_pass.set_error(tr("Неверный пароль"))
                    self.agent.log(tr("ошибка входа: {e}").format(e=type(e).__name__), "ERROR")
                finally:
                    self._set_busy(False)
                if self._authorized:
                    await self._to_groups()
                return
            if not self._code_sent:
                self._set_busy(True, tr("Отправляю код…"))
                try:
                    await self._request_code(False)
                except Exception as e:
                    self.f_phone.set_error(code_error_text(e))
                    self.agent.log(tr("ошибка отправки кода: {e}").format(e=f"{type(e).__name__}: {e}"), "ERROR")
                finally:
                    self._set_busy(False)
                return
            self._set_busy(True, tr("Вхожу…"))
            try:
                await self.agent.sign_in(self.f_code.text(), self.f_pass.edit.text())
                self._authorized = True
            except Exception as e:
                if tr("Нужен облачный пароль") == str(e):
                    self.f_pass.set_error(tr("Нужен облачный пароль"))
                    self.f_pass.edit.setFocus()
                elif "password" in type(e).__name__.lower() or "Password" in str(e):
                    self.f_pass.set_error(tr("Неверный пароль"))
                else:
                    self.f_code.set_error(tr("Неверный или устаревший код"))
                self.agent.log(tr("ошибка входа: {e}").format(e=type(e).__name__), "ERROR")
            finally:
                self._set_busy(False)
            if self._authorized:
                await self._to_groups()
        elif i == 2:
            self.s.group_id, self.s.group_title = self._group.gid, self._group.title
            self.s.save()
            self.show_step(3)
        elif i == 3:
            self.s.model = self.model.currentText()
            self.s.setup_done = True
            self.s.save()
            self.finished.emit()

    # ---------- вход по QR-коду
    def toggle_qr(self):
        self._qr_mode = not self._qr_mode
        self.phone_panel.setVisible(not self._qr_mode)
        self.qr_panel.setVisible(self._qr_mode)
        self.resend.setVisible(not self._qr_mode and self._code_sent)
        self.resend_wait.setVisible(False)
        self.mode_link.setText(tr("Войти по номеру телефона") if self._qr_mode else tr("Войти по QR-коду"))
        self.mode_link.setIcon(icon("message" if self._qr_mode else "window", T.accent, 14))
        self._label_next()
        self._validate()
        if self._qr_mode and not self._authorized and not self._qr_running:
            asyncio.ensure_future(self._qr_loop())

    async def _qr_loop(self):
        self._qr_running = True
        self.qr.set_data(None)
        self.qr_status.setText(tr("Готовлю QR-код…"))
        try:
            url = await self.agent.qr_start()
            while self._qr_mode and self.stack.currentIndex() == 1 and not self._authorized:
                self.qr.set_data(url)
                self.qr_status.setText(tr("Жду сканирования… Код обновляется сам."))
                try:
                    res = await self.agent.qr_wait()
                except asyncio.TimeoutError:
                    url = await self.agent.qr_recreate()
                    continue
                if res == "ok":
                    self._authorized = True
                    self.qr_status.setText(tr("Готово, вход выполнен ✓"))
                    await self._to_groups()
                elif res == "password":
                    self._qr_need_pass = True
                    self.f_qr_pass.show()
                    self.f_qr_pass.edit.setFocus()
                    self.qr_status.setText(tr("Код отсканирован. Введите облачный пароль и нажмите «Дальше»."))
                    self._validate()
                break
        except Exception as e:
            self.qr_status.setText(code_error_text(e))
            self.agent.log(tr("ошибка входа по QR: {e}").format(e=f"{type(e).__name__}: {e}"), "ERROR")
        finally:
            self._qr_running = False

    def _phone_changed(self, _):
        if self._code_sent and not self._busy:   # номер исправили — код надо запросить заново
            self._code_sent = False
            self.resend.hide()
            self.resend_wait.hide()
            self.login_info.setText("")
            self._label_next()

    async def _request_code(self, force_sms: bool):
        where, nxt = await self.agent.send_code(self.f_phone.text(), force_sms=force_sms)
        self._code_sent = True
        info = tr("Код отправлен {w}.").format(w=where)
        info += " " + tr("Если включена двухэтапная проверка — введите и облачный пароль.")
        self.login_info.setText(info)
        self.resend.setText(tr("Не пришёл код? Отправить ещё раз {w}").format(w=nxt) if nxt
                            else tr("Не пришёл код? Отправить ещё раз"))
        self.resend.show()
        self._start_resend_timer()
        self.f_code.edit.setFocus()

    def _start_resend_timer(self, sec=60):
        self._resend_left = sec
        self.resend.setEnabled(False)
        self.resend_wait.show()
        self._resend_tick()

    def _resend_tick(self):
        if self._resend_left <= 0:
            self.resend.setEnabled(True)
            self.resend_wait.hide()
            return
        self.resend_wait.setText(tr("Повторно можно через {s} с").format(s=self._resend_left))
        self._resend_left -= 1
        QTimer.singleShot(1000, self._resend_tick)

    @qasync.asyncSlot()
    async def on_resend(self):
        self.f_phone.set_error("")
        self._set_busy(True, tr("Отправляю код…"))
        try:
            await self._request_code(True)
        except Exception as e:
            self.f_code.set_error(code_error_text(e))
            self.agent.log(tr("ошибка отправки кода: {e}").format(e=f"{type(e).__name__}: {e}"), "ERROR")
        finally:
            self._set_busy(False)

    async def _to_groups(self):
        self._set_busy(True, tr("Загружаю чаты…"))
        try:
            dialogs = await self.agent.dialogs()
        except Exception as e:
            self._show_err(tr("Не удалось получить список чатов: {e}").format(e=e))
            self._set_busy(False)
            return
        self._set_busy(False)
        self.fill_groups(dialogs)
        self.show_step(2)
        asyncio.ensure_future(self._load_photos())

    def fill_groups(self, dialogs):
        for r in self.group_rows:
            r.deleteLater()
        self.group_rows = []
        self._group = None
        for d in dialogs:
            row = GroupRow(d["id"], d["title"], d.get("members"))
            row.clicked.connect(self._select)
            self.groups_lay.insertWidget(self.groups_lay.count() - 1, row)
            self.group_rows.append(row)
            if d["id"] == self.s.group_id:
                self._select(row)
        self.groups_empty.setVisible(not dialogs)

    async def _load_photos(self):
        for r in list(self.group_rows):
            data = await self.agent.photo(r.gid)
            if data:
                r.avatar.set_photo(data)

    def _select(self, row):
        self._group = row
        for r in self.group_rows:
            r.set_selected(r is row)
        self._validate()

    def _filter(self, text):
        shown = 0
        for r in self.group_rows:
            vis = text.lower() in r.title.lower()
            r.setVisible(vis)
            shown += vis
        self.groups_empty.setVisible(shown == 0)

    def use_cloud(self):
        """Без Ollama: адрес и ключ вписываются потом в настройках."""
        if self._pulling or self._busy:
            return
        self.s.cloud_on = True
        self.s.setup_done = True
        self.s.save()
        self.finished.emit()

    # ---------- Ollama
    def check_ollama(self):
        ver = self.agent.ollama.version()
        self.plate_ok.setVisible(bool(ver))
        self.plate_err.setVisible(not ver)
        self.model.setEnabled(bool(ver))
        self._ollama_ready = False
        if not ver:
            self.pull_lbl.setText("")
            self.pull_pct.setText("")
            self.pull_bar.setValue(0)
            self._validate()
            return
        self.ol_ver.setText(tr("Версия: {v}").format(v=ver))
        if self.model.currentText() in self.agent.ollama.models():
            self.pull_lbl.setText(tr("Модель скачана"))
            self.pull_pct.setText("100%")
            self.pull_bar.setValue(100)
            self._ollama_ready = True
        elif not self._pulling:
            asyncio.ensure_future(self._pull(self.model.currentText()))
        self._validate()

    async def _pull(self, model):
        self._pulling = True
        self.pull_lbl.setText(tr("Скачивание модели..."))
        self.pull_pct.setText("0%")
        self.pull_bar.setValue(0)
        loop = asyncio.get_running_loop()

        def progress(done, total, status):
            def ui():
                if total:
                    pct = int(done * 100 / total)
                    self.pull_bar.setValue(pct)
                    self.pull_pct.setText(tr("{p}% ({a:.1f} / {b:.1f} ГБ)").format(p=pct, a=done / 1e9, b=total / 1e9))
            loop.call_soon_threadsafe(ui)

        try:
            await asyncio.to_thread(self.agent.ollama.pull, model, progress)
        except Exception as e:
            self._show_err(tr("Не удалось скачать модель: {e}. Проверьте интернет и попробуйте снова.").format(e=e))
        self._pulling = False
        self.check_ollama()


# ================================================================ главное окно

class NavButton(QPushButton):
    def __init__(self, text, ico):
        super().__init__()
        self.setProperty("kind", "nav")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self._ico = ico
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 0, 10, 0)
        h.setSpacing(10)
        self.i = QLabel()
        self.t = QLabel(text)
        self.badge = CountBadge()
        h.addWidget(self.i)
        h.addWidget(self.t, 1)
        h.addWidget(self.badge)
        self.setFixedHeight(32)
        self.toggled.connect(self._sync)
        self._sync(False)

    def _sync(self, on):
        col = T.text if on else T.text2
        self.i.setPixmap(pixmap(self._ico, T.accent if on else T.text2, 18))
        self.t.setStyleSheet(f"color:{col}; font-weight:{600 if on else 400};")


class EventCard(QFrame):
    def __init__(self, e: dict, main: "Main"):
        super().__init__()
        kind = e["kind"]
        self.setProperty("role", f"ev_{kind}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(T.pad, 12, T.pad, 12)
        lay.setSpacing(12)
        ico, col = {"replied": ("check", T.ok), "skip": ("inbox", T.text2), "urgent": ("zap", T.err),
                    "pause": ("pause", T.accent)}[kind]
        circle = IconCircle(ico, col, 30, solid=kind in ("replied", "urgent"))
        lay.addWidget(circle, 0, Qt.AlignTop)
        v = QVBoxLayout()
        v.setSpacing(3)
        top = QHBoxLayout()
        title = {"replied": tr("Ответил"), "skip": tr("Пропустил"), "urgent": tr("Срочное"), "pause": tr("Пауза перепалки")}[kind]
        t = lbl(title, "h3")
        if kind == "urgent":
            t.setStyleSheet(f"color:{T.err};")
        top.addWidget(t)
        top.addStretch()
        when = tr("до {t}").format(t=e["until"]) if kind == "pause" else e.get("time", "")
        tl = lbl(when, "small")
        if kind == "pause":
            tl.setStyleSheet(f"color:{T.accent}; font-size:12px;")
        top.addWidget(tl)
        v.addLayout(top)
        who = elide(e.get("who", ""), 60)
        if kind == "skip":
            v.addWidget(lbl(tr("Сообщение от {w}").format(w=who), wrap=True))
        else:
            v.addWidget(lbl(who, wrap=True))
        if e.get("quote") and kind != "skip":
            v.addWidget(lbl(f"«{elide(e['quote'], 280)}»", "muted", wrap=True))
        if kind == "replied":
            v.addWidget(lbl(f"→ «{elide(e['answer'], 280)}»", "muted", wrap=True))
        if e.get("reason"):
            v.addWidget(lbl(e["reason"], "small", wrap=True))
        if kind == "urgent":
            br = QHBoxLayout()
            br.setSpacing(8)
            ob = btn(tr("Открыть в Telegram"), "primary", "external", "white", 14)
            ob.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(e.get("link", "tg://"))))
            rb = btn(tr("Ответить самому"), None, "pencil", T.text, 14)
            br.addWidget(ob)
            br.addWidget(rb)
            br.addStretch()
            v.addSpacing(4)
            v.addLayout(br)
            # строка ручного ответа
            self.reply_row = QWidget()
            rr = QHBoxLayout(self.reply_row)
            rr.setContentsMargins(0, 4, 0, 0)
            self.reply_edit = QLineEdit()
            self.reply_edit.setPlaceholderText(tr("Ваш ответ (уйдёт без подписи агента)"))
            self.reply_send = btn(tr("Отправить"), "success", "send", "white", 14)
            rr.addWidget(self.reply_edit, 1)
            rr.addWidget(self.reply_send)
            self.reply_row.hide()
            self.reply_err = lbl("", "error", wrap=True)
            self.reply_err.hide()
            v.addWidget(self.reply_row)
            v.addWidget(self.reply_err)
            rb.clicked.connect(lambda: (self.reply_row.show(), self.reply_edit.setFocus()))
            self.reply_edit.returnPressed.connect(self.reply_send.click)
            self.reply_send.clicked.connect(lambda: main.reply_self(self, e))
        if kind == "pause":
            ub = btn(tr("Снять паузу"))
            ub.setStyleSheet("font-size:12px; padding:5px 12px;")

            def unpause():
                main.agent.unpause(e["sender_id"])
                ub.setEnabled(False)
                ub.setText(tr("Пауза снята"))
            ub.clicked.connect(unpause)
            r = QHBoxLayout()
            r.addStretch()
            r.addWidget(ub)
            v.addLayout(r)
        lay.addLayout(v, 1)


class DraftEdit(QPlainTextEdit):
    """Многострочный ответ: Ctrl+Enter отправляет."""
    submit = Signal()

    def __init__(self, text):
        super().__init__(text)
        self.setReadOnly(True)
        self.setProperty("ro", True)
        self.document().documentLayout().documentSizeChanged.connect(lambda *_: self._fit())
        self._fit()

    def _fit(self):
        self.setFixedHeight(min(max(int(self.document().size().height()), 1), 5) * self.fontMetrics().lineSpacing() + 32)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff if self.document().size().height() <= 5 else Qt.ScrollBarAsNeeded)

    def text(self):
        return self.toPlainText()

    def setText(self, t):
        self.setPlainText(t)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and e.modifiers() & Qt.ControlModifier:
            self.submit.emit()
            return
        super().keyPressEvent(e)


class DraftCard(QFrame):
    def __init__(self, d: dict, main: "Main"):
        super().__init__()
        self.d, self.main = d, main
        self.setProperty("role", "card")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(T.pad, 12, T.pad, 12)
        lay.setSpacing(12)
        lay.addWidget(Avatar(d["sender"], 34), 0, Qt.AlignTop)
        v = QVBoxLayout()
        v.setSpacing(6)
        top = QHBoxLayout()
        top.addWidget(lbl(elide(d["sender"], 50), "h3"))
        top.addStretch()
        top.addWidget(lbl(d["time"], "small"))
        v.addLayout(top)
        v.addWidget(lbl(f"«{elide(d['quote'], 300)}»", "muted", wrap=True))
        self.tr_l = lbl("", "small", wrap=True)
        v.addWidget(self.tr_l)
        self.set_tr(d.get("tr", ""))
        if d.get("note"):
            v.addWidget(lbl(d["note"], "error", wrap=True))
        self.edit = DraftEdit(d["text"])
        v.addWidget(self.edit)
        br = QHBoxLayout()
        br.setSpacing(8)
        self.b_send = btn(tr("Отправить"), "success", "send", "white", 14)
        self.b_edit = btn(tr("Изменить"), None, "pencil", T.text, 14)
        self.b_skip = btn(tr("Не отвечать"), None, "x", T.text, 14)
        self.b_other = btn(tr("Ещё вариант"), None, "refresh", T.text, 14)
        self.b_auto = btn(tr("Одобрять похожие…"), None, "check", T.text, 14)
        self.b_other.setToolTip(tr("Ещё один запрос к нейросети"))
        self.b_auto.setToolTip(tr("Агент сам ответит на почти такие же сообщения в этом чате. Сначала спрошу подтверждение"))
        self.btns = (self.b_send, self.b_edit, self.b_other, self.b_auto, self.b_skip)
        for b in self.btns:
            b.setStyleSheet("padding:6px 8px;")
            br.addWidget(b)
        br.addStretch()
        v.addLayout(br)
        self.err = lbl("", "error", wrap=True)
        self.err.hide()
        v.addWidget(self.err)
        lay.addLayout(v, 1)
        self.b_send.clicked.connect(self.send)
        self.b_edit.clicked.connect(self.start_edit)
        self.b_skip.clicked.connect(lambda: self.skip())
        self.b_skip.setToolTip(tr("Правая кнопка мыши: отклонить и указать причину"))
        self.b_skip.setContextMenuPolicy(Qt.CustomContextMenu)
        self.b_skip.customContextMenuRequested.connect(self.skip_menu)
        self.b_other.clicked.connect(self.other)
        self.b_auto.clicked.connect(self.auto)
        self.edit.submit.connect(self.send)
        self._sending = False

    def set_tr(self, t):
        self.tr_l.setText(tr("Перевод: ") + t if t else "")
        self.tr_l.setVisible(bool(t))

    @qasync.asyncSlot()
    async def other(self):
        if self._sending:
            return
        self.b_other.setEnabled(False)
        self.b_other.setText(" " + tr("Думаю…"))
        self.err.hide()
        try:
            t = await self.main.agent.regenerate(self.d["id"])
        except Exception as e:
            t = ""
            self.main.agent.log(tr("ошибка нейросети: {e}").format(e=e), "ERROR")
        if t:
            self.edit.setText(t)
        else:
            self.err.setText(tr("Другого варианта не получилось. Поправьте этот сами."))
            self.err.show()
        self.b_other.setText(" " + tr("Ещё вариант"))
        self.b_other.setEnabled(True)

    def auto(self):
        f = self.main.agent.f
        if QMessageBox.question(self, APP_NAME, tr(
                "Агент будет сам, без вопроса, отвечать в этом чате на сообщения, похожие на «{q}». Не больше {n} раз в день. "
                "Деньги, встречи и всё важное всё равно придут вам. Правило можно удалить внизу этой вкладки.\n\nВключить?").format(
                q=elide(self.d["quote"], 120), n=f["queue"]["auto_day"])) != QMessageBox.Yes:
            return
        self.main.add_auto(self.d)
        self.b_auto.setEnabled(False)

    def start_edit(self):
        self.edit.setReadOnly(False)
        self.edit.setProperty("ro", False)
        repolish(self.edit)
        self.edit.setFocus()
        self.edit.selectAll()

    @qasync.asyncSlot()
    async def send(self):
        if self._sending:          # защита от двойного клика
            return
        text = self.edit.text().strip()
        if not text:
            self.err.setText(tr("Ответ пустой"))
            self.err.show()
            return
        self._sending = True
        for b in self.btns:
            b.setEnabled(False)
        self.b_send.setText(tr("Отправляю…"))
        self.err.hide()
        try:
            await self.main.agent.send_draft(self.d["id"], text)
            self.main.remove_draft(self)
        except Exception as e:
            self.err.setText(tr("Не отправилось: {e}. Черновик сохранён — попробуйте ещё раз.").format(e=e))
            self.err.show()
            for b in self.btns:
                b.setEnabled(True)
            self.b_send.setText(tr("Отправить"))
            self._sending = False

    def skip_menu(self, pos):
        m = QMenu(self)
        for r in learn.REASONS:
            m.addAction(tr(r), lambda r=r: self.skip(r))
        m.exec(self.b_skip.mapToGlobal(pos))

    def skip(self, why=""):
        why = why if isinstance(why, str) else ""
        self.main.agent.reject_draft(self.d["id"], why)
        self.main.remove_draft(self)


class LogRow(QWidget):
    COLORS = {"INFO": T.accent, "WARN": T.warn, "ERROR": T.err}
    NAMES = {"INFO": tr("ИНФО"), "WARN": tr("ВНИМАНИЕ"), "ERROR": tr("ОШИБКА")}

    def __init__(self, d):
        super().__init__()
        self.level, self.line = d["level"], f"[{d['time']}] {d['level']}: {d['text']}"
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 5, 10, 5)
        h.setSpacing(10)
        t = lbl(d["time"], "small")
        t.setStyleSheet(f"color:{T.text2}; font-family:Consolas; font-size:12px;")
        t.setFixedWidth(64 if len(d["time"]) < 9 else 84)
        col = self.COLORS.get(d["level"], T.text2)
        lv = QLabel(self.NAMES.get(d["level"], d["level"]))
        lv.setFixedWidth(82)
        lv.setAlignment(Qt.AlignCenter)
        lv.setStyleSheet(f"color:{col}; background:{rgba(col, 0.13)}; border-radius:5px; font-size:11px;"
                         f" font-weight:600; padding:2px 0;")
        msg = lbl(d["text"], wrap=True)
        msg.setTextInteractionFlags(Qt.TextSelectableByMouse)
        h.addWidget(t, 0, Qt.AlignTop)
        h.addWidget(lv, 0, Qt.AlignTop)
        h.addWidget(msg, 1)


class Main(QWidget):
    def __init__(self, agent: Agent, settings: Settings, window: "Window"):
        super().__init__()
        self.agent, self.s, self.win, self.demo = agent, settings, window, DEMO
        self.setObjectName("page")
        self.state = "off"
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(214)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(10, 14, 10, 14)
        sv.setSpacing(2)
        self.pages = QStackedWidget()
        self.nav = QButtonGroup(self)
        items = [(tr("Главная"), "home", self._home), (tr("Подтверждение"), "confirm", self._confirm),
                 (tr("Настройки"), "settings", self._settings), (tr("Тест"), "test", self._test),
                 (tr("Логи"), "logs", self._logs),
                 (tr("Личность"), "user", lambda: pages.PersonaPage(self)), (tr("Чаты и люди"), "users", lambda: pages.RulesPage(self)),
                 (tr("Расписание"), "clock", lambda: pages.SchedulePage(self)), (tr("Важное"), "zap", lambda: pages.ImportantPage(self)),
                 (tr("Память"), "book", lambda: pages.MemoryPage(self)), (tr("Расходы"), "chart", lambda: pages.CostsPage(self)),
                 (tr("Промпты"), "sparkles", lambda: pages.PromptsPage(self)), (tr("Система"), "shield", lambda: pages.SystemPage(self)),
                 (tr("Имя и вызов"), "message", lambda: pages2.CallPage(self)),
                 (tr("Вложения"), "link", lambda: pages2.MediaPage(self)),
                 (tr("Пульт и паника"), "power", lambda: pages2.ControlPage(self)),
                 (tr("Обучение"), "thumbs_up", lambda: pages2.LearnPage(self)),
                 (tr("База знаний"), "book", lambda: pages2.KnowledgePage(self)),
                 (tr("Слежение"), "eye", lambda: pages2.WatchPage(self)),
                 (tr("Репетиция"), "test", lambda: pages3.RehearsePage(self)),
                 (tr("Журнал решений"), "logs", lambda: pages3.DecisionsPage(self)),
                 (tr("С телефона"), "link", lambda: pages3.WebPage(self)),
                 (tr("Двойник"), "user", lambda: pages4.TwinPage(self)),
                 (tr("Помощник"), "check", lambda: pages4.HelperPage(self))]
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Поиск настроек  Ctrl+F"))
        self.search.installEventFilter(self)
        sv.addWidget(self.search)
        sv.addSpacing(4)
        self.nav_btns = [NavButton(name, ico) for name, ico, _ in items]
        self.ORDER = (0, 1, 8, None, 5, 13, 6, 7, 14, 9, 17, 16, 22, 23, None, 15, 21, 18, 2, 11, 10, None, 20, 19, 3, 4, 12)     # порядок в меню; номера страниц не меняются
        navw = QWidget()                              # вкладок много: список прокручивается, если окно низкое
        nv = QVBoxLayout(navw)
        nv.setContentsMargins(0, 0, 0, 0)
        nv.setSpacing(2)
        for i in self.ORDER:
            if i is None:
                nv.addSpacing(3)
                nv.addWidget(sep())
                nv.addSpacing(3)
            else:
                self.nav.addButton(self.nav_btns[i], i)
                nv.addWidget(self.nav_btns[i])
        nv.addStretch()
        self.nav_scroll = scroll(navw)
        self.nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.nav_scroll.setStyleSheet("background:transparent;")
        sv.addWidget(self.nav_scroll, 1)
        self.page_w = []
        for i, (name, ico, build) in enumerate(items):
            pw = QWidget()
            pw.setObjectName("content")
            pl = QVBoxLayout(pw)
            pl.setContentsMargins(22, 18, 22, 18)
            self.page_w.append(build())
            pl.addWidget(self.page_w[-1])
            self.pages.addWidget(pw)
        self.nav.idClicked.connect(self.go)
        foot = QHBoxLayout()
        foot.setContentsMargins(6, 0, 0, 0)
        foot.setSpacing(8)
        self.side_dot = Dot(T.text2, 8)
        foot.addWidget(self.side_dot)
        foot.addWidget(lbl(f"{APP_NAME} v{__version__}", "small"))
        foot.addStretch()
        sv.addLayout(foot)
        root.addWidget(side)
        root.addWidget(self.pages, 1)
        for k, fn in [(f"Ctrl+{n}", lambda i=i: self.go(i)) for n, i in enumerate([x for x in self.ORDER if x is not None][:9], 1)] + [
                ("Ctrl+F", self.search.setFocus), ("Ctrl+Shift+A", lambda: self.win.away(60)), ("Ctrl+Shift+M", lambda: self.win.mute(60))]:
            QShortcut(QKeySequence(k), self).activated.connect(fn)
        self.go(0)

    def go(self, i):
        self.nav_btns[i].setChecked(True)
        self.nav_scroll.ensureWidgetVisible(self.nav_btns[i], 0, 40)
        self.pages.setCurrentIndex(i)
        if isinstance(self.page_w[i], pages.Page):
            self.page_w[i].shown()

    def set_badge(self, i, n):
        self.nav_btns[i].badge.set_count(n)

    def flush(self):
        """Дописать несохранённое перед снимком, копией или пересборкой."""
        if self._save_timer.isActive():
            self._save_timer.stop()
            self.save_settings()
        for p in self.page_w:
            if isinstance(p, pages.Page) and p._timer.isActive():
                p._timer.stop()
                p.save()

    def rebuild(self, page):
        QTimer.singleShot(0, lambda: self.win.open_main(rebuild=True, page=page))

    # ---------- поиск по настройкам
    def eventFilter(self, o, e):
        if o is self.search and e.type() == QEvent.FocusIn:
            self._index()
        return super().eventFilter(o, e)

    def _index(self):
        self._found = {}
        for i, b in enumerate(self.nav_btns):
            for w in self.page_w[i].findChildren(QWidget):
                t = w.text() if isinstance(w, (QLabel, QCheckBox)) and not isinstance(w, CountBadge) else ""
                t = " ".join(t.split())
                if i not in (0, 4) and 2 < len(t) < 60 and not w.isHidden():
                    self._found.setdefault(f"{b.t.text()} › {t}", (i, w))
        c = QCompleter(sorted(self._found), self)
        c.setFilterMode(Qt.MatchContains)
        c.setCaseSensitivity(Qt.CaseInsensitive)
        c.setMaxVisibleItems(12)
        c.popup().setMinimumWidth(460)
        c.activated.connect(lambda t: QTimer.singleShot(0, lambda: self.jump(t)))
        self.search.setCompleter(c)

    def jump(self, t):
        hit = self._found.get(t)
        self.search.clear()
        if not hit:
            return
        i, w = hit
        self.go(i)
        try:
            p = w.parent()
            while p and not isinstance(p, QScrollArea):
                p = p.parent()
            if p:
                p.ensureWidgetVisible(w, 0, 120)
            old = w.styleSheet()
            w.setStyleSheet(f"background:{rgba(T.accent, 0.35)}; border-radius:4px;")
            QTimer.singleShot(1500, w, lambda: w.setStyleSheet(old))
        except RuntimeError:
            pass                                        # виджет уже пересоздан

    # ---------------------------------------------------------- Главная
    def _home(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(T.gap)
        top, tl = card(margins=(16, 12, 18, 12))
        row = QHBoxLayout()
        row.setSpacing(12)
        self.switch = Toggle(False, 50, 28)
        self.switch_lbl = lbl(tr("Агент выключен"), "h1")
        self.badge = StatusBadge()
        row.addWidget(self.switch)
        row.addWidget(self.switch_lbl)
        row.addSpacing(6)
        row.addWidget(self.badge)
        row.addStretch()
        self.group_lbl = lbl("", "h3")
        self.model_lbl = lbl("", "h3")
        for title, l in ((tr("Группа:"), self.group_lbl), (tr("Модель:"), self.model_lbl)):
            c = QVBoxLayout()
            c.setSpacing(1)
            c.addWidget(lbl(title, "small"))
            c.addWidget(l)
            row.addSpacing(18)
            row.addLayout(c)
        tl.addLayout(row)
        v.addWidget(top)
        self.switch.toggled.connect(self.on_switch)

        body = QHBoxLayout()
        body.setSpacing(T.gap)
        left = QVBoxLayout()
        left.setSpacing(10)
        left.addWidget(lbl(tr("Лента событий"), "h2"))
        self.feed_box = QWidget()
        self.feed_lay = QVBoxLayout(self.feed_box)
        self.feed_lay.setContentsMargins(0, 0, 6, 0)
        self.feed_lay.setSpacing(8)
        self.feed_empty = empty_state("inbox", tr("Пока событий нет.\nВключите агента — здесь появятся его ответы,\n"
                                               "пропуски и срочные вопросы."))
        self.feed_lay.addWidget(self.feed_empty)
        self.feed_lay.addStretch()
        left.addWidget(scroll(self.feed_box), 1)
        body.addLayout(left, 1)
        right = QVBoxLayout()
        right.setSpacing(10)
        right.addWidget(lbl(tr("Статистика за сегодня"), "h2"))
        self.stat = {}
        for key, name, ico, col in (("replied", tr("Ответов"), "message", T.ok), ("urgent", tr("Срочных"), "zap", T.err),
                                    ("skipped", tr("Пропущенных"), "skip", T.text2)):
            f, l = card(margins=(12, 10, 16, 10))
            r = QHBoxLayout()
            r.setSpacing(12)
            r.addWidget(IconTile(ico, col, 36))
            r.addWidget(lbl(name))
            r.addStretch()
            num = lbl("0", "num")
            r.addWidget(num)
            l.addLayout(r)
            self.stat[key] = num
            right.addWidget(f)
        right.addStretch()
        rw = QWidget()
        rw.setLayout(right)
        rw.setFixedWidth(236)
        body.addWidget(rw)
        v.addLayout(body, 1)
        self.refresh_header()
        return w

    def refresh_header(self):
        self.group_lbl.setText(tr("Все чаты") if self.s.secretary and self.s.all_chats else elide(self.s.group_title or "—", 34))
        self.group_lbl.setToolTip(self.s.group_title)
        self.model_lbl.setText(elide(self.s.cloud_model if self.s.cloud_on else self.s.model, 26))

    def set_state(self, state):
        self.state = state
        self.badge.set_state(state)
        self.side_dot.set_color(STATUS[state][2])
        self.win.tray_state(state)

    @qasync.asyncSlot(bool)
    async def on_switch(self, on):
        await self._apply_switch(on, True)

    async def remote_switch(self, on: bool):
        """/on и /off из Telegram: окно показывает то же. Панику отсюда не снять, /on после паники агент уже отказал."""
        if on and panic.active():
            return
        self.switch.blockSignals(True)
        self.switch.setChecked(on)
        self.switch.blockSignals(False)
        await self._apply_switch(on, False)

    async def _apply_switch(self, on: bool, manual: bool):
        self.switch_lbl.setText(tr("Агент включён") if on else tr("Агент выключен"))
        self.win.tray_sync_switch(on)
        if DEMO:
            self.set_state("ok" if on else "off")
            return
        try:
            if on:
                if manual:
                    panic.clear()                      # пользователь сам включил агента
                else:
                    panic.check()
                if self.s.cloud_on:
                    if not self.agent.cloud.ready():
                        raise RuntimeError(tr("Заполните адрес, ключ и модель облака в настройках"))
                elif not self.agent.ollama.version():
                    raise RuntimeError(tr("Ollama не запущена — запустите её и попробуйте снова"))
                await self.agent.start()
            else:
                await self.agent.stop()
            self.s.enabled = on
            self.s.save()
        except Exception as e:
            self.agent.log(tr("не удалось включить агента: {e}").format(e=e), "ERROR")
            self.set_state("error")
            self.switch.blockSignals(True)
            self.switch.setChecked(False)
            self.switch.blockSignals(False)
            self.switch_lbl.setText(tr("Агент выключен"))
            self.win.tray_sync_switch(False)
            self.win.notify(tr("Агент не включился"), str(e), "home")

    def add_event(self, e: dict, notify=True):
        self.feed_empty.hide()
        self.feed_lay.insertWidget(0, EventCard(e, self))
        while self.feed_lay.count() > 203:   # держим ~200 последних карточек
            it = self.feed_lay.itemAt(self.feed_lay.count() - 3)
            if it and it.widget() and it.widget() is not self.feed_empty:
                it.widget().deleteLater()
                self.feed_lay.removeItem(it)
            else:
                break
        if notify and e["kind"] == "urgent" and not e.get("quiet") and self.s.urgent_notify:
            self.win.notify(tr("Срочный вопрос"), f"{e['who']}: «{elide(e.get('quote', ''), 120)}»", "home")

    @qasync.asyncSlot()
    async def reply_self(self, cardw: EventCard, e: dict):
        text = cardw.reply_edit.text().strip()
        if not text:
            return
        cardw.reply_send.setEnabled(False)
        cardw.reply_err.hide()
        try:
            await self.agent.reply_self(e["chat_id"], e["msg_id"], text)
            cardw.reply_edit.setEnabled(False)
            cardw.reply_send.setText(tr("Отправлено"))
        except Exception as ex:
            cardw.reply_err.setText(tr("Не отправилось: {e}").format(e=ex))
            cardw.reply_err.show()
            cardw.reply_send.setEnabled(True)

    def set_stats(self, st: dict):
        for k, num in self.stat.items():
            num.setText(str(st.get(k, 0)))

    # ---------------------------------------------------------- Подтверждение
    def _confirm(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(T.gap)
        head = QHBoxLayout()
        head.addLayout(page_header(tr("Режим подтверждения"), tr("Новые ответы требуют вашего подтверждения")))
        head.addStretch()
        seg = QFrame()
        seg.setStyleSheet(f"QFrame {{ background:{T.surface}; border:1px solid {T.border}; border-radius:8px; }}")
        sl = QHBoxLayout(seg)
        sl.setContentsMargins(3, 3, 3, 3)
        sl.setSpacing(2)
        self.seg_auto = btn(tr("Отвечать сам"), "seg")
        self.seg_ask = btn(tr("Спрашивать меня"), "seg")
        grp = QButtonGroup(w)
        for b in (self.seg_auto, self.seg_ask):
            b.setCheckable(True)
            b.setMinimumWidth(b.fontMetrics().horizontalAdvance(b.text()) + 44)  # жирный активный текст не обрезается
            grp.addButton(b)
            sl.addWidget(b)
        (self.seg_ask if self.s.confirm_mode else self.seg_auto).setChecked(True)
        self.seg_ask.toggled.connect(self.on_mode)
        head.addWidget(seg, 0, Qt.AlignTop)
        v.addLayout(head)
        self.drafts_title = lbl(tr("Черновики ответов (0)"), "h2")
        r = QHBoxLayout()
        r.addWidget(self.drafts_title)
        r.addStretch()
        self.b_reject = btn(tr("Отклонить все"), None, "x", T.text, 14)
        self.b_reject.clicked.connect(self.reject_all)
        self.b_reject.hide()
        r.addWidget(self.b_reject)
        v.addLayout(r)
        self.drafts_box = QWidget()
        self.drafts_lay = QVBoxLayout(self.drafts_box)
        self.drafts_lay.setContentsMargins(0, 0, 6, 0)
        self.drafts_lay.setSpacing(10)
        self.drafts_empty = empty_state("confirm", tr("Черновиков нет.\nВ режиме «Спрашивать меня» новые ответы "
                                                    "сначала появятся здесь."))
        self.drafts_lay.addWidget(self.drafts_empty)
        self.drafts_lay.addStretch()
        self.drafts_scroll = scroll(self.drafts_box)
        self.drafts_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        v.addWidget(self.drafts_scroll, 1)
        self.auto_box = QWidget()
        self.auto_lay = QVBoxLayout(self.auto_box)
        self.auto_lay.setContentsMargins(0, 0, 6, 0)
        self.auto_lay.setSpacing(4)
        v.addWidget(self.auto_box)
        self.fill_auto()
        self.draft_cards: dict[int, DraftCard] = {}
        return w

    def on_mode(self, ask):
        self.s.confirm_mode = ask
        self.s.save()
        self.agent.log(tr("режим: ") + (tr("спрашивать меня") if ask else tr("отвечать сам")))

    def add_auto(self, d: dict):
        f = self.agent.f
        f["auto_ok"].append({"chat_id": d["chat_id"], "quote": d["quote"], "who": d["sender"], "ts": time.time()})
        if not DEMO:
            f.save()
        self.agent.log(tr("новое правило «одобрять похожие»"))
        self.fill_auto()

    def fill_auto(self):
        pages.clear(self.auto_lay)
        rules = self.agent.f["auto_ok"]
        self.auto_box.setVisible(bool(rules))
        if not rules:
            return
        self.auto_lay.addWidget(lbl(tr("Одобряются сами ({n}), не больше {m} в день").format(
            n=len(rules), m=self.agent.f["queue"]["auto_day"]), "h3"))
        for r in rules[-5:]:
            h = QHBoxLayout()
            h.addWidget(lbl(f"«{elide(r['quote'], 70)}»", "muted"), 1)
            x = btn("", "ghost", "trash", T.err, 14)
            x.setToolTip(tr("Удалить правило"))
            x.clicked.connect(lambda _=0, r=r: self.drop_auto(r))
            h.addWidget(x)
            self.auto_lay.addLayout(h)

    def drop_auto(self, r):
        self.agent.f["auto_ok"].remove(r)
        self.agent.f.save()
        QTimer.singleShot(0, self.fill_auto)

    def reject_all(self):
        if self.draft_cards and QMessageBox.question(self, APP_NAME, tr("Отклонить все черновики ({n})?").format(
                n=len(self.draft_cards))) == QMessageBox.Yes:
            for c in list(self.draft_cards.values()):
                if not c._sending:
                    c.skip()

    def _drafts_changed(self):
        n = len(self.draft_cards)
        self.drafts_title.setText(tr("Черновики ответов ({n})").format(n=n))
        self.nav_btns[1].badge.set_count(n)
        self.drafts_empty.setVisible(n == 0)
        self.b_reject.setVisible(n > 1)

    def add_draft(self, d: dict, notify=True):
        c = DraftCard(d, self)
        self.draft_cards[d["id"]] = c
        self.drafts_lay.insertWidget(0, c)
        self._drafts_changed()
        if notify:
            self.win.notify(tr("Новый ответ готов"), f"{d['sender']}: «{elide(d['quote'], 110)}»",
                            ("draft", d["id"]))

    def remove_draft(self, c: DraftCard):
        self.draft_cards.pop(c.d["id"], None)
        c.deleteLater()
        self._drafts_changed()

    def show_draft(self, draft_id):
        self.go(1)
        c = self.draft_cards.get(draft_id)
        if c:
            QTimer.singleShot(50, lambda: self.drafts_scroll.ensureWidgetVisible(c))
            c.edit.setFocus()

    # ---------------------------------------------------------- Настройки
    def _settings(self):
        inner = QWidget()
        outer = QVBoxLayout(inner)
        outer.setContentsMargins(0, 0, 10, 0)
        outer.setSpacing(T.gap)
        hr = QHBoxLayout()
        hr.addLayout(page_header(tr("Настройки")))
        hr.addStretch()
        self.saved_lbl = lbl("", "small")
        hr.addWidget(self.saved_lbl, 0, Qt.AlignBottom)
        outer.addLayout(hr)
        s = self.s

        def section(parent: QVBoxLayout, title):
            parent.addSpacing(6)
            parent.addWidget(lbl(title, "h3"))

        panel, v = card(margins=(18, 14, 18, 18), spacing=8)
        section(v, tr("Общие"))
        r = QHBoxLayout()
        r.setSpacing(12)
        l = lbl(tr("Подпись к ответам"))
        l.setFixedWidth(150)
        r.addWidget(l)
        self.f_sig = QLineEdit(s.signature)
        self.f_sig.setPlaceholderText(tr("без подписи"))
        r.addWidget(self.f_sig, 1)
        v.addLayout(r)
        r = QHBoxLayout()
        r.setSpacing(12)
        l = lbl(tr("Язык"))
        l.setFixedWidth(150)
        r.addWidget(l)
        r.addWidget(lang_combo(self.s.language, self.win.apply_language), 1)
        v.addLayout(r)
        section(v, tr("Стиль общения"))
        self.f_style = QPlainTextEdit(s.style)
        self.f_style.setFixedHeight(78)
        v.addWidget(self.f_style)
        section(v, tr("Запреты"))
        self.f_bans = QPlainTextEdit(s.bans)
        self.f_bans.setFixedHeight(66)
        v.addWidget(self.f_bans)
        section(v, tr("Обо мне"))
        self.f_about = QPlainTextEdit(s.about)
        self.f_about.setFixedHeight(78)
        self.f_about.setPlaceholderText(tr("Например: делаю мод для Minecraft, сроков не называю; играю в Баротравму"))
        v.addWidget(self.f_about)
        v.addWidget(lbl(tr("Только то, что агенту можно рассказывать. В режиме облака этот текст уходит на сервер."),
                        "small", wrap=True))
        section(v, tr("Где отвечать"))
        self.f_where = ComboBox()
        self.f_where.addItems([tr("Только выбранная группа"), tr("Выбранная группа, личка и все группы")])
        self.f_where.setCurrentIndex(1 if s.all_chats else 0)
        v.addWidget(self.f_where)
        section(v, tr("На что отвечать"))
        self.f_tag = CheckBox(tr("Когда тегают (@)"), s.on_tag)
        self.f_reply = CheckBox(tr("Когда отвечают на моё сообщение"), s.on_reply)
        self.f_all = CheckBox(tr("На все сообщения"), s.on_all)
        for cb in (self.f_tag, self.f_reply, self.f_all):
            v.addWidget(cb)

        def slider(parent, title, lo, hi, val, suffix=""):
            section(parent, title)
            r = QHBoxLayout()
            r.setSpacing(14)
            sl = QSlider(Qt.Horizontal)
            sl.setRange(lo, hi)
            sl.setValue(val)
            num = QLabel(f"{val}{suffix}")
            num.setFixedSize(58, 30)
            num.setAlignment(Qt.AlignCenter)
            num.setStyleSheet(f"background:{T.surface}; border:1px solid {T.border}; border-radius:8px;")
            sl.valueChanged.connect(lambda x: num.setText(f"{x}{suffix}"))
            r.addWidget(sl, 1)
            r.addWidget(num)
            parent.addLayout(r)
            return sl

        self.f_ctx = slider(v, tr("Сколько сообщений читать перед ответом"), 5, 30, s.context_messages)
        outer.addWidget(panel)

        # дополнительные настройки (нет на макете) — тем же стилем
        panel2, v2 = card(margins=(18, 14, 18, 18), spacing=8)
        self.f_deb = slider(v2, tr("Ждать, пока допишут"), 5, 60, s.debounce_sec, tr(" с"))
        section(v2, tr("Анти-перепалка"))
        r = QHBoxLayout()
        r.setSpacing(8)
        self.f_spat = QSpinBox()
        self.f_spat.setRange(1, 10)
        self.f_spat.setValue(s.spat_limit)
        self.f_pause = QSpinBox()
        self.f_pause.setRange(1, 240)
        self.f_pause.setValue(s.spat_pause_min)
        r.addWidget(lbl(tr("После")))
        r.addWidget(self.f_spat)
        r.addWidget(lbl(tr("ответов одному человеку за 10 минут молчать")))
        r.addWidget(self.f_pause)
        r.addWidget(lbl(tr("мин")))
        r.addStretch()
        v2.addLayout(r)
        section(v2, tr("Срочные вопросы"))
        self.f_saved = CheckBox(tr("Присылать в «Избранное»"), s.urgent_to_saved)
        self.f_notify = CheckBox(tr("Показывать уведомление Windows"), s.urgent_notify)
        v2.addWidget(self.f_saved)
        v2.addWidget(self.f_notify)
        section(v2, tr("Самообучение"))
        self.f_learn = CheckBox(tr("Учиться на моих сообщениях в группе"), s.learn_enabled)
        v2.addWidget(self.f_learn)
        v2.addWidget(lbl(tr("Агент изучает, как вы сами отвечали людям, и подставляет похожие примеры "
                            "перед каждым ответом. Ответы агента не учитываются. Работает только с Ollama."), "small", wrap=True))
        r = QHBoxLayout()
        self.learn_lbl = lbl("", "muted")
        self.learn_btn = btn(tr("Обновить сейчас"), None, "refresh", T.text, 15)
        self.learn_btn.clicked.connect(self.on_learn)
        r.addWidget(self.learn_lbl, 1)
        r.addWidget(self.learn_btn)
        v2.addLayout(r)
        self.update_learn({"state": "running" if self.agent.learning else "done",
                           "count": len(self.agent.style.pairs), "updated": self.agent.style.updated})
        section(v2, tr("Нейросеть"))
        r = QHBoxLayout()
        r.setSpacing(12)
        l = lbl(tr("Чем отвечать"))
        l.setFixedWidth(150)
        r.addWidget(l)
        self.f_engine = ComboBox()
        self.f_engine.addItems([tr("Ollama (на этом ПК)"), tr("Облако (API)")])
        self.f_engine.setCurrentIndex(1 if s.cloud_on else 0)
        r.addWidget(self.f_engine, 1)
        v2.addLayout(r)
        self.box_ollama = QWidget()
        r = QHBoxLayout(self.box_ollama)
        r.setContentsMargins(0, 0, 0, 0)
        r.setSpacing(12)
        l = lbl(tr("Модель Ollama"))
        l.setFixedWidth(150)
        r.addWidget(l)
        self.f_model = ComboBox()
        models = sorted(set(self.agent.ollama.models() + ["qwen3.5:4b", "qwen2.5:7b", "qwen2.5:3b", s.model]))
        self.f_model.addItems(models)
        self.f_model.setCurrentText(s.model)
        r.addWidget(self.f_model, 1)
        v2.addWidget(self.box_ollama)
        self.box_cloud = QWidget()
        cv = QVBoxLayout(self.box_cloud)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(8)
        cv.addWidget(lbl(tr("Облако отвечает в выбранной группе, когда тегнули или ответили: переписка группы уходит на "
                            "этот сервер (имена авторов скрыты). Личные чаты и другие группы туда не попадают, "
                            "там важное ищется только по словам (деньги, встречи)."), "small", wrap=True))
        self.f_curl = Field("https://…/v1")
        self.f_ckey = Field("", password=True)
        for title, f, val in ((tr("Адрес API"), self.f_curl, s.cloud_url), (tr("Ключ API"), self.f_ckey, s.cloud_key),
                              ):
            r = QHBoxLayout()
            r.setSpacing(12)
            l = lbl(title)
            l.setFixedWidth(150)
            r.addWidget(l)
            f.set_text(val)
            r.addWidget(f, 1)
            cv.addLayout(r)
        r = QHBoxLayout()
        r.setSpacing(12)
        l = lbl(tr("Модель в облаке"))
        l.setFixedWidth(150)
        r.addWidget(l)
        self.f_cmodel = ComboBox()
        self.f_cmodel.setMaxVisibleItems(14)
        self._fill_cloud_models([], s.cloud_model)
        self.f_cmodel_own = Field(tr("Название модели"))
        self.f_cmodel_own.hide()
        self.cmodels_btn = btn(tr("Загрузить список"), None, "download", T.text, 15)
        self.cmodels_btn.clicked.connect(self.on_cloud_models)
        r.addWidget(self.f_cmodel, 1)
        r.addWidget(self.f_cmodel_own, 1)
        r.addWidget(self.cmodels_btn)
        cv.addLayout(r)
        self.f_cmodel.currentIndexChanged.connect(lambda *_: self.f_cmodel_own.setVisible(self._cloud_own()))
        r = QHBoxLayout()
        self.cloud_lbl = lbl("", "muted", wrap=True)
        self.cloud_btn = btn(tr("Проверить облако"), None, "refresh", T.text, 15)
        self.cloud_btn.clicked.connect(self.on_cloud_check)
        r.addWidget(self.cloud_lbl, 1)
        r.addWidget(self.cloud_btn)
        cv.addLayout(r)
        r = QHBoxLayout()
        r.setSpacing(8)
        self.f_daylim = QSpinBox()
        self.f_daylim.setRange(1, 100000)
        self.f_daylim.setValue(s.cloud_day_limit)
        self.usage_lbl = lbl("", "muted")
        r.addWidget(lbl(tr("Запросов в день не больше")))
        r.addWidget(self.f_daylim)
        r.addStretch()
        r.addWidget(self.usage_lbl)
        cv.addLayout(r)

        def usage():
            n, tok = self.agent.cloud.usage()
            self.usage_lbl.setText(tr("Сегодня: {n} запросов, {t} тыс. токенов").format(n=n, t=f"{tok / 1000:.1f}"))
        usage()
        self._usage_timer = QTimer(self)
        self._usage_timer.timeout.connect(usage)
        self._usage_timer.start(3000)
        self.f_fallback = CheckBox(tr("Если кончился лимит или баланс, отвечает Ollama"), s.cloud_fallback)
        cv.addWidget(self.f_fallback)
        v2.addWidget(self.box_cloud)

        def engine(*_):
            on = self.f_engine.currentIndex() == 1
            self.box_cloud.setVisible(on)
            self.box_ollama.setVisible(not on or self.f_fallback.isChecked())
        engine()
        self.f_engine.currentIndexChanged.connect(engine)
        self.f_fallback.toggled.connect(engine)
        section(v2, tr("Аккаунт"))
        r = QHBoxLayout()
        r.addWidget(lbl(tr("Группа: {g}").format(g=elide(s.group_title or "—", 40)), "muted"))
        r.addStretch()
        lo = btn(tr("Выйти из аккаунта Telegram"), None, "logout", T.err, 15)
        lo.setStyleSheet(f"color:{T.err};")
        lo.clicked.connect(self.on_logout)
        r.addWidget(lo)
        v2.addLayout(r)
        outer.addWidget(panel2)
        outer.addStretch()

        for w_, tip in ((self.f_sig, tr("Дописывается к каждому ответу агента. По ней друзья видят, что пишет программа")),
                        (self.f_style, tr("Главное описание тона. Характер и вкусы: вкладка «Личность»")),
                        (self.f_ctx, tr("Больше сообщений: понятнее контекст, но дороже запрос")),
                        (self.f_deb, tr("Сколько ждать после последнего сообщения человека, прежде чем отвечать")),
                        (self.f_all, tr("Отвечать на всё подряд в выбранной группе. Быстро тратит запросы")),
                        (self.f_daylim, tr("После лимита отвечает Qwen, если это разрешено ниже")),
                        (self.f_spat, tr("Чтобы агент не спорил с одним человеком без конца"))):
            w_.setToolTip(tip)
        # автосохранение
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(500)
        self._save_timer.timeout.connect(self.save_settings)
        kick = lambda *_: self._save_timer.start()
        self.f_sig.textChanged.connect(kick)
        self.f_style.textChanged.connect(kick)
        self.f_bans.textChanged.connect(kick)
        self.f_about.textChanged.connect(kick)
        self.f_where.currentIndexChanged.connect(kick)
        self.f_daylim.valueChanged.connect(kick)
        for cb in (self.f_tag, self.f_reply, self.f_all, self.f_saved, self.f_notify, self.f_learn, self.f_fallback):
            cb.toggled.connect(kick)
        for sl in (self.f_ctx, self.f_deb):
            sl.valueChanged.connect(kick)
        self.f_spat.valueChanged.connect(kick)
        self.f_pause.valueChanged.connect(kick)
        self.f_model.currentTextChanged.connect(kick)
        for f in (self.f_curl, self.f_ckey, self.f_cmodel_own):
            f.changed.connect(kick)
        self.f_cmodel.currentIndexChanged.connect(kick)
        self.f_engine.currentIndexChanged.connect(kick)
        return scroll(inner)

    CLOUD_MODELS = ["claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5", "gpt-6-luna", "gpt-6-sol"]

    def _cloud_own(self) -> bool:
        return self.f_cmodel.currentIndex() == self.f_cmodel.count() - 1

    def _fill_cloud_models(self, found: list[str], current: str):
        """found — что вернул сервис; пусто — популярные. Последний пункт: ввести вручную."""
        items = list(dict.fromkeys(([current] if current else []) + (found or self.CLOUD_MODELS)))
        self.f_cmodel.blockSignals(True)
        self.f_cmodel.clear()
        self.f_cmodel.addItems(items + [tr("Другая…")])
        self.f_cmodel.setCurrentIndex(0)
        self.f_cmodel.blockSignals(False)

    @qasync.asyncSlot()
    async def on_cloud_models(self):
        self.save_settings()
        self.cmodels_btn.setEnabled(False)
        self.cloud_lbl.setText(tr("Загружаю список…"))
        try:
            found = await asyncio.to_thread(self.agent.cloud.models)
            if found:
                self._fill_cloud_models(found, self.s.cloud_model)
                self.f_cmodel_own.hide()
            self.cloud_lbl.setText((tr("Моделей в списке: {n}").format(n=len(found)) +
                                    ("" if self.s.cloud_model in found else tr(" · выбранной среди них нет")))
                                   if found else tr("Сервис не отдал список, выберите из популярных"))
        except Exception as e:
            self.cloud_lbl.setText(tr("Не получилось: {e}").format(e=e))
        finally:
            self.cmodels_btn.setEnabled(True)

    @qasync.asyncSlot()
    async def on_cloud_check(self):
        self.save_settings()
        self.cloud_btn.setEnabled(False)
        self.cloud_lbl.setText(tr("Проверяю…"))
        try:
            t = time.time()
            self.agent.cloud._blocked = 0          # пополнили баланс: пробуем сразу
            ans = await asyncio.to_thread(self.agent.cloud.chat, "Ответь одним словом по-русски.", "привет")
            self.cloud_lbl.setText(tr("Работает ✓ {t} с: {a}").format(t=f"{time.time() - t:.1f}", a=elide(ans, 60))
                                   if ans else tr("Пустой ответ"))
        except Exception as e:
            self.cloud_lbl.setText(tr("Не получилось: {e}").format(e=e))
        finally:
            self.cloud_btn.setEnabled(True)

    def update_learn(self, d: dict):
        if d.get("state") == "running":
            self.learn_lbl.setText(tr("Изучаю ваши сообщения…"))
            self.learn_btn.setEnabled(False)
            return
        self.learn_btn.setEnabled(True)
        n, upd = d.get("count", 0), d.get("updated", 0)
        if not upd:
            self.learn_lbl.setText(tr("Ещё не обучался. Нажмите «Обновить сейчас» после входа в Telegram."))
        else:
            self.learn_lbl.setText(tr("Изучено ответов: {n} · обновлено {t}").format(
                n=n, t=time.strftime("%d.%m %H:%M", time.localtime(upd))))

    @qasync.asyncSlot()
    async def on_learn(self):
        try:
            if not await self.agent.connect():
                raise RuntimeError(tr("Telegram не авторизован"))
            await self.agent.learn_style()
        except Exception as e:
            self.learn_lbl.setText(tr("Не получилось: {e}").format(e=e))
            self.learn_btn.setEnabled(True)

    def save_settings(self):
        s = self.s
        s.learn_enabled = self.f_learn.isChecked()
        s.signature = self.f_sig.text().strip()
        s.about = self.f_about.toPlainText().strip()
        s.all_chats = self.f_where.currentIndex() == 1
        s.cloud_day_limit = self.f_daylim.value()
        s.style = self.f_style.toPlainText().strip()
        s.bans = self.f_bans.toPlainText().strip()
        s.on_tag, s.on_reply, s.on_all = self.f_tag.isChecked(), self.f_reply.isChecked(), self.f_all.isChecked()
        s.context_messages = self.f_ctx.value()
        s.debounce_sec = self.f_deb.value()
        s.spat_limit = self.f_spat.value()
        s.spat_pause_min = self.f_pause.value()
        s.urgent_to_saved = self.f_saved.isChecked()
        s.urgent_notify = self.f_notify.isChecked()
        s.model = self.f_model.currentText()
        s.cloud_fallback = self.f_fallback.isChecked()
        s.cloud_on = self.f_engine.currentIndex() == 1
        s.cloud_url, s.cloud_key = self.f_curl.text(), self.f_ckey.text()
        s.cloud_model = (self.f_cmodel_own.text() if self._cloud_own() else self.f_cmodel.currentText()) or s.cloud_model
        if not DEMO:
            s.save()
        self.refresh_header()
        self.saved_lbl.setText(tr("Сохранено ✓ ") + time.strftime("%H:%M:%S"))

    @qasync.asyncSlot()
    async def on_logout(self):
        if not await pages.ask_a(self, tr("Выйти из аккаунта Telegram? Придётся заново пройти "
                                         "настройку.")):
            return
        await self.agent.logout()
        self.s.setup_done = False
        self.s.enabled = False
        self.s.save()
        self.win.open_wizard()

    # ---------------------------------------------------------- Тест
    def _test(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        v.addLayout(page_header(tr("Тест ответа"), tr("Проверь, как агент ответит в заданной ситуации")))
        self.t_in = QPlainTextEdit()
        self.t_in.setPlaceholderText(tr("@user1: когда будет обнова?\n@user2: ты опять пропал(\n"
                                     "@user1: ну хоть примерно скажи"))
        v.addWidget(self.t_in, 1)
        self.t_btn = btn(tr("Что бы ответил агент?"), "primary", "sparkles", "white", 16)
        self.t_btn.setMinimumHeight(42)
        v.addWidget(self.t_btn)
        v.addSpacing(4)
        v.addWidget(lbl(tr("Ответ модели:"), "h3"))
        out, ol = card("tile", (14, 10, 8, 10))
        out.setMinimumHeight(86)
        h = QHBoxLayout()
        self.t_out = lbl(tr("Здесь появится ответ агента. В Telegram ничего не отправляется."), "muted", wrap=True)
        self.t_out.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.t_copy = btn("", "ghost", "copy", T.text2, 16)
        self.t_copy.setToolTip(tr("Копировать ответ"))
        self.t_copy.setEnabled(False)
        h.addWidget(self.t_out, 1)
        h.addWidget(self.t_copy, 0, Qt.AlignTop)
        ol.addLayout(h)
        self.t_edit = QLineEdit()          # исправление ответа перед лайком
        self.t_edit.hide()
        ol.addWidget(self.t_edit)
        ol.addStretch()
        v.addWidget(out)
        # --- оценка ответа: обучение лайками и дизлайками
        rr = QHBoxLayout()
        rr.setSpacing(8)
        self.t_like = btn(tr("Нравится"), "success", "thumbs_up", "white", 15)
        self.t_dislike = btn(tr("Не нравится — другой вариант"), None, "thumbs_down", T.err, 15)
        self.t_fix = btn(tr("Исправить"), None, "pencil", T.text, 15)
        for b in (self.t_like, self.t_dislike, self.t_fix):
            b.setEnabled(False)
            rr.addWidget(b)
        rr.addStretch()
        v.addLayout(rr)
        mr = QHBoxLayout()
        self.t_rate_info = lbl("", "small", wrap=True)
        self.t_mem = lbl("", "small")
        clr = btn(tr("Очистить память оценок"), "link", "trash", T.text2, 13)
        clr.setStyleSheet(f"color:{T.text2}; font-size:12px;")
        clr.clicked.connect(self.on_clear_feedback)
        mr.addWidget(self.t_rate_info, 1)
        mr.addWidget(self.t_mem)
        mr.addSpacing(10)
        mr.addWidget(clr)
        v.addLayout(mr)
        self._t_conv, self._t_ans, self._t_avoid = "", "", []
        self._update_mem()
        self.t_btn.clicked.connect(self.on_test)
        self.t_like.clicked.connect(self.on_like)
        self.t_dislike.clicked.connect(self.on_dislike)
        self.t_fix.clicked.connect(self.on_fix)
        self.t_copy.clicked.connect(lambda: (QGuiApplication.clipboard().setText(self.t_out.text()),
                                             self.t_copy.setToolTip(tr("Скопировано"))))
        return w

    def _t_state(self, text, role, copy=False):
        self.t_out.setText(text)
        self.t_out.setProperty("role", role)
        repolish(self.t_out)
        self.t_copy.setEnabled(copy)

    def _update_mem(self):
        fb = self.agent.feedback
        self.t_mem.setText(tr("В памяти: 👍 {g} · 👎 {b}").format(g=len(fb.good), b=len(fb.bad)))

    def _rating_enabled(self, on):
        for b in (self.t_like, self.t_dislike, self.t_fix):
            b.setEnabled(on)

    async def _generate(self, regen=False):
        self._rating_enabled(False)
        self.t_edit.hide()
        self.t_like.setText(" " + tr("Нравится"))
        self.t_btn.setEnabled(False)
        self.t_btn.setText(" " + tr("Генерирую ответ…"))
        self._t_state(tr("Думаю…"), "muted")
        try:
            ans = await self.agent.test(self._t_conv, self._t_avoid if regen else None)
            self._t_ans = ""
            if ans.upper().startswith("СРОЧНО"):
                self._t_state(tr("⚡ Агент счёл это срочным: в чат бы не ответил, а прислал вам уведомление."), None)
            elif not ans or ans.upper().startswith("SKIP"):
                self._t_state(tr("Агент решил, что отвечать нечего."), "muted")
            else:
                self._t_ans = ans
                self._t_state(f"{ans} {self.s.signature}".strip(), None, copy=True)
                self._rating_enabled(True)
        except Exception as e:
            self._t_state((tr("Ошибка: {e}") if self.s.cloud_on else tr("Ошибка: {e}. Проверьте, что Ollama запущена и модель скачана.")).format(e=e), "error")
        finally:
            self.t_btn.setEnabled(True)
            self.t_btn.setText(" " + tr("Что бы ответил агент?"))

    @qasync.asyncSlot()
    async def on_test(self):
        conv = self.t_in.toPlainText().strip()
        if not conv:
            self._t_state(tr("Вставьте пример переписки в поле выше."), "error")
            return
        self._t_conv, self._t_avoid = conv, []
        self.t_rate_info.setText("")
        await self._generate()

    def on_like(self):
        ans = self.t_edit.text().strip() if self.t_edit.isVisible() else self._t_ans
        if not ans:
            return
        self.agent.rate(self._t_conv, ans, True)
        if self.t_edit.isVisible():
            self.t_edit.hide()
            self._t_state(f"{ans} {self.s.signature}".strip(), None, copy=True)
        self._rating_enabled(False)
        self.t_rate_info.setText(tr("Запомнил как хороший ответ ✓ Теперь агент будет отвечать похоже."))
        self._update_mem()

    @qasync.asyncSlot()
    async def on_dislike(self):
        if not self._t_ans:
            return
        self.agent.rate(self._t_conv, self._t_ans, False)
        self._t_avoid.append(self._t_ans)
        self._update_mem()
        self.t_rate_info.setText(tr("Запомнил как плохой ответ. Генерирую другой вариант (попытка {n})…")
                                 .format(n=len(self._t_avoid) + 1))
        await self._generate(regen=True)
        if self._t_ans:
            self.t_rate_info.setText(tr("Новый вариант (попытка {n}). Оцените его.").format(n=len(self._t_avoid) + 1))

    def on_fix(self):
        self.t_edit.setText(self._t_ans)
        self.t_edit.show()
        self.t_edit.setFocus()
        self.t_edit.selectAll()
        self.t_like.setText(" " + tr("Сохранить как хороший"))
        self.t_rate_info.setText(tr("Напишите, как надо было ответить, и нажмите «Сохранить как хороший»."))

    def on_clear_feedback(self):
        if QMessageBox.question(self, APP_NAME, tr("Удалить все лайки и дизлайки из памяти агента?")) \
                != QMessageBox.Yes:
            return
        self.agent.feedback.clear()
        self._update_mem()
        self.t_rate_info.setText(tr("Память оценок очищена."))

    # ---------------------------------------------------------- Логи
    def _logs(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        head = QHBoxLayout()
        head.addLayout(page_header(tr("Логи"), tr("Без паролей, кодов и ключей")))
        head.addStretch()
        self.log_filter = ComboBox()
        self.log_filter.addItems([tr("Все уровни"), tr("Инфо"), tr("Внимание"), tr("Ошибки")])
        self.log_filter.setFixedWidth(160)
        self.log_filter.currentIndexChanged.connect(self._apply_log_filter)
        copy = btn(tr("Копировать"), None, "copy", T.text, 15)
        copy.clicked.connect(self._copy_logs)
        self.log_find = QLineEdit()
        self.log_find.setPlaceholderText(tr("Поиск"))
        self.log_find.setFixedWidth(150)
        self.log_find.textChanged.connect(self._apply_log_filter)
        self.b_old = btn(tr("Раньше"), None, "clock", T.text, 15)
        self.b_old.setToolTip(tr("Показать записи из файла за прошлые запуски"))
        self.b_old.clicked.connect(self.load_old_logs)
        head.addWidget(self.log_find, 0, Qt.AlignTop)
        head.addWidget(self.b_old, 0, Qt.AlignTop)
        head.addWidget(self.log_filter, 0, Qt.AlignTop)
        head.addWidget(copy, 0, Qt.AlignTop)
        v.addLayout(head)
        panel, pl = card(margins=(4, 6, 4, 6), spacing=0)
        self.log_box = QWidget()
        self.log_lay = QVBoxLayout(self.log_box)
        self.log_lay.setContentsMargins(0, 0, 0, 0)
        self.log_lay.setSpacing(0)
        self.log_empty = empty_state("logs", tr("Логов пока нет"))
        self.log_lay.addWidget(self.log_empty)
        self.log_lay.addStretch()
        self.log_scroll = scroll(self.log_box)
        pl.addWidget(self.log_scroll)
        v.addWidget(panel, 1)
        self.log_rows: list[LogRow] = []
        return w

    def _log_visible(self, r):
        f, q = self.log_filter.currentIndex(), self.log_find.text().strip().lower()
        return (f == 0 or {1: "INFO", 2: "WARN", 3: "ERROR"}[f] == r.level) and q in r.line.lower()

    def load_old_logs(self):
        """Последние записи из файла, которых нет на экране."""
        from agent_core import LOG_FILE
        try:
            lines = LOG_FILE.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            lines = []
        rows = [m.groups() for m in (re.match(r"\d{4}-(\d\d)-(\d\d) (\d\d:\d\d):\d\d (INFO|WARN|ERROR): (.*)", x) for x in lines) if m]
        rows = rows[:len(rows) - min(len(self.log_rows), len(rows))][-400:]
        self.b_old.setEnabled(False)
        for k, (mon, day, hm, level, text) in enumerate(rows):
            r = LogRow({"time": f"{day}.{mon} {hm}", "level": level, "text": text})
            r.setVisible(self._log_visible(r))
            self.log_lay.insertWidget(1 + k, r)
            self.log_rows.insert(k, r)
        if rows:
            self.log_empty.hide()

    def add_log(self, d: dict):
        self.log_empty.hide()
        r = LogRow(d)
        r.setVisible(self._log_visible(r))
        self.log_lay.insertWidget(self.log_lay.count() - 1, r)
        self.log_rows.append(r)
        if len(self.log_rows) > 1000:
            old = self.log_rows.pop(0)
            old.deleteLater()
        sb = self.log_scroll.verticalScrollBar()
        QTimer.singleShot(0, lambda: sb.setValue(sb.maximum()))

    def _apply_log_filter(self, *_):
        for r in self.log_rows:
            r.setVisible(self._log_visible(r))

    def _copy_logs(self):
        QGuiApplication.clipboard().setText("\n".join(r.line for r in self.log_rows if r.isVisible()))


# ================================================================ окно, трей

class Window(QWidget):
    MAIN_SIZE, MAIN_MIN = QSize(1155, 700), QSize(1040, 600)       # ≈1.65:1
    WIZ_SIZE, WIZ_MIN = QSize(608, 450), QSize(560, 415)          # ≈1.35:1

    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(logo_icon())
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint | Qt.WindowMinMaxButtonsHint)
        self.setObjectName("root")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setStyleSheet(f"QWidget#root {{ background:{T.bg}; border:1px solid {T.border}; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(1, 1, 1, 1)
        lay.setSpacing(0)
        self.title = TitleBar(self, APP_NAME)
        lay.addWidget(self.title)
        self.body = QStackedWidget()
        lay.addWidget(self.body, 1)
        self.resizer = EdgeResizer(self)
        QApplication.instance().installEventFilter(self.resizer)
        self.setMouseTracking(True)

        self.s = Settings() if DEMO else Settings.load()
        if DEMO and "--en" in sys.argv:
            self.s.language = "en"
        set_lang(self.s.language)
        self.history: list[tuple[str, dict]] = []   # для пересборки интерфейса при смене языка
        self.agent = Agent(self.s, self.on_agent_event)
        self.main: Main | None = None
        self._quitting = False
        self._notify_target = None
        self._hidden_hint_shown = False
        self._backup_day = ""
        self._build_tray()

        if self.s.setup_done or DEMO:
            self.open_main()
        else:
            self.open_wizard()

        self.timer = QTimer(self)
        self.timer.setInterval(30_000)
        self.timer.timeout.connect(self._tick)
        self.timer.start()

    # ---------- экраны
    def _set_body(self, w, size, minsize):
        while self.body.count():
            old = self.body.widget(0)
            self.body.removeWidget(old)
            old.deleteLater()
        self.body.addWidget(w)
        self.setMinimumSize(minsize)
        if not self.isMaximized():
            self.resize(size)
            scr = self.screen().availableGeometry()
            self.move(scr.center() - self.rect().center())

    def open_wizard(self):
        self.main = None
        wiz = Wizard(self.agent, self.s)
        wiz.finished.connect(self.open_main)
        wiz.cancelled.connect(self.really_quit)
        self._set_body(wiz, self.WIZ_SIZE, self.WIZ_MIN)

    def open_main(self, rebuild=False, page=0):
        state = self.main.state if (rebuild and self.main) else "off"
        self.main = Main(self.agent, self.s, self)
        self._set_body(self.main, self.MAIN_SIZE, self.MAIN_MIN)
        self.main.set_stats(vars(self.agent.stats))
        if rebuild:
            # восстанавливаем ленту, логи и черновики после смены языка
            for kind, data in self.history:
                if kind == "event":
                    self.main.add_event(data, notify=False)
                elif kind == "log":
                    self.main.add_log(data)
            for d in self.agent.drafts.values():
                self.main.add_draft(vars(d), notify=False)
            on = self.agent.running or (DEMO and state != "off")
            self.main.switch.blockSignals(True)
            self.main.switch.setChecked(on)
            self.main.switch.blockSignals(False)
            self.main.switch_lbl.setText(tr("Агент включён") if on else tr("Агент выключен"))
            self.tray_sync_switch(on)
            self.main.set_state(state)
            self.main.go(page)
            return
        for d in self.agent.drafts.values():             # черновики с прошлого запуска
            self.main.add_draft(vars(d), notify=False)
        self.main.set_state("off")
        self.agent.log(tr("запуск {app} v{v}").format(app=APP_NAME, v=__version__))
        self.agent.on_remote = self.main.remote_switch
        if self.s.enabled and not DEMO and not panic.active():
            self.main.switch.setChecked(True)
        elif not DEMO and self.agent.f["control"]["remote_on"]:
            asyncio.ensure_future(self._arm_remote())

    async def _arm_remote(self):
        """Ждать моих команд из Telegram при выключенном агенте. Только если вход уже выполнен: логику входа не трогаем."""
        try:
            if await self.agent.arm_remote():
                self.agent.log(tr("жду ваших команд из Telegram (/on с кодом, /status)"))
        except Exception as e:
            self.agent.log(tr("ожидание команд не включилось: {e}").format(e=e), "WARN")

    def apply_language(self, code: str):
        if code == self.s.language:
            return
        self.s.language = code
        if not DEMO:
            self.s.save()
        set_lang(code)
        self.tray.hide()
        self.tray.deleteLater()
        self._build_tray()
        if self.main:
            self.open_main(rebuild=True, page=self.main.pages.currentIndex())
        else:
            self.open_wizard()
        self.agent.log(tr("язык интерфейса: {l}").format(l=dict(LANGS)[code]))

    def changeEvent(self, e):
        super().changeEvent(e)
        if hasattr(self, "title"):
            self.title.sync()

    _last_tick = 0.0
    _watched = False                                       # сторож запущен (main)

    def self_restart(self, why: str):
        """Агент оглох или цикл задач встал: перезапуск всей программы, после подъёма — сообщение мне."""
        self.agent.log(tr("перезапускаю программу: {e}").format(e=why), "ERROR")
        if not getattr(sys, "frozen", False):
            return
        F.save_json(F.APP_DIR / "running.json", {"pid": os.getpid(), "ts": time.time(), "why": why})
        if not self._watched and may_restart(time.time()):
            subprocess.Popen([sys.executable, "--restarted"], close_fds=True)
        os._exit(3)

    def _tick(self):
        self.agent.check_day()
        if self.main and self.main.state == "pause" and not self.agent.any_paused():
            self.main.set_state("ok" if self.agent.running else "off")
        if DEMO or not self.main:
            return
        a, now = self.agent, time.time()
        a.heartbeat()
        if now - self._last_tick > 90 or not a.running:   # сон компьютера или агент выключен: отсчёт заново
            a._watch_ts = now
        self._last_tick = now
        why = a._deaf or ("задачи программы перестали выполняться" if now - a.__dict__.setdefault("_watch_ts", now) > 180 else "")
        if why:
            self.self_restart(why)
            return
        if a.running:
            asyncio.ensure_future(a.watch())
            asyncio.ensure_future(a.tick())
        elif a._standby:                                  # агент выключен, но ждёт моих команд: мои напоминания всё равно приходят
            asyncio.ensure_future(a.owner_tick())
        for i in a.expire_drafts():
            c = self.main.draft_cards.get(i)
            if c:
                self.main.remove_draft(c)
        due = a.inbox.due(now, a.f["important"]["remind_min"])
        if due:
            self.notify(tr("Ждёт вашего ответа: {n}").format(n=len(due)),
                        f"{due[-1].get('who', '')}: «{elide(due[-1].get('quote', ''), 110)}»", ("page", 8))
        if a.summary_due(now):
            self.notify(tr("Сводка за день"), elide(a.summary_text(), 220), ("summary",))
        day = time.strftime("%Y-%m-%d")
        if self._backup_day != day:
            self._backup_day = day
            try:
                F.daily_backup()
                a.journal.trim(a.f["journal"]["days"])
            except OSError as e:
                a.log(tr("копия не сделана: {e}").format(e=e), "WARN")

    def away(self, minutes):
        self.agent.f["schedule"].update(away_until=time.time() + minutes * 60, mute_until=0.0)
        self._quick(tr("я отошёл до ") + time.strftime("%H:%M", time.localtime(time.time() + minutes * 60)))

    def mute(self, minutes):
        self.agent.f["schedule"].update(mute_until=time.time() + minutes * 60, away_until=0.0)
        self._quick(tr("молчу до ") + time.strftime("%H:%M", time.localtime(time.time() + minutes * 60)))

    def reset_quick(self):
        self.agent.f["schedule"].update(mute_until=0.0, away_until=0.0)
        self._quick(tr("обычный режим"))

    def _quick(self, text):
        if not DEMO:
            self.agent.f.save()
        self.agent.log(text)
        if self.main:
            self.main.page_w[7].refresh()
        self.notify(APP_NAME, text[:1].upper() + text[1:], ("page", 7))

    def quit_without_saving(self):
        """После восстановления копии: файлы на диске новее того, что в памяти."""
        if self.main:
            self.main._save_timer.stop()
            for p in self.main.page_w:
                if isinstance(p, pages.Page):
                    p._timer.stop()
        self.really_quit()

    # ---------- события агента
    def on_agent_event(self, kind: str, data: dict):
        m = self.main
        if kind == "status":
            if m:
                m.set_state(data["state"])
            return
        if kind in ("event", "log"):
            self.history.append((kind, data))
            del self.history[:-400]
        if kind == "notice":
            self.notify(data["title"], data["text"], ("page", 10))
            return
        if not m:
            return
        if kind == "draft_gone":
            c = m.draft_cards.get(data["id"])
            if c:
                m.remove_draft(c)
        elif kind == "draft_text":
            c = m.draft_cards.get(data["id"])
            if c and c.edit.isReadOnly():
                c.edit.setText(data["text"])
        elif kind == "draft_tr":
            c = m.draft_cards.get(data["id"])
            if c:
                c.set_tr(data["tr"])
        elif kind == "panic":
            m.switch.blockSignals(True)
            m.switch.setChecked(False)
            m.switch.blockSignals(False)
            m.switch_lbl.setText(tr("Агент выключен"))
            self.tray_sync_switch(False)
            self.notify(tr("Паника: агент выключен"), tr("Черновики сохранены. Включить можно только здесь."), ("page", 15))
        elif kind == "quick":
            m.page_w[7].refresh()
        elif kind == "mode":
            (m.seg_ask if data["ask"] else m.seg_auto).setChecked(True)
        elif kind == "inbox":
            m.page_w[8].fill()
        elif kind == "event":
            m.add_event(data)
        elif kind == "draft":
            m.add_draft(data)
        elif kind == "stats":
            m.set_stats(data)
        elif kind == "log":
            m.add_log(data)
        elif kind == "learn":
            m.update_learn(data)

    # ---------- трей
    def _build_tray(self):
        self.tray = QSystemTrayIcon(logo_icon(), self)
        self.tray.setToolTip(APP_NAME)
        m = QMenu()
        heada = QWidgetAction(m)
        headw = QWidget()
        hl = QHBoxLayout(headw)
        hl.setContentsMargins(10, 6, 10, 6)
        hl.setSpacing(10)
        hi = QLabel()
        hi.setPixmap(logo_icon().pixmap(18, 18))
        hl.addWidget(hi)
        hl.addWidget(lbl(APP_NAME, "h3"), 1)
        heada.setDefaultWidget(headw)
        m.addAction(heada)
        m.addSeparator()
        rowa = QWidgetAction(m)
        roww = QWidget()
        rl = QHBoxLayout(roww)
        rl.setContentsMargins(10, 6, 10, 6)
        rl.setSpacing(12)
        ri = QLabel()
        ri.setPixmap(pixmap("power", T.text, 16))
        self.tray_lbl = QLabel(tr("Включить агента"))
        self.tray_toggle = Toggle(False, 38, 22)
        rl.addWidget(ri)
        rl.addWidget(self.tray_lbl, 1)
        rl.addWidget(self.tray_toggle)
        rowa.setDefaultWidget(roww)
        m.addAction(rowa)
        m.addAction(icon("window", T.text, 16), tr("Открыть приложение"), self.show_window)
        m.addAction(icon("settings", T.text, 16), tr("Настройки"), lambda: self.show_window(page=2))
        q = m.addMenu(icon("clock", T.text, 16), tr("Быстрый режим"))
        for name, fn in ((tr("Я отошёл на 30 мин"), lambda: self.away(30)), (tr("Я отошёл на 1 час"), lambda: self.away(60)),
                         (tr("Я отошёл на 2 часа"), lambda: self.away(120)), (tr("Молчать 1 час"), lambda: self.mute(60)),
                         (tr("Обычный режим"), self.reset_quick)):
            q.addAction(name, fn)
        self.tray_pers = m.addMenu(icon("user", T.text, 16), tr("Личность"))
        self.tray_pers.aboutToShow.connect(self._fill_tray_pers)
        self.tray_mode = m.addMenu(icon("confirm", T.text, 16), tr("Как отвечать"))
        self.tray_mode.aboutToShow.connect(self._fill_tray_mode)
        m.addSeparator()
        m.addAction(icon("alert", T.err, 16), tr("Паника: выключить сейчас"), lambda: panic.trigger("трей"))
        m.addAction(icon("power", T.err, 16), tr("Выход"), self.really_quit)
        self.tray_menu = m
        self.tray.setContextMenu(m)
        self.tray_toggle.toggled.connect(self._tray_toggled)
        self.tray.activated.connect(lambda r: self.show_window() if r == QSystemTrayIcon.Trigger else None)
        self.tray.messageClicked.connect(self._open_notify_target)
        self.tray.show()

    def _fill_tray_pers(self):
        self.tray_pers.clear()
        for n in self.agent.f.personas():
            a = self.tray_pers.addAction(n, lambda n=n: self.set_persona(n))
            a.setCheckable(True)
            a.setChecked(n == self.agent.f["persona"]["active"])

    def set_persona(self, n):
        self.agent.f["persona"]["active"] = n
        if not DEMO:
            self.agent.f.save()
        self.agent.log(tr("личность: {n}").format(n=n))
        if self.main:
            self.main.page_w[5].fill_sel()

    def _fill_tray_mode(self):
        self.tray_mode.clear()
        for name, askme in ((tr("Спрашивать меня"), True), (tr("Отвечать сам"), False)):
            a = self.tray_mode.addAction(name, lambda v=askme: self.set_mode(v))
            a.setCheckable(True)
            a.setChecked(self.s.confirm_mode == askme)

    def set_mode(self, askme):
        if not self.main or askme == self.s.confirm_mode:
            return
        if not askme and QMessageBox.question(self, APP_NAME, tr(
                "Агент будет отправлять ответы сам, без вашего подтверждения. Включить?")) != QMessageBox.Yes:
            return
        (self.main.seg_ask if askme else self.main.seg_auto).setChecked(True)

    def _tray_toggled(self, on):
        self.tray_lbl.setText(tr("Выключить агента") if on else tr("Включить агента"))
        if self.main and self.main.switch.isChecked() != on:
            self.main.switch.setChecked(on)

    def tray_sync_switch(self, on):
        self.tray_toggle.blockSignals(True)
        self.tray_toggle.setChecked(on)
        self.tray_toggle.blockSignals(False)
        self.tray_lbl.setText(tr("Выключить агента") if on else tr("Включить агента"))

    def tray_state(self, state):
        name, hint, col = STATUS[state]
        self.tray.setIcon(logo_icon(dot=None if state == "off" else col))
        self.tray.setToolTip(f"{APP_NAME} — {tr(name)}: {tr(hint)}")

    def notify(self, title, text, target=None):
        self._notify_target = target
        self.tray.showMessage(title, text, logo_icon(), 7000)

    def _open_notify_target(self):
        t = self._notify_target
        if isinstance(t, tuple) and t[0] == "draft":
            self.show_window()
            if self.main:
                self.main.show_draft(t[1])
        elif isinstance(t, tuple) and t[0] == "page":
            self.show_window(page=t[1])
        elif isinstance(t, tuple) and t[0] == "summary":
            self.show_window(page=8)
            if self.main:
                self.main.page_w[8].summary()
        else:
            self.show_window(page=0)

    def show_window(self, page=None):
        self.showNormal() if self.isMinimized() or not self.isVisible() else None
        self.raise_()
        self.activateWindow()
        if page is not None and self.main:
            self.main.go(page)

    def closeEvent(self, e):
        if self._quitting:
            e.accept()
            return
        e.ignore()
        self.hide()
        if not self._hidden_hint_shown:
            self._hidden_hint_shown = True
            self.tray.showMessage(APP_NAME, tr("Работаю в фоне. Иконка — в трее."), logo_icon(), 3000)

    def really_quit(self):
        """Корректный выход: отключаемся от Telegram и только потом останавливаем цикл событий."""
        if self._quitting:
            return
        self._quitting = True
        self.tray.hide()
        self.hide()
        asyncio.ensure_future(self._shutdown())

    async def _shutdown(self):
        self.agent.media.warm.stop()
        self.agent.web.stop()
        try:
            if self.agent.running:
                await self.agent.stop()
            if self.agent.client and self.agent.client.is_connected():
                await asyncio.wait_for(self.agent.client.disconnect(), 5)
        except Exception:
            pass
        if self.agent.f["guard"]["lock_session"] and not DEMO:      # по желанию: файл входа лежит зашифрованным, пока программа закрыта
            try:
                vault.lock_session(Path(SESSION_FILE + ".session"))
            except Exception as e:
                self.agent.log(tr("файл входа не зашифрован: {e}").format(e=e), "WARN")
        QUIT.set()


QUIT: asyncio.Event | None = None
SINGLE_KEY = "TGAgentManager-single-instance"


RESTARTS = F.APP_DIR / "restarts.json"


def may_restart(now: float) -> bool:
    """Не больше трёх перезапусков за 10 минут: иначе сбой повторяется, и крутиться бессмысленно."""
    recent = [t for t in F.load_json(RESTARTS, []) if now - t < 600]
    if len(recent) >= 3:
        return False
    F.save_json(RESTARTS, recent + [now])
    return True


def main():
    global QUIT
    try:  # своя иконка на панели задач Windows
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("TGAgentManager.App")
    except Exception:
        pass
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)

    # --- только одна копия программы: вторая просит первую показать окно и выходит
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    if not DEMO:
        sock = QLocalSocket()
        sock.connectToServer(SINGLE_KEY)
        if sock.waitForConnected(500):
            sock.write(b"show")
            sock.flush()
            sock.waitForBytesWritten(500)
            sock.disconnectFromServer()
            return
        QLocalServer.removeServer(SINGLE_KEY)   # хвост от упавшей копии
        server = QLocalServer()
        server.listen(SINGLE_KEY)

    runflag = F.APP_DIR / "running.json"
    if not DEMO:                               # прошлый запуск не закрылся штатно: скажем мне, почему поднялись
        prev = F.load_json(runflag, None)
        upd = F.APP_DIR / "no_restart"
        why = ""
        if upd.exists():
            try:
                why = upd.read_text(encoding="utf-8").strip()
            except OSError:
                why = ""
            upd.unlink(missing_ok=True)
        elif prev:
            why = prev.get("why") or "программа была закрыта не штатно (сбой, выключение компьютера или снятие процесса)"
        if why:
            import agent_core as _ac
            _ac.RESTART_NOTE.append(f"⚠ был перезапуск в {time.strftime('%H:%M')}, причина: {why}")
        F.save_json(runflag, {"pid": os.getpid(), "ts": time.time()})
    app.setStyleSheet(qss())
    loop = qasync.QEventLoop(app)
    asyncio.set_event_loop(loop)
    QUIT = asyncio.Event()
    moved = ""
    if not DEMO:
        try:
            moved = vault.migrate(F.APP_DIR, F.BACKUP_DIR)
        except Exception as e:                     # не вышло: файлы прежние, программа работает как раньше
            moved = tr("секреты не зашифрованы: {e}").format(e=e)
    w = Window()
    if not DEMO:
        w.agent.media.warm_up()                    # по настройке, по умолчанию выключено
        if w.agent.f["web"]["on"]:
            why = w.agent.web.start(loop)
            if why:
                w.agent.log(tr("панель для телефона не запущена: {e}").format(e=why), "WARN")
    if moved:
        w.agent.log(moved)
    if getattr(w.agent.s, "lost", None) or w.agent.control.bot.lost:
        w.agent.log(tr("ключи зашифрованы другой учётной записью Windows: введите их заново (вкладка «Система», «Секреты»)"), "WARN")

    def crash_log(kind, e, _tb=None):              # ошибка в окне не должна ронять агента: пишем в журнал
        tb = getattr(e, "__traceback__", None)
        while tb and tb.tb_next:
            tb = tb.tb_next
        where = f" ({os.path.basename(tb.tb_frame.f_code.co_filename)}:{tb.tb_lineno})" if tb else ""
        w.agent.log(tr("внутренняя ошибка: {e}").format(e=f"{getattr(kind, '__name__', kind)}: {e}{where}"), "ERROR")
    sys.excepthook = crash_log
    loop.set_exception_handler(lambda _l, c: crash_log("async", c.get("exception") or c.get("message")))
    if not DEMO:
        def on_conn():
            c = server.nextPendingConnection()
            if c:
                c.readyRead.connect(lambda: (c.readAll(), w.show_window()))
        server.newConnection.connect(on_conn)
        panic.hard_exit = bool(getattr(sys, "frozen", False))
        w.agent._loop = loop
        if w.agent.f["control"]["hotkey"] and not panic.set_hotkey(w.agent.f["control"]["hotkey"]):
            w.agent.log(tr("клавиша паники занята другой программой: выберите другую на вкладке «Пульт и паника»"), "WARN")
    watched = False
    if not DEMO and getattr(sys, "frozen", False) and w.agent.f["restart"]["on"]:
        try:                                    # сторож поднимет программу, если она упадёт
            subprocess.Popen([sys.executable, "--watchdog", str(os.getpid())], close_fds=True, creationflags=0x00000008 | 0x08000000)
            watched = w._watched = True
        except Exception as e:
            w.agent.log(tr("сторож не запустился: {e}").format(e=e), "WARN")
    if DEMO:
        import demo
        demo.fill(w)
    w.show()
    app.aboutToQuit.connect(QUIT.set)
    crashed = False
    with loop:
        try:
            loop.run_until_complete(QUIT.wait())
        except RuntimeError:
            pass   # цикл остановлен системой (выход из Windows и т.п.)
        except Exception as e:
            crashed = True
            crash_log(type(e), e)
    if not DEMO:
        server.close()
        if crashed:
            F.save_json(runflag, {"pid": os.getpid(), "ts": time.time(), "why": "внутренняя ошибка программы (подробности в app.log)"})
            if not watched and getattr(sys, "frozen", False) and may_restart(time.time()):
                subprocess.Popen([sys.executable, "--restarted"], close_fds=True)
        else:
            runflag.unlink(missing_ok=True)     # штатный выход: сторож не перезапускает


if __name__ == "__main__":
    main()
