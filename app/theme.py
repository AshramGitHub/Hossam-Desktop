"""نظام الوضع الليلي (Night Mode) الموحّد لبرنامج إدارة المكاتبات والإشارات:
- لوحة ألوان بحرية داكنة متناسقة (Deep Naval Midnight + Slate Navy + Gold Accent).
- تكييف تلقائي غير مُتلِف لكل البطاقات والجداول والقوائم والنصوص الملوّنة داخل النوافذ الحالية والمستقبلية،
  مع استعادة فورية ودقيقة للوضع النهاري عند التبديل."""
from __future__ import annotations

import re

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QPalette
from PySide6.QtWidgets import QApplication, QLabel, QListWidget, QMainWindow, QStackedWidget, QTableWidget, QWidget

_DARK_ENABLED = False
_FILTER: _ThemePolishFilter | None = None

DARK_BASE_STYLE = """
QWidget { color: #f8fafc; font-family: "@FONT@", "Cairo", "Segoe UI", Tahoma, Arial; font-size: 13px; }
QMainWindow, QDialog, QStackedWidget, QWidget#page { background: #0b1220; }
QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }
QLabel { background: transparent; }
QToolTip { background-color: #0f172a; color: #ffffff; border: 1px solid #d4a017; border-radius: 6px; padding: 6px 10px; font-size: 12.5px; font-weight: bold; }
QWidget#sidebarBox { background: #070d18; border-left: 1px solid #1e293b; }
QWidget#brandBox { background: #050912; }
QListWidget#sidebar { background: #070d18; color: #e2e8f0; border: none; font-size: 13px; outline: 0; padding: 4px 0; }
QListWidget#sidebar::item { padding: 7px 12px; margin: 1px 8px; border-radius: 9px; border: none; }
QListWidget#sidebar::item:hover:!selected { background: #13213a; color: #ffffff; }
QListWidget#sidebar::item:selected { background: #1e3a6d; color: #ffffff; font-weight: bold; border-right: 4px solid #d9a441; }
QLabel#pageTitle { font-size: 21px; font-weight: bold; color: #93c5fd; padding-bottom: 2px; }
QLabel#pageSub { color: #cbd5e1; font-size: 12px; }
QLabel#sectionTitle { font-size: 15px; font-weight: bold; color: #93c5fd; padding-top: 2px; }
QLabel#fieldLabel { font-weight: bold; color: #e2e8f0; font-size: 12px; }
QLabel#warn { color: #f87171; font-size: 13px; font-weight: bold; }
QFrame#card { background: #131d31; border: 1px solid #243452; border-radius: 12px; }
QFrame#topbar { background: #0f172a; border-bottom: 1px solid #243452; }
QMenu { background: #131d31; color: #f8fafc; border: 1px solid #334155; border-radius: 10px; padding: 6px; }
QMenu::item { padding: 7px 18px; border-radius: 6px; color: #f1f5f9; }
QMenu::item:selected { background: #1e3a6d; color: #ffffff; font-weight: bold; }
QMenu::item:disabled { color: #94a3b8; }
QMenu::separator { height: 1px; background: #243452; margin: 4px 8px; }
QTabWidget::pane { background: #131d31; border: 1px solid #243452; border-radius: 12px; top: -1px; }
QTabBar::tab { background: #162238; color: #e2e8f0; border: 1px solid #243452; padding: 7px 16px; margin-left: 4px;
    border-top-left-radius: 9px; border-top-right-radius: 9px; font-weight: bold; }
QTabBar::tab:selected { background: #1e3a6d; color: #ffffff; border-color: #3b82f6; }
QTabBar::tab:hover:!selected { background: #1e2d4a; color: #ffffff; }
QLineEdit, QComboBox, QDateEdit, QDateTimeEdit, QPlainTextEdit, QListWidget {
    background: #0f172a; color: #f8fafc; border: 1px solid #334155; border-radius: 8px; padding: 4px 8px;
    selection-background-color: #2563eb; selection-color: #ffffff; }
QLineEdit:hover, QComboBox:hover, QDateEdit:hover { border: 1px solid #475569; }
QLineEdit:focus, QComboBox:focus, QDateEdit:focus, QPlainTextEdit:focus { border: 2px solid #3b82f6; }
QLineEdit:disabled, QComboBox:disabled, QDateEdit:disabled, QPlainTextEdit:disabled { background: #162033; color: #94a3b8; }
QComboBox QAbstractItemView { background: #131d31; color: #f8fafc; selection-background-color: #1e3a6d; selection-color: #ffffff; border: 1px solid #334155; }
QComboBox::drop-down, QDateEdit::drop-down { border: none; width: 26px; }
QComboBox::down-arrow, QDateEdit::down-arrow { image: url(@ARROW@); width: 14px; height: 9px; }
QPushButton { background: #2563eb; color: #ffffff; border: none; border-radius: 9px; padding: 6px 14px; font-weight: bold; }
QPushButton:hover { background: #1d4ed8; }
QPushButton:pressed { background: #1e40af; }
QPushButton:disabled { background: #1e293b; color: #64748b; }
QPushButton#success { background: #16a34a; color: #ffffff; } QPushButton#success:hover { background: #15803d; }
QPushButton#danger { background: #dc2626; color: #ffffff; } QPushButton#danger:hover { background: #b91c1c; }
QPushButton#orange { background: #d97706; color: #ffffff; } QPushButton#orange:hover { background: #b45309; }
QPushButton#gray { background: #1e293b; color: #f1f5f9; border: 1px solid #334155; }
QPushButton#gray:hover { background: #283750; color: #ffffff; }
QPushButton#gray:disabled { background: #131d31; color: #64748b; border-color: #1e293b; }
QPushButton#side { background: rgba(255,255,255,0.07); color: #f1f5f9; border: 1px solid rgba(255,255,255,0.16); }
QPushButton#side:hover { background: rgba(255,255,255,0.15); }
QPushButton#sideLogout { background: #d9a441; color: #0b1220; } QPushButton#sideLogout:hover { background: #e9b852; }
QTableWidget { background: #131d31; alternate-background-color: #17233a; color: #f8fafc; gridline-color: #243452;
    border: 1px solid #243452; border-radius: 10px; selection-background-color: #1e3a8a; selection-color: #ffffff; }
QTableWidget::item { padding: 4px 6px; }
QTableWidget::item:hover { background: #1e3152; }
QHeaderView::section { background: #0d1b34; color: #f1f5f9; padding: 7px 8px; border: none; border-left: 1px solid #243452; font-weight: bold; }
QHeaderView::section:hover { background: #162b50; }
QCheckBox { color: #f8fafc; spacing: 8px; font-weight: bold; }
QCheckBox::indicator, QListWidget::indicator { width: 22px; height: 22px; border: 2px solid #3b82f6; border-radius: 6px; background: #0f172a; }
QCheckBox::indicator:hover, QListWidget::indicator:hover { border-color: #60a5fa; background: #172544; }
QCheckBox::indicator:checked, QListWidget::indicator:checked { background: #2563eb; border-color: #3b82f6; image: url(@CHECK@); }
QCheckBox::indicator:disabled, QListWidget::indicator:disabled { border-color: #334155; background: #162033; }
QCheckBox::indicator:checked:disabled, QListWidget::indicator:checked:disabled { background: #15803d; border-color: #16a34a; image: url(@CHECK@); }
QListWidget::item { padding: 8px 6px; border-bottom: 1px solid #1e293b; color: #f8fafc; }
QListWidget::item:hover { background: #1b2c4a; }
QListWidget::item:selected { background: #1e3a6d; color: #ffffff; }
QMessageBox { background: #131d31; color: #f8fafc; }
QMessageBox QLabel { color: #f8fafc; }
QCalendarWidget QWidget { alternate-background-color: #17233a; background: #131d31; color: #f8fafc; }
QCalendarWidget QAbstractItemView:enabled { background: #0f172a; color: #f8fafc; selection-background-color: #2563eb; selection-color: #ffffff; }
QScrollBar:vertical { background: transparent; width: 12px; margin: 2px; }
QScrollBar::handle:vertical { background: #334155; border-radius: 5px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: #475569; }
QScrollBar:horizontal { background: transparent; height: 12px; margin: 2px; }
QScrollBar::handle:horizontal { background: #334155; border-radius: 5px; min-width: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
"""

