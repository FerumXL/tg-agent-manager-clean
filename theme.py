"""Дизайн-система TG Agent Manager: токены, стили, иконки. Все цвета — только отсюда."""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap, QPolygonF
from PySide6.QtSvg import QSvgRenderer

import features as F


class T:
    # цвета
    bg = "#0E1621"          # фон основной
    card = "#182433"        # фон карточки
    surface = "#223042"     # поверхность (поля, плитки)
    accent = "#2AABEE"
    accent_hover = "#3FB6FF"
    accent_pressed = "#1E8FCB"
    ok = "#22C55E"
    warn = "#F59E0B"
    err = "#EF4444"
    text = "#E6EDF3"
    text2 = "#8B9AA7"
    border = "#2E3A4A"
    hover_border = "#46586D"
    hover = "#283A4F"
    pressed = "#1C2A3A"
    disabled = "#1B2736"
    disabled_border = "#26323F"
    disabled_text = "#5E6E7E"
    scrollbar = "#33445A"
    scrollbar_hover = "#42566E"
    off = "#3A4656"
    mute = "#5A6B7E"
    primary_dis = "#2A4A5E"
    primary_dis_text = "#8FA7B8"
    ok_dis = "#24573A"
    ok_dis_text = "#8FB59D"
    # типографика (px)
    font = "Segoe UI"
    h1 = 20
    h2 = 16
    body = 14
    small = 12
    # отступы и радиусы
    pad = 14          # внутри блоков 12–16
    gap = 18          # между блоками 16–24
    radius = 10
    radius_sm = 8


# Тема читается один раз при запуске: цвета нужны уже при создании виджетов
THEME = (F.load_json(F.APP_DIR / "features.json", {}).get("ui") or {}).get("theme", "dark")
if THEME == "light":
    for _k, _v in dict(bg="#F3F6F9", card="#FFFFFF", surface="#EBF0F5", accent="#1583C7", accent_hover="#1B93DC",
                       accent_pressed="#106BA3", ok="#15803D", warn="#B45309", err="#DC2626", text="#16202B",
                       text2="#5B6B7A", border="#D3DCE5", hover_border="#A9B8C7", hover="#E1E9F1", pressed="#D5DFE9",
                       disabled="#EEF2F6", disabled_border="#DDE4EB", disabled_text="#95A3B0", scrollbar="#C3CFDA",
                       scrollbar_hover="#A9B8C7", off="#B9C5D0", mute="#9AA9B7", primary_dis="#A9CFE6",
                       primary_dis_text="#F4FAFE", ok_dis="#A8D5B7", ok_dis_text="#F4FBF6").items():
        setattr(T, _k, _v)


def rgba(hex_color: str, a: float) -> str:
    c = QColor(hex_color)
    return f"rgba({c.red()},{c.green()},{c.blue()},{a})"


# Статусы агента — одинаковые в шапке, сайдбаре и трее
STATUS = {
    "ok": ("Работает", "Агент отвечает", T.ok),
    "pause": ("Пауза", "Временная остановка", T.warn),
    "error": ("Ошибка", "Требует внимания", T.err),
    "off": ("Выключен", "Агент не запущен", T.text2),
}

