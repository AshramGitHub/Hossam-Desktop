"""نظام الوضع الليلي (Night Mode) الموحّد لبرنامج إدارة المكاتبات والإشارات:
- لوحة ألوان بحرية داكنة متناسقة (Deep Naval Midnight + Slate Navy + Gold Accent).
- تكييف تلقائي غير مُتلِف لكل البطاقات والجداول والقوائم والنصوص الملوّنة داخل النوافذ الحالية والمستقبلية،
  مع استعادة فورية ودقيقة للوضع النهاري عند التبديل."""
from __future__ import annotations

import re

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QPalette
from PySide6.QtWidgets import QApplication, QLabel, QListWidget, QMainWindow, QTableWidget, QWidget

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
}

_CELL_BG_MAP = {
    "#ffffff": "#131d31",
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

_PROP_RE = re.compile(
    r"(?P<prop>background-color|background|border-color|border-top|border-bottom|border-left|border-right|border|color)"
    r"\s*:\s*(?P<val>[^;{}]+)",
    re.IGNORECASE,
)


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
    return _CELL_BG_MAP.get(color.strip().lower(), _BG_MAP.get(color.strip().lower(), color))


def _map_qss_color(prop: str, val: str) -> str:
    p = prop.lower()
    if p in ("background", "background-color"):
        table = _BG_MAP
    elif p.startswith("border"):
        table = _BORDER_MAP
    else:
        table = _FG_MAP
    out = val
    for src, dst in table.items():
        if src.startswith("#"):
            out = re.sub(re.escape(src) + r"(?![0-9a-fA-F])", dst, out, flags=re.IGNORECASE)
        else:
            out = re.sub(r"\b" + re.escape(src) + r"\b", dst, out, flags=re.IGNORECASE)
    return out


def transform_inline_qss(qss: str) -> str:
    """يحوّل الألوان النهارية داخل inline stylesheet إلى ألوان ليلية متناسقة دون الإضرار بالـ gradients أو ألوان التمييز."""
    if not qss:
        return qss
    return _PROP_RE.sub(lambda m: f"{m.group('prop')}: {_map_qss_color(m.group('prop'), m.group('val'))}", qss)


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
            if hx in _CELL_BG_MAP:
                if it.data(_ROLE_ORIG_BG) is None:
                    it.setData(_ROLE_ORIG_BG, hx)
                it.setBackground(QBrush(QColor(_CELL_BG_MAP[hx])))
                changed = True
        fg = it.foreground()
        if fg.style() != 0 and fg.color().isValid():
            hx = fg.color().name().lower()
            if hx in _FG_MAP:
                if it.data(_ROLE_ORIG_FG) is None:
                    it.setData(_ROLE_ORIG_FG, hx)
                it.setForeground(QBrush(QColor(_FG_MAP[hx])))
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


def _harmonize_widget(w: QWidget, dark: bool) -> None:
    if isinstance(w, QMainWindow) or w.objectName() in ("lockOverlay", "lockHdr", "brandBox", "sidebarBox", "sidebar"):
        return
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
            touched = False
            for i in range(w.count()):
                if _harmonize_item(w.item(i), dark):
                    touched = True
            w.setProperty("_has_dark_cells", bool(dark and touched))
    elif isinstance(w, QTableWidget):
        if dark or w.property("_has_dark_cells"):
            touched = False
            for r in range(w.rowCount()):
                for c in range(w.columnCount()):
                    if _harmonize_item(w.item(r, c), dark):
                        touched = True
            w.setProperty("_has_dark_cells", bool(dark and touched))


def retheme_widget_tree(root: QWidget, dark: bool) -> None:
    if root is None:
        return
    was_enabled = root.updatesEnabled()
    root.setUpdatesEnabled(False)
    try:
        _harmonize_widget(root, dark)
        for child in root.findChildren(QWidget):
            _harmonize_widget(child, dark)
    finally:
        root.setUpdatesEnabled(was_enabled)
        root.update()


class _ThemePolishFilter(QObject):
    """فلتر خفيف يضمن تكييف أي نافذة أو بطاقة أو جدول يُفتح أو يُحدَّث أثناء تفعيل الوضع الليلي."""

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if _DARK_ENABLED and event.type() == QEvent.Type.Show and isinstance(obj, QWidget):
            if obj.isWindow() or obj.objectName() in ("pcard", "card", "page", "filterGroup", "viewAsBanner", "accountCard"):
                QTimer.singleShot(0, obj, lambda w=obj: retheme_widget_tree(w, True) if _DARK_ENABLED else None)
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
    app.setPalette(pal)


def _theme_state_key() -> str:
    """مفتاح مستقل لكل حساب مستخدم حتى يحتفظ كل أكونت بوضعه المفضّل (ليلي/نهاري)."""
    from . import security
    me = security.current()
    uname = (me.username if me and me.username else "").strip().lower()
    return f"theme:{uname}" if uname else "theme"


def set_dark_mode(dark: bool, app: QApplication | None = None) -> bool:
    """تبديل الوضع الليلي/النهاري فورًا بدون تهنيج على التطبيق بالكامل وحفظ تفضيل الحساب الحالي."""
    global _DARK_ENABLED, _FILTER
    _DARK_ENABLED = bool(dark)
    from . import ui
    target_app = app or QApplication.instance()
    if target_app is not None:
        if _FILTER is None:
            _FILTER = _ThemePolishFilter(target_app)
            target_app.installEventFilter(_FILTER)
        _apply_palette(target_app, _DARK_ENABLED)
    ui.STYLE = ui.build_style(ui.APP_FONT_FAMILY)
    if target_app is not None:
        wins = list(target_app.topLevelWidgets())
        for w in wins:
            w.setUpdatesEnabled(False)
        try:
            for w in wins:
                if isinstance(w, QMainWindow):
                    w.setProperty("_light_qss", None)
                    if w.styleSheet():
                        w.setStyleSheet("")
            target_app.setStyleSheet(ui.STYLE)
            for w in wins:
                retheme_widget_tree(w, _DARK_ENABLED)
        finally:
            for w in wins:
                w.setUpdatesEnabled(True)
                w.update()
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