# خريطة تحويل الألوان المضمّنة (inline QSS / RichText HTML) من النهاري إلى الليلي بدقة عالية
_BG_MAP = {
    "#ffffff": "#131d31",
    "#fff": "#131d31",
    "white": "#131d31",
    "#f8fafc": "#18243a",
    "#f3f5f9": "#0b1220",
    "#f1f5f9": "#162238",
    "#eef2f7": "#1a2842",
    "#eef2ff": "#172544",
    "#f5f7ff": "#172544",
    "#eff6ff": "#172544",
    "#e0ecff": "#1a2e52",
    "#dbeafe": "#1e3a6d",
    "#e8edf4": "#1e293b",
    "#e2e8f0": "#1e293b",
    "#fffbeb": "#3a2e12",
    "#fef9c3": "#3a2e12",
    "#fef3c7": "#3d3014",
    "#fef08a": "#4a3a16",
    "#fef2f2": "#2d161c",
    "#fee2e2": "#3b1820",
    "#ecfdf5": "#0f2b22",
    "#d1fae5": "#133b2e",
    "#dcfce7": "#123426",
    "#f0fdf4": "#0f2920",
}

_BORDER_MAP = {
    "#e2e8f0": "#243452",
    "#cbd5e1": "#334155",
    "#c9d3e0": "#334155",
    "#bfdbfe": "#2b4c7e",
    "#c7d2fe": "#2b4c7e",
    "#fcd34d": "#926815",
    "#fecaca": "#7f1d1d",
    "#6ee7b7": "#15803d",
    "#94a3b8": "#475569",
}