# ---------------------------------------------------------------- иконки (линейные, 24×24)
_ICONS = {
    "home": '<path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V21h5v-6h4v6h5V9.5"/>',
    "confirm": '<path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
    "test": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="3.5"/>',
    "logs": '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><path d="M8 13h8M8 17h8"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "x": '<path d="M18 6 6 18M6 6l12 12"/>',
    "pause": '<path d="M9 5v14M15 5v14"/>',
    "zap": '<path d="M13 2 3 14h9l-1 8 10-12h-9z"/>',
    "message": '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    "skip": '<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M9 9l6 6M15 9l-6 6"/>',
    "inbox": '<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M3 13h5l2 3h4l2-3h5"/>',
    "external": '<path d="M15 3h6v6M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
    "pencil": '<path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4z"/>',
    "send": '<path d="M22 2 11 13"/><path d="M22 2l-7 20-4-9-9-4z"/>',
    "eye": '<path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/>',
    "eye_off": '<path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94"/><path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19"/><path d="M1 1l22 22"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.35-4.35"/>',
    "download": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="M7 10l5 5 5-5M12 15V3"/>',
    "arrow_left": '<path d="M19 12H5M12 19l-7-7 7-7"/>',
    "arrow_right": '<path d="M5 12h14M12 5l7 7-7 7"/>',
    "copy": '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
    "sparkles": '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/><path d="M19 3v4M17 5h4"/>',
    "link": '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>',
    "power": '<path d="M18.36 6.64a9 9 0 1 1-12.73 0"/><path d="M12 2v10"/>',
    "window": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18"/>',
    "logout": '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="M16 17l5-5-5-5M21 12H9"/>',
    "chevron_down": '<path d="M6 9l6 6 6-6"/>',
    "min": '<path d="M5 12h14"/>',
    "max": '<rect x="5" y="5" width="14" height="14" rx="1"/>',
    "restore": '<rect x="4" y="8" width="12" height="12" rx="1"/><path d="M8 8V5a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1h-3"/>',
    "refresh": '<path d="M21 12a9 9 0 1 1-2.64-6.36L21 8"/><path d="M21 3v5h-5"/>',
    "alert": '<circle cx="12" cy="12" r="9"/><path d="M12 8v5M12 16.5v.01"/>',
    "thumbs_up": '<path d="M7 10v11H3V10z"/><path d="M7 10l4-8a3 3 0 0 1 3 3v4h5.5a2 2 0 0 1 2 2.3l-1.4 8A2 2 0 0 1 18.1 21H7"/>',
    "thumbs_down": '<path d="M17 14V3h4v11z"/><path d="M17 14l-4 8a3 3 0 0 1-3-3v-4H4.5a2 2 0 0 1-2-2.3l1.4-8A2 2 0 0 1 5.9 3H17"/>',
    "trash": '<path d="M3 6h18M8 6V4h8v2M6 6l1 15h10l1-15"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 4-6 8-6s8 2 8 6"/>',
    "users": '<circle cx="9" cy="8" r="3.5"/><path d="M2 20c0-3.5 3.5-5 7-5s7 1.500 7 5"/><path d="M16 4.500a3.500 3.500 0 0 1 0 7M18 15c2.500.5 4 2 4 5"/>',
    "book": '<path d="M4 5a2 2 0 0 1 2-2h14v16H6a2 2 0 0 0-2 2z"/><path d="M20 19v2H6"/>',
    "chart": '<path d="M4 20V10M10 20V4M16 20v-7M21 20H3"/>',
    "star": '<path d="M12 3l2.700 5.700 6.300.8-4.600 4.300 1.200 6.200-5.600-3.100-5.600 3.100 1.200-6.200L3 9.500l6.300-.8z"/>',
    "shield": '<path d="M12 3l8 3v6c0 5-3.500 8-8 9-4.500-1-8-4-8-9V6z"/>',
    "clock":'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
}


def _svg(name: str, color: str, stroke: float = 2.0) -> bytes:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
            f'stroke="{color}" stroke-width="{stroke}" stroke-linecap="round" '
            f'stroke-linejoin="round">{_ICONS[name]}</svg>').encode()


@lru_cache(maxsize=512)
def pixmap(name: str, color: str = T.text, size: int = 18, ratio: float = 2.0) -> QPixmap:
    pm = QPixmap(int(size * ratio), int(size * ratio))
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(QByteArray(_svg(name, color))).render(p, QRectF(0, 0, pm.width(), pm.height()))
    p.end()
    pm.setDevicePixelRatio(ratio)
    return pm


def icon(name: str, color: str = T.text, size: int = 18) -> QIcon:
    return QIcon(pixmap(name, color, size))


def logo_pixmap(size: int = 64, color: str = T.accent, dot: str | None = None) -> QPixmap:
    """Круглая синяя иконка с самолётиком (как у Telegram)."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(QRectF(0, 0, size, size))
    s = size / 64
    p.setBrush(QColor("white"))
    p.drawPolygon(QPolygonF([QPointF(15 * s, 31 * s), QPointF(48 * s, 18 * s),
                             QPointF(42 * s, 47 * s), QPointF(31 * s, 39 * s)]))
    p.setBrush(QColor("#C8E6F7"))
    p.drawPolygon(QPolygonF([QPointF(31 * s, 39 * s), QPointF(28 * s, 47 * s), QPointF(27 * s, 36 * s),
                             QPointF(48 * s, 18 * s)]))
    if dot:
        r = size * 0.36
        p.setBrush(QColor(T.bg))
        p.drawEllipse(QRectF(size - r - 1, size - r - 1, r + 2, r + 2))
        p.setBrush(QColor(dot))
        p.drawEllipse(QRectF(size - r, size - r, r, r))
    p.end()
    return pm


def logo_icon(dot: str | None = None) -> QIcon:
    ic = QIcon()
    for sz in (16, 24, 32, 48, 64, 256):
        ic.addPixmap(logo_pixmap(sz, dot=dot))
    return ic


# ---------------------------------------------------------------- QSS
def qss() -> str:
    return f"""
