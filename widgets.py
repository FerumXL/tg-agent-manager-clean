"""Общие компоненты интерфейса. Цвета и размеры — только из theme.T."""
from __future__ import annotations

import hashlib

from PySide6.QtCore import (QEvent, QObject, QPoint, QPropertyAnimation, QRect, QRectF, QSize, Qt,
                            Property, Signal)
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from i18n import tr
from theme import STATUS, T, icon, logo_pixmap, pixmap, rgba


# ---------------------------------------------------------------- простые фабрики
def lbl(text="", role=None, wrap=False) -> QLabel:
    w = QLabel(text)
    if role:
        w.setProperty("role", role)
    w.setWordWrap(wrap)
    if wrap:
        w.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
    return w


def btn(text="", kind=None, ico=None, ico_color=None, size=16) -> QPushButton:
    b = QPushButton((" " + text) if (ico and text) else text)   # зазор между иконкой и текстом
    if kind:
        b.setProperty("kind", kind)
    if ico:
        color = ico_color or ("white" if kind in ("primary", "success") else T.text)
        b.setIcon(icon(ico, color, size))
        b.setIconSize(QSize(size, size))
    b.setCursor(Qt.PointingHandCursor)
    return b


def card(role="card", margins=None, spacing=8) -> tuple[QFrame, QVBoxLayout]:
    f = QFrame()
    f.setProperty("role", role)
    lay = QVBoxLayout(f)
    m = margins if margins is not None else (T.pad, 12, T.pad, 12)
    lay.setContentsMargins(*m)
    lay.setSpacing(spacing)
    return f, lay


def sep() -> QFrame:
    f = QFrame()
    f.setProperty("role", "sep")
    return f


def repolish(w: QWidget):
    w.style().unpolish(w)
    w.style().polish(w)
    w.update()


def elide(text: str, n: int) -> str:
    return text if len(text) <= n else text[: n - 1] + "…"


def scroll(inner: QWidget) -> QScrollArea:
    s = QScrollArea()
    s.setWidgetResizable(True)
    s.setFrameShape(QFrame.NoFrame)
    inner.setObjectName("scrollInner")
    s.setWidget(inner)
    return s


def page_header(title, subtitle=None) -> QVBoxLayout:
    v = QVBoxLayout()
    v.setSpacing(4)
    v.addWidget(lbl(title, "h1"))
    if subtitle:
        v.addWidget(lbl(subtitle, "muted"))
    return v


def empty_state(ico, text) -> QWidget:
    w = QWidget()
    v = QVBoxLayout(w)
    v.setContentsMargins(0, 40, 0, 40)
    v.setSpacing(10)
    i = QLabel()
    i.setPixmap(pixmap(ico, T.text2, 36))
    i.setAlignment(Qt.AlignCenter)
    t = lbl(text, "muted", wrap=True)
    t.setAlignment(Qt.AlignCenter)
    v.addWidget(i)
    v.addWidget(t)
    return w