_FG_MAP = {
    "#0f172a": "#f8fafc",
    "#1e293b": "#f1f5f9",
    "#14284b": "#93c5fd",
    "#0f2547": "#93c5fd",
    "#1e3a8a": "#93c5fd",
    "#1e40af": "#93c5fd",
    "#1d4ed8": "#60a5fa",
    "#0b5394": "#7dd3fc",
    "#334155": "#e2e8f0",
    "#475569": "#cbd5e1",
    "#64748b": "#cbd5e1",
    "#854d0e": "#fde047",
    "#92400e": "#fbbf24",
    "#b45309": "#fbbf24",
    "#065f46": "#6ee7b7",
    "#15803d": "#4ade80",
    "#0f766e": "#5eead4",
    "#0369a1": "#38bdf8",
    "#b91c1c": "#f87171",
    "#c62828": "#f87171",
    "#6d28d9": "#d8b4fe",
    "#7c3aed": "#d8b4fe",
    "#5b21b6": "#d8b4fe",
    "#3730a3": "#c4b5fd",
    "#111827": "#f8fafc",
    "#1f2937": "#f1f5f9",
    "#374151": "#e2e8f0",
    "#4b5563": "#cbd5e1",
    "#1e1b4b": "#e0e7ff",
    "#14532d": "#86efac",
    "#78350f": "#fde68a",
}

_CELL_BG_MAP = {
    "#ffffff": "#131d31",
    "#f8fffb": "#10231c",
    "#f4fdf7": "#10231c",
    "#f8fafc": "#18243a",
    "#eff6ff": "#1a2f54",
    "#dbeafe": "#1e3a6d",
    "#fef2f2": "#2f171d",
    "#fee2e2": "#3b1820",
    "#fffbeb": "#3a2e12",
    "#fef9c3": "#3a2e12",
    "#fef3c7": "#3d3014",
    "#ecfdf5": "#102d24",
    "#dcfce7": "#123426",
    "#e2e8f0": "#1e293b",
}

_BG_MAP["#f8fffb"] = "#10231c"
_BG_MAP["#f4fdf7"] = "#10231c"
_BG_MAP["#f0f9ff"] = "#11223a"
_BG_MAP["#faf5ff"] = "#211936"

_PROP_RE = re.compile(
    r"(?P<prop>background-color|background|border-color|border-top|border-bottom|border-left|border-right|border|color)"
    r"\s*:\s*(?P<val>[^;{}]+)",
    re.IGNORECASE,
)
_HEX_RE = re.compile(r"#[0-9a-fA-F]{6}(?![0-9a-fA-F])")
_WHITE_WORD_RE = re.compile(r"\bwhite\b", re.IGNORECASE)


def _auto_dark_bg(hx: str) -> str:
    """إذا كان لون الخلفية فاتحًا جدًا وغير مدرج في _BG_MAP، يحوّله تلقائيًا لخلفية داكنة متناسقة."""
    r, g, b = int(hx[1:3], 16), int(hx[3:5], 16), int(hx[5:7], 16)
    lum = (299 * r + 587 * g + 114 * b) / 1000.0
    if lum < 210:
        return hx
    if g > r + 4 and g >= b:
        return "#10231c"
    if r > g + 8 and r > b + 8:
        return "#2a161b"
    if r > b + 12 and g > b + 10:
        return "#2b2110"
    return "#131d31"


def is_dark() -> bool:
    return _DARK_ENABLED


def adapt_fg(color: str) -> str:
    """يحوّل لون نص داكن إلى لون ساطع واضح في الوضع الليلي (ويتركه كما هو في النهاري)."""
    if not _DARK_ENABLED or not color:
        return color
    return _FG_MAP.get(color.strip().lower(), color)


def adapt_bg(color: str) -> str:
    """يحوّل لون خلفية فاتح إلى لون داكن متناسق في الوضع الليلي (ويتركه كما هو في النهاري)."""
    if not _DARK_ENABLED or not color:
        return color
    low = color.strip().lower()
    if low in _CELL_BG_MAP:
        return _CELL_BG_MAP[low]
    if low in _BG_MAP:
        return _BG_MAP[low]
    if len(low) == 7 and low.startswith("#"):
        return _auto_dark_bg(low)
    return color