* {{ font-family: '{T.font}'; font-size: {T.body}px; color: {T.text}; outline: none; }}
QWidget#root, QWidget#page, QStackedWidget, QWidget#content {{ background: {T.bg}; }}
QWidget#scrollInner {{ background: transparent; }}
QScrollArea, QScrollArea > QWidget#qt_scrollarea_viewport {{ background: transparent; border: none; }}
QToolTip {{ background: {T.surface}; color: {T.text}; border: 1px solid {T.border}; padding: 4px 8px; }}

QLabel {{ background: transparent; }}
QLabel[role="h1"] {{ font-size: {T.h1}px; font-weight: 600; }}
QLabel[role="h2"] {{ font-size: {T.h2}px; font-weight: 600; }}
QLabel[role="h3"] {{ font-size: {T.body}px; font-weight: 600; }}
QLabel[role="muted"] {{ color: {T.text2}; font-size: 13px; }}
QLabel[role="small"] {{ color: {T.text2}; font-size: {T.small}px; }}
QLabel[role="error"] {{ color: {T.err}; font-size: {T.small}px; }}
QLabel[role="num"] {{ font-size: 24px; font-weight: 600; }}

/* --- карточки --- */
QFrame[role="card"] {{ background: {T.card}; border: 1px solid {T.border}; border-radius: {T.radius}px; }}
QFrame[role="tile"] {{ background: {T.surface}; border: 1px solid {T.border}; border-radius: {T.radius}px; }}
QFrame[role="ev_replied"] {{ background: {rgba(T.ok, 0.08)}; border: 1px solid {rgba(T.ok, 0.45)}; border-radius: {T.radius}px; }}
QFrame[role="ev_skip"]    {{ background: {T.card}; border: 1px solid {T.border}; border-radius: {T.radius}px; }}
QFrame[role="ev_urgent"]  {{ background: {rgba(T.err, 0.14)}; border: 1px solid {rgba(T.err, 0.65)}; border-radius: {T.radius}px; }}
QFrame[role="ev_pause"]   {{ background: {rgba(T.accent, 0.08)}; border: 1px solid {rgba(T.accent, 0.35)}; border-radius: {T.radius}px; }}
QFrame[role="plate_ok"]   {{ background: {rgba(T.ok, 0.10)}; border: 1px solid {rgba(T.ok, 0.45)}; border-radius: {T.radius}px; }}
QFrame[role="plate_err"]  {{ background: {rgba(T.err, 0.10)}; border: 1px solid {rgba(T.err, 0.45)}; border-radius: {T.radius}px; }}
QFrame#sidebar {{ background: {T.card}; border-right: 1px solid {T.border}; }}
QFrame#titlebar {{ background: {T.card}; border-bottom: 1px solid {T.border}; }}
QFrame[role="sep"] {{ background: {T.border}; max-height: 1px; min-height: 1px; border: none; }}

/* --- поля --- */
QLineEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
  background: {T.surface}; border: 1px solid {T.border}; border-radius: {T.radius_sm}px;
  padding: 7px 10px; selection-background-color: {T.accent}; selection-color: white; }}
QLineEdit:hover, QPlainTextEdit:hover, QComboBox:hover, QSpinBox:hover {{ border-color: {T.hover_border}; }}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border-color: {T.accent}; }}
QLineEdit:disabled, QPlainTextEdit:disabled, QComboBox:disabled {{ color: {T.text2}; background: {T.disabled}; }}
QLineEdit[invalid="true"], QPlainTextEdit[invalid="true"] {{ border-color: {T.err}; }}
QLineEdit[ro="true"], QPlainTextEdit[ro="true"] {{ background: {T.bg}; }}
QComboBox {{ padding-right: 30px; }}
QComboBox::drop-down {{ border: none; width: 28px; }}
QComboBox::down-arrow {{ image: none; width: 0; height: 0; }}
QComboBox QAbstractItemView {{ background: {T.surface}; border: 1px solid {T.border}; padding: 4px;
  selection-background-color: {rgba(T.accent, 0.25)}; selection-color: {T.text}; outline: none; }}
QSpinBox, QDoubleSpinBox {{ padding: 4px 8px; min-width: 56px; min-height: 24px; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 0; border: none; }}

/* --- кнопки --- */
QPushButton {{ background: {T.surface}; border: 1px solid {T.border}; border-radius: {T.radius_sm}px;
  padding: 7px 16px; min-height: 20px; }}