# ---------------------------------------------------------------- иконка в круге / аватар
class IconCircle(QLabel):
    def __init__(self, name: str, color: str, size=32, fill_alpha=0.18, solid=False):
        super().__init__()
        self.setFixedSize(size, size)
        self._name, self._color, self._alpha, self._solid = name, color, fill_alpha, solid

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        c = QColor(self._color)
        if not self._solid:
            c.setAlphaF(self._alpha)
        p.setBrush(c)
        p.drawEllipse(self.rect())
        s = int(self.width() * 0.5)
        pm = pixmap(self._name, "white" if self._solid else self._color, s)
        p.drawPixmap((self.width() - s) // 2, (self.height() - s) // 2, s, s, pm)


class IconTile(QLabel):
    """Иконка в скруглённом квадрате (плитки статистики)."""

    def __init__(self, name, color, size=36):
        super().__init__()
        self.setFixedSize(size, size)
        self._name, self._color = name, color

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        c = QColor(self._color)
        c.setAlphaF(0.16)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(self.rect()), 8, 8)
        s = int(self.width() * 0.52)
        p.drawPixmap((self.width() - s) // 2, (self.height() - s) // 2, s, s, pixmap(self._name, self._color, s))


_AVATAR_COLORS = ["#E17076", "#7BC862", "#E5CA77", "#65AADD", "#A695E7", "#EE7AAE", "#6EC9CB", "#FAA774"]


class Avatar(QLabel):
    def __init__(self, title: str, size=34, photo: bytes | None = None):
        super().__init__()
        self.setFixedSize(size, size)
        self._title = title
        self._pm: QPixmap | None = None
        if photo:
            self.set_photo(photo)

    def set_photo(self, data: bytes):
        pm = QPixmap()
        if pm.loadFromData(data):
            self._pm = pm
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addEllipse(QRectF(self.rect()))
        p.setClipPath(path)
        if self._pm:
            p.drawPixmap(self.rect(), self._pm.scaled(self.size() * 2, Qt.KeepAspectRatioByExpanding,
                                                      Qt.SmoothTransformation))
            return
        name = self._title.lstrip("@") or "?"
        h = int(hashlib.md5(name.encode()).hexdigest(), 16)
        p.fillRect(self.rect(), QColor(_AVATAR_COLORS[h % len(_AVATAR_COLORS)]))
        parts = [w for w in name.replace("_", " ").split() if w]
        initials = (parts[0][0] + (parts[1][0] if len(parts) > 1 else "")).upper() if parts else "?"
        f = QFont(T.font)
        f.setPixelSize(int(self.width() * 0.38))
        f.setWeight(QFont.DemiBold)
        p.setFont(f)
        p.setPen(QColor("white"))
        p.drawText(self.rect(), Qt.AlignCenter, initials)


# ---------------------------------------------------------------- переключатель, чекбокс, радио
class Toggle(QCheckBox):
    def __init__(self, checked=False, w=46, h=26):
        super().__init__()
        self._w, self._h = w, h
        self.setChecked(checked)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(w, h)
        self._pos = 1.0 if checked else 0.0
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(140)
        self.toggled.connect(self._animate)

    def _animate(self, on):
        self._anim.stop()
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def _get(self):
        return self._pos

    def _set(self, v):
        self._pos = v
        self.update()

    knob = Property(float, _get, _set)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        # если состояние сменили без сигнала (blockSignals) — рисуем по факту
        running = self._anim.state() == QPropertyAnimation.Running
        pos = self._pos if running else (1.0 if self.isChecked() else 0.0)
        self._pos = pos
        on = QColor(T.accent)
        off = QColor(T.off)
        c = QColor(int(off.red() + (on.red() - off.red()) * pos),
                   int(off.green() + (on.green() - off.green()) * pos),
                   int(off.blue() + (on.blue() - off.blue()) * pos))
        if not self.isEnabled():
            c.setAlphaF(0.5)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(0, 0, self._w, self._h), self._h / 2, self._h / 2)
        d = self._h - 6
        p.setBrush(QColor("white"))
        p.drawEllipse(QRectF(3 + pos * (self._w - d - 6), 3, d, d))
        if self.hasFocus():
            p.setPen(QPen(QColor(T.accent_hover), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(0.5, 0.5, self._w - 1, self._h - 1), self._h / 2, self._h / 2)


class CheckBox(QCheckBox):
    """Чекбокс, полностью нарисованный по дизайн-системе."""
    BOX = 18

    def __init__(self, text="", checked=False):
        super().__init__(text)
        self.setChecked(checked)
        self.setCursor(Qt.PointingHandCursor)

    def sizeHint(self):
        fm = QFontMetrics(self.font())
        return QSize(self.BOX + 10 + fm.horizontalAdvance(self.text()) + 2, max(self.BOX, fm.height()) + 4)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        y = (self.height() - self.BOX) / 2
        r = QRectF(0.5, y + 0.5, self.BOX - 1, self.BOX - 1)
        if self.isChecked():
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.accent))
            p.drawRoundedRect(r, 4, 4)
            p.drawPixmap(int(r.x() + 2), int(r.y() + 2), 14, 14, pixmap("check", "white", 14))
        else:
            p.setPen(QPen(QColor(T.border if not self.underMouse() else T.hover_border), 1))
            p.setBrush(QColor(T.surface))
            p.drawRoundedRect(r, 4, 4)
        if self.hasFocus():
            p.setPen(QPen(QColor(T.accent_hover), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(-2, -2, 2, 2), 5, 5)
        p.setPen(QColor(T.text if self.isEnabled() else T.text2))
        p.setFont(self.font())
        p.drawText(QRect(self.BOX + 10, 0, self.width(), self.height()), Qt.AlignVCenter | Qt.AlignLeft,
                   self.text())


class Radio(QWidget):
    """Радио-кружок справа в строке группы (выбранный — синий с галочкой)."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(20, 20)
        self.checked = False

    def set_checked(self, v):
        self.checked = v
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(1, 1, 18, 18)
        if self.checked:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.accent))
            p.drawEllipse(r)
            p.drawPixmap(4, 4, 12, 12, pixmap("check", "white", 12))
        else:
            p.setPen(QPen(QColor(T.mute), 1.5))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(r)


class ComboBox(QComboBox):
    """Выпадающий список с нарисованной стрелкой-шевроном."""

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.drawPixmap(self.width() - 26, (self.height() - 14) // 2, 14, 14, pixmap("chevron_down", T.text2, 14))


# ---------------------------------------------------------------- бейдж статуса, точка, счётчик
class Dot(QWidget):
    def __init__(self, color=T.text2, size=8):
        super().__init__()
        self.setFixedSize(size, size)
        self.color = color

    def set_color(self, c):
        self.color = c
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self.color))
        p.drawEllipse(self.rect())


class StatusBadge(QFrame):
    def __init__(self):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 4, 12, 4)
        lay.setSpacing(7)
        self.dot = Dot(T.text2, 8)
        self.text = QLabel()
        lay.addWidget(self.dot)
        lay.addWidget(self.text)
        self.set_state("off")

    def set_state(self, state):
        name, hint, col = STATUS[state]
        self.dot.set_color(col)
        self.text.setText(tr(name))
        self.setToolTip(tr(hint))
        self.text.setStyleSheet(f"color:{col}; font-size:13px; font-weight:600;")
        self.setStyleSheet(f"StatusBadge {{ background:{rgba(col, 0.12)}; border:1px solid {rgba(col, 0.35)};"
                           f" border-radius:13px; }}")


class CountBadge(QLabel):
    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignCenter)
        self.setStyleSheet(f"background:{T.accent}; color:white; border-radius:9px; font-size:11px;"
                           f" font-weight:600; padding:0 6px;")
        self.setFixedHeight(18)
        self.setMinimumWidth(18)
        self.set_count(0)

    def set_count(self, n):
        self.setText(str(n))
        self.setVisible(n > 0)


# ---------------------------------------------------------------- степпер
class Stepper(QWidget):
    def __init__(self, n=4):
        super().__init__()
        self.n, self.cur = n, 0
        self.setFixedHeight(32)

    def set(self, i):
        self.cur = i
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        d, gap = 24, 62
        total = d * self.n + gap * (self.n - 1)
        x0 = (self.width() - total) / 2
        cy = self.height() / 2
        for i in range(self.n - 1):
            x1 = x0 + i * (d + gap) + d + 4
            p.setPen(QPen(QColor(T.accent if i < self.cur else T.border), 2))
            p.drawLine(int(x1), int(cy), int(x1 + gap - 8), int(cy))
        f = QFont(T.font)
        f.setPixelSize(12)
        f.setWeight(QFont.DemiBold)
        p.setFont(f)
        for i in range(self.n):
            r = QRectF(x0 + i * (d + gap), cy - d / 2, d, d)
            if i < self.cur:
                p.setPen(QPen(QColor(T.accent), 1.6))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(r.adjusted(0.8, 0.8, -0.8, -0.8))
                p.drawPixmap(int(r.x() + 5), int(r.y() + 5), 14, 14, pixmap("check", T.accent, 14))
            elif i == self.cur:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(T.accent))
                p.drawEllipse(r)
                p.setPen(QColor("white"))
                p.drawText(r, Qt.AlignCenter, str(i + 1))
            else:
                p.setPen(QPen(QColor(T.mute), 1.4))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(r.adjusted(0.7, 0.7, -0.7, -0.7))
                p.setPen(QColor(T.text2))
                p.drawText(r, Qt.AlignCenter, str(i + 1))


# ---------------------------------------------------------------- поле с ошибкой и «глазом»
class Field(QWidget):
    """Поле ввода + подпись ошибки под ним."""
    changed = Signal(str)

    def __init__(self, placeholder="", password=False):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(3)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(placeholder)
        v.addWidget(self.edit)
        self.err = lbl("", "error", wrap=True)
        self.err.hide()
        v.addWidget(self.err)
        self.edit.textChanged.connect(self._on_change)
        if password:
            self.edit.setEchoMode(QLineEdit.Password)
            self._eye = self.edit.addAction(icon("eye", T.text2, 16), QLineEdit.TrailingPosition)
            self._eye.setToolTip(tr("Показать пароль"))
            self._eye.triggered.connect(self._toggle_eye)

    def _toggle_eye(self):
        hidden = self.edit.echoMode() == QLineEdit.Password
        self.edit.setEchoMode(QLineEdit.Normal if hidden else QLineEdit.Password)
        self._eye.setIcon(icon("eye_off" if hidden else "eye", T.text2, 16))
        self._eye.setToolTip(tr("Скрыть пароль") if hidden else tr("Показать пароль"))

    def _on_change(self, t):
        self.set_error("")
        self.changed.emit(t)

    def text(self):
        return self.edit.text().strip()

    def set_text(self, t):
        self.edit.setText(t)

    def set_error(self, msg: str):
        self.err.setText(msg)
        self.err.setVisible(bool(msg))
        self.edit.setProperty("invalid", bool(msg))
        repolish(self.edit)


# ---------------------------------------------------------------- заголовок окна (свой)
class TitleBar(QFrame):
    def __init__(self, window: QWidget, title="TG Agent Manager"):
        super().__init__()
        self.setObjectName("titlebar")
        self.win = window
        self.setFixedHeight(36)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 0, 0, 0)
        lay.setSpacing(8)
        logo = QLabel()
        logo.setPixmap(logo_pixmap(36).scaled(18, 18, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        logo.setFixedSize(18, 18)
        lay.addWidget(logo)
        t = QLabel(title)
        t.setStyleSheet(f"font-size:13px; color:{T.text};")
        lay.addWidget(t)
        lay.addStretch()
        self.b_min = btn("", "title", "min", T.text2, 14)
        self.b_max = btn("", "title", "max", T.text2, 13)
        self.b_close = btn("", "close", "x", T.text2, 15)
        for b in (self.b_min, self.b_max, self.b_close):
            b.setFocusPolicy(Qt.NoFocus)
            lay.addWidget(b)
        self.b_min.setToolTip(tr("Свернуть"))
        self.b_max.setToolTip(tr("Развернуть"))
        self.b_close.setToolTip(tr("Закрыть"))
        self.b_min.clicked.connect(window.showMinimized)
        self.b_max.clicked.connect(self.toggle_max)
        self.b_close.clicked.connect(window.close)

    def toggle_max(self):
        if self.win.isMaximized():
            self.win.showNormal()
        else:
            self.win.showMaximized()

    def sync(self):
        m = self.win.isMaximized()
        self.b_max.setIcon(icon("restore" if m else "max", T.text2, 13))
        self.b_max.setToolTip(tr("Восстановить") if m else tr("Развернуть"))

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.win.windowHandle():
            self.win.windowHandle().startSystemMove()   # перетаскивание + Snap Windows

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.toggle_max()


class EdgeResizer(QObject):
    """Изменение размера безрамочного окна за края (через системный resize — работает Snap)."""
    M = 6

    def __init__(self, window: QWidget):
        super().__init__(window)
        self.win = window

    def _edges(self, gp: QPoint):
        if self.win.isMaximized():
            return Qt.Edges()
        r = self.win.frameGeometry()
        x, y, m = gp.x(), gp.y(), self.M
        e = Qt.Edges()
        if abs(x - r.left()) <= m:
            e |= Qt.LeftEdge
        if abs(x - r.right()) <= m:
            e |= Qt.RightEdge
        if abs(y - r.top()) <= m:
            e |= Qt.TopEdge
        if abs(y - r.bottom()) <= m:
            e |= Qt.BottomEdge
        return e

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t not in (QEvent.MouseMove, QEvent.MouseButtonPress, QEvent.HoverMove):
            return False
        if not isinstance(obj, QWidget) or obj.window() is not self.win:
            return False
        gp = ev.globalPosition().toPoint() if hasattr(ev, "globalPosition") else None
        if gp is None:
            return False
        edges = self._edges(gp)
        if t in (QEvent.MouseMove, QEvent.HoverMove):
            if edges in (Qt.LeftEdge | Qt.TopEdge, Qt.RightEdge | Qt.BottomEdge):
                self.win.setCursor(Qt.SizeFDiagCursor)
            elif edges in (Qt.RightEdge | Qt.TopEdge, Qt.LeftEdge | Qt.BottomEdge):
                self.win.setCursor(Qt.SizeBDiagCursor)
            elif edges & (Qt.LeftEdge | Qt.RightEdge):
                self.win.setCursor(Qt.SizeHorCursor)
            elif edges & (Qt.TopEdge | Qt.BottomEdge):
                self.win.setCursor(Qt.SizeVerCursor)
            else:
                self.win.unsetCursor()
            return False
        if t == QEvent.MouseButtonPress and ev.button() == Qt.LeftButton and edges:
            self.win.windowHandle().startSystemResize(edges)
            return True
        return False