def _map_qss_color(prop: str, val: str) -> str:
    p = prop.lower()
    if p in ("background", "background-color"):
        def _rep_bg(m: re.Match) -> str:
            hx = m.group(0).lower()
            return _BG_MAP.get(hx) or _auto_dark_bg(hx)
        out = _HEX_RE.sub(_rep_bg, val)
        if "white" in out.lower():
            out = _WHITE_WORD_RE.sub("#131d31", out)
        return out
    if p.startswith("border"):
        return _HEX_RE.sub(lambda m: _BORDER_MAP.get(m.group(0).lower(), m.group(0)), val)
    return _HEX_RE.sub(lambda m: _FG_MAP.get(m.group(0).lower(), m.group(0)), val)


_QSS_CACHE: dict[str, str] = {}


def transform_inline_qss(qss: str) -> str:
    """يحوّل الألوان النهارية داخل inline stylesheet إلى ألوان ليلية متناسقة (مع كاش فوري للسرعة)."""
    if not qss:
        return qss
    cached = _QSS_CACHE.get(qss)
    if cached is not None:
        return cached
    res = _PROP_RE.sub(lambda m: f"{m.group('prop')}: {_map_qss_color(m.group('prop'), m.group('val'))}", qss)
    if len(_QSS_CACHE) < 1024:
        _QSS_CACHE[qss] = res
    return res


_ROLE_ORIG_BG = int(Qt.ItemDataRole.UserRole) + 91
_ROLE_ORIG_FG = int(Qt.ItemDataRole.UserRole) + 92


def _harmonize_item(it, dark: bool) -> bool:
    if it is None:
        return False
    changed = False
    if dark:
        bg = it.background()
        if bg.style() != 0 and bg.color().isValid():
            hx = bg.color().name().lower()
            mapped = _CELL_BG_MAP.get(hx)
            if mapped:
                if it.data(_ROLE_ORIG_BG) is None:
                    it.setData(_ROLE_ORIG_BG, hx)
                it.setBackground(QBrush(QColor(mapped)))
                changed = True
        fg = it.foreground()
        if fg.style() != 0 and fg.color().isValid():
            hx = fg.color().name().lower()
            mapped = _FG_MAP.get(hx)
            if mapped:
                if it.data(_ROLE_ORIG_FG) is None:
                    it.setData(_ROLE_ORIG_FG, hx)
                it.setForeground(QBrush(QColor(mapped)))
                changed = True
    else:
        orig_bg = it.data(_ROLE_ORIG_BG)
        if orig_bg:
            it.setBackground(QBrush(QColor(orig_bg)))
            it.setData(_ROLE_ORIG_BG, None)
            changed = True
        orig_fg = it.data(_ROLE_ORIG_FG)
        if orig_fg:
            it.setForeground(QBrush(QColor(orig_fg)))
            it.setData(_ROLE_ORIG_FG, None)
            changed = True
    return changed


_THEME_GEN = 0


def _harmonize_table_rows(w: QTableWidget, dark: bool, rows, gen: int) -> bool:
    if gen != _THEME_GEN:
        return False
    m = w.model()
    wb = w.blockSignals(True)
    mb = m.blockSignals(True) if m is not None else False
    touched = False
    try:
        cols = w.columnCount()
        for r in rows:
            for c in range(cols):
                if _harmonize_item(w.item(r, c), dark):
                    touched = True
    finally:
        if m is not None:
            m.blockSignals(mb)
        w.blockSignals(wb)
    return touched


def _schedule_table_rest(w: QTableWidget, dark: bool, pending_rows: list[int], gen: int) -> None:
    if not pending_rows or gen != _THEME_GEN:
        return
    chunk, rest = pending_rows[:150], pending_rows[150:]

    def _step() -> None:
        if gen != _THEME_GEN:
            return
        try:
            if _harmonize_table_rows(w, dark, chunk, gen):
                if dark:
                    w.setProperty("_has_dark_cells", True)
            if rest:
                _schedule_table_rest(w, dark, rest, gen)
            else:
                if not dark:
                    w.setProperty("_has_dark_cells", False)
                w.viewport().update()
        except RuntimeError:
            pass

    QTimer.singleShot(0, _step)