QPushButton:hover {{ border-color: {T.hover_border}; background: {T.hover}; }}
QPushButton:pressed {{ background: {T.pressed}; }}
QPushButton:focus {{ border-color: {T.accent}; }}
QPushButton:disabled {{ color: {T.disabled_text}; background: {T.disabled}; border-color: {T.disabled_border}; }}
QPushButton[kind="primary"] {{ background: {T.accent}; border: 1px solid {T.accent}; color: white; font-weight: 600; }}
QPushButton[kind="primary"]:hover {{ background: {T.accent_hover}; border-color: {T.accent_hover}; }}
QPushButton[kind="primary"]:pressed {{ background: {T.accent_pressed}; }}
QPushButton[kind="primary"]:focus {{ border: 1px solid white; }}
QPushButton[kind="primary"]:disabled {{ background: {T.primary_dis}; border-color: {T.primary_dis}; color: {T.primary_dis_text}; }}
QPushButton[kind="success"] {{ background: {T.ok}; border: 1px solid {T.ok}; color: white; font-weight: 600; }}
QPushButton[kind="success"]:hover {{ background: #34D06E; border-color: #34D06E; }}
QPushButton[kind="success"]:pressed {{ background: #1BA34E; }}
QPushButton[kind="success"]:disabled {{ background: {T.ok_dis}; border-color: {T.ok_dis}; color: {T.ok_dis_text}; }}
QPushButton[kind="link"] {{ background: transparent; border: none; color: {T.accent}; padding: 2px 0; text-align: left; }}
QPushButton[kind="link"]:hover {{ color: {T.accent_hover}; text-decoration: underline; }}
QPushButton[kind="ghost"] {{ background: transparent; border: none; padding: 4px; border-radius: 6px; }}
QPushButton[kind="ghost"]:hover {{ background: {T.surface}; }}
QPushButton[kind="nav"] {{ background: transparent; border: none; text-align: left; padding: 5px 12px;
  border-radius: {T.radius_sm}px; color: {T.text2}; }}
QPushButton[kind="nav"]:hover {{ color: {T.text}; background: {T.surface}; }}
QPushButton[kind="nav"]:checked {{ background: {rgba(T.accent, 0.16)}; color: {T.text}; font-weight: 600; }}
QPushButton[kind="seg"] {{ background: transparent; border: none; border-radius: 6px; padding: 6px 14px; color: {T.text2}; font-size: 13px; }}
QPushButton[kind="seg"]:hover {{ color: {T.text}; }}
QPushButton[kind="seg"]:checked {{ background: {T.accent}; color: white; font-weight: 600; }}
QPushButton[kind="title"] {{ background: transparent; border: none; border-radius: 0; padding: 0; min-width: 44px; min-height: 34px; }}
QPushButton[kind="title"]:hover {{ background: {T.surface}; }}
QPushButton[kind="close"] {{ background: transparent; border: none; border-radius: 0; padding: 0; min-width: 44px; min-height: 34px; }}
QPushButton[kind="close"]:hover {{ background: #E81123; }}

/* --- прочее --- */
QProgressBar {{ background: {T.surface}; border: none; border-radius: 4px; max-height: 8px; min-height: 8px; }}
QProgressBar::chunk {{ background: {T.accent}; border-radius: 4px; }}
QSlider::groove:horizontal {{ height: 4px; background: {T.surface}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {T.accent}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {T.accent}; border: 3px solid {T.bg}; width: 12px; height: 12px;
  margin: -7px 0; border-radius: 9px; }}
QSlider::handle:horizontal:hover {{ background: {T.accent_hover}; }}
QListWidget {{ background: transparent; border: none; outline: none; }}
QListWidget::item {{ border: none; padding: 0; margin: 0; }}
QListWidget::item:selected, QListWidget::item:hover {{ background: transparent; }}
QTableWidget {{ background: {T.card}; border: 1px solid {T.border}; border-radius: {T.radius_sm}px; outline: none; font-size: 13px; }}
QTableWidget::item {{ padding: 4px 6px; border-bottom: 1px solid {T.border}; }}
QTableWidget::item:selected {{ background: {rgba(T.accent, 0.16)}; color: {T.text}; }}
QHeaderView {{ background: {T.surface}; }}
QHeaderView::section {{ background: {T.surface}; color: {T.text2}; border: none; padding: 6px; font-size: 12px; text-align: left; }}
QTableCornerButton::section {{ background: {T.surface}; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {T.scrollbar}; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {T.scrollbar_hover}; }}
QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {T.scrollbar}; border-radius: 3px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; width: 0; background: none; }}
QMenu {{ background: {T.card}; border: 1px solid {T.border}; border-radius: {T.radius_sm}px; padding: 6px; }}
QMenu::item {{ padding: 8px 18px 8px 10px; border-radius: 6px; }}
QMenu::item:selected {{ background: {T.surface}; }}
QMenu::item:disabled {{ color: {T.text}; font-weight: 600; }}
QMenu::separator {{ height: 1px; background: {T.border}; margin: 4px 6px; }}
QMenu::icon {{ padding-left: 8px; }}
QMessageBox {{ background: {T.card}; }}
"""