def _harmonize_widget(w: QWidget, dark: bool) -> None:
    if isinstance(w, QMainWindow) or w.objectName() in ("lockOverlay", "lockHdr", "brandBox", "sidebarBox", "sidebar"):
        return
    if w.property("_themed_dark") is dark:
        return
    if not w.property("_is_style_root"):
        cur = w.styleSheet()
        orig = w.property("_light_qss")
        if dark:
            if cur:
                if orig is None:
                    w.setProperty("_light_qss", cur)
                    orig = cur
                new_qss = transform_inline_qss(orig)
                if new_qss != cur:
                    w.setStyleSheet(new_qss)
        else:
            if orig is not None and cur != orig:
                w.setStyleSheet(orig)

    if isinstance(w, QLabel):
        txt = w.text()
        orig_html = w.property("_light_html")
        if dark:
            if txt and ("color:" in txt or "background:" in txt):
                if orig_html is None:
                    w.setProperty("_light_html", txt)
                    orig_html = txt
                new_html = transform_inline_qss(orig_html)
                if new_html != txt:
                    w.setText(new_html)
        else:
            if orig_html is not None and txt != orig_html:
                w.setText(orig_html)

    if isinstance(w, QListWidget) and w.objectName() != "sidebar":
        if dark or w.property("_has_dark_cells"):
            m = w.model()
            wb = w.blockSignals(True)
            mb = m.blockSignals(True) if m is not None else False
            touched = False
            try:
                for i in range(w.count()):
                    if _harmonize_item(w.item(i), dark):
                        touched = True
            finally:
                if m is not None:
                    m.blockSignals(mb)
                w.blockSignals(wb)
            w.setProperty("_has_dark_cells", bool(dark and touched))
            w.viewport().update()
    elif isinstance(w, QTableWidget):
        if dark or w.property("_has_dark_cells"):
            rc = w.rowCount()
            if rc <= 120:
                touched = _harmonize_table_rows(w, dark, range(rc), _THEME_GEN)
                w.setProperty("_has_dark_cells", bool(dark and touched))
                w.viewport().update()
            else:
                vp = w.viewport()
                first = w.rowAt(0)
                if first < 0:
                    first = 0
                last = w.rowAt(max(0, vp.height() - 1))
                if last < 0:
                    last = min(rc - 1, first + 40)
                lo = max(0, first - 20)
                hi = min(rc, last + 25)
                touched = _harmonize_table_rows(w, dark, range(lo, hi), _THEME_GEN)
                if dark and touched:
                    w.setProperty("_has_dark_cells", True)
                w.viewport().update()
                rest = list(range(0, lo)) + list(range(hi, rc))
                if rest:
                    _schedule_table_rest(w, dark, rest, _THEME_GEN)
                elif not dark:
                    w.setProperty("_has_dark_cells", False)
    w.setProperty("_themed_dark", dark)


def retheme_widget_tree(root: QWidget, dark: bool, visible_only: bool = False) -> None:
    if root is None:
        return
    own_disabled = root.testAttribute(Qt.WidgetAttribute.WA_UpdatesDisabled)
    if not own_disabled:
        root.setUpdatesEnabled(False)
    try:
        stack = [root]
        while stack:
            w = stack.pop()
            if visible_only and w is not root and w.isHidden():
                continue
            _harmonize_widget(w, dark)
            for ch in w.children():
                if isinstance(ch, QWidget):
                    stack.append(ch)
    finally:
        if not own_disabled:
            root.setUpdatesEnabled(True)
            root.update()


_PENDING_RETHEME: list[QWidget] = []
_RETHEME_SCHEDULED = False


def _flush_pending_retheme() -> None:
    global _RETHEME_SCHEDULED
    _RETHEME_SCHEDULED = False
    batch = list(_PENDING_RETHEME)
    _PENDING_RETHEME.clear()
    seen: set[int] = set()
    for w in batch:
        wid = id(w)
        if wid in seen:
            continue
        seen.add(wid)
        try:
            if w.isVisible() and w.property("_themed_dark") is not _DARK_ENABLED:
                retheme_widget_tree(w, _DARK_ENABLED, visible_only=True)
        except RuntimeError:
            pass


_SIDEBAR_LIGHT = """
QWidget#sidebarBox { background: #0b1c36; }
QWidget#brandBox { background: #09162b; }
QListWidget#sidebar { background: #0b1c36; color: #e2e8f0; border: none; font-size: 13px; outline: 0; padding: 4px 0; }
QListWidget#sidebar::item { padding: 7px 12px; margin: 1px 8px; border-radius: 9px; border: none; }
QListWidget#sidebar::item:hover:!selected { background: #142c52; color: #ffffff; }
QListWidget#sidebar::item:selected { background: #1e40af; color: #ffffff; font-weight: bold; border-right: 4px solid #d9a441; }
QWidget#sidebarBox QPushButton { background: #13294b; color: #e2e8f0; border: 1px solid #1e3a6d; border-radius: 9px; padding: 7px 12px; font-weight: bold; font-size: 12.5px; }
QWidget#sidebarBox QPushButton:hover { background: #1d3b6b; color: #ffffff; border-color: #2b5292; }
QWidget#sidebarBox QPushButton:pressed { background: #0f213d; }
QWidget#sidebarBox QScrollBar:vertical { background: #0b1c36; width: 6px; margin: 2px 0; border: none; }
QWidget#sidebarBox QScrollBar::handle:vertical { background: #223b66; border-radius: 3px; min-height: 24px; }
QWidget#sidebarBox QScrollBar::handle:vertical:hover { background: #33558f; }
QWidget#sidebarBox QScrollBar::add-line:vertical, QWidget#sidebarBox QScrollBar::sub-line:vertical { height: 0px; border: none; background: none; }
QWidget#sidebarBox QScrollBar::add-page:vertical, QWidget#sidebarBox QScrollBar::sub-page:vertical { background: none; }
QToolTip { background-color: #0f2547; color: #ffffff; border: 1px solid #d4a017; border-radius: 6px; padding: 6px 10px; font-size: 12.5px; font-weight: bold; }
"""

_SIDEBAR_DARK = """
QWidget#sidebarBox { background: #070d18; border-left: 1px solid #1e293b; }
QWidget#brandBox { background: #050912; }
QListWidget#sidebar { background: #070d18; color: #e2e8f0; border: none; font-size: 13px; outline: 0; padding: 4px 0; }
QListWidget#sidebar::item { padding: 7px 12px; margin: 1px 8px; border-radius: 9px; border: none; }
QListWidget#sidebar::item:hover:!selected { background: #13213a; color: #ffffff; }
QListWidget#sidebar::item:selected { background: #1e3a6d; color: #ffffff; font-weight: bold; border-right: 4px solid #d9a441; }
QWidget#sidebarBox QPushButton { background: #101b2e; color: #e2e8f0; border: 1px solid #1e2f4d; border-radius: 9px; padding: 7px 12px; font-weight: bold; font-size: 12.5px; }
QWidget#sidebarBox QPushButton:hover { background: #182947; color: #ffffff; border-color: #2b4470; }
QWidget#sidebarBox QPushButton:pressed { background: #0b1322; }
QWidget#sidebarBox QScrollBar:vertical { background: #070d18; width: 6px; margin: 2px 0; border: none; }
QWidget#sidebarBox QScrollBar::handle:vertical { background: #1e2f4d; border-radius: 3px; min-height: 24px; }
QWidget#sidebarBox QScrollBar::handle:vertical:hover { background: #2e4875; }
QWidget#sidebarBox QScrollBar::add-line:vertical, QWidget#sidebarBox QScrollBar::sub-line:vertical { height: 0px; border: none; background: none; }
QWidget#sidebarBox QScrollBar::add-page:vertical, QWidget#sidebarBox QScrollBar::sub-page:vertical { background: none; }
QToolTip { background-color: #0f172a; color: #ffffff; border: 1px solid #d4a017; border-radius: 6px; padding: 6px 10px; font-size: 12.5px; font-weight: bold; }
"""

_TOPBAR_LIGHT = """
QWidget { color: #0f172a; font-family: "@FONT@", "Cairo", "Segoe UI", Tahoma, Arial; font-size: 13px; }
QFrame#topbar { background: #ffffff; border-bottom: 1px solid #e2e8f0; }
QLabel { background: transparent; }
QLabel#fieldLabel { color: #334155; font-weight: bold; }
QPushButton { background: #1d4ed8; color: #ffffff; border: none; border-radius: 9px; padding: 5px 12px; font-weight: bold; }
QPushButton[kind="gray"] { background: #eef2f7; color: #0f172a; border: 1px solid #cbd5e1; }
QPushButton[kind="gray"]:hover { background: #e2e8f0; }
QPushButton[kind="seg"] { background: #f1f5f9; color: #334155; border: 1px solid #cbd5e1; border-radius: 8px; padding: 5px 12px; font-weight: bold; }
QPushButton[kind="seg"]:checked { background: #1d4ed8; color: #ffffff; border-color: #1d4ed8; }
QToolTip { background-color: #0f2547; color: #ffffff; border: 1px solid #d4a017; border-radius: 6px; padding: 6px 10px; font-size: 12.5px; font-weight: bold; }
"""

_TOPBAR_DARK = """
QWidget { color: #f8fafc; font-family: "@FONT@", "Cairo", "Segoe UI", Tahoma, Arial; font-size: 13px; }
QFrame#topbar { background: #0f172a; border-bottom: 1px solid #1e293b; }
QLabel { background: transparent; }
QLabel#fieldLabel { color: #cbd5e1; font-weight: bold; }
QPushButton { background: #2563eb; color: #ffffff; border: none; border-radius: 9px; padding: 5px 12px; font-weight: bold; }
QPushButton[kind="gray"] { background: #1e293b; color: #f1f5f9; border: 1px solid #334155; }
QPushButton[kind="gray"]:hover { background: #283548; }
QPushButton[kind="seg"] { background: #162238; color: #e2e8f0; border: 1px solid #2b3c58; border-radius: 8px; padding: 5px 12px; font-weight: bold; }
QPushButton[kind="seg"]:checked { background: #2563eb; color: #ffffff; border-color: #3b82f6; }
QToolTip { background-color: #0f172a; color: #ffffff; border: 1px solid #d4a017; border-radius: 6px; padding: 6px 10px; font-size: 12.5px; font-weight: bold; }
"""


def _sheet_for_target(target: QWidget, dark: bool, font_fam: str, full_style: str) -> str:
    oname = target.objectName()
    if oname == "sidebarBox":
        return _SIDEBAR_DARK if dark else _SIDEBAR_LIGHT
    if oname == "topbar":
        return (_TOPBAR_DARK if dark else _TOPBAR_LIGHT).replace("@FONT@", font_fam)
    return full_style


def apply_scoped_style(target: QWidget | None, dark: bool) -> None:
    """تطبيق الـ stylesheet وتكييف كل عناصر الجزء (بما فيها المخفية كالفلاتر) في مرور cascade واحد بلا أي بقايا من الثيم السابق."""
    if target is None:
        return
    from . import ui
    font_fam = getattr(ui, "APP_FONT_FAMILY", "")
    need_sheet = (target.property("_sheet_dark") is not dark) or (target.property("_sheet_font") != font_fam)
    need_tree = (target.property("_themed_dark") is not dark)
    if not need_sheet and not need_tree:
        return
    own_disabled = target.testAttribute(Qt.WidgetAttribute.WA_UpdatesDisabled)
    if not own_disabled:
        target.setUpdatesEnabled(False)
    try:
        # تكييف الأبناء قبل تطبيق stylesheet الحاوية يقلّص الـ cascade إلى مرور واحد ويشمل العناصر المخفية (الفلاتر/التبويبات)
        target.setProperty("_is_style_root", True)
        retheme_widget_tree(target, dark, visible_only=False)
        if need_sheet:
            target.setStyleSheet(_sheet_for_target(target, dark, font_fam, ui.STYLE))
            target.setProperty("_sheet_dark", dark)
            target.setProperty("_sheet_font", font_fam)
    finally:
        if not own_disabled:
            target.setUpdatesEnabled(True)
            target.update()


def apply_to_window(win: QWidget, dark: bool) -> None:
    """تطبيق الثيم بسرعة فائقة على النافذة الرئيسية (الشريط العلوي + القائمة الجانبية + الصفحة المفتوحة حاليًا فقط)."""
    if win is None:
        return
    own_disabled = win.testAttribute(Qt.WidgetAttribute.WA_UpdatesDisabled)
    if not own_disabled:
        win.setUpdatesEnabled(False)
    try:
        if isinstance(win, QMainWindow):
            win.setProperty("_light_qss", None)
            if win.styleSheet():
                win.setStyleSheet("")
            bg_col = QColor("#0b1220" if dark else "#f3f5f9")
            cw = win.centralWidget()
            if cw is not None:
                if cw.styleSheet():
                    cw.setStyleSheet("")
                cw.setAutoFillBackground(True)
                pal = cw.palette()
                pal.setColor(QPalette.ColorRole.Window, bg_col)
                cw.setPalette(pal)
            topbar = win.findChild(QWidget, "topbar")
            sidebar = win.findChild(QWidget, "sidebarBox")
            stack = getattr(win, "stack", None)
            if isinstance(stack, QStackedWidget):
                stack.setAutoFillBackground(True)
                spal = stack.palette()
                spal.setColor(QPalette.ColorRole.Window, bg_col)
                stack.setPalette(spal)
            cur_page = stack.currentWidget() if isinstance(stack, QStackedWidget) else None
            if topbar is not None or sidebar is not None or cur_page is not None:
                for part in (topbar, sidebar, cur_page):
                    if part is not None:
                        apply_scoped_style(part, dark)
            else:
                apply_scoped_style(win, dark)
        else:
            apply_scoped_style(win, dark)
    finally:
        if not own_disabled:
            win.setUpdatesEnabled(True)
            win.update()


class _ThemePolishFilter(QObject):
    """فلتر خفيف يضمن تكييف أي صفحة مخفية في QStackedWidget أو نافذة حوارية أو بطاقة جديدة فور ظهورها مع الوضع الحالي."""

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        global _RETHEME_SCHEDULED
        if event.type() == QEvent.Type.Show and isinstance(obj, QWidget):
            parent = obj.parent()
            is_stacked_page = isinstance(parent, QStackedWidget)
            is_dialog_win = obj.isWindow() and not isinstance(obj, QMainWindow)
            if is_stacked_page or is_dialog_win:
                from . import ui
                font_fam = getattr(ui, "APP_FONT_FAMILY", "")
                if (obj.property("_sheet_dark") is not _DARK_ENABLED) or (obj.property("_sheet_font") != font_fam):
                    apply_scoped_style(obj, _DARK_ENABLED)
                elif obj.property("_themed_dark") is not _DARK_ENABLED:
                    retheme_widget_tree(obj, _DARK_ENABLED, visible_only=False)
            elif obj.property("_themed_dark") is not _DARK_ENABLED:
                if (
                    obj.objectName() in ("pcard", "card", "vcard", "visitCard", "distCard", "voyageCard", "page", "filterGroup", "viewAsBanner", "accountCard", "personCard", "branchCard", "positionsCard")
                    or (isinstance(obj, QWidget) and bool(obj.styleSheet()))
                ):
                    _PENDING_RETHEME.append(obj)
                    if not _RETHEME_SCHEDULED:
                        _RETHEME_SCHEDULED = True
                        QTimer.singleShot(0, _flush_pending_retheme)
        return False


def _apply_palette(app: QApplication, dark: bool) -> None:
    pal = app.style().standardPalette()
    if dark:
        pal.setColor(QPalette.ColorRole.Window, QColor("#0b1220"))
        pal.setColor(QPalette.ColorRole.WindowText, QColor("#f8fafc"))
        pal.setColor(QPalette.ColorRole.Base, QColor("#0f172a"))
        pal.setColor(QPalette.ColorRole.AlternateBase, QColor("#17233a"))
        pal.setColor(QPalette.ColorRole.ToolTipBase, QColor("#0f172a"))
        pal.setColor(QPalette.ColorRole.ToolTipText, QColor("#ffffff"))
        pal.setColor(QPalette.ColorRole.Text, QColor("#f8fafc"))
        pal.setColor(QPalette.ColorRole.Button, QColor("#1e293b"))
        pal.setColor(QPalette.ColorRole.ButtonText, QColor("#f8fafc"))
        pal.setColor(QPalette.ColorRole.Highlight, QColor("#2563eb"))
        pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
        pal.setColor(QPalette.ColorRole.PlaceholderText, QColor("#94a3b8"))
    else:
        # تثبيت ألوان الوضع النهاري صراحةً حتى لا يتسرب Windows Dark Theme إلى جداول النوافذ الحوارية (مثل عرض حساب شخص)
        pal.setColor(QPalette.ColorRole.Window, QColor("#f3f5f9"))
        pal.setColor(QPalette.ColorRole.WindowText, QColor("#0f172a"))
        pal.setColor(QPalette.ColorRole.Base, QColor("#ffffff"))
        pal.setColor(QPalette.ColorRole.AlternateBase, QColor("#f8fafc"))
        pal.setColor(QPalette.ColorRole.ToolTipBase, QColor("#0f2547"))
        pal.setColor(QPalette.ColorRole.ToolTipText, QColor("#ffffff"))
        pal.setColor(QPalette.ColorRole.Text, QColor("#0f172a"))
        pal.setColor(QPalette.ColorRole.Button, QColor("#eef2f7"))
        pal.setColor(QPalette.ColorRole.ButtonText, QColor("#0f172a"))
        pal.setColor(QPalette.ColorRole.Highlight, QColor("#1d4ed8"))
        pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
        pal.setColor(QPalette.ColorRole.PlaceholderText, QColor("#64748b"))
    app.setPalette(pal)


def _theme_state_key() -> str:
    """مفتاح مستقل لكل حساب مستخدم حتى يحتفظ كل أكونت بوضعه المفضّل (ليلي/نهاري)."""
    from . import security
    me = security.current()
    uname = (me.username if me and me.username else "").strip().lower()
    return f"theme:{uname}" if uname else "theme"


def set_dark_mode(dark: bool, app: QApplication | None = None) -> bool:
    """تبديل فوري للوضع الليلي/النهاري (~100-150ms) عبر تطبيق الـ stylesheet على الصفحة النشطة والشريط العلوي والجانبي فقط مع تكييف كسول للصفحات المخفية عند فتحها."""
    global _DARK_ENABLED, _FILTER, _THEME_GEN
    _DARK_ENABLED = bool(dark)
    _THEME_GEN += 1
    from . import ui
    target_app = app or QApplication.instance()
    if target_app is not None:
        if _FILTER is None:
            _FILTER = _ThemePolishFilter(target_app)
            target_app.installEventFilter(_FILTER)
        _apply_palette(target_app, _DARK_ENABLED)
    ui.STYLE = ui.build_style(ui.APP_FONT_FAMILY)
    if target_app is not None:
        if target_app.styleSheet():
            target_app.setStyleSheet("")
        wins = [w for w in target_app.topLevelWidgets() if w.isVisible()]
        for w in wins:
            apply_to_window(w, _DARK_ENABLED)
    try:
        ui._state_set("ui", _theme_state_key(), "dark" if _DARK_ENABLED else "light")
    except Exception:
        pass
    return _DARK_ENABLED


def load_saved_theme(app: QApplication | None = None) -> bool:
    """استعادة الوضع المحفوظ (ليلي/نهاري) للحساب الحالي عند تشغيل البرنامج."""
    from . import ui
    saved = str(ui._state_get("ui", _theme_state_key(), "light") or "light").strip().lower()
    return set_dark_mode(saved == "dark", app=app)
