"""واجهة البرنامج (PySide6) - عربي من اليمين لليسار."""
from __future__ import annotations

import functools
import html
import inspect
import logging
import os
import sys
import threading
import time
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QDate, QDateTime, QDir, QEvent, QItemSelectionModel, QObject, QRect, QSize, Qt, QTime, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QFontDatabase, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QAbstractScrollArea, QAbstractSpinBox, QApplication, QCheckBox, QComboBox, QDateEdit, QDateTimeEdit, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLayout, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QStackedWidget, QTabWidget, QTableWidget, QTableWidgetItem, QTimeEdit, QVBoxLayout, QWidget)

from . import clock, favorites, flowmath, links, perf, reports, security, status_style, textutil, ui_table, viewscope, workflow
from . import services as sv
from .database import BACKUP_DIR, DATA_DIR, DB_PATH, EXPORT_DIR
from .security import AppError, PermissionDenied

RESTART_CODE = 1000  # خروج التطبيق بهذا الكود = العودة لشاشة تسجيل الدخول

log = logging.getLogger(__name__)


@contextmanager
def busy_cursor():
    """مؤشر انتظار أثناء العمليات الطويلة (النسخ الاحتياطي، الاستعادة، التصدير) مع ضمان إعادته حتى عند الخطأ."""
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        yield
    finally:
        QApplication.restoreOverrideCursor()


def exec_dialog(dlg: QDialog) -> int:
    """يشغّل نافذة حوارية ويحرر ذاكرتها بعد الإغلاق لمنع تسريب النوافذ المؤقتة."""
    try:
        return dlg.exec()
    finally:
        dlg.deleteLater()


def _is_alive(obj) -> bool:
    """يتحقق أن كائن Qt/C++ ما زال صالحًا ولم يُحذف."""
    if obj is None:
        return False
    try:
        from shiboken6 import isValid
        return bool(isValid(obj))
    except Exception:
        return True


def toast(parent: QWidget | None, message: str, kind: str = "success", msec: int = 2600) -> None:
    """إشعار خفيف غير مقاطع يظهر أسفل النافذة ويختفي تلقائيًا بدل نوافذ QMessageBox المتكررة للنجاح."""
    try:
        host = parent.window() if (parent is not None and _is_alive(parent)) else QApplication.activeWindow()
    except RuntimeError:
        host = QApplication.activeWindow()
    if not _is_alive(host):
        return
    bg = {"success": "#15803d", "info": "#14284b", "warn": "#b45309"}.get(kind, "#14284b")
    lbl = QLabel(message, host)
    lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lbl.setWordWrap(True)
    lbl.setStyleSheet(
        f'background: {bg}; color: #ffffff; border-radius: 10px; padding: 9px 18px; '
        f'font-weight: bold; font-size: 13px; border: 1px solid rgba(255,255,255,0.25);'
    )
    lbl.adjustSize()
    max_w = max(240, host.width() - 60)
    if lbl.width() > max_w:
        lbl.setFixedWidth(max_w)
        lbl.adjustSize()
    x = max(16, (host.width() - lbl.width()) // 2)
    y = max(16, host.height() - lbl.height() - 26)
    lbl.move(x, y)
    lbl.show()
    lbl.raise_()

    def _close():
        if _is_alive(lbl):
            try:
                lbl.hide()
                lbl.deleteLater()
            except RuntimeError:
                pass

    QTimer.singleShot(msec, lbl, _close)


def _seg_radius(i: int, total: int) -> str:
    """زوايا مستديرة صالحة في Qt QSS لأزرار الشريط القطعي (RTL: الأول يمينًا والأخير يسارًا)."""
    if total <= 1:
        return "border-radius: 9px;"
    if i == 0:
        return "border-top-right-radius: 9px; border-bottom-right-radius: 9px; border-top-left-radius: 0px; border-bottom-left-radius: 0px;"
    if i == total - 1:
        return "border-top-left-radius: 9px; border-bottom-left-radius: 9px; border-top-right-radius: 0px; border-bottom-right-radius: 0px;"
    return "border-radius: 0px;"

_BASE_STYLE = """
QWidget { color: #0f172a; font-family: "@FONT@", "Cairo", "Segoe UI", Tahoma, Arial; font-size: 13px; }
QMainWindow, QDialog, QStackedWidget, QWidget#page { background: #f3f5f9; }
QLabel { background: transparent; }
QToolTip { background-color: #0f2547; color: #ffffff; border: 1px solid #d4a017; border-radius: 6px; padding: 6px 10px; font-size: 12.5px; font-weight: bold; }
QWidget#sidebarBox { background: #14284b; }
QWidget#brandBox { background: #0b1730; }
QListWidget#sidebar { background: #14284b; color: #cdd9ee; border: none; font-size: 13px; outline: 0; padding: 4px 0; }
QListWidget#sidebar::item { padding: 7px 12px; margin: 1px 8px; border-radius: 9px; border: none; }
QListWidget#sidebar::item:hover:!selected { background: #1d3a6b; color: #ffffff; }
QListWidget#sidebar::item:selected { background: #24477f; color: #ffffff; font-weight: bold; border-right: 4px solid #d9a441; }
QLabel#pageTitle { font-size: 21px; font-weight: bold; color: #14284b; padding-bottom: 2px; }
QLabel#pageSub { color: #64748b; font-size: 12px; }
QLabel#sectionTitle { font-size: 15px; font-weight: bold; color: #14284b; padding-top: 2px; }
QLabel#fieldLabel { font-weight: bold; color: #334155; font-size: 12px; }
QLabel#warn { color: #b91c1c; font-size: 13px; font-weight: bold; }
QFrame#card { background: #ffffff; border: 1px solid #e2e8f0; border-radius: 12px; }
QMenu { background: #ffffff; color: #0f172a; border: 1px solid #cbd5e1; border-radius: 10px; padding: 6px; }
QMenu::item { padding: 7px 18px; border-radius: 6px; }
QMenu::item:selected { background: #eff6ff; color: #14284b; font-weight: bold; }
QMenu::item:disabled { color: #94a3b8; }
QMenu::separator { height: 1px; background: #e2e8f0; margin: 4px 8px; }
QTabWidget::pane { background: #ffffff; border: 1px solid #e2e8f0; border-radius: 12px; top: -1px; }
QTabBar::tab { background: #e8edf4; color: #334155; border: 1px solid #cbd5e1; padding: 7px 16px; margin-left: 4px;
    border-top-left-radius: 9px; border-top-right-radius: 9px; font-weight: bold; }
QTabBar::tab:selected { background: #14284b; color: #ffffff; border-color: #14284b; }
QTabBar::tab:hover:!selected { background: #dbe3ee; }
QLineEdit, QComboBox, QDateEdit, QDateTimeEdit, QPlainTextEdit, QListWidget {
    background: #ffffff; color: #0f172a; border: 1px solid #cbd5e1; border-radius: 8px; padding: 4px 8px;
    selection-background-color: #1d4ed8; selection-color: white; }
QLineEdit:hover, QComboBox:hover, QDateEdit:hover { border: 1px solid #94a3b8; }
QLineEdit:focus, QComboBox:focus, QDateEdit:focus, QPlainTextEdit:focus { border: 2px solid #1d4ed8; }
QLineEdit:disabled, QComboBox:disabled, QDateEdit:disabled, QPlainTextEdit:disabled { background: #f1f5f9; color: #64748b; }
QComboBox QAbstractItemView { background: white; color: #0f172a; selection-background-color: #dbeafe; selection-color: #0f172a; border: 1px solid #cbd5e1; }
QComboBox::drop-down, QDateEdit::drop-down { border: none; width: 26px; }
QComboBox::down-arrow, QDateEdit::down-arrow { image: url(@ARROW@); width: 14px; height: 9px; }
QPushButton { background: #1d4ed8; color: white; border: none; border-radius: 9px; padding: 6px 14px; font-weight: bold; }
QPushButton:hover { background: #1e40af; }
QPushButton:pressed { background: #1e3a8a; }
QPushButton:disabled { background: #cbd5e1; color: #f8fafc; }
QPushButton#success { background: #15803d; } QPushButton#success:hover { background: #166534; }
QPushButton#danger { background: #dc2626; } QPushButton#danger:hover { background: #b91c1c; }
QPushButton#orange { background: #d97706; } QPushButton#orange:hover { background: #b45309; }
QPushButton#gray { background: #e8edf4; color: #334155; border: 1px solid #cbd5e1; }
QPushButton#gray:hover { background: #dbe3ee; }
QPushButton#gray:disabled { background: #f1f5f9; color: #94a3b8; }
QPushButton#side { background: rgba(255,255,255,0.08); color: #e2e8f0; border: 1px solid rgba(255,255,255,0.18); }
QPushButton#side:hover { background: rgba(255,255,255,0.16); }
QPushButton#sideLogout { background: #d9a441; color: #14284b; } QPushButton#sideLogout:hover { background: #e9b852; }
QTableWidget { background: white; alternate-background-color: #f8fafc; color: #0f172a; gridline-color: #eef2f7;
    border: 1px solid #e2e8f0; border-radius: 10px; selection-background-color: #dbeafe; selection-color: #0f172a; }
QTableWidget::item { padding: 4px 6px; }
QTableWidget::item:hover { background: #eff6ff; }
QHeaderView::section { background: #14284b; color: white; padding: 7px 8px; border: none; border-left: 1px solid #2b4570; font-weight: bold; }
QHeaderView::section:hover { background: #1d3a6b; }
QCheckBox { color: #0f172a; spacing: 8px; font-weight: bold; }
QCheckBox::indicator, QListWidget::indicator { width: 22px; height: 22px; border: 2px solid #1d4ed8; border-radius: 6px; background: #ffffff; }
QCheckBox::indicator:hover, QListWidget::indicator:hover { border-color: #1e3a8a; background: #eff6ff; }
QCheckBox::indicator:checked, QListWidget::indicator:checked { background: #1d4ed8; border-color: #1d4ed8; image: url(@CHECK@); }
QCheckBox::indicator:disabled, QListWidget::indicator:disabled { border-color: #94a3b8; background: #e2e8f0; }
QCheckBox::indicator:checked:disabled, QListWidget::indicator:checked:disabled { background: #15803d; border-color: #15803d; image: url(@CHECK@); }
QListWidget::item { padding: 8px 6px; border-bottom: 1px solid #eef2f7; }
QListWidget::item:hover { background: #eff6ff; }
QListWidget::item:selected { background: #dbeafe; color: #0f172a; }
QMessageBox { background: white; }
QScrollBar:vertical { background: transparent; width: 12px; margin: 2px; }
QScrollBar::handle:vertical { background: #b6c2d3; border-radius: 5px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: #94a3b8; }
QScrollBar:horizontal { background: transparent; height: 12px; margin: 2px; }
QScrollBar::handle:horizontal { background: #b6c2d3; border-radius: 5px; min-width: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
"""

RESOURCES = (Path(sys._MEIPASS) / "app" / "resources") if hasattr(sys, "_MEIPASS") else Path(__file__).parent / "resources"
APP_FONT_FAMILY = "Cairo"
_FONTS_LOADED = False


def build_style(font_family: str = APP_FONT_FAMILY) -> str:
    """يبني ورقة الأنماط بالخط المختار والوضع الحالي (نهاري/ليلي) مع مسارات الأيقونات الصحيحة."""
    from . import theme
    base = theme.DARK_BASE_STYLE if theme.is_dark() else _BASE_STYLE
    return (base
            .replace("@FONT@", font_family)
            .replace("@ARROW@", (RESOURCES / "arrow_down.png").as_posix())
            .replace("@CHECK@", (RESOURCES / "check.png").as_posix()))


STYLE = build_style(APP_FONT_FAMILY)


def load_app_fonts() -> str:
    """تحميل خط Cairo المدمج داخل app/resources/fonts ليعمل Offline على أي جهاز حتى لو لم يكن مثبّتًا في ويندوز."""
    global _FONTS_LOADED
    if not _FONTS_LOADED:
        fonts_dir = RESOURCES / "fonts"
        if fonts_dir.is_dir():
            for ext in ("*.ttf", "*.otf"):
                for font_file in sorted(fonts_dir.glob(ext)):
                    QFontDatabase.addApplicationFont(str(font_file))
        _FONTS_LOADED = True
    try:
        return sv.get_app_font()
    except Exception:
        return APP_FONT_FAMILY


def apply_app_font(app: QApplication | None = None, family: str | None = None) -> str:
    """يطبّق الخط المختار فورًا على التطبيق بالكامل والنوافذ المفتوحة دون الحاجة لإعادة التشغيل."""
    global STYLE, APP_FONT_FAMILY
    default_fam = load_app_fonts()
    fam = (family or default_fam or "Cairo").strip()
    APP_FONT_FAMILY = fam
    STYLE = build_style(fam)
    target_app = app or QApplication.instance()
    if target_app is not None:
        target_app.setFont(QFont(fam, 10))
        from . import theme as _thm
        _thm.set_dark_mode(_thm.is_dark(), app=target_app)
    return fam


class NoWheelFilter(QObject):
    """يمنع عجلة الماوس من تغيير قيم القوائم المنسدلة وحقول التاريخ والأرقام؛ ويمرّر التمرير للمنطقة القابلة للتمرير."""
    _GUARDED = (QComboBox, QAbstractSpinBox)

    def eventFilter(self, obj, event) -> bool:      # noqa: N802
        if event.type() == QEvent.Type.Wheel and isinstance(obj, self._GUARDED):
            parent = obj.parentWidget()
            while parent is not None and not isinstance(parent, QAbstractScrollArea):
                parent = parent.parentWidget()
            if parent is not None:
                QApplication.sendEvent(parent.viewport(), event)
            return True
        return False


def fit_dialog_to_screen(dlg: QDialog) -> None:
    """يضمن ألا تتجاوز أي نافذة حوارية أبعاد الشاشة المتاحة وألا يُدفع شريط عنوانها خارج الشاشة حتى على الدقات المنخفضة."""
    screen = dlg.screen() or QApplication.primaryScreen()
    if screen is None:
        return
    avail = screen.availableGeometry()
    max_w = max(360, avail.width() - 28)
    max_h = max(320, avail.height() - 56)
    if dlg.minimumWidth() > max_w:
        dlg.setMinimumWidth(max_w)
    if dlg.minimumHeight() > max_h:
        dlg.setMinimumHeight(max_h)
    w = min(max(dlg.width(), dlg.sizeHint().width()), max_w)
    h = min(max(dlg.height(), dlg.sizeHint().height()), max_h)
    dlg.resize(w, h)
    x = max(avail.left() + 8, avail.left() + (avail.width() - w) // 2)
    y = max(avail.top() + 8, avail.top() + (avail.height() - h) // 2)
    dlg.move(x, y)


class ResponsiveDialogFilter(QObject):
    """حارس عالمي على مستوى التطبيق: يمنع أي QDialog من الخروج عن حدود الشاشة عند فتحه على أي دقة أو DPI."""

    def eventFilter(self, obj, event) -> bool:      # noqa: N802
        if event.type() == QEvent.Type.Show and isinstance(obj, QDialog) and not isinstance(obj, QMessageBox):
            QTimer.singleShot(0, obj, lambda d=obj: _safe_fit(d))
        return False


def _safe_fit(dlg: QDialog) -> None:
    if not _is_alive(dlg):
        return
    try:
        if dlg.isVisible():
            fit_dialog_to_screen(dlg)
    except RuntimeError:
        pass


def install_wheel_guard(app: QApplication) -> None:
    app._wheel_guard = NoWheelFilter(app)       # نحتفظ بمرجع حتى لا يُحذف
    app.installEventFilter(app._wheel_guard)
    app._responsive_guard = ResponsiveDialogFilter(app)
    app.installEventFilter(app._responsive_guard)

BRAND_TITLE = "نظام إدارة ومتابعة المكاتبات والإشارات"
BRAND_SHIP = "سجم القدير"
APP_VERSION = "1.0"
DEVELOPER = "Developed by LT/ Mohammed Hossam"
COPYRIGHT = f"حقوق النشر © 2026  |  الإصدار {APP_VERSION}"


def app_icon() -> QIcon:
    """أيقونة البرنامج (app/resources/app_icon.png). لتغييرها استبدل الملف بصورة مركبك."""
    path = RESOURCES / "app_icon.png"
    return QIcon(str(path)) if path.exists() else QIcon()


def logo_label(size: int) -> QLabel | None:
    """شعار الجهة (app/resources/logo.png) بحجم مناسب، أو None لو الملف غير موجود. لتغييره استبدل الملف."""
    path = RESOURCES / "logo.png"
    if not path.exists():
        return None
    pm = QPixmap(str(path)).scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    if pm.isNull():
        return None
    lbl = QLabel(); lbl.setPixmap(pm); lbl.setFixedSize(pm.size())
    lbl.setStyleSheet("background: transparent; border: none;")
    lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    return lbl


def brand_header(ship_size: int = 120, title_px: int = 22, light: bool = False, show_ship: bool = True) -> QWidget:
    """رأس الشاشة: صورة المركب، ثم عنوان النظام، وتحته اسم المركب."""
    box = QWidget()
    lay = QVBoxLayout(box); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(4)
    path = RESOURCES / "ship.png"
    if show_ship and path.exists():
        pic = QLabel(); pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pm = QPixmap(str(path)).scaled(ship_size, ship_size, Qt.AspectRatioMode.KeepAspectRatio,
                                       Qt.TransformationMode.SmoothTransformation)
        pic.setPixmap(pm)
        lay.addWidget(pic)
    color, sub = ("#ffffff", "#ffd86b") if light else ("#14284b", "#b7791f")
    title = QLabel(BRAND_TITLE); title.setAlignment(Qt.AlignmentFlag.AlignCenter); title.setWordWrap(True)
    title.setStyleSheet(f"font-size: {title_px}px; font-weight: bold; color: {color};")
    ship = QLabel(BRAND_SHIP); ship.setAlignment(Qt.AlignmentFlag.AlignCenter)
    ship.setStyleSheet(f"font-size: {title_px - 2}px; font-weight: bold; color: {sub};")
    lay.addWidget(title); lay.addWidget(ship)
    return box

STATUS_COLORS = {"جديدة": "#1565c0", "قيد الإجراء": "#ef6c00", "تم الرد": "#2e7d32",
                 "مغلقة": "#546e7a", "مؤجلة": "#6a1b9a", "ملغاة": "#c62828"}
IMPORTANCE_COLORS = {"عاجلة": "#dc2626", "مهمة": "#d97706"}
TYPE_COLORS = {"وارد": "#0f766e", "صادر": "#6d28d9"}
STAT_COLORS = {"إجمالي المكاتبات": "#1e88e5", "إجمالي الوارد": "#00897b", "إجمالي الصادر": "#5e35b1",
               "المكاتبات الجديدة": "#1565c0", "قيد الإجراء": "#ef6c00", "تم الرد": "#2e7d32",
               "المغلقة": "#546e7a", "العاجلة": "#d32f2f"}


# ---------------------------------------------------------------- أدوات مساعدة
def safe(fn):
    """التقاط أي خطأ وعرض رسالة عربية بدل ظهور تفاصيل بايثون."""
    wanted = len(inspect.signature(fn).parameters) - 1   # عدد معاملات الدالة غير self (مثل row, col في cellClicked)

    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        try:
            return fn(self, *args[:wanted], **kwargs)   # إشارات Qt (مثل clicked) ترسل معاملات زائدة تُتجاهل؛ والمعاملات المسماة (مثل force=True) تُمرَّر كما هي
        except PermissionDenied as e:
            QMessageBox.warning(self, "غير مسموح", str(e))
        except AppError as e:
            QMessageBox.warning(self, "تنبيه", str(e))
        except FileNotFoundError:
            log.exception("ملف غير موجود")
            QMessageBox.critical(self, "خطأ", "الملف غير موجود، ربما تم نقله أو حذفه.")
        except PermissionError:
            log.warning("صلاحية غير كافية في %s", fn.__name__)
            QMessageBox.warning(self, "تنبيه صلاحيات السيرفر",
                                "هذا الجهاز لا يملك صلاحية الكتابة/التعديل على هذا المجلد على السيرفر.\n"
                                "يمكنك التصفح وفتح المرفقات بشكل طبيعي.")
        except TimeoutError:
            log.warning("انشغال مؤقت في قاعدة البيانات في %s", fn.__name__)
            QMessageBox.warning(self, "تنبيه", "قاعدة البيانات مشغولة لحظيًا بعملية أخرى على السيرفر. أعد المحاولة بعد ثوانٍ.")
        except Exception as exc:
            msg_l = str(exc).lower()
            if "readonly" in msg_l or "read-only" in msg_l:
                log.warning("قاعدة البيانات للقراءة فقط في %s", fn.__name__)
                QMessageBox.warning(self, "تنبيه صلاحيات السيرفر",
                                    "هذا الجهاز يملك صلاحية قراءة فقط على قاعدة البيانات على السيرفر.\n"
                                    "يمكنك التصفح وفتح المرفقات، ولا يمكن حفظ تعديلات من هذا الجهاز.")
                return
            if "database is locked" in msg_l or "database is busy" in msg_l:
                log.warning("انشغال مؤقت في قاعدة البيانات في %s", fn.__name__)
                QMessageBox.warning(self, "تنبيه", "قاعدة البيانات مشغولة لحظيًا بعملية أخرى على السيرفر. أعد المحاولة بعد ثوانٍ.")
                return
            log.exception("خطأ غير متوقع في %s", fn.__name__)
            QMessageBox.critical(self, "خطأ", "حدث خطأ غير متوقع. تم تسجيل التفاصيل في ملف السجل (logs/application.log).")
    return wrapper


def ask(parent, text: str) -> bool:
    box = QMessageBox(QMessageBox.Icon.Question, "تأكيد", text, parent=parent)
    yes = box.addButton("نعم", QMessageBox.ButtonRole.YesRole)
    box.addButton("لا", QMessageBox.ButtonRole.NoRole)
    box.exec()
    return box.clickedButton() is yes


def info(parent, text: str) -> None:
    QMessageBox.information(parent, "تنبيه", text)


def warn(parent, text: str) -> None:
    QMessageBox.warning(parent, "تنبيه", text)


def fmt(d: date | None) -> str:
    return d.strftime("%d/%m/%Y") if d else ""


def make_date_edit(value: QDate | None = None) -> QDateEdit:
    edit = QDateEdit(value or QDate.currentDate())
    edit.setCalendarPopup(True)
    edit.setDisplayFormat("dd/MM/yyyy")
    return edit


def py_date(q: QDate) -> date:
    return date(q.year(), q.month(), q.day())


def page_title(text: str) -> QLabel:
    label = QLabel(text); label.setObjectName("pageTitle")
    return label


def make_card() -> QFrame:
    card = QFrame(); card.setObjectName("card")
    return card


class FilterBar:
    """زر «🔎 فلاتر» + بطاقة الفلاتر (مطوية افتراضيًا) بنفس تصميم وتفاعل مركز المتابعة، تُعاد استعمالها في الزيارات وطلعات الإبحار.
    الزر يعرض عدد الفلاتر الفعّالة، والبطاقة تحوي أي ويدجت يُمرَّر."""
    LABEL = "🔎  فلاتر"

    def __init__(self, inner: QWidget):
        self.card = make_card()
        pl = QVBoxLayout(self.card); pl.setContentsMargins(14, 12, 14, 12); pl.addWidget(inner)
        self.card.setVisible(False)
        self.button = make_button(self.LABEL, self._toggle, "gray"); self.button.setCheckable(True)

    def _toggle(self) -> None:
        self.card.setVisible(self.button.isChecked())

    def set_active(self, count: int) -> None:
        self.button.setText(self.LABEL + (f" ({count})" if count else ""))


class ActiveFiltersBar(QWidget):
    """شريط شرائح الفلاتر النشطة + زر «✕ مسح الفلاتر» السريع: يظهر بوضوح حتى عند طي قائمة الفلاتر."""

    def __init__(self, on_clear=None, parent=None):
        super().__init__(parent)
        self._on_clear = on_clear
        self.flow = FlowLayout(self, 0, 6, 4)
        self.setVisible(False)

    def update_chips(self, chips: list[tuple[str, object]], toggle_btn: QPushButton | None = None, base_label: str = "🔎  فلاتر") -> bool:
        while self.flow.count():
            it = self.flow.takeAt(0)
            w = it.widget()
            if w:
                w.hide(); w.setParent(None); w.deleteLater()
        for text, clear_fn in chips:
            b = QPushButton(f"{text}  ✕")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet("QPushButton { background: #e0ecff; color: #14284b; border: 1px solid #bfdbfe; "
                            "border-radius: 12px; padding: 2px 10px; font-size: 12px; font-weight: bold; }"
                            "QPushButton:hover { background: #dbeafe; }")
            b.clicked.connect(lambda _c=False, fn=clear_fn: fn())
            self.flow.addWidget(b)
        self.clear_btn: QPushButton | None = None
        if chips and self._on_clear is not None:
            clr = QPushButton("✕  مسح الفلاتر")
            clr.setCursor(Qt.CursorShape.PointingHandCursor)
            clr.setStyleSheet("QPushButton { background: #fef2f2; color: #b91c1c; border: 1px solid #fecaca; "
                              "border-radius: 12px; padding: 2px 10px; font-size: 12px; font-weight: bold; }"
                              "QPushButton:hover { background: #fee2e2; }")
            clr.clicked.connect(lambda _c=False: self._on_clear())
            self.flow.addWidget(clr)
            self.clear_btn = clr
        if toggle_btn is not None:
            toggle_btn.setText(f"{base_label} ({len(chips)})" if chips else base_label)
        self.setVisible(bool(chips))
        return bool(chips)


def panel_active_chips(p: "FilterPanel", search_box: QLineEdit | None = None, on_search_clear=None) -> list[tuple[str, object]]:
    """يجمع كل الفلاتر المفعّلة في FilterPanel لعرضها كشرائح واضحة مع إمكانية إلغاء كل فلتر بضغطة."""
    chips: list[tuple[str, object]] = []
    if search_box is not None:
        q = search_box.text().strip()
        if q:
            chips.append((f"بحث: {q[:24]}", lambda: (search_box.clear(), on_search_clear() if on_search_clear else None)))
    for name, combo in (("الوحدة", p.kind_box), ("النوع", p.type), ("السنة", p.year), ("الفرع", p.branch),
                        ("القسم", p.department), ("الضابط", p.person), ("العمل الإضافي", p.position),
                        ("الجهة الوارد منها", p.origin), ("الجهة الوارد إليها", p.directed_to),
                        ("الجهة الصادر إليها", p.outgoing), ("الرد", p.resp_req), ("حالة الرد", p.resp_status),
                        ("حالة العرض", p.pres_state), ("المرفقات", p.attach), ("الربط", p.linked)):
        if combo.currentData() is not None and combo.currentData() != "":
            chips.append((f"{name}: {combo.currentText()}", lambda c=combo: c.setCurrentIndex(0)))
    if p.favorite.currentData():
        chips.append(("⭐ مهم للغاية فقط", lambda: p.favorite.setCurrentIndex(0)))
    if p.d_range.combo.currentData() != "all":
        chips.append((f"التاريخ: {p.d_range.combo.currentText()}", lambda: p.d_range.set_preset("all")))
    if p.recv_range.combo.currentData() != "all":
        chips.append((f"الاستلام: {p.recv_range.combo.currentText()}", lambda: p.recv_range.set_preset("all")))
    return chips


def make_button(text: str, slot, name: str = "") -> QPushButton:
    button = QPushButton(text)
    if slot is not None:
        button.clicked.connect(slot)
    if name:
        button.setObjectName(name)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


class LookupPicker(QWidget):
    """اختيار من القوائم المُدارة (جهة / قسم) مع زر لإضافة عنصر جديد. يرجع رقم العنصر (id)."""
    def __init__(self, kind: str, label: str):
        super().__init__()
        self.kind, self.label = kind, label
        self.combo = QComboBox()
        self.combo.setMinimumHeight(34)
        self.btn_new = make_button("+ جديد", self.add_new, "success")
        add_perm = ("visits_manage" if kind in ("company", "visit_type")
                    else "voyages_manage" if kind == "voyage_category"
                    else "add_list_item" if kind in ("entity", "department")
                    else "manage_lists")
        self.btn_new.setEnabled(security.can(add_perm))
        row = QHBoxLayout(self); row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.combo, 1)
        row.addWidget(self.btn_new)
        self.set_value(None)

    def set_value(self, item_id: int | None, name: str = "") -> None:
        """يملأ القائمة بالعناصر المفعّلة؛ لو القيمة الحالية معطّلة تظهر مع كلمة (معطّل) حتى لا تضيع."""
        self.combo.clear()
        self.combo.addItem("— اختر —", None)
        for obj in sv.lookup_list(self.kind):
            self.combo.addItem(getattr(obj, "label", obj.name), obj.id)
        if item_id and self.combo.findData(item_id) < 0:
            self.combo.addItem(f"{name} (معطّل)", item_id)
        self.combo.setCurrentIndex(self.combo.findData(item_id) if item_id else 0)

    def value(self) -> int | None:
        return self.combo.currentData()

    @safe
    def add_new(self) -> None:
        dlg = QInputDialog(self.window())
        dlg.setWindowTitle("إضافة جديد")
        dlg.setLabelText(f"اكتب {self.label} الجديد:")
        dlg.setOkButtonText("إضافة"); dlg.setCancelButtonText("إلغاء")
        if not dlg.exec():
            return
        value = dlg.textValue().strip()
        if value:
            self.set_value(sv.lookup_add(self.kind, value), value)


def color_item(item: QTableWidgetItem, color: str | None, bold: bool = True) -> None:
    if color and item is not None:
        from . import theme
        if theme.is_dark():
            item.setData(theme._ROLE_ORIG_FG, color.strip().lower())
            tbl = item.tableWidget()
            if tbl is not None:
                tbl.setProperty("_has_dark_cells", True)
        item.setForeground(QBrush(QColor(theme.adapt_fg(color))))
        font = QFont(); font.setBold(bold); item.setFont(font)


class SortItem(QTableWidgetItem):
    """خلية جدول تدعم الترتيب الصحيح للأرقام والتواريخ."""
    def __init__(self, text: str, key=None):
        super().__init__(text)
        self.key = text if key is None else key

    def __lt__(self, other):
        return self.key < other.key if isinstance(other, SortItem) else super().__lt__(other)


def fmt_dt(d: datetime | None) -> str:
    return d.strftime("%d/%m/%Y %H:%M") if d else ""


class OptionalDate(QWidget):
    """خانة اختيار + تاريخ: التاريخ لا يُحفظ إلا لو الخانة مفعّلة."""
    changed = Signal()

    def __init__(self, label: str):
        super().__init__()
        self.check = QCheckBox(label)
        self.edit = make_date_edit()
        self.edit.setEnabled(False)
        row = QHBoxLayout(self); row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.check); row.addWidget(self.edit, 1)
        self.check.toggled.connect(self.edit.setEnabled)
        self.check.toggled.connect(lambda _c: self.changed.emit())
        self.edit.dateChanged.connect(lambda _d: self.changed.emit())

    def value(self) -> date | None:
        return py_date(self.edit.date()) if self.check.isChecked() else None

    def set_value(self, d) -> None:
        if d:
            self.edit.setDate(QDate(d.year, d.month, d.day))
        self.check.setChecked(bool(d))

    def clear(self) -> None:
        self.check.blockSignals(True); self.check.setChecked(False); self.check.blockSignals(False)
        self.edit.setEnabled(False)


class DateFilter(QWidget):
    """فلتر تاريخ يعمل بضغطة واحدة: اضغط على الحقل فيفتح التقويم، واختيار التاريخ يفعّل الفلتر فورًا، وزر ✕ يمسحه.
    (بدلًا من خانة اختيار منفصلة كانت تُنسى فيبدو الفلتر مغلقًا.)"""
    changed = Signal()
    EMPTY = QDate(1900, 1, 1)

    def __init__(self, label: str):
        super().__init__()
        self.edit = QDateEdit(self.EMPTY)
        self.edit.setCalendarPopup(True)
        self.edit.setDisplayFormat("dd/MM/yyyy")
        self.edit.setMinimumDate(self.EMPTY)
        self.edit.setSpecialValueText("اضغط لاختيار التاريخ")
        self.edit.setMinimumWidth(170)
        self.clear_btn = QPushButton("✕"); self.clear_btn.setFixedWidth(34); self.clear_btn.setObjectName("gray")
        self.clear_btn.setToolTip("مسح هذا الفلتر"); self.clear_btn.setStyleSheet("QPushButton { padding: 2px 0px; font-size: 15px; }")
        self.clear_btn.clicked.connect(self.clear)
        lab = QLabel(label); lab.setObjectName("fieldLabel")
        row = QHBoxLayout(self); row.setContentsMargins(0, 0, 0, 0); row.setSpacing(6)
        row.addWidget(lab); row.addWidget(self.edit, 1); row.addWidget(self.clear_btn)
        self.edit.dateChanged.connect(lambda _d: self.changed.emit())
        self.edit.installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:      # noqa: N802
        """عند فتح التقويم والفلتر فارغ يظهر شهر اليوم (وليس سنة 1900)."""
        if event.type() == QEvent.Type.MouseButtonPress and self.value() is None:
            today = QDate.currentDate()
            self.edit.calendarWidget().setCurrentPage(today.year(), today.month())
        return False

    def value(self) -> date | None:
        d = self.edit.date()
        return None if d == self.EMPTY else date(d.year(), d.month(), d.day())

    def set_value(self, d) -> None:
        self.edit.setDate(QDate(d.year, d.month, d.day) if d else self.EMPTY)

    def clear(self) -> None:
        self.edit.blockSignals(True); self.edit.setDate(self.EMPTY); self.edit.blockSignals(False)
        self.changed.emit()


class DeadlineDialog(QDialog):
    """تحديد موعد (تاريخ يُعتبر نهاية ذلك اليوم). إلغاء الخانة = بدون موعد خاص."""
    def __init__(self, parent, title: str, current: datetime | None = None, label: str = "تحديد موعد خاص"):
        super().__init__(parent)
        self.setWindowTitle(title); self.setMinimumWidth(380)
        self.opt = OptionalDate(label)
        self.opt.set_value(current.date() if current else None)
        note = QLabel("الموعد المحدد ينتهي في آخر ذلك اليوم (23:59). التأخر يُحسب بالأيام التقويمية.")
        note.setWordWrap(True)
        row = QHBoxLayout()
        row.addWidget(make_button("حفظ", self.accept, "success")); row.addWidget(make_button("إلغاء", self.reject, "gray"))
        row.addStretch()
        layout = QVBoxLayout(self)
        layout.addWidget(self.opt); layout.addWidget(note); layout.addLayout(row)

    def value(self) -> date | None:
        return self.opt.value()


def _combo(items: list[tuple[str, object]]) -> QComboBox:
    combo = QComboBox()
    for label, data in items:
        combo.addItem(label, data)
    return combo


_YES_NO = lambda all_label, *_: [(all_label, None), ("نعم", True), ("لا", False)]  # noqa: E731
RESPONSE_FILTER = [("كل حالات الرد", ""), ("لم يُرد بعد", "pending"), ("تم الرد", "issued")]
PRESENT_FILTER = [("كل حالات العرض", ""), ("لا توجد مهام عرض", "none"), ("بانتظار العرض", "pending"),
                  ("تم العرض على الكل", "completed")]
TARGET_STATE = [("— أي حالة —", ""), ("معلّق", "pending"), ("مكتمل", "completed"), ("متأخر", "overdue")]


class DateRangeFilter(QWidget):
    """فلتر فترة بسيط: اختر من القائمة (اليوم، أمس، آخر 7 أيام، هذا الشهر...) أو «فترة محددة» فيظهر حقلا (من/إلى)
    وكلاهما مضبوط على تاريخ اليوم ويفتح التقويم عند اليوم. «كل التواريخ» = بلا فلتر."""
    changed = Signal()
    PRESETS = [("كل التواريخ", "all"), ("اليوم", "today"), ("أمس", "yesterday"), ("آخر 7 أيام", "7d"), ("آخر 30 يومًا", "30d"),
               ("هذا الشهر", "month"), ("الشهر الماضي", "lastmonth"), ("هذه السنة", "year"), ("فترة محددة...", "custom")]

    def __init__(self, label: str):
        super().__init__()
        self.combo = _combo(self.PRESETS)
        self.combo.setMinimumWidth(150)
        self.edit_from, self.edit_to = make_date_edit(), make_date_edit()
        for e in (self.edit_from, self.edit_to):
            e.setMinimumWidth(135)
            e.setMaximumDate(QDate(2100, 12, 31)); e.setMinimumDate(QDate(2000, 1, 1))
        self.lab_from, self.lab_to = QLabel("من"), QLabel("إلى")
        for w in (self.lab_from, self.lab_to):
            w.setObjectName("fieldLabel")
        lab = QLabel(label); lab.setObjectName("fieldLabel")
        row = QHBoxLayout(self); row.setContentsMargins(0, 0, 0, 0); row.setSpacing(6)
        for w in (lab, self.combo, self.lab_from, self.edit_from, self.lab_to, self.edit_to):
            row.addWidget(w)
        row.addStretch(1)
        self._show_custom(False)
        self.combo.currentIndexChanged.connect(self._preset_changed)
        self.edit_from.dateChanged.connect(lambda _d: self._custom_changed())
        self.edit_to.dateChanged.connect(lambda _d: self._custom_changed())

    def _show_custom(self, on: bool) -> None:
        for w in (self.lab_from, self.edit_from, self.lab_to, self.edit_to):
            w.setVisible(on)

    @staticmethod
    def _range(key: str) -> tuple[date, date] | None:
        today = clock.now().date()
        if key == "today":
            return today, today
        if key == "yesterday":
            y = today - timedelta(days=1)
            return y, y
        if key == "7d":
            return today - timedelta(days=6), today
        if key == "30d":
            return today - timedelta(days=29), today
        if key == "month":
            return today.replace(day=1), today
        if key == "lastmonth":
            last = today.replace(day=1) - timedelta(days=1)
            return last.replace(day=1), last
        if key == "year":
            return today.replace(month=1, day=1), today
        return None

    def _preset_changed(self) -> None:
        key = self.combo.currentData()
        if key == "custom":
            for e in (self.edit_from, self.edit_to):          # الاثنان بتاريخ اليوم عند اختيار «فترة محددة»
                today = clock.now().date()
                e.blockSignals(True); e.setDate(QDate(today.year, today.month, today.day)); e.blockSignals(False)
        elif key != "all":
            rng = self._range(key)
            for e, d in ((self.edit_from, rng[0]), (self.edit_to, rng[1])):
                e.blockSignals(True); e.setDate(QDate(d.year, d.month, d.day)); e.blockSignals(False)
        self._show_custom(key == "custom")
        self.changed.emit()

    def _custom_changed(self) -> None:
        if self.combo.currentData() != "custom":
            self.combo.blockSignals(True); self.combo.setCurrentIndex(self.combo.findData("custom")); self.combo.blockSignals(False)
            self._show_custom(True)
        self.changed.emit()

    def values(self) -> tuple[date | None, date | None]:
        key = self.combo.currentData()
        if key == "all":
            return None, None
        if key != "custom":
            rng = self._range(key)
            if rng:
                return rng
        a, b = py_date(self.edit_from.date()), py_date(self.edit_to.date())
        return (a, b) if a <= b else (b, a)

    def clear(self) -> None:
        self.combo.blockSignals(True); self.combo.setCurrentIndex(0); self.combo.blockSignals(False)
        self._show_custom(False)

    def set_preset(self, key: str) -> None:
        self.combo.setCurrentIndex(max(self.combo.findData(key), 0))


def _tracks_unseen() -> bool:
    """كل حساب يتتبّع السجلات الجديدة الخاصة به (القائد عبر Seen by CO، وباقي الحسابات عبر Seen بفتح المرفق)."""
    return True


class SeenBar(QWidget):
    """شريط اختيار: 🆕 الجديد | ✔ Seen by CO (للقائد) أو ✔ Seen (لبقية الحسابات) | 📚 الكل — بأعدادها."""
    changed = Signal()
    OPTIONS = [("unseen", "🆕  الجديد"), ("seen", "✔  Seen by CO"), ("all", "📚  الكل")]

    @staticmethod
    def _current_options() -> list[tuple[str, str]]:
        seen_label = "✔  Seen by CO" if reports._use_co_seen() else "✔  Seen"
        return [("unseen", "🆕  الجديد"), ("seen", seen_label), ("all", "📚  الكل")]

    def __init__(self, default: str | None = None):
        super().__init__()
        self._options = self._current_options()
        self.buttons: dict[str, QPushButton] = {}
        self._value = default or ("unseen" if _tracks_unseen() else "all")
        row = QHBoxLayout(self); row.setContentsMargins(0, 0, 0, 0); row.setSpacing(0)
        for key, text in self._options:
            b = QPushButton(text); b.setCheckable(True); b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setMinimumHeight(38)
            b.clicked.connect(lambda _c=False, k=key: self.set_value(k))
            self.buttons[key] = b
            row.addWidget(b)
        row.addStretch(1)
        self._style()
        self.set_value(self._value, emit=False)

    def _style(self) -> None:
        names = list(self.buttons)
        total = len(names)
        for i, key in enumerate(names):
            rad = _seg_radius(i, total)
            self.buttons[key].setStyleSheet(
                "QPushButton { background: #ffffff; color: #334155; border: 1px solid #cbd5e1; padding: 6px 16px; "
                f"font-weight: bold; {rad} }}"
                "QPushButton:hover { background: #eff6ff; }"
                "QPushButton:checked { background: #14284b; color: #ffffff; border-color: #14284b; }")

    def value(self) -> str:
        """القيمة المرسلة للفلتر: "unseen" / "seen" / "" (الكل)."""
        return "" if self._value == "all" else self._value

    def set_value(self, key: str, emit: bool = True) -> None:
        self._value = key
        for k, b in self.buttons.items():
            b.blockSignals(True); b.setChecked(k == key); b.blockSignals(False)
        if emit:
            self.changed.emit()

    def set_counts(self, counts: dict) -> None:
        self._options = self._current_options()
        for key, text in self._options:
            self.buttons[key].setText(f"{text}\u200f  ({counts.get(key, 0)})")


class FlowLayout(QLayout):
    """تخطيط يلتف: العناصر تتتالى من بداية السطر (اليمين في RTL) وتنزل لسطر جديد عند ضيق العرض، فلا تُقص الأزرار والنصوص على اللاب توب.
    حساب المواضع في flowmath (يُختبر بلا Qt). لا يدعم addStretch؛ استعمل QHBoxLayout حيث لا حاجة للالتفاف."""

    def __init__(self, parent=None, margin: int = 0, hspacing: int = 8, vspacing: int = 6):
        super().__init__(parent)
        self._items: list = []
        self._h, self._v = hspacing, vspacing
        self.setContentsMargins(margin, margin, margin, margin)

    def setSpacing(self, spacing: int) -> None:
        self._h = self._v = spacing

    def addItem(self, item) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int):
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._arrange(QRect(0, 0, width, 0), False)

    def setGeometry(self, rect) -> None:
        super().setGeometry(rect)
        self._arrange(rect, True)

    def _visible(self) -> list:
        return [i for i in self._items if not i.isEmpty()]

    def sizeHint(self):
        items = self._visible()
        m = self.contentsMargins()
        width = sum(i.sizeHint().width() for i in items) + self._h * max(0, len(items) - 1)       # كله في سطر واحد لو اتسع
        height = max((i.sizeHint().height() for i in items), default=0)
        return QSize(width + m.left() + m.right(), height + m.top() + m.bottom())

    def minimumSize(self):
        size = QSize()
        for i in self._visible():
            size = size.expandedTo(i.minimumSize())                                               # أصغر عرض = أعرض عنصر
        m = self.contentsMargins()
        return size + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _arrange(self, rect, apply: bool) -> int:
        m = self.contentsMargins()
        inner = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        items = self._visible()
        host = self.parentWidget()
        rtl = (host.layoutDirection() if host is not None else QApplication.layoutDirection()) == Qt.LayoutDirection.RightToLeft
        rects, total = flowmath.flow_positions([(i.sizeHint().width(), i.sizeHint().height()) for i in items], inner.width(), self._h, self._v, rtl)
        if apply:
            for item, (x, y, w, h) in zip(items, rects):
                item.setGeometry(QRect(inner.x() + x, inner.y() + y, w, h))
        return total + m.top() + m.bottom()


class SegmentBar(QWidget):
    """أزرار اختيار متجاورة (واحد فقط محدد) مع أعداد اختيارية. options: [(مفتاح، نص)]."""
    changed = Signal()

    def __init__(self, options: list[tuple[str, str]], default: str):
        super().__init__()
        self.options, self._value = options, default
        self.buttons: dict[str, QPushButton] = {}
        row = FlowLayout(self, 0, 0, 4)                 # يلتف لسطر ثانٍ على الشاشات الضيقة بدل قص الأزرار
        for i, (key, text) in enumerate(options):
            b = QPushButton(text); b.setCheckable(True); b.setCursor(Qt.CursorShape.PointingHandCursor); b.setMinimumHeight(36)
            rad = _seg_radius(i, len(options))
            b.setStyleSheet("QPushButton { background: #ffffff; color: #334155; border: 1px solid #cbd5e1; padding: 6px 16px; "
                            f"font-weight: bold; {rad} }}"
                            "QPushButton:hover { background: #eff6ff; }"
                            "QPushButton:checked { background: #14284b; color: #ffffff; border-color: #14284b; }")
            b.clicked.connect(lambda _c=False, k=key: self.set_value(k))
            self.buttons[key] = b
            row.addWidget(b)
        self.set_value(default, emit=False)

    def value(self) -> str:
        return self._value

    def set_value(self, key: str, emit: bool = True) -> None:
        self._value = key
        for k, b in self.buttons.items():
            b.blockSignals(True); b.setChecked(k == key); b.blockSignals(False)
        if emit:
            self.changed.emit()

    def set_counts(self, counts: dict) -> None:
        for key, text in self.options:
            self.buttons[key].setText(f"{text}  ({counts.get(key, 0)})")


class SingleClickGuard(QObject):
    """ينفّذ إجراء الضغطة الواحدة بعد انتظار فترة الضغط المزدوج، ويلغيه لو حدثت ضغطة مزدوجة؛ فلا تُفتح نافذة (تعديل/عرض/رد)
    قبل أن يفتح الضغط المزدوج المرفق. الضغطة التي تلي الضغط المزدوج مباشرة (إطلاق الزر الثاني) تُتجاهل أيضًا."""

    def __init__(self, parent, handler):
        super().__init__(parent)
        self.handler, self.pending, self.block_until = handler, None, 0.0
        self.timer = QTimer(self); self.timer.setSingleShot(True); self.timer.timeout.connect(self._fire)

    def click(self, row: int, col: int) -> None:
        if time.monotonic() < self.block_until:
            return
        self.pending = (row, col)
        self.timer.start(QApplication.doubleClickInterval() + 40)

    def cancel(self) -> None:
        self.timer.stop(); self.pending = None
        self.block_until = time.monotonic() + (QApplication.doubleClickInterval() + 40) / 1000

    def _fire(self) -> None:
        if self.pending:
            row, col = self.pending
            self.pending = None
            self.handler(row, col)


class DoubleClickFrame(QFrame):
    """بطاقة تُصدر doubleClicked عند الضغط المزدوج عليها (لفتح مرفق السجل الذي تمثله)."""
    doubleClicked = Signal()

    def mouseDoubleClickEvent(self, event) -> None:      # noqa: N802
        self.doubleClicked.emit()
        event.accept()


def _group_title(rec_type: str, number: str) -> str:
    return f"مرفق الوارد — رقم {number}" if rec_type == "وارد" else f"مرفق الصادر (الرد) — رقم {number}"


def _after_ui_attachment_open(widget, att) -> None:
    """بعد فتح مرفق من الجداول/المرفقات:
    - حساب القائد (is_commander): يُعلَّم السجل «Seen by CO» ويسمّع أيضًا في التوزيع الإلكتروني لو عليه توزيعة معلّقة.
    - أي حساب دوره «مدير نظام» (admin): يسمّع في التوزيع الإلكتروني تلقائيًا لو عليه توزيعة معلّقة (دون تغيير Seen by CO الخاص بالقائد).
    - باقي الحسابات (المحرر/المشاهد): الفتح من خارج «التوزيعات الإلكترونية» للمشاهدة فقط ولا يسمّع في التوزيع الإلكتروني."""
    kind, rid = (("signal", att.signal_id) if hasattr(att, "signal_id") else ("correspondence", getattr(att, "correspondence_id", None)))
    if not rid:
        return
    is_co = sv.is_current_commander()
    if not (is_co or sv.auto_confirm_dist_on_open()):
        return
    try:
        seen_now = sv.record_commander_view(rid, kind) if is_co else False
        from . import distribution
        res = distribution.note_attachment_opened_ui(kind, rid, att.id)
    except Exception as exc:
        if "readonly" in str(exc).lower() or isinstance(exc, PermissionError):
            log.warning("تعذّر تسجيل التأكيد التلقائي بعد فتح المرفق (صلاحيات القراءة فقط)")
            return
        raise
    if res and res.get("confirmed"):
        cnt = res.get("total_count", 1)
        toast(widget, f"تم فتح جميع المرفقات ({cnt}) وتأكيد الاطلاع تلقائيًا" if cnt > 1 else "تم فتح المرفق وتأكيد الاطلاع تلقائيًا")
    elif res and res.get("remaining"):
        toast(widget, f"تم فتح {res['opened_count']} من {res['total_count']} مرفقات — افتح المتبقية ({res['remaining']}) لتأكيد الاطلاع تلقائيًا", "info")
    elif seen_now:
        toast(widget, "تم تسجيل اطلاع القائد (Seen by CO)")


def open_record_attachments(parent, rid: int, kind: str, include_related: bool = True) -> None:
    """الإجراء الافتراضي عند الضغط على سجل من الجداول:
    - إذا كان للسجل مرفق واحد فقط (ولا مرفقات للمرتبطة به): يُفتح مباشرةً.
    - إذا كان له أكثر من مرفق: تظهر نافذة اختيار المرفق (لا تُفتح كل المرفقات مرة واحدة أبدًا).
    - حساب القائد يعلّم السجل «Seen by CO»، وحساب القائد وأي مدير نظام يؤكّد التوزيعة الإلكترونية تلقائيًا بعد فتح جميع مرفقات السجل."""
    groups = []
    own = sv.list_attachments(rid, kind)
    if own:
        rec = sv.get(rid, kind)
        groups.append((_group_title(rec.type, rec.number), own))
    if include_related:
        for rel in sv.related_records(rid, kind):
            files = sv.list_attachments(rel.id, kind)
            if files:
                groups.append((_group_title(rel.type, rel.number), files))
    total = sum(len(files) for _title, files in groups)
    if total == 0:
        info(parent, "لا توجد مرفقات لهذا السجل.\nلإضافة مرفق استخدم زر «تعديل».")
        return
    auto_dist = sv.auto_confirm_dist_on_open()
    if total == 1:
        att = groups[0][1][0]
        sv.open_attachment(att, record_dist_open=auto_dist)
        _after_ui_attachment_open(parent, att)
    else:
        RecordFilesDialog(parent, groups, kind=kind, record_id=rid).exec()


class RecordFilesDialog(QDialog):
    """اختيار المرفق المراد فتحه: مرفقات السجل ومرفقات السجلات المرتبطة به (الوارد/الصادر) في قائمة واحدة.
    يدعم أيضًا وضع التوزيع الإلكتروني (distribution_mode=True) حيث تُفتح المرفقات واحدًا تلو الآخر ولا يُؤكَّد الاطلاع إلا بعد فتحها جميعًا."""
    def __init__(self, parent, groups: list, *, distribution_mode: bool = False,
                 kind: str = "", record_id: int = 0, on_change=None):
        super().__init__(parent)
        from . import distribution
        self.distribution_mode = distribution_mode
        self.kind, self.record_id, self.on_change = kind, record_id, on_change
        self.setWindowTitle("اختر المرفق المراد فتحه"); self.resize(620, 420)
        opened_ids = distribution.opened_attachment_ids_ui(kind, record_id) if (kind and record_id) else set()
        self._items_by_att: dict[int, QListWidgetItem] = {}
        self.list = QListWidget()
        for title, files in groups:
            head = QListWidgetItem(f"▼  {title}")
            head.setFlags(Qt.ItemFlag.NoItemFlags)
            font = head.font(); font.setBold(True); head.setFont(font)
            self.list.addItem(head)
            for att in files:
                name = att.file_name or sv.attachment_display(att)
                is_done = getattr(att, "id", None) in opened_ids
                item = QListWidgetItem(f"      ✔  {name}  (تم الفتح)" if is_done else f"      📎  {name}")
                item.setData(Qt.ItemDataRole.UserRole, att)
                item.setToolTip(sv.attachment_display(att))
                if is_done:
                    item.setForeground(QColor("#15803d"))
                self.list.addItem(item)
                if getattr(att, "id", None) is not None:
                    self._items_by_att[att.id] = item
        self.list.itemDoubleClicked.connect(lambda _i: self.open_selected())
        quick = QHBoxLayout()                                    # اختيار واضح بزر لكل مرفق وحيد (الوارد / الصادر)
        for title, files in groups:
            if len(files) == 1:
                quick.addWidget(make_button(f"📎  فتح {title}", lambda _c=False, a=files[0]: self._open(a), "success"))
        row = QHBoxLayout()
        row.addWidget(make_button("📎  فتح المرفق المحدد", self.open_selected, "gray"))
        row.addStretch(); row.addWidget(make_button("إغلاق", self.accept, "gray"))
        layout = QVBoxLayout(self)
        hint = ("لهذا السجل أكثر من مرفق. اختر المرفق المراد فتحه (يجب فتح جميع مرفقات السجل لتأكيد الاطلاع في التوزيع الإلكتروني):"
                if distribution_mode else "لهذا السجل أكثر من مرفق. اختر ما تريد فتحه:")
        lbl = QLabel(hint); lbl.setWordWrap(True)
        layout.addWidget(lbl)
        layout.addLayout(quick)
        layout.addWidget(self.list, 1); layout.addLayout(row)

    def _mark_opened(self, att) -> None:
        item = self._items_by_att.get(getattr(att, "id", None))
        if item is not None:
            name = att.file_name or sv.attachment_display(att)
            item.setText(f"      ✔  {name}  (تم الفتح)")
            item.setForeground(QColor("#15803d"))

    @safe
    def _open(self, att) -> None:
        if self.distribution_mode and self.kind and self.record_id:
            from . import distribution
            distribution.open_distribution_attachment(self.kind, self.record_id, att.id)
            sv.record_commander_view(self.record_id, self.kind)
            self._mark_opened(att)
            res = None
            try:
                res = distribution.note_attachment_opened_ui(self.kind, self.record_id, att.id)
            except Exception as e:  # noqa: BLE001
                if not (isinstance(e, PermissionError) or "readonly" in str(e).lower() or "read-only" in str(e).lower()):
                    raise
            if res and res.get("confirmed"):
                cnt = res.get("total_count", 1)
                toast(self, f"تم فتح جميع المرفقات ({cnt}) وتأكيد الاطلاع تلقائيًا" if cnt > 1 else "تم فتح المرفق وتأكيد الاطلاع تلقائيًا")
            elif res and res.get("remaining"):
                toast(self, f"تم فتح {res['opened_count']} من {res['total_count']} مرفقات — افتح المتبقية ({res['remaining']}) لتأكيد الاطلاع تلقائيًا", "info")
            if self.on_change:
                QTimer.singleShot(0, self.on_change)
            return
        sv.open_attachment(att, record_dist_open=sv.auto_confirm_dist_on_open())
        self._mark_opened(att)
        _after_ui_attachment_open(self, att)

    @safe
    def open_selected(self) -> None:
        item = self.list.currentItem()
        att = item.data(Qt.ItemDataRole.UserRole) if item else None
        if att is None:
            info(self, "اختر مرفقًا من القائمة أولًا.")
            return
        self._open(att)


class FilterPanel(QWidget):
    """فلاتر البحث. الصف الأول ظاهر دائمًا، والباقي في «فلاتر متقدمة» مقسّم إلى: فلاتر الوارد، فلاتر الصادر، فلاتر عامة.
    في لوحة المعلومات (dashboard=True) الصف الرئيسي: الوحدة، النوع، الفرع، الجهة الوارد منها، الجهة الصادر إليها،
    ويُنقل القسم والضابط المختص إلى الفلاتر المتقدمة."""
    changed = Signal()

    def __init__(self, kind: str = "correspondence", kind_selector: bool = False, statuses: bool = True,
                 dashboard: bool = False):
        super().__init__()
        self.kind, self.kind_selector, self.dashboard = kind, kind_selector, dashboard
        self._muted = False
        self.timer = QTimer(self); self.timer.setSingleShot(True); self.timer.setInterval(250)
        self.timer.timeout.connect(self.changed.emit)
        self.kind_box = _combo([("المكاتبات والإشارات", ""), ("المكاتبات فقط", "correspondence"), ("الإشارات فقط", "signal")])
        self.type = _combo([("وارد وصادر", "")] + [(t, t) for t in sv.TYPES])
        self.branch, self.department, self.person, self.position = QComboBox(), QComboBox(), QComboBox(), QComboBox()
        self.origin, self.outgoing, self.directed_to = QComboBox(), QComboBox(), QComboBox()
        self.d_range = DateRangeFilter("التاريخ")
        self.recv_range = DateRangeFilter("تاريخ الاستلام")
        self.toggle = make_button("فلاتر متقدمة ▾", self._toggle_adv, "gray")
        self.toggle.setCheckable(True); self.toggle.setMinimumWidth(130)
        self.clear_btn = make_button("مسح الفلاتر", self.clear, "gray")
        for combo in (self.branch, self.department, self.person, self.position, self.origin, self.directed_to, self.outgoing, self.type, self.kind_box):
            combo.setMinimumWidth(170)

        row = QHBoxLayout(); row.setSpacing(10)
        if kind_selector:
            row.addLayout(self._labeled("الوحدة", self.kind_box))
        primary = [("النوع", self.type), ("الفرع", self.branch)]
        primary += ([("الجهة الوارد منها", self.origin), ("الجهة الصادر إليها", self.outgoing)] if dashboard
                    else [("القسم", self.department), ("الضابط المختص", self.person), ("العمل الإضافي", self.position)])
        for label, w in primary:
            row.addLayout(self._labeled(label, w), 1)
        self.favorite = _combo([("الكل", None), ("⭐ المهمة للغاية فقط", True)])
        self.favorite.setMinimumWidth(165)
        self.year = QComboBox(); self.year.setMinimumWidth(115)
        self.year.addItem("كل السنوات", None)
        row2 = QHBoxLayout(); row2.setSpacing(12)
        row2.addWidget(self.d_range)
        year_row = QHBoxLayout(); year_row.setContentsMargins(0, 0, 0, 0); year_row.setSpacing(6)
        year_lbl = QLabel("السنة"); year_lbl.setObjectName("fieldLabel")
        year_row.addWidget(year_lbl); year_row.addWidget(self.year)
        row2.addLayout(year_row)
        fav_row = QHBoxLayout(); fav_row.setContentsMargins(0, 0, 0, 0); fav_row.setSpacing(6)
        fav_lbl = QLabel("المفضلة"); fav_lbl.setObjectName("fieldLabel")
        fav_row.addWidget(fav_lbl); fav_row.addWidget(self.favorite)
        row2.addLayout(fav_row)
        row2.addStretch(1)
        row2.addWidget(self.toggle); row2.addWidget(self.clear_btn)

        # ---- الفلاتر المتقدمة: ثلاث مجموعات واضحة وبأحجام مريحة
        self.resp_req = _combo([("الكل", None), ("تحتاج رد", True), ("لا تحتاج رد", False)])
        self.resp_status = _combo(RESPONSE_FILTER)
        self.pres_state = _combo(PRESENT_FILTER)
        self.attach = _combo([("الكل", None), ("لها مرفقات", True), ("بلا مرفقات", False)])
        self.linked = _combo([("الكل", None), ("لها مراسلات مرتبطة", True), ("بلا مراسلات مرتبطة", False)])
        for combo in (self.resp_req, self.resp_status, self.pres_state, self.attach, self.linked):
            combo.setMinimumWidth(230)
        incoming_items = [("الجهة الوارد منها", self.origin), ("الجهة الوارد إليها", self.directed_to), ("الرد", self.resp_req),
                          ("حالة الرد", self.resp_status), ("حالة العرض", self.pres_state)]
        if dashboard:                      # الجهة الوارد منها صارت في الصف الرئيسي
            incoming_items = incoming_items[1:]
        general_items = [("المرفقات", self.attach), ("الربط", self.linked)]
        if dashboard:
            general_items = [("القسم", self.department), ("الضابط المختص", self.person), ("العمل الإضافي", self.position)] + general_items
        incoming = self._group("📥  فلاتر الوارد", "#0f766e", incoming_items, extra=[self.recv_range])
        outgoing = self._group("📤  فلاتر الصادر", "#6d28d9", [] if dashboard else [("الجهة الصادر إليها", self.outgoing)])
        general = self._group("⚙  فلاتر عامة", "#475569", general_items)
        adv = QGridLayout(); adv.setHorizontalSpacing(14); adv.setVerticalSpacing(12)
        groups = [g for g in (incoming, outgoing, general) if g is not None]
        for i, g in enumerate(groups):
            adv.addWidget(g, 0, i)
            adv.setColumnStretch(i, 1)
        self.adv = QWidget(); self.adv.setLayout(adv); self.adv.setVisible(False)

        layout = QVBoxLayout(self); layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(10)
        layout.addLayout(row); layout.addLayout(row2); layout.addWidget(self.adv)
        self.kind_box.setVisible(kind_selector)
        self.reload_lists()
        self._combos = [self.kind_box, self.type, self.branch, self.department, self.person, self.position, self.origin,
                        self.directed_to, self.outgoing, self.resp_req, self.resp_status, self.pres_state, self.attach, self.linked, self.favorite, self.year]
        for combo in self._combos:
            combo.currentIndexChanged.connect(lambda _i: self._emit())
        self._ranges = [self.d_range, self.recv_range]
        for o in self._ranges:
            o.changed.connect(self._emit)
        self.kind_box.currentIndexChanged.connect(lambda _i: self.reload_lists())
        self.branch.currentIndexChanged.connect(lambda _i: self.reload_lists())     # الأقسام تتبع الفرع المختار

    def _group(self, title: str, color: str, items: list, extra: list | None = None) -> QFrame | None:
        """مجموعة فلاتر بعنوان ملوّن وإطار جانبي، لتفصيل الوارد عن الصادر بوضوح."""
        if not items and not extra:
            return None
        box = QFrame(); box.setObjectName("filterGroup"); box.setMinimumWidth(360)
        box.setStyleSheet(f"QFrame#filterGroup {{ background: #ffffff; border: 1px solid #e2e8f0; border-right: 5px solid {color}; "
                          f"border-radius: 10px; }}")
        lay = QVBoxLayout(box); lay.setContentsMargins(14, 10, 14, 12); lay.setSpacing(8)
        head = QLabel(title); head.setStyleSheet(f"font-weight: bold; font-size: 15px; color: {color}; background: transparent;")
        lay.addWidget(head)
        for label, w in items:
            lay.addLayout(self._labeled(label, w))
        for w in (extra or []):
            lay.addWidget(w)
        lay.addStretch(1)
        return box

    @staticmethod
    def _labeled(label: str, widget: QWidget) -> QVBoxLayout:
        box = QVBoxLayout(); box.setSpacing(3)
        lab = QLabel(label); lab.setObjectName("fieldLabel")
        box.addWidget(lab); box.addWidget(widget)
        return box

    def _emit(self) -> None:
        if not self._muted:
            self.timer.start()

    def _toggle_adv(self) -> None:
        self.adv.setVisible(self.toggle.isChecked())
        self.toggle.setText("فلاتر متقدمة ▴" if self.toggle.isChecked() else "فلاتر متقدمة ▾")

    def _fill(self, combo: QComboBox, first: str, items: list[tuple[str, object]]) -> None:
        current = combo.currentData()
        combo.blockSignals(True); combo.clear(); combo.addItem(first, None)
        for label, data in items:
            combo.addItem(label, data)
        combo.setCurrentIndex(max(combo.findData(current), 0)); combo.blockSignals(False)

    def reload_lists(self) -> None:
        """يعيد تحميل القوائم (أفرع/أقسام/ضباط/جهات) مع الإبقاء على الاختيار الحالي."""
        branch_id = self.branch.currentData()
        depts = [(d.name, d.id) for d in sv.lookup_list("department", False) if not branch_id or d.branch_id in (branch_id, None)]
        self._fill(self.branch, "كل الأفرع", [(b.name, b.id) for b in sv.lookup_list("branch", False)])
        self._fill(self.department, "كل الأقسام", depts)
        self._fill(self.person, "كل الضباط", [(p.label, p.id) for p in sv.lookup_list("person", False)])
        self._fill(self.position, "كل الأعمال الإضافية", [(p.name, p.id) for p in sv.lookup_list("position", False)])
        ents = [(e.name, e.id) for e in sv.lookup_list("entity", False)]
        for combo in (self.origin, self.directed_to, self.outgoing):
            self._fill(combo, "كل الجهات", ents)
        self._fill(self.year, "كل السنوات", [(str(y), y) for y in sv.available_years(self.kind or None)])

    def filters(self) -> reports.Filters:
        d_from, d_to = self.d_range.values()
        r_from, r_to = self.recv_range.values()
        return reports.Filters(
            kind=self.kind_box.currentData() or "", ctype=self.type.currentData() or "",
            department_id=self.department.currentData(), branch_id=self.branch.currentData(),
            person_id=self.person.currentData(), position_id=self.position.currentData(),
            origin_entity_id=self.origin.currentData(), intended_entity_id=self.directed_to.currentData(),
            outgoing_entity_id=self.outgoing.currentData(),
            date_from=d_from, date_to=d_to, year=self.year.currentData(), received_from=r_from, received_to=r_to,
            response_required=self.resp_req.currentData(), response_status=self.resp_status.currentData() or "",
            presentation_state=self.pres_state.currentData() or "",
            has_attachments=self.attach.currentData(), has_links=self.linked.currentData(), favorites_only=bool(self.favorite.currentData()), scoped=True)       # scoped: نطاق العرض الموحّد

    def clear(self) -> None:
        self._muted = True
        for combo in self._combos:
            combo.setCurrentIndex(0)
        for o in self._ranges:
            o.clear()
        box = getattr(self, "search_edit", None)             # المرحلة 6: «مسح الفلاتر» يمسح نص البحث المرتبط بها أيضًا
        if box is not None:
            box.blockSignals(True); box.clear(); box.blockSignals(False)
            timer = getattr(self, "search_timer", None)
            if timer is not None:
                timer.stop()
        self._muted = False
        self.changed.emit()


class MultiSelectDialog(QDialog):
    """اختيار عدة عناصر بعلامات، مع بحث. العناصر المنجزة (locked) تبقى معلَّمة ولا تُلغى."""
    def __init__(self, parent, title: str, options: list[tuple[int, str]], selected, locked=(), groups: dict | None = None):
        super().__init__(parent)
        self.setWindowTitle(title)
        saved_sz = _state_get("dialog_sizes", "multi_select", [480, 580])
        try:
            w, h = max(360, int(saved_sz[0])), max(380, int(saved_sz[1]))
        except Exception:
            w, h = 480, 580
        self.resize(w, h)
        self.search = QLineEdit(); self.search.setPlaceholderText("بحث...")
        self.list = QListWidget()
        self._headers: list[tuple[QListWidgetItem, list[QListWidgetItem]]] = []     # عنوان المجموعة (مثل اسم الفرع) وعناصره
        last_group, members = object(), []
        for oid, label in options:
            group = (groups or {}).get(oid)
            if groups is not None and group != last_group:
                header = QListWidgetItem(f"▪ {group or 'بدون فرع'}")
                header.setFlags(Qt.ItemFlag.ItemIsEnabled)                        # عنوان بسيط: لا يُحدَّد ولا يُختار
                f = header.font(); f.setBold(True); header.setFont(f)
                from . import theme as _thm
                header.setBackground(QBrush(QColor(_thm.adapt_bg("#e2e8f0")))); header.setForeground(QBrush(QColor(_thm.adapt_fg("#334155"))))
                self.list.addItem(header)
                members = []
                self._headers.append((header, members))
                last_group = group
            item = QListWidgetItem(label + ("   ✔ منجز (لا يُلغى)" if oid in locked else ""))
            item.setData(Qt.ItemDataRole.UserRole, oid)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if oid in selected or oid in locked else Qt.CheckState.Unchecked)
            if oid in locked:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
            self.list.addItem(item)
            if groups is not None:
                members.append(item)
        self.search.textChanged.connect(self._filter)
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.ItemDataRole.UserRole) is not None:
                self._paint(self.list.item(i))
        self.selected_ids: list[int] = []

        # شريط تحديد الكل / إلغاء التحديد + عدّاد المحدد
        bulk_row = QHBoxLayout(); bulk_row.setSpacing(6)
        btn_all = make_button("☑  تحديد الكل", lambda: self._set_all(True), "primary")
        btn_none = make_button("☐  إلغاء تحديد الكل", lambda: self._set_all(False), "gray")
        btn_all.setToolTip("تحديد كل العناصر الظاهرة حاليًا في القائمة")
        btn_none.setToolTip("إلغاء تحديد كل العناصر الظاهرة (باستثناء المنجز)")
        self._count_lbl = QLabel(); self._count_lbl.setObjectName("pageSub")
        bulk_row.addWidget(btn_all); bulk_row.addWidget(btn_none); bulk_row.addStretch(); bulk_row.addWidget(self._count_lbl)
        self._update_count()
        self.list.itemChanged.connect(self._on_item_changed)

        row = QHBoxLayout()
        row.addWidget(make_button("موافق", self.choose, "success")); row.addWidget(make_button("إلغاء", self.reject, "gray"))
        row.addStretch()
        layout = QVBoxLayout(self)
        layout.addWidget(page_title(title))
        layout.addWidget(QLabel("ضع علامة على كل عنصر تريده (يمكن اختيار أكثر من واحد أو تحديد الكل)." if options else "لا توجد عناصر متاحة."))
        layout.addWidget(self.search); layout.addLayout(bulk_row); layout.addWidget(self.list, 1); layout.addLayout(row)

    @staticmethod
    def _paint(item: QListWidgetItem) -> None:
        """الصف المحدّد يتلوّن ويصير خطه عريضًا فيظهر المختار بوضوح (متوافق مع الوضع النهاري والليلي)."""
        from . import theme
        on = item.checkState() == Qt.CheckState.Checked
        font = item.font(); font.setBold(on); item.setFont(font)
        if theme.is_dark():
            item.setBackground(QBrush(QColor("#1e3a6d" if on else "#0f172a")))
        else:
            item.setBackground(QBrush(QColor("#dbeafe" if on else "#ffffff")))

    def _on_item_changed(self, item: QListWidgetItem) -> None:
        if item.data(Qt.ItemDataRole.UserRole) is not None:
            self._paint(item)
            self._update_count()

    def _update_count(self) -> None:
        total = checked = 0
        for i in range(self.list.count()):
            it = self.list.item(i)
            if it.data(Qt.ItemDataRole.UserRole) is None:
                continue
            total += 1
            if it.checkState() == Qt.CheckState.Checked or not (it.flags() & Qt.ItemFlag.ItemIsUserCheckable):
                checked += 1
        self._count_lbl.setText(f"المحدد: {checked} / {total}")

    def _set_all(self, checked: bool) -> None:
        """تحديد أو إلغاء تحديد كل العناصر الظاهرة حاليًا (مع احترام العناصر المنجزة المقفولة)."""
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        self.list.blockSignals(True)
        try:
            for i in range(self.list.count()):
                it = self.list.item(i)
                if it.data(Qt.ItemDataRole.UserRole) is None or it.isHidden():
                    continue
                if not (it.flags() & Qt.ItemFlag.ItemIsUserCheckable):
                    continue
                it.setCheckState(state)
                self._paint(it)
        finally:
            self.list.blockSignals(False)
        self._update_count()

    def _filter(self, text: str) -> None:
        from .textutil import normalize
        words = normalize(text).split()
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.ItemDataRole.UserRole) is None:          # عنوان مجموعة: يُعالَج بعد عناصره
                continue
            label = normalize(self.list.item(i).text())
            self.list.item(i).setHidden(not all(w in label for w in words))
        for header, members in self._headers:
            header.setHidden(all(m.isHidden() for m in members))

    def choose(self) -> None:
        self.selected_ids = [self.list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.list.count())
                             if self.list.item(i).data(Qt.ItemDataRole.UserRole) is not None
                             and (self.list.item(i).checkState() == Qt.CheckState.Checked
                                  or not (self.list.item(i).flags() & Qt.ItemFlag.ItemIsUserCheckable))]
        self.accept()

    def done(self, r: int) -> None:
        try:
            _state_set("dialog_sizes", "multi_select", [max(360, self.width()), max(380, self.height())])
        except Exception:
            pass
        super().done(r)


class MultiSelect(QWidget):
    """حقل اختيار متعدد من القوائم المُدارة (أفرع / أقسام / أشخاص): يعرض الأسماء المختارة وزر «اختيار».
    الأقسام يمكن ربطها بحقل أفرع (branch_field) فتظهر أقسام الأفرع المختارة فقط."""
    changed = Signal()

    def __init__(self, lookup_kind: str, title: str, branch_field: "MultiSelect | None" = None):
        super().__init__()
        self.kind, self.title, self.branch_field = lookup_kind, title, branch_field
        self.ids: list[int] = []
        self.locked: set[int] = set()
        self._objs: dict[int, object] = {}
        self.label = QLabel("— لم يُحدَّد —"); self.label.setWordWrap(True)
        self.label.setStyleSheet("background: white; border: 1px solid #c9d3e0; border-radius: 6px; padding: 6px 8px;")
        self.btn = make_button("اختيار...", self.pick, "gray")
        row = QHBoxLayout(self); row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.label, 1); row.addWidget(self.btn, 0, Qt.AlignmentFlag.AlignTop)
        self.reload()

    def reload(self) -> None:
        self._objs = {o.id: o for o in sv.lookup_list(self.kind, active_only=False)}
        self._branches = {o.id: o.name for o in sv.lookup_list("branch", active_only=False)}
        self._show()

    def _label_of(self, obj) -> str:
        base = getattr(obj, "label", obj.name)
        name = base if obj.is_active else f"{base} (معطّل)"
        bid = getattr(obj, "branch_id", None)
        return f"{name}  —  {self._branches[bid]}" if bid in self._branches and self.kind != "branch" else name

    def _show(self) -> None:
        names = [getattr(self._objs[i], "label", self._objs[i].name) for i in self.ids if i in self._objs]
        self.label.setText("، ".join(names) if names else "— لم يُحدَّد —")

    def set_value(self, ids, locked=()) -> None:
        self.ids, self.locked = list(ids), set(locked)
        self._show(); self.changed.emit()

    def value(self) -> list[int]:
        return list(self.ids)

    def names(self) -> dict[int, str]:
        """أسماء العناصر (لاستعمالها في قوائم مشتقة من الاختيار، مثل مسؤول تقرير نجاح الزيارة)."""
        return {i: getattr(o, "label", o.name) for i, o in self._objs.items()}

    def setEnabled(self, on: bool) -> None:      # noqa: N802
        super().setEnabled(on)

    def prune_to_branches(self) -> None:
        """أقسام: عند تغيير الأفرع المختارة تُسقَط الأقسام التابعة لفرع غير مختار (أما غير التابعة لفرع فتبقى)."""
        if self.branch_field is None:
            return
        chosen = set(self.branch_field.value())
        if chosen:
            self.ids = [i for i in self.ids if i in self.locked or getattr(self._objs.get(i), "branch_id", None) in chosen
                        or getattr(self._objs.get(i), "branch_id", None) is None]
            self._show()

    def pick(self) -> None:
        self.reload()
        chosen_branches = set(self.branch_field.value()) if self.branch_field else set()
        options, groups = [], {}
        for obj in self._objs.values():                       # الترتيب المعتمد من إدارة القوائم (يدوي للأفرع/الأعمال، وبترتيب الفرع للأقسام والأشخاص)
            if not obj.is_active and obj.id not in self.ids:
                continue
            if chosen_branches and self.kind == "department" and obj.id not in self.ids \
                    and getattr(obj, "branch_id", None) not in chosen_branches:
                continue
            options.append((obj.id, self._label_of(obj)))
            if self.kind in (*sv.PERSON_KINDS, "department"):
                groups[obj.id] = self._branches.get(getattr(obj, "branch_id", None), "")
        dlg = MultiSelectDialog(self.window(), self.title, options, set(self.ids), self.locked, groups if groups else None)
        if dlg.exec():
            self.ids = dlg.selected_ids
            self._show(); self.changed.emit()


class AddAttachmentsDialog(QDialog):
    """إضافة عدة مرفقات مرة واحدة: اختيار عدة ملفات من السيرفر، و/أو لصق عدة روابط (رابط في كل سطر)."""
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("إضافة مرفقات"); self.setMinimumSize(620, 380)
        self.box = QPlainTextEdit()
        self.box.setPlaceholderText("رابط أو مسار في كل سطر، مثل:\n\\\\server\\share\\ملف1.pdf\nZ:\\المكاتبات\\ملف2.pdf\nhttps://...")
        self.err = QLabel(); self.err.setObjectName("warn"); self.err.setWordWrap(True)
        row = QHBoxLayout()
        row.addWidget(make_button("اختيار ملفات متعددة...", self.browse, "orange"))
        row.addStretch()
        btns = QHBoxLayout()
        btns.addWidget(make_button("إضافة", self.accept_values, "success")); btns.addWidget(make_button("إلغاء", self.reject, "gray"))
        btns.addStretch()
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("يمكنك إضافة أكثر من مرفق دفعة واحدة. يُستنتج اسم كل مرفق من اسم الملف."))
        layout.addLayout(row); layout.addWidget(self.box, 1); layout.addWidget(self.err); layout.addLayout(btns)
        self.items: list[dict] = []

    def browse(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "اختر الملفات من السيرفر", "")
        if paths:
            current = self.box.toPlainText().rstrip()
            self.box.setPlainText((current + "\n" if current else "") + "\n".join(QDir.toNativeSeparators(p) for p in paths))

    def accept_values(self) -> None:
        lines = [l.strip() for l in self.box.toPlainText().splitlines() if l.strip()]
        if not lines:
            self.err.setText("أدخل رابطًا واحدًا على الأقل.")
            return
        items, errors = [], []
        for n, line in enumerate(lines, 1):
            try:
                items.append({"name": "", "link": links.validate_link(line), "description": ""})
            except AppError as e:
                errors.append(f"السطر {n}: {e}")
        if errors:
            self.err.setText("\n".join(errors[:5]))
            return
        self.items = items
        self.accept()


class AttachmentEditDialog(QDialog):
    """إدخال أو تعديل مرفق: اسم + وصف + رابط (مسار على السيرفر أو رابط إنترنت)."""
    def __init__(self, parent, name: str = "", link: str = "", description: str = "", link_editable: bool = True):
        super().__init__(parent)
        self.setWindowTitle("بيانات المرفق")
        self.setMinimumWidth(560)
        self.name = QLineEdit(name)
        self.description = QLineEdit(description)
        self.link = QLineEdit(link)
        self.link.setPlaceholderText("\\\\server\\share\\ملف.pdf   أو   Z:\\المكاتبات\\ملف.pdf   أو   https://...")
        self.link.setReadOnly(not link_editable)
        self.err = QLabel(); self.err.setObjectName("warn"); self.err.setWordWrap(True)
        link_row = QHBoxLayout(); link_row.addWidget(self.link, 1)
        if link_editable:
            link_row.addWidget(make_button("استعراض...", self.browse, "gray"))
        form = QFormLayout()
        for label, widget in (("اسم المرفق", self.name), ("الوصف (اختياري)", self.description)):
            lab = QLabel(label); lab.setObjectName("fieldLabel"); form.addRow(lab, widget)
        lab = QLabel("الرابط *"); lab.setObjectName("fieldLabel"); form.addRow(lab, link_row)
        row = QHBoxLayout()
        row.addWidget(make_button("موافق", self.accept_values, "success"))
        row.addWidget(make_button("إلغاء", self.reject, "gray"))
        row.addStretch()
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        if not link_editable:
            layout.addWidget(QLabel("هذا مرفق قديم منسوخ داخل البرنامج، ويمكن تعديل اسمه ووصفه فقط."))
        layout.addWidget(self.err)
        layout.addLayout(row)

    def browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "اختر الملف من السيرفر", "")
        if path:
            self.link.setText(QDir.toNativeSeparators(path))

    def accept_values(self) -> None:
        if self.link.isReadOnly():
            self.accept()
            return
        try:
            self.link.setText(links.validate_link(self.link.text()))
        except AppError as e:
            self.err.setText(str(e))
            return
        self.accept()

    def values(self) -> dict:
        return {"name": self.name.text(), "link": self.link.text(), "description": self.description.text()}


class AttachmentsDialog(QDialog):
    """قائمة مرفقات مكاتبة (تُفتح بالضغط على عدد المرفقات): فتح، وإضافة وتعديل وحذف للمصرّح لهم."""
    COLS = ["اسم المرفق", "الوصف", "الرابط / المسار"]

    def __init__(self, parent, cid: int, kind: str = "correspondence"):
        super().__init__(parent)
        self.cid, self.kind = cid, kind
        self.items: list = []
        self.setWindowTitle(f"مرفقات {sv.KINDS[kind]['one']}")
        self.resize(820, 420)
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 220); self.table.setColumnWidth(1, 220)
        self.table.itemDoubleClicked.connect(lambda _i: self.open_selected())
        self.empty = QLabel(f"لا توجد مرفقات لهذه {sv.KINDS[kind]['one']}."); self.empty.setObjectName("warn")
        can_edit = security.can("edit")
        row = QHBoxLayout()
        row.addWidget(make_button("فتح المرفق", self.open_selected, "success"))
        add = make_button("إضافة مرفقات", self.add, "orange"); add.setEnabled(can_edit)
        edit = make_button("تعديل", self.edit); edit.setEnabled(can_edit)
        remove = make_button("حذف", self.remove, "danger"); remove.setEnabled(can_edit)
        for w in (add, edit, remove):
            row.addWidget(w)
        row.addStretch()
        row.addWidget(make_button("إغلاق", self.accept, "gray"))
        layout = QVBoxLayout(self)
        layout.addWidget(page_title("المرفقات"))
        layout.addWidget(self.empty)
        layout.addWidget(self.table, 1)
        layout.addLayout(row)
        self.refresh()

    @safe
    def refresh(self) -> None:
        self.items = sv.list_attachments(self.cid, self.kind)
        self.empty.setVisible(not self.items)
        self.table.setRowCount(len(self.items))
        for i, att in enumerate(self.items):
            for j, value in enumerate((att.file_name, att.description, sv.attachment_display(att))):
                self.table.setItem(i, j, QTableWidgetItem(value))

    def _selected(self):
        row = self.table.currentRow()
        if row < 0 or row >= len(self.items):
            info(self, "اختر مرفقًا من القائمة أولًا.")
            return None
        return self.items[row]

    @safe
    def open_selected(self) -> None:
        att = self._selected()
        if att:
            sv.open_attachment(att)
            _after_ui_attachment_open(self, att)

    @safe
    def add(self) -> None:
        dlg = AddAttachmentsDialog(self)
        if dlg.exec():
            for v in dlg.items:
                sv.add_attachment(self.cid, v["name"], v["link"], v["description"], self.kind)
            self.refresh()

    @safe
    def edit(self) -> None:
        att = self._selected()
        if not att:
            return
        is_link = att.kind == "link"
        dlg = AttachmentEditDialog(self, att.file_name, sv.attachment_target(att), att.description, is_link)
        if dlg.exec():
            v = dlg.values()
            sv.update_attachment(att.id, v["name"], v["description"], v["link"] if is_link else None, self.kind)
            self.refresh()

    @safe
    def remove(self) -> None:
        att = self._selected()
        if att and ask(self, f"حذف المرفق \"{att.file_name}\" من هذه المكاتبة؟\n"
                             "(الملف الأصلي على السيرفر لن يتأثر)"):
            sv.remove_attachment(att.id, self.kind)
            self.refresh()


class SelectRecordDialog(QDialog):
    """اختيار سجل أو أكثر من الجهة المقابلة (وارد أو صادر) للربط به: كل السجلات المتاحة (غير المرتبطة بالفعل) بتحميل تدريجي أثناء التمرير،
    بحث على كل البيانات، وترتيب بالضغط على أي عنوان (الأحدث أولًا افتراضيًا)."""
    COLS = ["الرقم", "التاريخ", "العنوان", "الجهة"]
    PAGE_SIZE = 100

    def __init__(self, parent, kind: str, ctype: str, exclude_ids=(), manage_callback=None):
        super().__init__(parent)
        self.kind, self.ctype, self.exclude = kind, ctype, set(exclude_ids)
        self.selected_id: int | None = None
        self.selected_ids: list[int] = []
        self.rows: list = []
        self.total = 0
        self._loading = False
        self.sort_keys = ["number", "date", "title", "from" if ctype == "وارد" else "to"]
        self.sort_col, self.sort_desc = 1, True               # الأحدث أولًا
        self.manage_callback = manage_callback
        one = sv.KINDS[kind]["one"]
        self.setWindowTitle(f"اختيار {one} {ctype} للربط")
        self.resize(940, 560)
        self.setSizeGripEnabled(True)
        self.search_box = QLineEdit(); self.search_box.setPlaceholderText(f"ابحث برقم أو عنوان أو جهة ({one} {ctype})...")
        self.search_box.setMinimumHeight(36); self.search_box.setClearButtonEnabled(True)
        self.timer = QTimer(self); self.timer.setSingleShot(True); self.timer.setInterval(250)
        self.timer.timeout.connect(self.refresh)
        self.search_box.textChanged.connect(lambda _t: self.timer.start())
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)   # أكثر من سجل (Ctrl / Shift)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(34)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive); header.setStretchLastSection(True)
        header.setSectionsClickable(True); header.setSortIndicatorShown(True)
        for col, width in {0: 120, 1: 110, 2: 380, 3: 220}.items():
            self.table.setColumnWidth(col, width)
        header.sectionClicked.connect(self._header_clicked)
        self._show_sort_arrow()
        self.table.itemDoubleClicked.connect(lambda _i: self.choose())
        self.table.verticalScrollBar().valueChanged.connect(self._maybe_more)
        self.empty = QLabel(""); self.empty.setObjectName("warn")
        self.count = QLabel(""); self.count.setObjectName("pageSub")
        row = QHBoxLayout()
        row.addWidget(make_button("ربط المحدد", self.choose, "success"))
        if manage_callback is not None:
            row.addWidget(make_button("الروابط الحالية...", self._manage, "gray"))
        row.addWidget(make_button("إلغاء", self.reject, "gray"))
        row.addStretch(); row.addWidget(self.count)
        layout = QVBoxLayout(self)
        layout.addWidget(page_title(f"اختر {one} {ctype}"))
        layout.addWidget(QLabel("يمكنك تحديد أكثر من سجل (Ctrl / Shift) وربطها دفعة واحدة. اضغط على عنوان العمود للترتيب. تظهر السجلات غير المرتبطة بالفعل فقط."))
        layout.addWidget(self.search_box)
        layout.addWidget(self.empty)
        layout.addWidget(self.table, 1)
        layout.addLayout(row)
        self.refresh()

    def _manage(self) -> None:
        self.manage_callback()
        self.reject()

    def sort_string(self) -> str:
        return f"{self.sort_keys[self.sort_col]}_{'desc' if self.sort_desc else 'asc'}"

    def _show_sort_arrow(self) -> None:
        self.table.horizontalHeader().setSortIndicator(self.sort_col, Qt.SortOrder.DescendingOrder if self.sort_desc else Qt.SortOrder.AscendingOrder)

    def _header_clicked(self, col: int) -> None:
        if col == self.sort_col:
            self.sort_desc = not self.sort_desc
        else:
            self.sort_col, self.sort_desc = col, self.sort_keys[col] == "date"
        self._show_sort_arrow()
        self.refresh()

    def _fetch(self, offset: int):
        f = reports.Filters(text=self.search_box.text(), ctype=self.ctype)
        return reports.search_records(f, self.kind, self.sort_string(), self.PAGE_SIZE, offset)

    def _add_rows(self, rows: list) -> None:
        start = self.table.rowCount()
        self.table.setRowCount(start + len(rows))
        for k, r in enumerate(rows):
            for j, value in enumerate((r.number, fmt(r.date), r.title, r.party)):
                self.table.setItem(start + k, j, QTableWidgetItem(value))
        self.rows.extend(rows)

    def _update_count(self) -> None:
        self.count.setText(f"معروض {len(self.rows)} من {max(self.total - len(self.exclude_seen), 0)}" if self.rows else "")
        self.empty.setText("" if self.rows else "لا توجد سجلات متاحة للربط مطابقة للبحث.")

    @safe
    def refresh(self) -> None:
        """بحث/ترتيب جديد: نبدأ من أول النتائج على كل البيانات."""
        self.rows = []
        self.table.setRowCount(0)
        self.exclude_seen: set[int] = set()
        self.offset = 0
        self.total = 0
        self._load_page()
        self._fill_view()

    def _load_page(self) -> None:
        """يقرأ المجموعة التالية من القاعدة، يستبعد المرتبط بالفعل وما سبق عرضه (فلا تكرار)."""
        res = self._fetch(self.offset)
        self.total = res.total
        self.offset += len(res.rows)
        known = {r.id for r in self.rows}
        fresh = []
        for r in res.rows:
            if r.id in self.exclude:
                self.exclude_seen.add(r.id)
            elif r.id not in known:
                fresh.append(r)
        self._add_rows(fresh)
        self._update_count()

    def _has_more(self) -> bool:
        return self.offset < self.total

    def _fill_view(self) -> None:
        """لو المستبعد (المرتبط بالفعل) جعل المجموعة فارغة/قصيرة نكمل التحميل حتى يمتلئ الجدول أو تنتهي البيانات."""
        guard = 0
        while self._has_more() and len(self.rows) < 20 and guard < 50:
            self._load_page(); guard += 1

    def _maybe_more(self, value: int) -> None:
        bar = self.table.verticalScrollBar()
        if self._loading or not self._has_more() or value < bar.maximum() - 3 * self.table.verticalHeader().defaultSectionSize():
            return
        self._loading = True
        try:
            self._load_page()
        except Exception:
            log.exception("تعذّر تحميل المزيد من السجلات")
        finally:
            self._loading = False

    def choose(self) -> None:
        picked = sorted({i.row() for i in self.table.selectedIndexes() if 0 <= i.row() < len(self.rows)})
        if not picked:
            info(self, "اختر سجلًا واحدًا أو أكثر من الجدول أولًا.")
            return
        self.selected_ids = [self.rows[r].id for r in picked]
        self.selected_id = self.selected_ids[0]
        self.accept()


class RelatedDialog(QDialog):
    """السجلات المرتبطة بسجل (الوارد: ردوده الصادرة، والصادر: الواردات التي يرد عليها) مع الربط وفصله."""
    COLS = ["النوع", "الرقم", "التاريخ", "العنوان", "الجهة", "المرفقات"]

    def __init__(self, parent, record_id: int, kind: str = "correspondence"):
        super().__init__(parent)
        self.record_id, self.kind = record_id, kind
        self.items: list = []
        record = sv.get(record_id, kind)
        one = sv.KINDS[kind]["one"]
        self.record_type = record.type
        self.setWindowTitle(f"{sv.KINDS[kind]['many']} المرتبطة بـ {one} {record.number}")
        self.resize(860, 440)
        hint = ("الصادرات المرتبطة بهذا الوارد (يمكن ربط أكثر من صادر)" if record.type == "وارد"
                else "الواردات المرتبطة بهذا الصادر (يمكن ربط أكثر من وارد)")
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        for col, width in {0: 70, 1: 110, 2: 100, 3: 260, 4: 150}.items():
            self.table.setColumnWidth(col, width)
        self.table.itemDoubleClicked.connect(lambda _i: self.open_file())
        self.empty = QLabel("لا توجد سجلات مرتبطة."); self.empty.setObjectName("warn")
        can_edit = security.can("edit")
        row = QHBoxLayout()
        row.addWidget(make_button("📎  فتح مرفق السجل المرتبط", self.open_file, "success"))
        row.addWidget(make_button("تعديل السجل المرتبط", self.open_record, "gray"))
        row.addWidget(make_button("إدارة مرفقاته", self.open_attachments))
        add = make_button("ربط بسجلات أخرى (أكثر من واحد)", self.add_link, "orange"); add.setEnabled(can_edit)
        remove = make_button("إلغاء الربط", self.remove_link, "danger"); remove.setEnabled(can_edit)
        row.addWidget(add); row.addWidget(remove)
        row.addStretch()
        row.addWidget(make_button("إغلاق", self.accept, "gray"))
        layout = QVBoxLayout(self)
        layout.addWidget(page_title(f"{one} {record.number} ({record.type})"))
        layout.addWidget(QLabel(hint))
        layout.addWidget(self.empty)
        layout.addWidget(self.table, 1)
        layout.addLayout(row)
        self.refresh()

    @safe
    def refresh(self) -> None:
        self.items = sv.related_records(self.record_id, self.kind)
        self.empty.setVisible(not self.items)
        self.table.setRowCount(len(self.items))
        for i, r in enumerate(self.items):
            for j, value in enumerate((r.type, r.number, fmt(r.date), r.title, r.party, str(len(r.attachments)))):
                self.table.setItem(i, j, QTableWidgetItem(value))

    def _selected(self):
        row = self.table.currentRow()
        if row < 0 or row >= len(self.items):
            info(self, "اختر سجلًا من الجدول أولًا.")
            return None
        return self.items[row]

    @safe
    def open_file(self) -> None:
        item = self._selected()
        if item:
            open_record_attachments(self, item.id, self.kind, include_related=False)

    @safe
    def open_record(self) -> None:
        item = self._selected()
        if item:
            CorrespondenceDialog(self, item.id, self.kind).exec()
            self.refresh()

    @safe
    def open_attachments(self) -> None:
        item = self._selected()
        if item:
            AttachmentsDialog(self, item.id, self.kind).exec()
            self.refresh()

    @safe
    def add_link(self) -> None:
        other_type = "صادر" if self.record_type == "وارد" else "وارد"
        dlg = SelectRecordDialog(self, self.kind, other_type, [i.id for i in self.items])
        if dlg.exec() and dlg.selected_ids:
            for other in dlg.selected_ids:
                sv.link_records(self.record_id, other, self.kind)
            self.refresh()

    @safe
    def remove_link(self) -> None:
        item = self._selected()
        if item and ask(self, "سيتم فصل الربط فقط، ولن يُحذف أي من السجلين.\nهل تريد المتابعة؟"):
            sv.unlink_records(self.record_id, item.id, self.kind)
            self.refresh()


class MultiPickDialog(QDialog):
    """اختيار عدة عناصر نشطة من قائمة (أفرع أو أقسام أو ضباط أو أعمال إضافية) بعلامات اختيار، مع بحث وتحديد الكل."""

    def __init__(self, parent, lookup_kind: str, title: str, exclude_ids=()):
        super().__init__(parent)
        self.setWindowTitle(title)
        saved_sz = _state_get("dialog_sizes", "multi_select", [480, 580])
        try:
            w, h = max(360, int(saved_sz[0])), max(380, int(saved_sz[1]))
        except Exception:
            w, h = 480, 580
        self.resize(w, h)
        self.search = QLineEdit(); self.search.setPlaceholderText("بحث...")
        self.list = QListWidget()
        for obj in sv.lookup_list(lookup_kind, True):
            if obj.id in exclude_ids:
                continue
            item = QListWidgetItem(getattr(obj, "label", obj.name))
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            item.setData(Qt.ItemDataRole.UserRole, obj.id)
            self.list.addItem(item)
        self.search.textChanged.connect(self._filter)
        self.selected_ids: list[int] = []

        bulk_row = QHBoxLayout(); bulk_row.setSpacing(6)
        btn_all = make_button("☑  تحديد الكل", lambda: self._set_all(True), "primary")
        btn_none = make_button("☐  إلغاء تحديد الكل", lambda: self._set_all(False), "gray")
        self._count_lbl = QLabel(); self._count_lbl.setObjectName("pageSub")
        bulk_row.addWidget(btn_all); bulk_row.addWidget(btn_none); bulk_row.addStretch(); bulk_row.addWidget(self._count_lbl)
        self._update_count()
        self.list.itemChanged.connect(self._on_item_changed)

        row = QHBoxLayout()
        row.addWidget(make_button("إسناد المحدد", self.choose, "success"))
        row.addWidget(make_button("إلغاء", self.reject, "gray")); row.addStretch()
        layout = QVBoxLayout(self)
        layout.addWidget(page_title(title))
        layout.addWidget(QLabel("ضع علامة على كل عنصر تريده (يمكن اختيار أكثر من واحد أو تحديد الكل)." if self.list.count()
                                else "لا توجد عناصر متاحة للإضافة."))
        layout.addWidget(self.search); layout.addLayout(bulk_row); layout.addWidget(self.list, 1); layout.addLayout(row)

    def _on_item_changed(self, item: QListWidgetItem) -> None:
        MultiSelectDialog._paint(item)
        self._update_count()

    def _update_count(self) -> None:
        total = self.list.count()
        checked = sum(1 for i in range(total) if self.list.item(i).checkState() == Qt.CheckState.Checked)
        self._count_lbl.setText(f"المحدد: {checked} / {total}")

    def _set_all(self, checked: bool) -> None:
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        self.list.blockSignals(True)
        try:
            for i in range(self.list.count()):
                it = self.list.item(i)
                if it.isHidden():
                    continue
                it.setCheckState(state)
                MultiSelectDialog._paint(it)
        finally:
            self.list.blockSignals(False)
        self._update_count()

    def _filter(self, text: str) -> None:
        from .textutil import normalize
        words = normalize(text).split()
        for i in range(self.list.count()):
            it = self.list.item(i)
            it.setHidden(not all(w in normalize(it.text()) for w in words))

    def choose(self) -> None:
        self.selected_ids = [self.list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.list.count())
                             if self.list.item(i).checkState() == Qt.CheckState.Checked]
        if not self.selected_ids:
            info(self, "اختر عنصرًا واحدًا على الأقل.")
            return
        self.accept()

    def done(self, r: int) -> None:
        try:
            _state_set("dialog_sizes", "multi_select", [max(360, self.width()), max(380, self.height())])
        except Exception:
            pass
        super().done(r)


class ReplyDialog(QDialog):
    """«تم الرد»: اكتب رقم الكتاب الصادر الذي رُدّ به فيُربط الوارد بالصادر تلقائيًا. أو اختر «بدون كتاب صادر» واكتب طريقة الرد
    (هاتفيًا، شفهيًا، برقية...) لما يكون الرد بغير كتاب."""
    COLS = ["رقم الصادر", "التاريخ", "العنوان"]
    METHODS = ["هاتفيًا", "شفهيًا", "برقية", "بريد إلكتروني", "رسالة", "أخرى"]

    def __init__(self, parent, incoming_id: int, kind: str, who: str):
        super().__init__(parent)
        self.incoming_id, self.kind, self.reply_id, self.method = incoming_id, kind, None, ""
        self.rows: list = []
        self.setWindowTitle("تم الرد"); self.resize(640, 420)
        inc = sv.get(incoming_id, kind)
        head = QLabel(f"رد {who} على {sv.KINDS[kind]['one']} رقم {inc.number}"); head.setObjectName("sectionTitle")
        self.no_out = QCheckBox("تم الرد بدون كتاب صادر (بطريقة أخرى)")
        self.method_box = QComboBox(); self.method_box.setEditable(True)
        self.method_box.addItems(self.METHODS); self.method_box.setCurrentIndex(-1)
        self.method_box.lineEdit().setPlaceholderText("اكتب طريقة الرد، مثل: هاتفيًا")
        self.method_box.setVisible(False)
        self.number = QLineEdit(); self.number.setPlaceholderText("رقم الكتاب الصادر...")
        self.number.setMinimumHeight(42)
        self.timer = QTimer(self); self.timer.setSingleShot(True); self.timer.setInterval(250)
        self.timer.timeout.connect(self.search)
        self.number.textChanged.connect(lambda _t: self.timer.start())
        self.number.returnPressed.connect(self.confirm)
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        for col, width in {0: 120, 1: 100}.items():
            self.table.setColumnWidth(col, width)
        self.table.itemDoubleClicked.connect(lambda _i: self.confirm())
        self.note = QLabel(); self.note.setObjectName("pageSub")
        self.btn_new = make_button("تسجيل صادر جديد بهذا الرقم", self.create_new, "gray")
        self.btn_new.setEnabled(security.can("create"))
        self.btn_ok = make_button("✔  تأكيد", self.confirm, "success")
        row = QHBoxLayout()
        row.addWidget(self.btn_ok); row.addWidget(self.btn_new); row.addWidget(make_button("إلغاء", self.reject, "gray"))
        row.addStretch()
        layout = QVBoxLayout(self)
        layout.addWidget(head); layout.addWidget(self.number); layout.addWidget(self.note)
        layout.addWidget(self.table, 1); layout.addWidget(self.no_out); layout.addWidget(self.method_box)
        layout.addLayout(row)
        self.no_out.toggled.connect(self._toggle_no_out)
        self.search()
        self.number.setFocus()

    def _toggle_no_out(self, on: bool) -> None:
        for w in (self.number, self.table, self.note, self.btn_new):
            w.setVisible(not on)
        self.method_box.setVisible(on)
        if on:
            self.method_box.setFocus()
        else:
            self.number.setFocus()

    @safe
    def search(self) -> None:
        text = self.number.text().strip()
        if text:
            res = reports.search_records(reports.Filters(text=text, ctype="صادر"), self.kind, "date_desc", 30)
            self.rows = res.rows
            self.note.setText(f"{len(self.rows)} نتيجة" + (" (منها تقريبية)" if res.approx else ""))
        else:
            self.rows = sv.related_records(self.incoming_id, self.kind)
            self.note.setText("الصادرات المرتبطة بهذا الوارد حاليًا:" if self.rows else "اكتب رقم الصادر للبحث عنه.")
        self.table.setRowCount(len(self.rows))
        for i, o in enumerate(self.rows):
            for j, v in enumerate((o.number, fmt(o.date), o.title)):
                self.table.setItem(i, j, QTableWidgetItem(v))
        if len(self.rows) == 1 and text:
            self.table.selectRow(0)

    @safe
    def confirm(self) -> None:
        if self.no_out.isChecked():
            method = self.method_box.currentText().strip()
            if not method:
                info(self, "اكتب طريقة الرد (مثل: هاتفيًا).")
                return
            self.method = method
            self.accept()
            return
        row = self.table.currentRow()
        if row < 0 and len(self.rows) == 1:
            row = 0
        if row < 0 or row >= len(self.rows):
            info(self, "اختر الكتاب الصادر من القائمة، أو سجّل صادرًا جديدًا بهذا الرقم، أو اختر «بدون كتاب صادر».")
            return
        self.reply_id = self.rows[row].id
        self.accept()

    @safe
    def create_new(self) -> None:
        number = self.number.text().strip()
        if not number:
            info(self, "اكتب رقم الكتاب الصادر أولًا.")
            return
        if self.rows and any(o.number.strip() == number for o in self.rows) and not ask(
                self, "يوجد صادر مسجّل بنفس الرقم. هل تريد تسجيل صادر جديد بنفس الرقم؟"):
            return
        att = AddAttachmentsDialog(self)          # المرفق إلزامي للصادر الجديد
        if not att.exec() or not att.items:
            info(self, "لا يمكن تسجيل الصادر بدون مرفق. أضف مرفقًا واحدًا على الأقل (مسار ملف أو رابط).")
            return
        self.reply_id = sv.create_reply_record(self.incoming_id, number, self.kind, att.items)
        self.accept()


def complete_reply_flow(parent, task: dict, record_id: int, kind: str) -> bool:
    """يفتح نافذة «تم الرد» ويُتمّ المهمة (برقم الصادر أو بدونه). يرجع True لو تمّ."""
    dlg = ReplyDialog(parent, record_id, kind, f"{task['target_label']} «{task['name']}»")
    if dlg.exec():
        if dlg.reply_id:
            sv.complete_presentation(task["id"], dlg.reply_id)
        elif dlg.method:
            sv.complete_presentation(task["id"], None, dlg.method)
        else:
            return False
        return True
    return False


class PresentationDialog(QDialog):
    """العرض أو الرد لسجل وارد: قائمة بسيطة (الجهة، الحالة) وثلاثة أزرار: إضافة، تم، المزيد.
    «تم العرض» للمدير فقط، و«تم الرد» للمدير والمحرر."""

    def __init__(self, parent, record_id: int, kind: str = "correspondence", purpose: str = "present"):
        super().__init__(parent)
        self.record_id, self.kind, self.purpose, self.items = record_id, kind, purpose, []
        record = sv.get(record_id, kind)
        one = sv.KINDS[kind]["one"]
        self.is_incoming = record.type == "وارد"
        self.needs = purpose == "present" or bool(record.response_required)
        self.setWindowTitle(f"{'العرض' if purpose == 'present' else 'الرد'} — {one} {record.number}")
        self.resize(640, 400)
        cols = ["الجهة", "الحالة"] + (["الرد بـ"] if purpose == "response" else [])
        self.table = QTableWidget(0, len(cols))
        self.table.setHorizontalHeaderLabels(cols)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True); self.table.setShowGrid(False)
        self.table.verticalHeader().setVisible(False); self.table.verticalHeader().setDefaultSectionSize(44)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 250); self.table.setColumnWidth(1, 130)
        self.table.itemDoubleClicked.connect(lambda _i: self.complete())
        self.summary = QLabel(); self.summary.setObjectName("sectionTitle")
        can_edit = security.can("edit") and self.is_incoming and self.needs
        can_done = security.can("complete_response" if purpose == "response" else "complete_workflow")
        is_admin = security.can("complete_workflow")
        add = make_button("＋  إضافة", None, "gray"); add.setEnabled(can_edit)
        menu = QMenu(add)
        for text, ttype in (("فرع", "branch"), ("قسم", "department"), ("ضابط", "person"), ("عمل إضافي", "position")):
            menu.addAction(text, lambda t=ttype: self.assign(t))
        add.setMenu(menu)
        done_text = "✔  تم العرض" if purpose == "present" else "✔  تم الرد"
        self.btn_done = make_button(done_text, self.complete, "success"); self.btn_done.setEnabled(can_done and self.needs)
        more = make_button("⋯", None, "gray"); more.setFixedWidth(52)
        mm = QMenu(more)
        a1 = mm.addAction("إعادة فتح (للمدير)", self.reopen); a1.setEnabled(is_admin and self.needs)
        a2 = mm.addAction("إزالة الإسناد", self.remove); a2.setEnabled(can_edit)
        more.setMenu(mm)
        row = QHBoxLayout(); row.setSpacing(8)
        row.addWidget(self.btn_done); row.addWidget(add); row.addWidget(more); row.addStretch()
        row.addWidget(make_button("إغلاق", self.accept, "gray"))
        layout = QVBoxLayout(self)
        layout.addWidget(self.summary)
        if not self.is_incoming:
            hint = "العرض والرد يخصان الوارد فقط."
        elif not self.needs:
            hint = "هذه المكاتبة لا تحتاج رداً. غيّر حالتها إلى «تحتاج رد» من نافذة التعديل."
        elif purpose == "response":
            hint = "اضغط على المسؤول ثم «تم الرد» واكتب رقم الصادر (أو «بدون صادر»)."
        else:
            hint = "اضغط على الجهة ثم «تم العرض»."
        lab = QLabel(hint); lab.setObjectName("pageSub"); lab.setWordWrap(True)
        layout.addWidget(lab); layout.addWidget(self.table, 1); layout.addLayout(row)
        self.refresh()

    @safe
    def refresh(self) -> None:
        self.items = sv.list_presentations(self.record_id, self.kind, self.purpose)
        self.table.setRowCount(len(self.items))
        done = sum(1 for i in self.items if i["status"] == "completed")
        self.summary.setText((f"تم {done} من {len(self.items)}" if self.items else
                              ("لا توجد جهات للعرض بعد" if self.purpose == "present" else "لم يُحدَّد مسؤول عن الرد بعد")))
        for i, it in enumerate(self.items):
            finished = it["status"] == "completed"
            label = ("✔ تم الرد" if finished else "⏳ لم يرد") if self.purpose == "response" else ("✔ تم العرض" if finished else "⏳ بانتظار")
            vals = [f"{it['target_label']}: {it['name']}", label]
            if self.purpose == "response":
                vals.append(f"صادر {it['reply_number']}" if it["reply_number"] else (f"بدون صادر: {it['notes']}" if it["notes"] else ""))
            for j, v in enumerate(vals):
                cell = QTableWidgetItem(v)
                if j == 1:
                    color_item(cell, ("#15803d" if finished else "#b45309") if self.purpose != "response"
                               else status_style.response_color(True, finished))
                self.table.setItem(i, j, cell)
        pending = [k for k, it in enumerate(self.items) if it["status"] != "completed"]
        if len(pending) == 1:                      # جهة واحدة معلّقة: نحددها تلقائيًا
            self.table.selectRow(pending[0])

    def _selected(self):
        r = self.table.currentRow()
        if r < 0:
            pending = [k for k, it in enumerate(self.items) if it["status"] != "completed"]
            r = pending[0] if len(pending) == 1 else (0 if len(self.items) == 1 else -1)
        if r < 0 or r >= len(self.items):
            info(self, "اختر الجهة من القائمة أولًا.")
            return None
        return self.items[r]

    @safe
    def assign(self, target_type: str) -> None:
        taken = [i["target_id"] for i in self.items if i["target_type"] == target_type]
        label = {"branch": "الأفرع", "department": "الأقسام", "person": "الضباط", "position": "الأعمال الإضافية"}[target_type]
        dlg = MultiPickDialog(self, target_type, f"{'العرض على' if self.purpose == 'present' else 'الرد من'} {label}", taken)
        if dlg.exec():
            sv.assign_presentation(self.record_id, target_type, dlg.selected_ids, self.kind, self.purpose)
            self.refresh()

    @safe
    def complete(self) -> None:
        it = self._selected()
        if not it:
            return
        if it["status"] == "completed":
            info(self, "هذه الجهة منجزة بالفعل.")
            return
        if self.purpose == "response":
            if complete_reply_flow(self, it, self.record_id, self.kind):
                self.refresh()
            return
        sv.complete_presentation(it["id"]); self.refresh()

    @safe
    def reopen(self) -> None:
        it = self._selected()
        if not it:
            return
        reason, ok = QInputDialog.getText(self, "إعادة فتح", "سبب إعادة فتح المهمة:")
        if ok:
            sv.reopen_presentation(it["id"], reason); self.refresh()

    @safe
    def remove(self) -> None:
        it = self._selected()
        if it and ask(self, "سيتم إزالة الإسناد الخاطئ فقط. هل تريد المتابعة؟"):
            sv.remove_presentation(it["id"]); self.refresh()


def ResponseDialog(parent, record_id: int, kind: str = "correspondence") -> PresentationDialog:   # noqa: N802
    """نافذة المسؤولين عن الرد (نفس نافذة المهام بغرض الرد)."""
    return PresentationDialog(parent, record_id, kind, "response")


# ---------------------------------------------------------------- ملاحظات التوزيع الإلكتروني (ملاحظات مستقلة بمستلمين محددين)
class DistNoteItemDialog(QDialog):
    """نافذة إضافة أو تعديل ملاحظة توزيع إلكتروني واحدة مع تحديد مستلميها (أفرع / أقسام / ضباط / أعمال إضافية)."""

    def __init__(self, parent, item: dict | None = None, *, default_targets_fn=None):
        super().__init__(parent)
        self.setWindowTitle("تعديل ملاحظة التوزيع الإلكتروني" if item else "إضافة ملاحظة توزيع إلكتروني")
        self.resize(560, 470)
        self._default_targets_fn = default_targets_fn
        self.result_item: dict | None = None

        self.txt = QPlainTextEdit()
        self.txt.setPlaceholderText("اكتب نص الملاحظة الموجهة للمستلمين المحددين...")
        self.txt.setMinimumHeight(95)

        self.branches = MultiSelect("branch", "مستلمو الملاحظة: الأفرع")
        self.departments = MultiSelect("department", "مستلمو الملاحظة: الأقسام")
        self.officers = MultiSelect("person", "مستلمو الملاحظة: الضباط")
        self.positions = MultiSelect("position", "مستلمو الملاحظة: الأعمال الإضافية")

        if item:
            self.txt.setPlainText(item.get("text") or "")
            t = item.get("targets") or {}
            self.branches.set_value(t.get("branch") or [])
            self.departments.set_value(t.get("department") or [])
            self.officers.set_value(t.get("person") or [])
            self.positions.set_value(t.get("position") or [])

        layout = QVBoxLayout(self)
        layout.addWidget(page_title(self.windowTitle()))
        lab_txt = QLabel("نص الملاحظة *"); lab_txt.setObjectName("fieldLabel")
        layout.addWidget(lab_txt); layout.addWidget(self.txt)

        hdr = QHBoxLayout()
        lab_t = QLabel("مستلمو هذه الملاحظة (اختر فرعًا أو قسمًا أو ضابطًا أو عملًا إضافيًا — مع «تحديد الكل» داخل كل قائمة):"); lab_t.setObjectName("fieldLabel"); lab_t.setWordWrap(True)
        hdr.addWidget(lab_t, 1)
        if default_targets_fn is not None:
            btn_copy = make_button("📋 نسخ مستلمي التوزيعة", self._copy_record_targets, "gray")
            btn_copy.setToolTip("نسخ المستلمين المحددين في قسم «التوزيعة» إلى هذه الملاحظة")
            hdr.addWidget(btn_copy)
        layout.addLayout(hdr)

        form = QFormLayout(); form.setVerticalSpacing(8)
        for lbl, w in (("الأفرع", self.branches), ("الأقسام", self.departments),
                       ("الضباط", self.officers), ("الأعمال الإضافية", self.positions)):
            l = QLabel(lbl); l.setObjectName("fieldLabel"); form.addRow(l, w)
        layout.addLayout(form)

        row = QHBoxLayout()
        row.addWidget(make_button("✔  حفظ الملاحظة", self.accept_note, "success"))
        row.addWidget(make_button("إلغاء", self.reject, "gray"))
        row.addStretch()
        layout.addLayout(row)
        self.txt.setFocus()

    def _copy_record_targets(self) -> None:
        if not self._default_targets_fn:
            return
        t = self._default_targets_fn() or {}
        self.branches.set_value(t.get("branch") or [])
        self.departments.set_value(t.get("department") or [])
        self.officers.set_value(t.get("person") or [])
        self.positions.set_value(t.get("position") or [])

    def accept_note(self) -> None:
        text = self.txt.toPlainText().strip()
        if not text:
            info(self, "اكتب نص الملاحظة أولًا.")
            return
        targets = {
            "branch": self.branches.value(),
            "department": self.departments.value(),
            "person": self.officers.value(),
            "position": self.positions.value(),
        }
        if not any(targets.values()):
            info(self, "اختر مستلمًا واحدًا على الأقل لهذه الملاحظة (فرع أو قسم أو ضابط أو عمل إضافي).")
            return
        self.result_item = {"text": text, "targets": targets}
        self.accept()


class DistNotesEditorWidget(QFrame):
    """مسار «ملاحظات التوزيع الإلكتروني» داخل شاشة إضافة/تعديل المكاتبة أو الإشارة:
    يتيح إضافة عدة ملاحظات وتحديد مستلمي كل ملاحظة وتعديلها أو حذفها قبل الحفظ."""

    def __init__(self, parent=None, *, default_targets_fn=None):
        super().__init__(parent)
        self.setObjectName("card")
        self._default_targets_fn = default_targets_fn
        self._items: list[dict] = []
        self._readonly = False

        lay = QVBoxLayout(self); lay.setContentsMargins(14, 10, 14, 10); lay.setSpacing(8)
        top = QHBoxLayout()
        self._title = QLabel("📝  ملاحظات التوزيع الإلكتروني (0)"); self._title.setObjectName("sectionTitle")
        self.btn_add = make_button("➕  إضافة ملاحظة", self.add_note, "primary")
        self.btn_edit = make_button("✏️  تعديل", self.edit_selected, "gray")
        self.btn_del = make_button("🗑  حذف", self.remove_selected, "danger")
        top.addWidget(self._title, 1)
        top.addWidget(self.btn_add); top.addWidget(self.btn_edit); top.addWidget(self.btn_del)
        lay.addLayout(top)

        hint = QLabel("أضف ملاحظة أو أكثر وحدّد مستلمي كل ملاحظة بشكل مستقل؛ تصل الملاحظة للمستلمين المحددين فقط داخل التوزيع الإلكتروني.")
        hint.setWordWrap(True); hint.setObjectName("pageSub")
        lay.addWidget(hint)

        self.list = QListWidget()
        self.list.setMinimumHeight(86); self.list.setMaximumHeight(170)
        self.list.setWordWrap(True)
        self.list.itemDoubleClicked.connect(lambda _i: self.edit_selected())
        lay.addWidget(self.list)
        self._render()

    def set_items(self, items: list[dict]) -> None:
        self._items = [dict(x) for x in (items or [])]
        self._render()

    def payload(self) -> list[dict]:
        return [{"id": x.get("id"), "text": x["text"], "targets": x["targets"]} for x in self._items]

    def setEnabled(self, enabled: bool) -> None:
        self._readonly = not enabled
        for b in (self.btn_add, self.btn_edit, self.btn_del):
            b.setEnabled(enabled)
        super().setEnabled(True)   # تبقى القائمة قابلة للتمرير والقراءة في وضع العرض فقط

    def _render(self) -> None:
        from . import dist_notes as dn
        self.list.clear()
        self._title.setText(f"📝  ملاحظات التوزيع الإلكتروني ({len(self._items)})")
        if not self._items:
            it = QListWidgetItem("لا توجد ملاحظات توزيع إلكتروني مضافة بعد — اضغط «➕ إضافة ملاحظة» لإضافة ملاحظة لمستلمين محددين.")
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            it.setForeground(QColor("#64748b"))
            self.list.addItem(it)
            return
        for idx, x in enumerate(self._items, 1):
            summary = x.get("targets_summary") or dn.format_targets_summary(x.get("targets") or {})
            x["targets_summary"] = summary
            badge = " [معدّلة]" if x.get("is_edited") else ""
            it = QListWidgetItem(f"{idx}) {x['text']}{badge}\n     ← المستلمون: {summary}")
            it.setData(Qt.ItemDataRole.UserRole, idx - 1)
            self.list.addItem(it)

    @safe
    def add_note(self) -> None:
        if self._readonly:
            return
        dlg = DistNoteItemDialog(self, default_targets_fn=self._default_targets_fn)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.result_item:
            self._items.append(dlg.result_item)
            self._render()

    @safe
    def edit_selected(self) -> None:
        if self._readonly:
            return
        cur = self.list.currentItem()
        idx = cur.data(Qt.ItemDataRole.UserRole) if cur else None
        if idx is None or not (0 <= idx < len(self._items)):
            info(self, "اختر ملاحظة من القائمة أولًا.")
            return
        old = self._items[idx]
        dlg = DistNoteItemDialog(self, old, default_targets_fn=self._default_targets_fn)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.result_item:
            updated = dict(dlg.result_item)
            if old.get("id"):
                updated["id"] = old["id"]
                updated["is_edited"] = old.get("is_edited", False) or (old.get("text") != updated["text"])
            self._items[idx] = updated
            self._render()

    @safe
    def remove_selected(self) -> None:
        if self._readonly:
            return
        cur = self.list.currentItem()
        idx = cur.data(Qt.ItemDataRole.UserRole) if cur else None
        if idx is None or not (0 <= idx < len(self._items)):
            info(self, "اختر ملاحظة من القائمة أولًا.")
            return
        self._items.pop(idx)
        self._render()


# ---------------------------------------------------------------- نافذة إضافة / تعديل
class CorrespondenceDialog(QDialog):
    """نموذج الإضافة/التعديل (مكاتبة أو إشارة بنفس الشكل). الترتيب: نوع، رقم، تاريخ، تاريخ الاستلام، عنوان، الجهة،
    ملاحظات التوزيع الإلكتروني، ثم التوزيعة، العرض، الرد، المرفقات، الربط بين الوارد والصادر."""
    FIXED = ("القائد", "ض.أ", "ض.ع")

    def __init__(self, parent, cid: int | None = None, kind: str = "correspondence"):
        super().__init__(parent)
        self.cid, self.kind = cid, kind
        self.one = sv.KINDS[kind]["one"]
        self.new_links: list[dict] = []
        self.removed_ids: list[int] = []
        self.link_ids: list[int] = []          # سجلات مختارة للربط عند الحفظ (لسجل جديد)
        self.old_attachments: dict[int, object] = {}
        self.loaded_at = None
        self._received_original = None
        self.setWindowTitle(f"تعديل {self.one}" if cid else f"إضافة {self.one} جديدة")
        self.resize(760, min(900, QApplication.primaryScreen().availableGeometry().height() - 90))
        self.setMinimumSize(600, 420)

        self.type = QComboBox(); self.type.addItems(sv.TYPES)
        self.number = QLineEdit()
        self.date = make_date_edit()
        self.received_date = make_date_edit()
        self._limit_future_dates()
        self.title = QLineEdit()
        self.party = LookupPicker("entity", "الجهة")                      # الجهة الوارد منها (للوارد)
        self.recipients = MultiSelect("entity", "الجهات الصادر إليها")     # الصادر إلى جهة أو أكثر
        self.directed = MultiSelect("entity", "الجهات الوارد إليها")        # الوارد إلى جهة أو أكثر (حقل مستقل عن «الوارد منها»)
        self.received_time = QTimeEdit(QTime(8, 0)); self.received_time.setDisplayFormat("HH:mm"); self.received_time.setEnabled(False)
        self.received_time_on = QCheckBox("تحديد وقت الاستلام")           # بدون تحديد: الوقت غير معلوم (لا وقت افتراضي)
        self.received_time_on.toggled.connect(self.received_time.setEnabled)
        self.received_box = QWidget(); rb = QHBoxLayout(self.received_box); rb.setContentsMargins(0, 0, 0, 0)
        rb.addWidget(self.received_date, 1); rb.addWidget(self.received_time_on); rb.addWidget(self.received_time)
        self._legacy_notes = ""                # يحفظ قيمة عمود notes القديم للسجلات الأرشيفية دون فقدانها
        self.dist_notes_box = DistNotesEditorWidget(
            self,
            default_targets_fn=lambda: self._sel(self.branches, self.departments, self.officers, self.positions),
        )

        # ---------------- التوزيعة: الفرع والقسم والضابط المسؤول + ثلاثة ثابتون (القائد، ض.أ، ض.ع)
        self.branches = MultiSelect("branch", "التوزيعة: الأفرع")
        self.departments = MultiSelect("department", "التوزيعة: الأقسام")
        self.officers = MultiSelect("person", "التوزيعة: الضباط")
        self.positions = MultiSelect("position", "التوزيعة: الأعمال الإضافية")
        self.review_label = QLabel(""); self.review_label.setVisible(False)       # حالة تأكيد الاطلاع للسجل المحفوظ (منفصلة عن الرد)
        if not cid:                                    # المستلمون الثابتون (من إدارة القوائم) محددون مسبقًا في التوزيعة الجديدة، ويمكن تعديل الاختيار
            fx = sv.get_fixed_targets()
            self.branches.set_value(fx["branch"]); self.officers.set_value(fx["person"]); self.positions.set_value(fx["position"])
        self.dist_title = QLabel("التوزيعة"); self.dist_title.setObjectName("sectionTitle")
        self.dist_card = make_card()
        dl = QVBoxLayout(self.dist_card); dl.setContentsMargins(16, 12, 16, 12); dl.setSpacing(8)
        fixed = QHBoxLayout(); fixed.setSpacing(8)
        cap = QLabel("ثابتون في كل توزيعة:"); cap.setObjectName("fieldLabel"); fixed.addWidget(cap)
        for name in self.FIXED:
            chip = QLabel(f"  {name}  ")
            chip.setStyleSheet("background: #14284b; color: #ffd27a; border-radius: 12px; padding: 4px 12px; font-weight: bold;")
            fixed.addWidget(chip)
        fixed.addStretch(1)
        dl.addLayout(fixed)
        dform = QFormLayout(); dform.setVerticalSpacing(8)
        for label, w in (("الفرع", self.branches), ("القسم", self.departments), ("الضابط المسؤول", self.officers),
                         ("العمل الإضافي", self.positions)):
            lab = QLabel(label); lab.setObjectName("fieldLabel"); dform.addRow(lab, w)
        dl.addLayout(dform)
        dl.addWidget(self.review_label)

        # ---------------- العرض (للوارد)
        self.pres_branches = MultiSelect("branch", "العرض على الأفرع")
        self.pres_departments = MultiSelect("department", "العرض على الأقسام")
        self.pres_officers = MultiSelect("person", "العرض على الضباط")
        self.pres_positions = MultiSelect("position", "العرض على الأعمال الإضافية")
        self.pres_progress = QLabel(); self.pres_progress.setWordWrap(True)
        self.btn_pres = make_button("متابعة العرض...", self.open_presentation, "gray")
        self.present_title = QLabel("العرض"); self.present_title.setObjectName("sectionTitle")
        self.pres_card = make_card()
        pf = QFormLayout(self.pres_card); pf.setVerticalSpacing(8); pf.setContentsMargins(16, 12, 16, 12)
        for label, w in (("الفرع", self.pres_branches), ("القسم", self.pres_departments),
                         ("الضابط المسؤول", self.pres_officers), ("العمل الإضافي", self.pres_positions),
                         ("", self.pres_progress), ("", self.btn_pres)):
            lab = QLabel(label); lab.setObjectName("fieldLabel"); pf.addRow(lab, w)

        # ---------------- الرد (للوارد)
        self.needs_resp = _combo([("لا تحتاج رد", False), ("تحتاج رد", True)])
        self.resp_branches = MultiSelect("branch", "الفرع المسؤول عن الرد")
        self.resp_departments = MultiSelect("department", "القسم المسؤول عن الرد")
        self.resp_officers = MultiSelect("person", "الضابط المسؤول عن الرد")
        self.resp_positions = MultiSelect("position", "العمل الإضافي المسؤول عن الرد")
        self.resp_progress = QLabel(); self.resp_progress.setWordWrap(True)
        self.deadline_hint = QLabel(); self.deadline_hint.setObjectName("warn"); self.deadline_hint.setWordWrap(True)
        self.btn_resp = make_button("متابعة الرد (تم الرد)...", self.open_response, "gray")
        self.wf_title = QLabel("الرد"); self.wf_title.setObjectName("sectionTitle")
        self.wf_card = make_card()
        wf_form = QFormLayout(self.wf_card); wf_form.setVerticalSpacing(8); wf_form.setContentsMargins(16, 12, 16, 12)
        self._wf_form = wf_form
        self._resp_rows = (self.resp_branches, self.resp_departments, self.resp_officers, self.resp_positions)
        for label, w in (("حالة المكاتبة", self.needs_resp), ("الفرع", self.resp_branches), ("القسم", self.resp_departments),
                         ("الضابط المسؤول", self.resp_officers), ("العمل الإضافي", self.resp_positions),
                         ("", self.deadline_hint), ("", self.resp_progress),
                         ("", self.btn_resp)):
            lab = QLabel(label); lab.setObjectName("fieldLabel"); wf_form.addRow(lab, w)
        self.needs_resp.currentIndexChanged.connect(lambda _i: self._update_workflow_ui())
        for w in (self.resp_branches, self.resp_departments, self.resp_officers, self.resp_positions):
            w.changed.connect(self._update_workflow_ui)

        # ---------------- النموذج الأساسي (بالترتيب المطلوب)
        self.form = QFormLayout(); self.form.setVerticalSpacing(10)
        self.date_label = QLabel(); self.date_label.setObjectName("fieldLabel")
        self.received_label = QLabel(); self.received_label.setObjectName("fieldLabel")
        self.party_label = QLabel(); self.party_label.setObjectName("fieldLabel")
        self.directed_label = QLabel("الجهة الوارد إليها"); self.directed_label.setObjectName("fieldLabel")
        for label_w, widget in [(f"نوع ال{self.one} *", self.type), (f"رقم ال{self.one} *", self.number),
                                (self.date_label, self.date), (self.received_label, self.received_box),
                                (f"عنوان ال{self.one} *", self.title), (self.party_label, self.party),
                                ("الجهات الصادر إليها", self.recipients), (self.directed_label, self.directed)]:
            lab = label_w if isinstance(label_w, QLabel) else QLabel(label_w)
            lab.setObjectName("fieldLabel")
            self.form.addRow(lab, widget)
        self.type.currentTextChanged.connect(self._on_type)
        form_card = make_card()
        fl = QVBoxLayout(form_card); fl.setContentsMargins(16, 12, 16, 12); fl.addLayout(self.form)

        self.files = QListWidget(); self.files.setFixedHeight(100)
        self.files.itemDoubleClicked.connect(lambda _i: self.open_file())
        file_btns = QHBoxLayout()
        self.btn_add_file = make_button("إضافة مرفقات (رابط / ملفات)", self.add_file, "success")
        self.btn_remove_file = make_button("حذف مرفق", self.remove_file, "danger")
        file_btns.addWidget(self.btn_add_file); file_btns.addWidget(self.btn_remove_file)
        file_btns.addWidget(make_button("فتح مرفق", self.open_file, "gray")); file_btns.addStretch()

        self.seen_label = QLabel(); self.seen_label.setObjectName("sectionTitle")
        self._commander_checked = False                # اطلاع القائد التلقائي يُسجَّل مرة واحدة عند ظهور النافذة فعليًا
        bottom = QHBoxLayout()
        self.btn_save = make_button("حفظ", self.save, "success")
        bottom.addWidget(self.btn_save)
        bottom.addWidget(make_button("إلغاء", self.reject, "gray"))
        self.btn_history = make_button("سجل التغييرات", self.history, "gray")
        bottom.addWidget(self.btn_history)
        self.btn_fav = make_button("☆ مهم للغاية", self.toggle_favorite, "gray")          # علامة المفضلة (حسابك أنت فقط) للسجل المحفوظ
        self.btn_fav.setVisible(bool(cid))
        bottom.addWidget(self.btn_fav)
        self.btn_history.setVisible(bool(cid))
        for b in (self.btn_resp, self.btn_pres):
            b.setVisible(bool(cid))
        bottom.addStretch()
        QShortcut(QKeySequence("Ctrl+S"), self, activated=self.save)

        content = QWidget(); content.setObjectName("page")
        cl = QVBoxLayout(content); cl.setContentsMargins(4, 4, 8, 4); cl.setSpacing(8)
        cl.addWidget(self.seen_label)
        cl.addWidget(form_card)
        cl.addWidget(self.dist_notes_box)
        cl.addWidget(self.dist_title); cl.addWidget(self.dist_card)
        cl.addWidget(self.present_title); cl.addWidget(self.pres_card)
        cl.addWidget(self.wf_title); cl.addWidget(self.wf_card)
        lab = QLabel("المرفقات"); lab.setObjectName("sectionTitle")
        cl.addWidget(lab); cl.addWidget(self.files); cl.addLayout(file_btns)
        lab = QLabel("الربط بين الوارد والصادر"); lab.setObjectName("sectionTitle")
        self.link_label = QLabel("")
        link_row = QHBoxLayout()
        link_row.addWidget(make_button("ربط وارد/صادر...", self.related, "gray"))
        link_row.addWidget(self.link_label, 1)
        cl.addWidget(lab); cl.addLayout(link_row)
        from .ui_visits import VisitLinksBox        # استيراد متأخر (ui_visits يعتمد على هذا الملف)
        self.visit_box = VisitLinksBox(cid, self.kind, lambda: self.type.currentText() == "صادر")
        lab = QLabel("الزيارة"); lab.setObjectName("sectionTitle")
        cl.addWidget(lab); cl.addWidget(self.visit_box)
        from .ui_voyages import VoyageLinksBox
        self.voyage_box = VoyageLinksBox(cid, self.kind)
        lab = QLabel("طلعات الإبحار"); lab.setObjectName("sectionTitle")
        cl.addWidget(lab); cl.addWidget(self.voyage_box)
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(content)
        layout = QVBoxLayout(self)
        layout.addWidget(page_title(f"تعديل {self.one}" if cid else f"إضافة {self.one} جديدة"))
        layout.addWidget(scroll, 1); layout.addLayout(bottom)

        if cid:
            self.load()
        self._on_type()
        if not security.can("edit" if cid else "create"):
            self._lock()

    # ------------------------------------------------------------ مساعدات
    def _on_type(self, _text: str = "") -> None:
        """الوارد: تاريخ استلام + الجهة الوارد منها + العرض والرد. الصادر: الجهة الصادر إليها فقط."""
        incoming = self.type.currentText() == "وارد"
        if self.link_ids:                  # تغيير النوع يلغي الروابط المختارة (لأنها للجهة المقابلة)
            self.link_ids.clear(); self.link_label.setText("")
        self.date_label.setText(f"تاريخ ال{self.one}")
        self.received_label.setText(f"تاريخ استلام ال{self.one}")
        self.party_label.setText("الجهة الوارد منها")
        self.form.setRowVisible(self.party, incoming)
        self.form.setRowVisible(self.recipients, not incoming)         # الصادر: جهة أو أكثر
        self.form.setRowVisible(self.received_box, incoming)
        self.form.setRowVisible(self.directed, incoming)        # «الجهة الوارد إليها» للوارد فقط
        for w in (self.wf_title, self.wf_card, self.present_title, self.pres_card):
            w.setVisible(incoming)
        if hasattr(self, "visit_box"):
            self.visit_box.set_outgoing()
        self._update_workflow_ui()

    def _update_workflow_ui(self) -> None:
        """يُظهر خانات المسؤول عن الرد فقط لو «تحتاج رد»، وينبّه لو لم يُحدَّد المسؤول."""
        needs = bool(self.needs_resp.currentData())
        for w in self._resp_rows:
            self._wf_form.setRowVisible(w, needs)
        hint = ""
        if needs and not (self.resp_branches.value() or self.resp_departments.value() or self.resp_officers.value()
                          or self.resp_positions.value()):
            hint = "⚠ لم يُحدَّد المسؤول عن الرد (فرع أو قسم أو ضابط أو عمل إضافي)."
        self.deadline_hint.setText(hint)

    def _show_review(self) -> None:
        """«تأكيد الاطلاع (n/m)» للتوزيعة الإلكترونية: أحمر حتى يؤكد كل المستلمين ثم أخضر، وتفاصيل كل مستلم في التلميح.
        منفصل عن حالة الرد، وفتح المرفق وحده لا يُحسب تأكيدًا."""
        from . import distribution as dist
        review = dist.record_review(self.kind, self.cid)
        text, color = status_style.review_summary(review["confirmed"], review["total"])
        self.review_label.setVisible(bool(text))
        self.review_label.setText(text)
        self.review_label.setStyleSheet(f"color: {color}; font-weight: bold;")
        self.review_label.setToolTip("\n".join(
            f"{t['label']}: {t['name']} — {t['state_label']}"
            + (f" (أكّد: {t['confirmed_by']})" if t["confirmed_by"] else (f" (فتحه: {t['opened_by']})" if t["opened_by"] else ""))
            for t in review["targets"]))

    def _lock(self) -> None:
        """وضع العرض فقط (للمشاهد): لا تعديل ولا حفظ."""
        self.setWindowTitle(f"تفاصيل {self.one}")
        for w in (self.type, self.number, self.date, self.received_box, self.title, self.party, self.recipients, self.directed, self.dist_notes_box, self.branches,
                  self.departments, self.officers, self.positions, self.btn_save, self.btn_add_file, self.btn_remove_file, self.needs_resp,
                  self.resp_branches, self.resp_departments, self.resp_officers, self.resp_positions, self.pres_branches,
                  self.pres_departments, self.pres_officers, self.pres_positions, self.visit_box, self.voyage_box):
            w.setEnabled(False)

    def _add_item(self, text: str, data: dict) -> None:
        item = QListWidgetItem(text)
        item.setData(Qt.ItemDataRole.UserRole, data)
        self.files.addItem(item)

    def _load_tasks(self) -> None:
        """يحمّل المسؤولين عن الرد والمعروض عليهم من قاعدة البيانات (المنجز منهم مقفول ولا يُلغى)."""
        for purpose, fields, label in (("response", (self.resp_branches, self.resp_departments, self.resp_officers, self.resp_positions),
                                        self.resp_progress),
                                       ("present", (self.pres_branches, self.pres_departments, self.pres_officers, self.pres_positions),
                                        self.pres_progress)):
            sel = sv.get_task_selection(self.cid, self.kind, purpose)
            for ttype, field in zip(("branch", "department", "person", "position"), fields):
                field.reload()
                field.set_value([i for i, _s in sel[ttype]], [i for i, st in sel[ttype] if st == "completed"])
            tasks = sv.list_presentations(self.cid, self.kind, purpose)
            done = sum(1 for t in tasks if t["status"] == "completed")
            noun = "تم الرد" if purpose == "response" else "تم العرض"
            label.setText(f"{noun}: {done} من {len(tasks)}" if tasks else "")

    def _update_seen_ui(self, obj) -> None:
        if obj.seen_by_co:
            self.seen_label.setText(f"✔ Seen by CO — {obj.seen_by} — {fmt_dt(obj.seen_at)}")
            self.seen_label.setStyleSheet("color: #15803d;")
        else:
            self.seen_label.setText("🆕 جديدة — لم يشاهدها القائد بعد")
            self.seen_label.setStyleSheet("color: #b45309;")

    def _limit_future_dates(self, *existing: date | None) -> None:
        """المرحلة 6: لا تاريخ مستقبلي في تاريخ السجل وتاريخ الاستلام. السجل القديم المسجَّل بتاريخ مستقبلي يحتفظ بتاريخه كحدّ أعلى حتى لا يتغيّر عند الحفظ."""
        top = max([clock.now().date(), *[d for d in existing if d]])
        for edit in (self.date, self.received_date):
            edit.setMaximumDate(QDate(top.year, top.month, top.day))

    def load(self) -> None:
        obj = sv.get(self.cid, self.kind)
        self.loaded_at = obj.updated_at          # لاكتشاف تعديل مستخدم آخر للسجل أثناء فتحه
        self._limit_future_dates(obj.date, obj.received_at.date() if obj.received_at else None)
        self.type.setCurrentText(obj.type); self.number.setText(obj.number)
        self.date.setDate(QDate(obj.date.year, obj.date.month, obj.date.day))
        self.title.setText(obj.title)
        tg = sv.get_targets(self.cid, self.kind)
        self.branches.set_value(tg["branch"]); self.departments.set_value(tg["department"])
        self.officers.set_value(tg["person"]); self.positions.set_value(tg["position"])
        self._show_review()
        incoming = obj.type == "وارد"
        ents = sv.record_entity_ids(self.kind, self.cid)
        if incoming:
            self.party.set_value(obj.origin_entity_id, obj.party)
            self.directed.set_value(ents["directed"] or ([obj.directed_entity_id] if obj.directed_entity_id else []))
        else:
            self.recipients.set_value(ents["recipient"] or ([obj.recipient_entity_id] if obj.recipient_entity_id else []))
        if obj.received_at:
            self._received_original = obj.received_at
            self.received_date.setDate(QDate(obj.received_at.year, obj.received_at.month, obj.received_at.day))
        if incoming and obj.received_time:                                  # السجلات القديمة بلا وقت تبقى بلا وقت
            self.received_time_on.setChecked(True)
            self.received_time.setTime(QTime(obj.received_time.hour, obj.received_time.minute))
        self._legacy_notes = obj.notes or ""
        from . import dist_notes as dn
        self.dist_notes_box.set_items(dn.list_record_notes(self.kind, self.cid))
        self.needs_resp.setCurrentIndex(self.needs_resp.findData(bool(obj.response_required)))
        if obj.response_required and obj.response_status in workflow.RESPONSE_DONE:
            self.needs_resp.setItemText(1, "✔ تم الرد")          # اكتملت عملية الرد (كل المسؤولين ردّوا)
        if incoming:
            self._load_tasks()
        for att in obj.attachments:
            self.old_attachments[att.id] = att
            self._add_item(f"{att.file_name}  —  {sv.attachment_display(att)}", {"kind": "old", "id": att.id})
        self._update_seen_ui(obj)
        self._update_fav_ui()

    def _update_fav_ui(self) -> None:
        if not self.cid:
            return
        mine = favorites.is_marked_by_me(self.kind, self.cid)
        marks = favorites.marks_for(self.kind, [self.cid]).get(self.cid, [])
        self.btn_fav.setText("⭐ مهم للغاية ✔ (اضغط للإزالة)" if mine else "☆ تحديد كمهم للغاية")
        self.btn_fav.setToolTip(favorites.describe(marks) or "لم يضع أحد علامة «مهم للغاية» ظاهرة لك على هذا السجل.")

    @safe
    def toggle_favorite(self) -> None:
        favorites.toggle(self.kind, self.cid)
        self._update_fav_ui()

    def showEvent(self, event) -> None:          # noqa: N802
        super().showEvent(event)
        if self.cid and not self._commander_checked:
            self._commander_checked = True
            self._record_commander_view()

    @safe
    def _record_commander_view(self) -> None:
        """القائد فقط: فتح التفاصيل (ظهور النافذة فعليًا) = اطلاع تلقائي بتاريخ ووقت، دون زر. لا أثر لأي حساب آخر."""
        if sv.record_commander_view(self.cid, self.kind):
            self._touch()                                  # تغيّر السجل من داخل النافذة: لا يُعدّ تعارضًا عند الحفظ
            self._update_seen_ui(sv.get(self.cid, self.kind))

    @safe
    def related(self) -> None:
        """سجل محفوظ: نافذة الربط المباشرة. سجل جديد: اختيار سجلات تُربط عند الحفظ."""
        if self.cid:
            RelatedDialog(self, self.cid, self.kind).exec()
            return
        security.require("create")
        other_type = "صادر" if self.type.currentText() == "وارد" else "وارد"
        dlg = SelectRecordDialog(self, self.kind, other_type, self.link_ids)
        if dlg.exec() and dlg.selected_ids:
            self.link_ids += [i for i in dlg.selected_ids if i not in self.link_ids]
            self.link_label.setText(f"تم اختيار {len(self.link_ids)} سجل للربط، وسيتم الربط عند الحفظ.")

    def _touch(self) -> None:
        """بعد نوافذ العرض/الرد (تغيّر حالة السجل من داخلها) نحدّث بصمة التعديل حتى لا يُعدّ تعديلنا نحن تعارضًا."""
        self.loaded_at = sv.get(self.cid, self.kind).updated_at

    @safe
    def open_presentation(self) -> None:
        PresentationDialog(self, self.cid, self.kind, "present").exec()
        self._load_tasks(); self._touch()

    @safe
    def open_response(self) -> None:
        if not sv.get(self.cid, self.kind).response_required:
            info(self, "احفظ المكاتبة أولًا بحالة «تحتاج رد» ثم تابع الرد من هنا.")
            return
        PresentationDialog(self, self.cid, self.kind, "response").exec()
        self._load_tasks(); self._touch()

    @safe
    def history(self) -> None:
        from .ui_admin import HistoryDialog
        HistoryDialog(self, self.cid, self.kind).exec()

    @safe
    def add_file(self) -> None:
        dlg = AddAttachmentsDialog(self)
        if dlg.exec():
            for v in dlg.items:
                self.new_links.append(v)
                self._add_item(f"{v['link']}  (جديد)", {"kind": "new", "link": v})

    @safe
    def remove_file(self) -> None:
        item = self.files.currentItem()
        if not item:
            info(self, "اختر مرفقًا من القائمة أولًا.")
            return
        data = item.data(Qt.ItemDataRole.UserRole)
        if data["kind"] == "new":
            self.new_links.remove(data["link"])
        else:
            self.removed_ids.append(data["id"])
        self.files.takeItem(self.files.row(item))

    @safe
    def open_file(self) -> None:
        item = self.files.currentItem()
        if not item and self.files.count() == 1:
            item = self.files.item(0)
        if not item:
            info(self, "اختر مرفقًا من القائمة أولًا.")
            return
        data = item.data(Qt.ItemDataRole.UserRole)
        if data["kind"] == "new":
            sv.open_attachment(SimpleNamespace(kind="link", file_path=links.clean_link(data["link"]["link"])))
        else:
            sv.open_attachment(self.old_attachments[data["id"]])

    @staticmethod
    def _sel(b, d, p, pos=None) -> dict:
        return {"branch": b.value(), "department": d.value(), "person": p.value(), "position": pos.value() if pos else []}

    def _received_value(self) -> datetime:
        d = py_date(self.received_date.date())
        if self.received_time_on.isChecked():                                # وقت مُسجَّل صراحةً
            return datetime.combine(d, self.received_time.time().toPython().replace(second=0, microsecond=0))
        orig = self._received_original
        if orig is not None and orig.date() == d:
            return orig                                  # نفس اليوم: نُبقي الوقت المسجّل
        now = clock.now()
        return datetime.combine(d, now.time().replace(microsecond=0)) if d == now.date() else datetime.combine(d, datetime.min.time())

    @safe
    def save(self) -> None:
        number, title = self.number.text().strip(), self.title.text().strip()
        if not number or not title:
            info(self, f"من فضلك أدخل رقم ال{self.one} وعنوانها.")
            return
        if not self.cid and not self.new_links:
            info(self, f"لا يمكن حفظ {self.one} جديدة بدون مرفق.\nأضف مرفقًا واحدًا على الأقل (مسار ملف أو رابط) ثم احفظ.")
            return
        ctype = self.type.currentText()
        incoming = ctype == "وارد"
        if incoming:                                                         # المرحلة 6: لا وقت استلام مستقبلي (الخدمة تفحصه أيضًا)
            rv = self._received_value()
            if rv > clock.now() and rv != self._received_original:
                info(self, f"لا يمكن تسجيل وقت استلام مستقبلي لل{self.one}. اختر الوقت الحالي أو وقتًا سابقًا.")
                return
        party_id = self.party.value() if incoming else (self.recipients.value() or [None])[0]
        dups = sv.find_duplicates(ctype, number, self.cid, self.kind, py_date(self.date.date()), party_id, title)
        if dups:
            lines = "\n".join(f"• {d.number} — {d.title} ({fmt(d.date)}) — {d.party}" for d in dups[:3])
            if not ask(self, f"يوجد سجل مشابه (نفس النوع والرقم، أو نفس التاريخ والجهة والعنوان):\n{lines}\n\nهل تريد الحفظ على أي حال؟"):
                return
        needs = incoming and bool(self.needs_resp.currentData())
        data = {"type": ctype, "number": number, "date": py_date(self.date.date()), "title": title,
                "notes": self._legacy_notes,
                "origin_entity_id": party_id if incoming else None,
                "response_required": needs}
        if not incoming:
            data["recipient_entity_ids"] = self.recipients.value()
        else:
            data["directed_entity_ids"] = self.directed.value()
            data["received_at"] = self._received_value()
            data["received_time"] = (self.received_time.time().toPython().replace(second=0, microsecond=0)
                                     if self.received_time_on.isChecked() else None)
        targets = self._sel(self.branches, self.departments, self.officers, self.positions)       # كل مستلم جديد يدخل التوزيع الإلكتروني تلقائيًا
        if not self.cid and not any(targets.get(k) for k in ("branch", "department", "person", "position")):
            label = "الإشارة" if self.kind == "signal" else "المكاتبة"
            return warn(self, f"يجب تحديد مستلمين في التوزيع الإلكتروني (فرع أو قسم أو ضابط أو عمل إضافي) قبل إضافة {label}.")
        tasks = ({"present": self._sel(self.pres_branches, self.pres_departments, self.pres_officers, self.pres_positions),
                  "response": self._sel(self.resp_branches, self.resp_departments, self.resp_officers, self.resp_positions) if needs
                  else {"branch": [], "department": [], "person": [], "position": []}} if incoming else None)
        rid = sv.save(data, self.cid, self.new_links, self.removed_ids, self.kind, self.link_ids, None, targets, tasks,
                      self.loaded_at if self.cid else None, dist_notes=self.dist_notes_box.payload())
        problems = self.visit_box.apply(rid) + self.voyage_box.apply(rid)      # ربط/فك الزيارات والطلعات بعد حفظ السجل
        if problems:
            warn(self, "تم الحفظ، لكن تعذّر ربط بعض العناصر:\n" + "\n".join(dict.fromkeys(problems)))
        self.accept()


# ---------------------------------------------------------------- صفحة المكاتبات والبحث
def rich_tip(*blocks: str) -> str:
    """تلميح بالنص الكامل (يلتفّ على أسطر ويحفظ الأسطر الجديدة) لعرض كل ما في الخلية عند الوقوف عليها."""
    import html
    body = "<br><br>".join(html.escape(b).replace("\n", "<br>") for b in blocks if b)
    return f"<div style='white-space: pre-wrap;'>{body}</div>" if body else ""


def _ui_state_path() -> Path:
    """تفضيلات الواجهة لكل مستخدم ويندوز على حدة؛ ولو كان مجلد البيانات على السيرفر مقيد الصلاحيات تُحفظ محليًا على جهاز المستخدم."""
    import getpass, tempfile
    from .database import DATA_DIR
    try:
        who = "".join(c for c in getpass.getuser() if c.isalnum() or c in "-_") or "user"
    except Exception:
        who = "user"
    folder = DATA_DIR / "ui_state"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        probe = folder / f"{who}.json"
        if probe.exists() and not os.access(probe, os.W_OK):
            raise PermissionError("ui_state file read-only")
        if not os.access(folder, os.W_OK):
            raise PermissionError("ui_state dir read-only")
        return probe
    except OSError:
        local = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "CorrespondenceSystem" / "ui_state"
        try:
            local.mkdir(parents=True, exist_ok=True)
        except OSError:
            local = Path(tempfile.gettempdir())
        return local / f"{who}.json"


def _state_get(section: str, key: str, default):
    import json
    try:
        return json.loads(_ui_state_path().read_text(encoding="utf-8")).get(section, {}).get(key, default)
    except Exception:
        return default


def _state_set(section: str, key: str, value) -> None:
    """يحفظ تفضيلات الواجهة (عرض الأعمدة وإخفاؤها) في data/ui_state.json كي تبقى بعد إعادة التشغيل."""
    import json
    try:
        path = _ui_state_path()
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        data.setdefault(section, {})[key] = value
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except Exception:
        log.warning("تعذّر حفظ تفضيلات الواجهة")


def load_column_widths(key: str) -> list[int]:
    return list(_state_get("columns", key, []))


def save_column_widths(key: str, widths: list[int]) -> None:
    _state_set("columns", key, widths)


class LinkedPickDialog(QDialog):
    """السجلات المرتبطة بسجل (الصادر لوارد أو العكس): افتح مرفق أي منها بالضغط المزدوج، أو اربط سجلات أخرى."""
    COLS = ["النوع", "الرقم", "التاريخ", "العنوان", "المرفقات"]

    def __init__(self, parent, record_id: int, kind: str, records: list):
        super().__init__(parent)
        self.record_id, self.kind, self.records = record_id, kind, records
        self.setWindowTitle(f"{sv.KINDS[kind]['many']} المرتبطة"); self.resize(720, 360)
        self.table = QTableWidget(len(records), len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().setVisible(False); self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.horizontalHeader().setStretchLastSection(False)
        for col, width in {0: 70, 1: 110, 2: 100, 3: 280, 4: 80}.items():
            self.table.setColumnWidth(col, width)
        for i, r in enumerate(records):
            for j, v in enumerate((r.type, r.number, fmt(r.date), r.title, str(len(r.attachments)))):
                self.table.setItem(i, j, QTableWidgetItem(v))
        self.table.itemDoubleClicked.connect(lambda _i: self.open_selected())
        row = QHBoxLayout()
        row.addWidget(make_button("📎  فتح المرفق", self.open_selected, "success"))
        row.addWidget(make_button("ربط سجلات أخرى...", self.manage, "gray"))
        row.addStretch(); row.addWidget(make_button("إغلاق", self.accept, "gray"))
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("اضغط مرتين على أي سجل لفتح مرفقه (لو له أكثر من مرفق تظهر قائمة مرفقاته)."))
        layout.addWidget(self.table, 1); layout.addLayout(row)
        if len(records) == 1:
            self.table.selectRow(0)

    @safe
    def open_selected(self) -> None:
        r = self.table.currentRow()
        if r < 0:                                   # المحدد بدون «صف حالي» (مثلًا بعد تحديد برمجي)
            sel = self.table.selectionModel().selectedRows()
            r = sel[0].row() if sel else (0 if len(self.records) == 1 else -1)
        if r < 0 or r >= len(self.records):
            info(self, "اختر سجلًا من القائمة أولًا.")
            return
        open_record_attachments(self, self.records[r].id, self.kind, include_related=False)

    @safe
    def manage(self) -> None:
        RelatedDialog(self, self.record_id, self.kind).exec()
        self.accept()


class ListPage(QWidget):
    """صفحة السجلات (مكاتبات / إشارات بنفس الشكل): شريط الاطلاع (الجديد / Seen by CO / الكل)، بحث دقيق وتقريبي، فلاتر،
    ترتيب بالضغط على أي عنوان (على كل الصفحات)، وضغطتان على السجل تفتح مرفقه."""
    changed = Signal()
    PAGE_SIZE = 100
    # (المعرّف، العنوان، مفتاح الترتيب، العرض)
    COLUMNS = [("id", "#", "id", 40), ("type", "النوع", "type", 55), ("number", "رقم المكاتبة", "number", 100),
               ("date", "تاريخ المكاتبة", "date", 115), ("received", "تاريخ الاستلام", "received", 115),
               ("title", "العنوان", "title", 200), ("seen", "اطلاع القائد", "seen", 120),
               ("from", "الجهة الوارد منها", "from", 145), ("directed", "الجهة الوارد إليها", "directed", 150),
               ("to", "الجهة الصادر إليها", "to", 145),
               ("response", "الرد", "response", 175), ("responsible", "المسؤول عن الرد", "response", 210),
               ("present", "العرض", "present", 80), ("branches", "الأفرع", "branches", 105),
               ("department", "الأقسام", "department", 105), ("attachments", "المرفقات", "attachments", 80),
               ("links", "المراسلات المرتبطة", "links", 150), ("favorite", "⭐", "favorite", 56)]
    DEFAULT_HIDDEN = ["id", "received"]            # تاريخ الاستلام مخفي افتراضيًا (محفوظ في القاعدة ومتاح في الفلاتر ومن «الأعمدة»)
    CENTER = {"id", "type", "date", "received", "seen", "present", "attachments", "favorite"}
    TITLE_COL = 5

    def __init__(self, kind: str = "correspondence"):
        super().__init__()
        from .ui_scope import follow_scope
        follow_scope(self, lambda _m: self._from_start())       # نطاق العرض الموحّد (الزر في الشريط العلوي المشترك)
        self.kind = kind
        self.one, self.many = sv.KINDS[kind]["one"], sv.KINDS[kind]["many"]
        self.col = {c[0]: i for i, c in enumerate(self.COLUMNS)}
        self.cols = [c[1] for c in self.COLUMNS]
        self.cols[self.col["number"]] = f"رقم ال{self.one}"
        self.cols[self.col["date"]] = f"تاريخ ال{self.one}"
        self.cols[self.col["received"]] = f"تاريخ استلام ال{self.one}"
        self.cols[self.col["links"]] = f"{self.many} المرتبطة"
        self.cols[self.col["favorite"]] = "⭐"
        self.sort_keys = [c[2] for c in self.COLUMNS]
        self.ATTACH_COL, self.LINK_COL = self.col["attachments"], self.col["links"]
        self.PRESENT_COL, self.RESP_COL, self.RESPONSIBLE_COL = self.col["present"], self.col["response"], self.col["responsible"]
        self.FAV_COL = self.col["favorite"]
        self.CLICK_COLS = (self.ATTACH_COL, self.LINK_COL, self.PRESENT_COL, self.RESP_COL, self.RESPONSIBLE_COL, self.FAV_COL)
        self.setObjectName("page")
        self.rows: list = []
        self.offset, self.total, self.approx = 0, 0, 0
        self.sort_col, self.sort_desc = self.col["date"], True        # الافتراضي: التاريخ الأحدث أولًا
        self.timer = QTimer(self); self.timer.setSingleShot(True); self.timer.setInterval(300)
        self.timer.timeout.connect(self._from_start)
        self.width_timer = QTimer(self); self.width_timer.setSingleShot(True); self.width_timer.setInterval(400)
        self.width_timer.timeout.connect(self._save_widths)

        self.seen_bar = SeenBar()
        self.seen_bar.changed.connect(self._from_start)
        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText(f"ابحث في {self.many}: رقم، عنوان، جهة، فرع، قسم، ضابط... (البحث يتحمّل أخطاء الكتابة)")
        self.search_box.setMinimumHeight(34)
        self.search_box.setClearButtonEnabled(True)
        self.search_box.textChanged.connect(lambda _t: self.timer.start())
        self.panel = FilterPanel(kind)
        self.panel.search_edit, self.panel.search_timer = self.search_box, self.timer
        self.panel.changed.connect(self._from_start)
        self.panel.type.currentIndexChanged.connect(lambda _i: self._apply_columns())
        search_card = make_card()
        sc = QVBoxLayout(search_card); sc.setContentsMargins(10, 6, 10, 6); sc.setSpacing(6)
        sc.addWidget(self.search_box); sc.addWidget(self.panel)

        self.table = QTableWidget(0, len(self.cols))
        self.table.setHorizontalHeaderLabels(self.cols)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)    # عدة سجلات (Ctrl/Shift) لتعليمها دفعة
        self.table.setAlternatingRowColors(True)
        self.table.setSortingEnabled(False)                    # الترتيب من الخادم (يشمل كل الصفحات)
        self.table.setWordWrap(False)
        self.table.setShowGrid(False)
        self.table.setMouseTracking(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(34)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(40)
        header.setSectionsMovable(True)
        header.setSectionsClickable(True)
        header.setSortIndicatorShown(True)
        header.setToolTip("اضغط على عنوان العمود للترتيب تصاعديًا أو تنازليًا، اسحب حافته لتوسيعه، أو اسحب عنوانه لتغيير ترتيبه")
        saved = load_column_widths(kind)
        cut = self.col["directed"]
        old_colver = _state_get("colver", kind, 1)
        swap = lambda i: cut + 1 if i == cut else (cut if i == cut + 1 else i)      # noqa: E731  (تبديل موضع «الصادر إليها» و«الوارد إليها»)
        if old_colver == 2 and len(saved) == len(self.cols):
            saved = [saved[swap(i)] for i in range(len(saved))]
        if old_colver >= 4 and len(saved) == len(self.cols) - 1:       # حُفظت قبل إضافة عمود المفضلة (يُضاف في الآخر منطقيًا)
            saved = list(saved) + [self.COLUMNS[-1][3]]
        if len(saved) == len(self.cols) - 1:                  # حُفظت قبل إضافة عمود «الجهة الموجه إليها»: نُدخل عرضه الافتراضي
            saved = saved[:cut] + [self.COLUMNS[cut][3]] + saved[cut:]
        for col, width in enumerate(saved if len(saved) == len(self.cols) else [c[3] for c in self.COLUMNS]):
            self.table.setColumnWidth(col, max(int(width), 40))
        raw_hidden = _state_get("hidden", kind, None)
        if raw_hidden is None:
            hidden_list = [self.col[c] for c in self.DEFAULT_HIDDEN]
        elif old_colver < 2:               # أعمدة مخفاة محفوظة بترقيم قديم: نزيح ما بعد العمود الجديد
            hidden_list = [i + 1 if i >= cut else i for i in raw_hidden]
        elif old_colver == 2:
            hidden_list = [swap(i) for i in raw_hidden]
        else:
            hidden_list = raw_hidden
        if raw_hidden is not None and old_colver < 4 and self.col["received"] not in hidden_list:
            hidden_list = list(hidden_list) + [self.col["received"]]       # المرحلة 2: مرة واحدة فقط (بعدها يختار المستخدم إظهاره من «الأعمدة»)
        self.user_hidden = set(hidden_list)
        _state_set("hidden", kind, sorted(self.user_hidden)); _state_set("colver", kind, 5)
        saved_order = ui_table.valid_visual_order(len(self.cols), _state_get("col_order", kind, None))
        if saved_order is not None:
            for visual_idx, logical_idx in enumerate(saved_order):
                cur_visual = header.visualIndex(logical_idx)
                if cur_visual != visual_idx:
                    header.moveSection(cur_visual, visual_idx)
        else:
            header.moveSection(header.visualIndex(self.FAV_COL), 1)            # عمود المفضلة يظهر بعد # مباشرة (الإضافة منطقيًا في الآخر حفاظًا على الإعدادات المحفوظة)
        self.sort_col, self.sort_desc = self.col["date"], True        # دائمًا عند الفتح: التاريخ الأحدث أولًا
        header.sectionClicked.connect(self._header_clicked)
        header.sectionResized.connect(lambda *_a: self.width_timer.start())
        header.sectionMoved.connect(lambda *_a: self.width_timer.start())
        QApplication.instance().aboutToQuit.connect(self._save_widths)      # حفظ العرض والترتيب عند إغلاق البرنامج
        self._show_sort_arrow()
        self._apply_columns()
        self.table.itemDoubleClicked.connect(self._row_double_clicked)
        self._click_guard = SingleClickGuard(self, self._cell_clicked)
        self.table.cellClicked.connect(self._click_guard.click)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        QShortcut(QKeySequence("Delete"), self.table, activated=self.delete_item,
                  context=Qt.ShortcutContext.WidgetShortcut)
        QShortcut(QKeySequence("Return"), self.table, activated=self._open_current_attachment,
                  context=Qt.ShortcutContext.WidgetShortcut)
        QShortcut(QKeySequence("Enter"), self.table, activated=self._open_current_attachment,
                  context=Qt.ShortcutContext.WidgetShortcut)

        self.message = QLabel(); self.message.setObjectName("warn")
        self.page_label = QLabel(); self.page_label.setObjectName("fieldLabel")
        self.more_timer = QTimer(self); self.more_timer.setSingleShot(True); self.more_timer.setInterval(0)
        self.more_timer.timeout.connect(self._ensure_filled)
        self._loading = False
        self.table.verticalScrollBar().valueChanged.connect(self._maybe_more)       # تحميل تدريجي أثناء التمرير
        self.table.verticalScrollBar().rangeChanged.connect(lambda *_a: self.more_timer.start())

        # شريط إجراءات أنظف: 5 أزرار أساسية ظاهرة + قائمة «⋯ المزيد» للإجراءات الثانوية (مع إبقاء المراجع للتوافق)
        actions_host = QWidget(); actions = FlowLayout(actions_host, 0, 8, 6)
        self.btn_add = make_button(f"＋ إضافة {self.one}", self.add_item, "success")
        self.btn_edit = make_button("✏ تعديل السجل", self.edit_item)
        self.btn_edit.setToolTip("فتح نموذج السجل للتعديل. الضغط المزدوج على السجل يفتح مرفقه.")
        self.btn_attachments = make_button("📎 المرفقات", self.open_attachment, "gray")
        self.btn_quick_present = make_button("📋 تم العرض", self.quick_present, "gray")
        self.btn_quick_reply = make_button("↩ تم الرد", self.quick_reply, "gray")
        self.btn_more = make_button("⋯ المزيد ▾", self._open_more_menu, "gray")
        self.btn_more.setToolTip("إجراءات إضافية: مهم للغاية، ربط وارد/صادر، سجل التغييرات، تصدير Excel، الأعمدة، حذف")
        self.btn_fav = make_button("⭐ المفضلة", self.toggle_favorite, "gray")
        self.btn_fav.setToolTip("إضافة أو إزالة علامة المفضلة (مهم للغاية) للسجلات المحددة")
        # أزرار مخفية المرجع للحفاظ على توافق الاختبارات والخصائص الموجودة
        self.btn_export = make_button("تصدير Excel", self.export, "gray"); self.btn_export.setVisible(False)
        self.btn_delete = make_button("حذف", self.delete_item, "danger"); self.btn_delete.setVisible(False)
        self.btn_cols = make_button("الأعمدة ▾", self.choose_columns, "gray"); self.btn_cols.setVisible(False)
        for w in (self.btn_add, self.btn_edit, self.btn_attachments, self.btn_fav, self.btn_quick_present, self.btn_quick_reply, self.btn_more):
            actions.addWidget(w)

        # شرائح الفلاتر النشطة (تظهر فقط عند تفعيل فلتر أو بحث وتسمح بإلغائه بضغطة واحدة)
        self.chips_host = QWidget()
        self.chips_flow = FlowLayout(self.chips_host, 0, 6, 4)
        self.chips_host.setVisible(False)

        # حالة فارغة ذكية بأزرار إجراءات فورية
        self.empty_box = make_card()
        ebl = QHBoxLayout(self.empty_box); ebl.setContentsMargins(16, 10, 16, 10); ebl.setSpacing(10)
        self.empty_label = QLabel(); self.empty_label.setStyleSheet("color: #475569; font-weight: bold;")
        self.empty_btn_all = make_button("عرض الكل", lambda: self.seen_bar.set_value("all"), "gray")
        self.empty_btn_clear = make_button("مسح الفلاتر والبحث", self.panel.clear, "gray")
        self.empty_btn_scope = make_button("عرض جميع البيانات", self._switch_scope_all, "gray")
        ebl.addWidget(self.empty_label, 1)
        ebl.addWidget(self.empty_btn_all); ebl.addWidget(self.empty_btn_clear); ebl.addWidget(self.empty_btn_scope)
        self.empty_box.setVisible(False)

        hint = QLabel("ضغطتان أو Enter لفتح المرفق • كليك يمين لخيارات السجل • اسحب العنوان لترتيب الأعمدة")
        hint.setObjectName("pageSub")

        layout = QVBoxLayout(self); layout.setContentsMargins(18, 12, 18, 12); layout.setSpacing(8)
        title_row = QHBoxLayout(); title_row.setSpacing(12)                # العنوان والتلميح وعدّاد العرض في صف واحد لتوفير الارتفاع
        title_row.addWidget(page_title(f"{self.many} والبحث")); title_row.addWidget(hint, 1); title_row.addWidget(self.page_label)
        layout.addLayout(title_row)
        layout.addWidget(self.seen_bar)
        layout.addWidget(search_card)
        layout.addWidget(actions_host)
        layout.addWidget(self.chips_host)
        layout.addWidget(self.empty_box)
        self.message.setVisible(False)
        layout.addWidget(self.table, 1)
        self.btn_add.setEnabled(security.can("create"))
        self.btn_export.setEnabled(security.can("export"))
        self.btn_delete.setEnabled(security.can("delete"))
        self.btn_quick_present.setEnabled(security.can("complete_workflow"))
        self.btn_quick_reply.setEnabled(security.can("complete_response"))
        if not security.can("edit"):
            self.btn_edit.setText("التفاصيل")

    # ------------------------------------------------------------ الأعمدة (ترتيب، عرض، إظهار/إخفاء)
    def sort_string(self) -> str:
        return f"{self.sort_keys[self.sort_col]}_{'desc' if self.sort_desc else 'asc'}"

    def _show_sort_arrow(self) -> None:
        self.table.horizontalHeader().setSortIndicator(
            self.sort_col, Qt.SortOrder.DescendingOrder if self.sort_desc else Qt.SortOrder.AscendingOrder)

    def _header_clicked(self, col: int) -> None:
        if col == self.FAV_COL:                       # عمود العلامة للعرض فقط
            return
        if col == self.sort_col:
            self.sort_desc = not self.sort_desc
        else:
            self.sort_col, self.sort_desc = col, self.sort_keys[col] in ("date", "received")      # التواريخ: الضغطة الأولى = الأحدث أولًا
        self._show_sort_arrow()
        self._from_start()

    def _auto_hidden(self) -> set[int]:
        """عمود «الجهة الصادر إليها» لا يظهر إلا مع الصادر (أو الاثنين)، وفي الصادر تُخفى أعمدة الوارد الخاصة به."""
        t = self.panel.type.currentData() or ""
        hide = set()
        if t == "وارد":
            hide.add(self.col["to"])
        elif t == "صادر":
            hide |= {self.col["from"], self.col["received"], self.col["directed"]}
        return hide

    def _apply_columns(self) -> None:
        hidden = self.user_hidden | self._auto_hidden()
        for col in range(self.table.columnCount()):
            self.table.setColumnHidden(col, col in hidden)

    def choose_columns(self) -> None:
        """قائمة بعلامات لإظهار/إخفاء أي عمود (الاختيار يُحفظ)."""
        menu = QMenu(self)
        for col, name in enumerate(self.cols):
            act = menu.addAction(name if col else "# (الرقم الداخلي)")
            act.setCheckable(True); act.setChecked(col not in self.user_hidden)
            act.toggled.connect(lambda on, c=col: self._set_column(c, on))
        anchor = self.btn_cols if self.btn_cols.isVisible() else self.btn_more
        menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def _set_column(self, col: int, visible: bool) -> None:
        (self.user_hidden.discard if visible else self.user_hidden.add)(col)
        _state_set("hidden", self.kind, sorted(self.user_hidden))
        self._apply_columns()

    def _save_widths(self) -> None:
        saved = load_column_widths(self.kind)
        if len(saved) != self.table.columnCount():
            saved = [c[3] for c in self.COLUMNS]
        for i in range(self.table.columnCount()):
            w = self.table.columnWidth(i)
            if not self.table.isColumnHidden(i) and w >= 40:
                saved[i] = w
        save_column_widths(self.kind, saved)
        header = self.table.horizontalHeader()
        _state_set("col_order", self.kind, [header.logicalIndex(v) for v in range(self.table.columnCount())])

    def hideEvent(self, event) -> None:      # noqa: N802
        self._save_widths()
        super().hideEvent(event)

    # ------------------------------------------------------------ الفلاتر والبحث
    def current_filters(self, with_seen: bool = True) -> reports.Filters:
        f = self.panel.filters()
        f.text = self.search_box.text()
        if with_seen:
            f.seen = self.seen_bar.value()
        return f

    def _from_start(self) -> None:
        """بحث/فلتر/ترتيب/نطاق جديد: نبدأ من أحدث/أول النتائج (على كل البيانات في قاعدة البيانات لا المحمّل فقط)."""
        self.rows = []
        self.refresh()
        self.table.verticalScrollBar().setValue(0)

    MAX_RELOAD = 2000                                  # أقصى عدد صفوف تُعاد قراءتها عند التحديث التلقائي (التحميل التدريجي يكمل بعدها عند التمرير)

    def _query(self, offset: int, limit: int):
        return reports.search_records(self.current_filters(), self.kind, self.sort_string(), limit, offset)

    @safe
    def refresh(self, keep_offset: bool = False) -> None:
        """يعيد قراءة ما هو معروض الآن (أول PAGE_SIZE أو كل ما حُمِّل بالتمرير، بحد أقصى) ويبقي التحديد ومكان التمرير."""
        selected = self.selected_ids()
        bar = self.table.verticalScrollBar()
        scroll = bar.value() if self.rows else 0
        self.panel.reload_lists()
        want = min(max(len(self.rows), self.PAGE_SIZE), self.MAX_RELOAD)
        res = self._query(0, want)
        self.rows, self.total, self.approx = list(res.rows), res.total, res.approx
        self.seen_bar.set_counts(reports.seen_counts(self.current_filters(with_seen=False), self.kind))
        t = self.table
        marks = favorites.marks_for(self.kind, [r.id for r in self.rows])         # علامات «مهم للغاية» المرئية للحساب (استعلام واحد للمجموعة)
        t.setUpdatesEnabled(False)
        try:
            t.setRowCount(len(self.rows))
            for i, r in enumerate(self.rows):
                self._fill_row(i, r, res.wf[r.id], marks.get(r.id, []))
        finally:
            t.setUpdatesEnabled(True)
        if selected:                         # نُبقي المحدد محددًا بعد التحديث (التلقائي أيضًا)
            self._select_rows([i for i, r in enumerate(self.rows) if r.id in selected])
        if scroll:
            bar.setValue(min(scroll, bar.maximum()))
        self._update_status()
        self.more_timer.start()

    def _update_status(self) -> None:
        extra = f"  —  منها {self.approx} نتيجة تقريبية" if self.approx else ""
        self.page_label.setText(f"معروض {len(self.rows)} من {self.total}{extra}")
        has_filters = self._refresh_chips()
        msg = ("" if self.rows else
               (f"لا توجد {self.many} جديدة. اضغط «عرض الكل» لإظهار كل {self.many}." if self.seen_bar.value() == "unseen"
                else f"لا توجد {self.many} مطابقة لمعايير البحث أو نطاق العرض الحالي."))
        self.message.setText(msg)
        self.empty_label.setText(msg)
        if not self.rows:
            self.empty_btn_all.setVisible(self.seen_bar.value() == "unseen")
            self.empty_btn_clear.setVisible(has_filters)
            self.empty_btn_scope.setVisible(viewscope.get_mode() == viewscope.MINE)
        self.empty_box.setVisible(not self.rows)

    def _switch_scope_all(self) -> None:
        from .ui_scope import BUS
        viewscope.clear_view_as()
        mode = viewscope.set_mode(viewscope.ALL)
        BUS.changed.emit(mode)

    def _refresh_chips(self) -> bool:
        """يعرض شرائح صغيرة لكل فلتر نشط مع زر ✕ لإلغائه وزر «مسح الفلاتر» الدائم. يرجع True إذا كان هناك أي فلتر أو بحث نشط."""
        while self.chips_flow.count():
            it = self.chips_flow.takeAt(0)
            w = it.widget()
            if w:
                w.hide(); w.setParent(None); w.deleteLater()
        chips = panel_active_chips(self.panel, self.search_box, self._from_start)
        for text, clear_fn in chips:
            b = QPushButton(f"{text}  ✕")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet("QPushButton { background: #e0ecff; color: #14284b; border: 1px solid #bfdbfe; "
                            "border-radius: 12px; padding: 2px 10px; font-size: 12px; font-weight: bold; }"
                            "QPushButton:hover { background: #dbeafe; }")
            b.clicked.connect(lambda _c=False, fn=clear_fn: fn())
            self.chips_flow.addWidget(b)
        if chips:
            clr = QPushButton("✕  مسح الفلاتر")
            clr.setCursor(Qt.CursorShape.PointingHandCursor)
            clr.setStyleSheet("QPushButton { background: #fef2f2; color: #b91c1c; border: 1px solid #fecaca; "
                              "border-radius: 12px; padding: 2px 10px; font-size: 12px; font-weight: bold; }"
                              "QPushButton:hover { background: #fee2e2; }")
            clr.clicked.connect(self.panel.clear)
            self.chips_flow.addWidget(clr)
        self.chips_host.setVisible(bool(chips))
        return bool(chips)

    def _open_more_menu(self) -> None:
        menu = QMenu(self)
        menu.addAction("⭐  مهم للغاية", self.toggle_favorite)
        menu.addAction("🔗  ربط وارد/صادر", self.open_related)
        menu.addAction("📜  سجل التغييرات", self.open_history)
        menu.addSeparator()
        act_exp = menu.addAction("📊  تصدير Excel", self.export)
        act_exp.setEnabled(self.btn_export.isEnabled())
        menu.addAction("⚙  إظهار / إخفاء الأعمدة...", self.choose_columns)
        menu.addSeparator()
        act_del = menu.addAction("🗑  حذف", self.delete_item)
        act_del.setEnabled(self.btn_delete.isEnabled())
        menu.exec(self.btn_more.mapToGlobal(self.btn_more.rect().bottomLeft()))

    def _context_menu(self, pos) -> None:
        """قائمة كليك يمين سريعة على صفوف الجدول."""
        idx = self.table.indexAt(pos)
        if not idx.isValid():
            return
        if idx.row() not in {i.row() for i in self.table.selectionModel().selectedRows()}:
            self.table.selectRow(idx.row())
        menu = QMenu(self)
        menu.addAction("📎  فتح المرفق", self._open_current_attachment)
        menu.addAction("✏  تعديل السجل" if security.can("edit") else "👁  التفاصيل", self.edit_item)
        menu.addAction("⭐  مهم للغاية", self.toggle_favorite)
        menu.addSeparator()
        if self.btn_quick_present.isEnabled():
            menu.addAction("📋  تم العرض", self.quick_present)
        if self.btn_quick_reply.isEnabled():
            menu.addAction("↩  تم الرد", self.quick_reply)
        menu.addAction("🔗  ربط وارد/صادر", self.open_related)
        menu.addAction("📜  سجل التغييرات", self.open_history)
        if self.btn_delete.isEnabled():
            menu.addSeparator()
            menu.addAction("🗑  حذف", self.delete_item)
        menu.exec(self.table.viewport().mapToGlobal(pos))

    @safe
    def _open_current_attachment(self) -> None:
        cid = self.current_id()
        if cid:
            open_record_attachments(self.window(), cid, self.kind)
            self.refresh(True); self.changed.emit()

    # ------------------------------------------------------------ التحميل التدريجي أثناء التمرير
    def _has_more(self) -> bool:
        return len(self.rows) < self.total

    def _maybe_more(self, value: int) -> None:
        bar = self.table.verticalScrollBar()
        if self._has_more() and value >= bar.maximum() - 3 * self.table.verticalHeader().defaultSectionSize():
            self.load_more()

    def _ensure_filled(self) -> None:
        """لو الجدول لا يملأ الشاشة (أو وصل التمرير للنهاية) والبيانات فيها المزيد، نحمّل المجموعة التالية (مرة واحدة؛ تغيّر مدى التمرير يعيد الفحص)."""
        try:
            if not self.table.isVisible() or not self._has_more():
                return
            bar = self.table.verticalScrollBar()
            if bar.maximum() > 0 and bar.value() < bar.maximum() - 3 * self.table.verticalHeader().defaultSectionSize():
                return
            self.load_more()
        except RuntimeError:
            pass

    @safe
    def load_more(self) -> None:
        """يضيف المجموعة التالية (PAGE_SIZE) أسفل الجدول دون إعادة بنائه، بلا تكرار سجل موجود."""
        if self._loading or not self._has_more():
            return
        self._loading = True
        try:
            res = self._query(len(self.rows), self.PAGE_SIZE)
            known = {r.id for r in self.rows}
            fresh = [r for r in res.rows if r.id not in known]
            self.total, self.approx = res.total, res.approx
            t = self.table
            start = len(self.rows)
            marks = favorites.marks_for(self.kind, [r.id for r in fresh])
            t.setUpdatesEnabled(False)
            try:
                t.setRowCount(start + len(fresh))
                for k, r in enumerate(fresh):
                    self._fill_row(start + k, r, res.wf[r.id], marks.get(r.id, []))
            finally:
                t.setUpdatesEnabled(True)
            self.rows.extend(fresh)
            if not res.rows:                           # لا مزيد فعليًا (حُذفت سجلات بعد العدّ): لا نكرر الطلب
                self.total = len(self.rows)
            self._update_status()
        finally:
            self._loading = False

    def showEvent(self, event) -> None:          # noqa: N802
        super().showEvent(event)
        self.more_timer.start()

    def _fill_row(self, i: int, r, wf, marks=()) -> None:
        t = self.table
        center = Qt.AlignmentFlag.AlignCenter
        bold = QFont(); bold.setBold(True)
        resp_text, _key, resp_color = self._response_cell(r, wf)
        present_text, _ratio = self._present_cell(r, wf)
        branches = "، ".join(wf.targets.get("branch", []))
        responsible = wf.responsible_with_replies if r.type == "وارد" and r.response_required else ""
        attach_tip = "\n".join(f"• {a.file_name}" for a in r.attachments[:12])
        incoming = r.type == "وارد"
        link_txt = "، ".join(li["number"] for li in wf.link_items)
        link_tip = "\n".join(f"{li['type']} {li['number']}" for li in wf.link_items)
        seen_txt = f"✔ Seen by CO" if r.seen_by_co else "🆕 جديدة"
        seen_tip = (f"شاهدها {r.seen_by} في {fmt_dt(r.seen_at)}" if r.seen_by_co else "لم يشاهدها القائد بعد")
        values = {
            "id": (str(r.id), ""), "type": (r.type, ""), "number": (r.number, rich_tip(r.number)),
            "date": (fmt(r.date), ""), "received": ((fmt(r.received_at.date()) + (f" {r.received_time:%H:%M}" if r.received_time else "")) if (incoming and r.received_at) else "", ""),
            "title": (r.title, rich_tip(r.title, f"ملاحظات: {r.notes}" if r.notes else "")),
            "seen": (seen_txt, seen_tip),
            "from": (r.party if incoming else "", rich_tip(r.party if incoming else "")),
            "to": (r.party if not incoming else "", rich_tip(r.party if not incoming else "")),
            "directed": (wf.directed if incoming else "", rich_tip(wf.directed if incoming else "")),
            "response": (resp_text, rich_tip(resp_text, "اضغط لتعليم «تم الرد»") if incoming else ""),
            "responsible": (responsible, rich_tip(responsible) if responsible else ""),
            "present": (present_text, "اضغط لتعليم «تم العرض»" if incoming else ""),
            "branches": (branches, rich_tip(branches)), "department": (r.department, rich_tip(r.department)),
            "attachments": (str(len(r.attachments)), rich_tip(attach_tip or "لا توجد مرفقات")),
            "links": (link_txt, rich_tip(link_tip, "اضغط لفتح مرفق السجل المرتبط") if link_txt else "اضغط للربط"),
            "favorite": ("⭐" if marks else "", favorites.describe(list(marks)) + "\nاضغط لإضافة/إزالة علامتك" if marks else "اضغط لتحديدها «مهم للغاية»"),
        }
        for j, (cid_, *_rest) in enumerate(self.COLUMNS):
            text, tip = values[cid_]
            item = QTableWidgetItem(text)
            if tip:
                item.setToolTip(tip)
            if cid_ in self.CENTER:
                item.setTextAlignment(center)
            if not r.seen_by_co and cid_ in ("number", "title"):
                item.setFont(bold)                       # غير المشاهد بخط عريض
            t.setItem(i, j, item)
        t.item(i, 0).setData(Qt.ItemDataRole.UserRole, r.id)
        color_item(t.item(i, 1), TYPE_COLORS.get(r.type))
        color_item(t.item(i, self.col["seen"]), status_style.seen_color(r.seen_by_co))
        for c in (self.ATTACH_COL, self.LINK_COL):
            color_item(t.item(i, c), "#1d4ed8")
        if marks:
            from . import theme
            color_item(t.item(i, self.FAV_COL), "#b45309")
            fav_bg = QColor("#3a2e12") if theme.is_dark() else QColor("#fffbeb")
            for c in ("number", "title"):
                cell = t.item(i, self.col[c])
                if cell is not None:
                    cell.setBackground(fav_bg)        # علامة واضحة في الصف نفسه متناسقة مع النهاري والليلي
                    if theme.is_dark():
                        cell.setData(theme._ROLE_ORIG_BG, "#fffbeb")
                        cell.setData(theme._ROLE_ORIG_FG, "#0f172a")
                        cell.setForeground(QBrush(QColor("#fef08a")))
                        t.setProperty("_has_dark_cells", True)
        if incoming:
            color_item(t.item(i, self.PRESENT_COL), "#1d4ed8")
            color_item(t.item(i, self.RESP_COL), resp_color)

    @staticmethod
    def _present_cell(r, wf) -> tuple[str, float]:
        """عمود العرض: «تم/إجمالي». الصادر: «—». وارد بلا إسناد: «لا يوجد»."""
        if r.type != "وارد":
            return "—", -1
        total = len(wf.tasks)
        if not total:
            return ("لا يوجد" if not r.presentation_required else "❓ لم يُسند"), -0.5
        done = sum(1 for t in wf.tasks if t["status"] == "completed")
        return (f"✔ {done}/{total}" if done == total else f"⏳ {done}/{total}"), done / total

    @staticmethod
    def _response_cell(r, wf) -> tuple[str, str, str | None]:
        """عمود الرد: لا تحتاج رد / ⏳ بانتظار الرد (تم/إجمالي المسؤولين) / ✔ تم الرد."""
        if r.type != "وارد":
            return "—", "0", None
        if not r.response_required:
            return "لا تحتاج رد", "0", status_style.response_color(False, False)
        total = len(wf.resp_tasks)
        done = sum(1 for t in wf.resp_tasks if t["status"] == "completed")
        count = f" ({done}/{total})" if total else ""
        if wf.response.state == workflow.COMPLETED:
            return f"✔ تم الرد{count}", wf.response.state, status_style.response_color(True, True)
        text = f"⏳ بانتظار الرد{count}" + ("" if total else " — لم يُحدَّد المسؤول")
        return text, wf.response.state, status_style.response_color(True, False)

    def clear_filters(self) -> None:
        self.panel.clear()                                   # يمسح الفلاتر ونص البحث ثم يحدّث النتائج

    # ------------------------------------------------------------ التحديد
    def selected_ids(self) -> list[int]:
        out = []
        for idx in self.table.selectionModel().selectedRows():
            item = self.table.item(idx.row(), 0)
            if item:
                out.append(item.data(Qt.ItemDataRole.UserRole))
        return out

    def _select_rows(self, rows: list[int]) -> None:
        """تحديد صفوف برمجيًا. (selectRow لا يعمل لو العمود الأول مخفيًا، وهو الافتراضي، فنحدد من أول عمود ظاهر.)"""
        t = self.table
        col = next((c for c in range(t.columnCount()) if not t.isColumnHidden(c)), 0)
        t.clearSelection()
        sm = t.selectionModel()
        flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
        for r in rows:
            sm.select(t.model().index(r, col), flags)
        if rows:
            sm.setCurrentIndex(t.model().index(rows[0], col), QItemSelectionModel.SelectionFlag.NoUpdate)

    def current_id(self) -> int | None:
        ids = self.selected_ids()
        if ids:
            return ids[0]
        row = self.table.currentRow()
        item = self.table.item(row, 0) if row >= 0 else None
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _need_selection(self) -> int | None:
        cid = self.current_id()
        if cid is None:
            info(self, f"اختر {self.one} من الجدول أولًا.")
        return cid

    # ------------------------------------------------------------ الإجراءات
    @safe
    def add_item(self) -> None:
        security.require("create")
        if exec_dialog(CorrespondenceDialog(self.window(), None, self.kind)):
            self._from_start(); self.changed.emit()

    @safe
    def edit_item(self) -> None:
        cid = self._need_selection()
        if cid:
            exec_dialog(CorrespondenceDialog(self.window(), cid, self.kind))
            self.refresh(True); self.changed.emit()

    @safe
    def delete_item(self) -> None:
        security.require("delete")
        cid = self._need_selection()
        if cid and ask(self, f"هل أنت متأكد من حذف هذه ال{self.one}؟"):
            sv.soft_delete(cid, self.kind)
            self.refresh(True); self.changed.emit()
            toast(self, f"تم حذف ال{self.one}")

    def _open(self, dialog_cls, rid: int) -> None:
        exec_dialog(dialog_cls(self, rid, self.kind))
        self.refresh(True); self.changed.emit()

    @safe
    def open_attachment(self) -> None:
        cid = self._need_selection()
        if cid:
            self._open(AttachmentsDialog, cid)

    @safe
    def open_related(self) -> None:
        """«ربط وارد/صادر»: لو المحدد وارد تُعرض كل الصادرات المتاحة للربط، ولو صادر تُعرض كل الواردات المتاحة (قائمة بحث وترتيب). الروابط الحالية من زر «الروابط الحالية...»."""
        cid = self._need_selection()
        if not cid:
            return
        record = sv.get(cid, self.kind)
        other_type = "صادر" if record.type == "وارد" else "وارد"
        linked = {r.id for r in sv.related_records(cid, self.kind)}
        dlg = SelectRecordDialog(self, self.kind, other_type, linked | {cid}, manage_callback=lambda: self._open(RelatedDialog, cid))
        try:
            if dlg.exec() and dlg.selected_ids:
                added = 0
                for other in dlg.selected_ids:
                    if other not in linked and other != cid:
                        sv.link_records(cid, other, self.kind); added += 1
                self.refresh(True); self.changed.emit()
                toast(self, f"تم ربط {added} سجل" if added else "الروابط موجودة مسبقًا", "success" if added else "info")
        finally:
            dlg.deleteLater()

    @safe
    def open_history(self) -> None:
        from .ui_admin import HistoryDialog
        cid = self._need_selection()
        if cid:
            exec_dialog(HistoryDialog(self, cid, self.kind))

    @safe
    def quick_present(self) -> None:
        """«تم العرض» السريع: لو جهة واحدة معلّقة يُعلَّم مباشرة، ولو أكثر تظهر قائمة بسيطة."""
        rid = self._need_selection()
        if not rid:
            return
        rec, wf = reports.record_workflow(rid, self.kind)
        if rec.type != "وارد":
            info(self, "العرض يخص الوارد فقط.")
            return
        pending = [t for t in wf.tasks if t["status"] != "completed"]
        if not wf.tasks:
            info(self, "لا توجد جهات للعرض على هذا السجل. أضفها من «تفاصيل / تعديل».")
        elif not pending:
            info(self, "تم العرض على كل الجهات.")
        elif len(pending) == 1:
            if ask(self, f"تعليم «تم العرض» على {pending[0]['target_label']} «{pending[0]['name']}»؟"):
                sv.complete_presentation(pending[0]["id"])
        else:
            exec_dialog(PresentationDialog(self, rid, self.kind, "present"))
        self.refresh(True); self.changed.emit()

    @safe
    def quick_reply(self) -> None:
        """«تم الرد» السريع: لو مسؤول واحد معلّق تفتح نافذة الصادر مباشرة، ولو أكثر تظهر قائمة بسيطة."""
        rid = self._need_selection()
        if not rid:
            return
        rec, wf = reports.record_workflow(rid, self.kind)
        if rec.type != "وارد" or not rec.response_required:
            info(self, "هذه المكاتبة لا تحتاج رداً.")
            return
        pending = [t for t in wf.resp_tasks if t["status"] != "completed"]
        if not wf.resp_tasks:
            info(self, "لم يُحدَّد مسؤول عن الرد. أضفه من «تفاصيل / تعديل».")
        elif not pending:
            info(self, "رد كل المسؤولين.")
        elif len(pending) == 1:
            complete_reply_flow(self, pending[0], rid, self.kind)
        else:
            exec_dialog(PresentationDialog(self, rid, self.kind, "response"))
        self.refresh(True); self.changed.emit()

    @safe
    def toggle_favorite(self) -> None:
        ids = self.selected_ids()
        if not ids:
            info(self, f"اختر {self.one} أولًا.")
            return
        self._toggle_favorite(ids)

    def _toggle_favorite(self, ids: list[int]) -> None:
        """علامتك أنت فقط: لو كل المحدد عليه علامتك تُزال، وإلا توضع على الكل. لا يغيّر بيانات السجل ولا علامات الآخرين."""
        mine = [favorites.is_marked_by_me(self.kind, rid) for rid in ids]
        on = not all(mine)
        for rid in ids:
            favorites.set_favorite(self.kind, rid, on)
        self.refresh(True)
        self.changed.emit()

    @safe
    def _open_linked(self, rid: int) -> None:
        """عمود المراسلات المرتبطة: مرفق السجل المرتبط يُفتح مباشرة (أو قائمة مرفقاته/قائمة السجلات لو أكثر من واحد)."""
        related = sv.related_records(rid, self.kind)
        if not related:
            self._open(RelatedDialog, rid)
        elif len(related) == 1:
            open_record_attachments(self, related[0].id, self.kind, include_related=False)
        else:
            LinkedPickDialog(self, rid, self.kind, related).exec()

    @safe
    def _row_double_clicked(self, item) -> None:
        """ضغطتان على السجل: يفتح مرفقه (أو نافذة اختيار لو متعدد/مرتبط). التعديل من زر «تعديل» المخصص."""
        self._click_guard.cancel()                               # لا تُنفَّذ ضغطة العمود قبل فتح المرفق
        rid = self.table.item(item.row(), 0).data(Qt.ItemDataRole.UserRole)
        open_record_attachments(self, rid, self.kind)
        self.refresh(True); self.changed.emit()

    @safe
    def _cell_clicked(self, row: int, col: int) -> None:
        if col not in self.CLICK_COLS:
            return
        item = self.table.item(row, 0)
        if not item:
            return
        rid = item.data(Qt.ItemDataRole.UserRole)
        is_in = self.table.item(row, 1).text() == "وارد"
        if col == self.ATTACH_COL:
            self._open(AttachmentsDialog, rid)
        elif col == self.LINK_COL:
            self._open_linked(rid)
        elif col == self.FAV_COL:
            self._toggle_favorite([rid])
        elif is_in and col == self.PRESENT_COL:
            self._select_rows([row])
            self.quick_present() if security.can("complete_workflow") else self._open(PresentationDialog, rid)
        elif is_in and col in (self.RESP_COL, self.RESPONSIBLE_COL):
            self._select_rows([row])
            self.quick_reply() if security.can("complete_response") else self._open(ResponseDialog, rid)

    @safe
    def export(self) -> None:
        security.require("export")
        if not self.total:
            info(self, "لا توجد بيانات لتصديرها.")
            return
        path = reports.export_records(self.current_filters(), self.kind, self.sort_string())
        info(self, f"تم تصدير {self.total} سجل (كل نتائج الفلاتر الحالية) بنجاح\n{path}")


# ---------------------------------------------------------------- صفحة إدارة القوائم
class LookupEditDialog(QDialog):
    """إضافة / تعديل عنصر قائمة (والشخص له فرع وقسم اختياريان)."""
    def __init__(self, parent, kind: str, title: str, item=None):
        super().__init__(parent)
        self.kind = kind
        self.setWindowTitle(f"{'تعديل' if item else 'إضافة'} - {title}")
        self.setMinimumWidth(420)
        self.name = QLineEdit(item.name if item else "")
        form = QFormLayout()
        self.branch = self.department = self.rank = self.specialty = self.crew_category = None
        self.positions = self.in_both = None
        if kind in sv.PERSON_KINDS:
            # طاقم السفينة: التصنيف ثم الرتبة (أول حقل أعلى الاسم) ثم الاسم. لا حقل أعمال إضافية هنا (تُربط من إدارة الأعمال الإضافية)
            self.crew_category = QComboBox()
            for key, label in textutil.CREW_CATEGORIES.items():
                self.crew_category.addItem(label, key)
            self.crew_category.setCurrentIndex(max(self.crew_category.findData(getattr(item, "crew_category", None) or "officer" if item else "officer"), 0))
            self.rank = QLineEdit(item.rank if item else ""); self.rank.setMaxLength(80); self.rank.setPlaceholderText("مثال: رائد، نقيب، رقيب...")
            for label, w in (("التصنيف *", self.crew_category), ("الرتبة", self.rank)):
                lab = QLabel(label); lab.setObjectName("fieldLabel"); form.addRow(lab, w)
        lab = QLabel("الاسم *"); lab.setObjectName("fieldLabel"); form.addRow(lab, self.name)
        if kind in sv.PERSON_KINDS:
            self.branch = self._combo("branch", item.branch_id if item else None)
            self.department = self._combo("department", item.department_id if item else None)
            for label, w in (("الفرع", self.branch), ("القسم", self.department)):
                lab = QLabel(label); lab.setObjectName("fieldLabel"); form.addRow(lab, w)
            # الأعمال الإضافية للشخص (متعددة) على نفس جدول التعيينات؛ تغييرها هنا ينعكس في «الأعمال الإضافية» والعكس
            self.positions = MultiSelect("position", "الأعمال الإضافية")
            if item:
                self.positions.set_value(sv.person_position_ids(item.id))
            lab = QLabel("الأعمال الإضافية"); lab.setObjectName("fieldLabel"); form.addRow(lab, self.positions)
            other = "طاقم السفينة أثناء طلعات الإبحار" if kind == "person" else "طاقم السفينة (التوزيعات والاختيارات العامة)"
            self.in_both = QCheckBox(f"إتاحته أيضًا في قائمة «{other}»")
            self.in_both.setChecked(bool(item) and getattr(item, "pool", "") == "both")
            form.addRow(QLabel(""), self.in_both)
        elif kind == "department":      # كل قسم يتبع فرعًا
            self.branch = self._combo("branch", item.branch_id if item else None)
            lab = QLabel("الفرع التابع له القسم"); lab.setObjectName("fieldLabel"); form.addRow(lab, self.branch)
        self.holders, self.item = None, item
        if kind == "position":          # الأفراد المصرّح لهم بالتعامل مع توزيعات العمل الإضافي (تغييرهم يحفظ التاريخ ولا يحذفه)
            current = {h["person_id"] for h in sv.position_holders(item.id)} if item else set()
            self.holders = QListWidget(); self.holders.setMinimumHeight(220)
            for p in sv.lookup_list("person", active_only=False, pool="all"):
                if not p.is_active and p.id not in current:        # المعطّل يظهر فقط لو كان مصرّحًا له
                    continue
                it = QListWidgetItem(p.label + ("" if p.is_active else " (معطّل)"))
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(Qt.CheckState.Checked if p.id in current else Qt.CheckState.Unchecked)
                it.setData(Qt.ItemDataRole.UserRole, p.id)
                self.holders.addItem(it)
            lab = QLabel("الأفراد المصرّح لهم بالتعامل مع التوزيعات الإلكترونية لهذا العمل الإضافي"); lab.setObjectName("fieldLabel")
            form.addRow(lab, self.holders)
            if item:
                form.addRow(QLabel(""), make_button("سجل التعيينات السابقة", self.show_history, "gray"))
        row = QHBoxLayout()
        row.addWidget(make_button("حفظ", self.accept, "success"))
        row.addWidget(make_button("إلغاء", self.reject, "gray"))
        row.addStretch()
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addLayout(row)

    @staticmethod
    def _combo(kind: str, current_id: int | None) -> QComboBox:
        combo = QComboBox()
        combo.addItem("— بدون —", None)
        for obj in sv.lookup_list(kind, active_only=False):
            if obj.is_active or obj.id == current_id:
                combo.addItem(obj.name if obj.is_active else f"{obj.name} (معطّل)", obj.id)
        combo.setCurrentIndex(combo.findData(current_id) if current_id else 0)
        return combo

    def show_history(self) -> None:
        lines = []
        for h in sv.position_history(self.item.id):
            end = fmt_dt(h["valid_to"]) if h["valid_to"] else "حتى الآن"
            lines.append(f"{h['name']}: من {fmt_dt(h['valid_from'])} إلى {end}" + (f" (أنهاه {h['ended_by']})" if h["ended_by"] else ""))
        info(self, "\n".join(lines) if lines else "لا توجد تعيينات مسجلة لهذا العمل الإضافي بعد.")

    def values(self) -> dict:
        holders = None if self.holders is None else [self.holders.item(i).data(Qt.ItemDataRole.UserRole)
                                                     for i in range(self.holders.count())
                                                     if self.holders.item(i).checkState() == Qt.CheckState.Checked]
        return {"name": self.name.text(), "holders": holders,
                "branch_id": self.branch.currentData() if self.branch else None,
                "department_id": self.department.currentData() if self.department else None,
                "rank": self.rank.text() if self.rank else None, "specialty": None,
                "crew_category": self.crew_category.currentData() if self.crew_category else None,
                "position_ids": self.positions.value() if self.positions else None,
                "in_both": self.in_both.isChecked() if self.in_both else None}


class _ReorderableTable(QTableWidget):
    """جدول يدعم السحب والإفلات المباشر لإعادة ترتيب الصفوف بالماوس دون المساس بمحتوى الخلايا."""
    row_moved = Signal(int, int)

    def __init__(self, rows: int, cols: int, parent=None):
        super().__init__(rows, cols, parent)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setDragDropOverwriteMode(False)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)

    def dropEvent(self, event) -> None:  # noqa: N802
        if event.source() is not self:
            event.ignore()
            return
        src_row = self.currentRow()
        if src_row < 0:
            event.ignore()
            return
        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
        dst_row = self.indexAt(pos).row()
        if dst_row < 0:
            dst_row = self.rowCount() - 1
        event.accept()
        if dst_row != src_row:
            self.row_moved.emit(src_row, dst_row)


class LookupPanel(QWidget):
    """إدارة قائمة (جهات / أفرع / أقسام / أشخاص): إضافة وتعديل وتعطيل بدل الحذف، مع ترتيب سهل بالسحب والإفلات."""
    def __init__(self, kind: str, title: str):
        super().__init__()
        self.kind, self.title = kind, title
        self.manual_order = kind in sv.MANUAL_ORDER_KINDS
        self.items: list = []
        self.search_box = QLineEdit(); self.search_box.setPlaceholderText(f"ابحث في {title}...")
        self.search_box.setMinimumHeight(36)
        self.search_box.textChanged.connect(lambda _t: self.refresh())
        self.show_inactive = QCheckBox("إظهار المعطّل")
        self.show_inactive.toggled.connect(lambda _c: self.refresh())
        self.category_filter = None
        if kind in sv.PERSON_KINDS:               # «طاقم السفينة» و«طاقم السفينة أثناء طلعات الإبحار»: تصفية بالتصنيف (الضباط / الأفراد / الدرجات الأخرى)
            self.category_filter = QComboBox(); self.category_filter.addItem("كل التصنيفات", "")
            for key, label in textutil.CREW_CATEGORIES.items():
                self.category_filter.addItem(label, key)
            self.category_filter.currentIndexChanged.connect(lambda _i: self.refresh())
        base_cols = (["الرتبة / الاسم", "الحالة", "التصنيف", "الفرع", "القسم", "الأعمال الإضافية"] if kind in sv.PERSON_KINDS else ["الاسم", "الحالة"]) + ([] if kind in sv.PERSON_KINDS else (["الفرع"] if kind == "department" else (["المصرّح لهم حاليًا"] if kind == "position" else [])))
        cols = (["#"] + base_cols) if self.manual_order else base_cols
        self.table = _ReorderableTable(0, len(cols)) if self.manual_order else QTableWidget(0, len(cols))
        self.table.setHorizontalHeaderLabels(cols)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(34)
        if kind in sv.PERSON_KINDS:
            def_widths = {0: 210, 1: 90, 2: 110, 3: 150, 4: 150, 5: 220}
        elif self.manual_order:
            def_widths = ({0: 52, 1: 260, 2: 95, 3: 260} if kind == "position" else {0: 52, 1: 360, 2: 110})
        elif kind == "department":
            def_widths = {0: 280, 1: 100, 2: 220}
        else:
            def_widths = {0: 360, 1: 110}
        self._table_ctrl = ui_table.configure_table(
            self.table, f"lookup_{kind}", def_widths, sortable=False, stretch_last=False, min_width=44, fit_width=True,
        )
        if self.manual_order:
            self.table.row_moved.connect(self._on_row_dropped)
        self.table.itemDoubleClicked.connect(lambda _i: self.edit())
        top = QHBoxLayout(); top.addWidget(self.search_box, 1)
        if self.category_filter:
            top.addWidget(self.category_filter)
        top.addWidget(self.show_inactive)
        row = QHBoxLayout()
        row.addWidget(make_button("إضافة", self.add, "success"))
        row.addWidget(make_button("تعديل", self.edit))
        row.addWidget(make_button("تعطيل / تفعيل", self.toggle, "orange"))
        self.btn_delete = make_button("🗑 حذف", self.delete, "danger")
        self.btn_delete.setEnabled(security.can("delete"))
        self.btn_delete.setToolTip("حذف نهائي للمدير فقط وبشرط ألا يكون العنصر مستخدمًا في أي سجل؛ وإلا استخدم «تعطيل».")
        row.addWidget(self.btn_delete)
        if self.manual_order:                      # ترتيب يدوي سهل (سحب وإفلات + أزرار سريعة + نقل لرقم)
            row.addWidget(make_button("⤒ للأول", lambda: self.move_to_edge(0), "gray"))
            row.addWidget(make_button("▲ أعلى", lambda: self.move(-1), "gray"))
            row.addWidget(make_button("▼ أسفل", lambda: self.move(1), "gray"))
            row.addWidget(make_button("⤓ للآخر", lambda: self.move_to_edge(-1), "gray"))
            row.addWidget(make_button("🔢 نقل إلى رقم...", self.move_to_number, "gray"))
        row.addStretch()
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        if self.manual_order:
            hint = QLabel("💡 اسحب أي صف بالماوس لأعلى أو لأسفل لإعادة الترتيب فورًا، أو استخدم أزرار الترتيب / «نقل إلى رقم».")
            hint.setStyleSheet("color: #475569; font-size: 12px;")
            layout.addWidget(hint)
        layout.addWidget(self.table, 1); layout.addLayout(row)

    @safe
    def refresh(self) -> None:
        self.items = sv.lookup_list(self.kind, active_only=not self.show_inactive.isChecked(),
                                    text=self.search_box.text())
        if self.category_filter and self.category_filter.currentData():
            self.items = [o for o in self.items if (o.crew_category or "other") == self.category_filter.currentData()]
        if self.manual_order:
            can_drag = not bool(self.search_box.text().strip())
            self.table.setDragEnabled(can_drag)
        names, pos_map = {}, {}
        if self.kind in (*sv.PERSON_KINDS, "department"):
            names = {("b", o.id): o.name for o in sv.lookup_list("branch", False)}
            names.update({("d", o.id): o.name for o in sv.lookup_list("department", False)})
        if self.kind in sv.PERSON_KINDS:
            pos_map = sv.person_positions_map()
        self.table.setRowCount(len(self.items))
        for i, obj in enumerate(self.items):
            person = self.kind in sv.PERSON_KINDS
            cells = []
            if self.manual_order:
                num_cell = QTableWidgetItem(str(i + 1))
                num_cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                color_item(num_cell, "#475569")
                cells.append(num_cell)
            name_cell = QTableWidgetItem(obj.label if person else obj.name)
            status_cell = QTableWidgetItem("مفعّل" if obj.is_active else "معطّل")
            color_item(status_cell, "#2e7d32" if obj.is_active else "#c62828")
            cells += [name_cell, status_cell]
            if person:
                cells += [QTableWidgetItem(textutil.CREW_CATEGORIES.get(obj.crew_category or "other", "")),
                          QTableWidgetItem(names.get(("b", obj.branch_id), "")),
                          QTableWidgetItem(names.get(("d", obj.department_id), "")),
                          QTableWidgetItem("، ".join(pos_map.get(obj.id, [])) or "—")]
            elif self.kind == "department":
                cells += [QTableWidgetItem(names.get(("b", obj.branch_id), "— بدون فرع —"))]
            elif self.kind == "position":
                cells += [QTableWidgetItem("، ".join(h["name"] for h in sv.position_holders(obj.id)) or "— لم يُحدَّد —")]
            for j, cell in enumerate(cells):
                self.table.setItem(i, j, cell)

    def _selected(self):
        row = self.table.currentRow()
        if row < 0 or row >= len(self.items):
            info(self, "اختر عنصرًا من الجدول أولًا.")
            return None
        return self.items[row]

    def _reselect(self, item_id: int) -> None:
        row = next((i for i, o in enumerate(self.items) if o.id == item_id), -1)
        if row >= 0:
            self.table.selectRow(row)
            self.table.scrollToItem(self.table.item(row, 0))

    @safe
    def _on_row_dropped(self, src_row: int, dst_row: int) -> None:
        if not (0 <= src_row < len(self.items)) or not (0 <= dst_row < len(self.items)) or src_row == dst_row:
            return
        ids = [o.id for o in self.items]
        moved_id = ids.pop(src_row)
        ids.insert(dst_row, moved_id)
        sv.lookup_set_order(self.kind, ids)
        self.refresh()
        self._reselect(moved_id)

    @safe
    def add(self) -> None:
        dlg = LookupEditDialog(self, self.kind, self.title)
        if dlg.exec():
            v = dlg.values()
            new_id = sv.lookup_add(self.kind, v["name"], v["branch_id"], v["department_id"], v["rank"] or "", v["specialty"] or "",
                                   v["crew_category"] or "", v["position_ids"], bool(v["in_both"]))
            if v["holders"] is not None:
                sv.set_position_holders(new_id, v["holders"])
            self.refresh()

    @safe
    def edit(self) -> None:
        item = self._selected()
        if not item:
            return
        dlg = LookupEditDialog(self, self.kind, self.title, item)
        if dlg.exec():
            v = dlg.values()
            sv.lookup_update(self.kind, item.id, v["name"], v["branch_id"], v["department_id"], v["rank"], v["specialty"], v["crew_category"],
                             v["position_ids"], v["in_both"])
            if v["holders"] is not None:
                sv.set_position_holders(item.id, v["holders"])
            self.refresh()

    @safe
    def move(self, direction: int) -> None:
        item = self._selected()
        if not item:
            return
        sv.lookup_move(self.kind, item.id, direction)
        self.refresh()
        self._reselect(item.id)

    @safe
    def move_to_edge(self, edge: int) -> None:
        item = self._selected()
        if not item:
            return
        sv.lookup_move_to(self.kind, item.id, 0 if edge == 0 else len(self.items) + 1000)
        self.refresh()
        self._reselect(item.id)

    @safe
    def move_to_number(self) -> None:
        item = self._selected()
        if not item or not self.items:
            return
        cur = next((i + 1 for i, o in enumerate(self.items) if o.id == item.id), 1)
        pos, ok = QInputDialog.getInt(self, "نقل إلى رقم", f"الترتيب الجديد لـ «{item.name}» (من 1 إلى {len(self.items)}):",
                                      cur, 1, len(self.items), 1)
        if not ok or pos == cur:
            return
        ids = [o.id for o in self.items]
        ids.remove(item.id)
        ids.insert(pos - 1, item.id)
        sv.lookup_set_order(self.kind, ids)
        self.refresh()
        self._reselect(item.id)

    @safe
    def delete(self) -> None:
        item = self._selected()
        if not item:
            return
        usage = sv.lookup_usage(self.kind, item.id)
        if usage:                                              # يُمنع مع بيان السبب (مستخدم في سجلات/علاقات)
            sv.lookup_delete(self.kind, item.id)
            return
        if ask(self, f"حذف \"{item.name}\" نهائيًا؟\nغير مستخدم في أي سجل. لا يمكن التراجع."):
            sv.lookup_delete(self.kind, item.id)
            self.refresh()

    @safe
    def toggle(self) -> None:
        item = self._selected()
        if not item:
            return
        if item.is_active:
            if not ask(self, f"تعطيل \"{item.name}\"؟\nلن يظهر في الاختيارات الجديدة، وستبقى المكاتبات القديمة كما هي."):
                return
        sv.lookup_set_active(self.kind, item.id, not item.is_active)
        self.refresh()


class FixedTargetsDialog(QDialog):
    """المستلمون الثابتون في التوزيعات الإلكترونية: أفرع / أعمال إضافية / أشخاص يُحدَّدون مرة واحدة هنا فيظهرون محددين مسبقًا في كل توزيعة جديدة.
    لا يمسّون الردود ولا العروض ولا المتابعة العامة، ولا يغيّرون توزيعات قائمة."""
    TYPES = (("branch", "الأفرع"), ("position", "الأعمال الإضافية"), ("person", "الأشخاص"))

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("التوزيعات الثابتة"); self.resize(520, 360)
        self.fixed = sv.get_fixed_targets(active_only=False)
        self.options = {t: [(o.id, getattr(o, "label", o.name)) for o in sv.lookup_list(t, True)] for t, _l in self.TYPES}
        self.labels: dict[str, QLabel] = {}
        lay = QVBoxLayout(self)
        lay.addWidget(page_title("التوزيعات الثابتة"))
        note = QLabel("اختر من يُوزَّع عليهم دائمًا: يُحدَّدون تلقائيًا عند إنشاء توزيع إلكتروني جديد (ويمكن تعديل الاختيار لكل مكاتبة/إشارة). "
                      "لا يؤثر هذا على الردود أو العروض أو أي مسار آخر.")
        note.setWordWrap(True); lay.addWidget(note)
        for t, title in self.TYPES:
            row = QHBoxLayout()
            lab = QLabel(); self.labels[t] = lab
            row.addWidget(QLabel(f"<b>{title}</b>")); row.addWidget(lab, 1)
            row.addWidget(make_button("تحديد...", lambda _c=False, k=t, ttl=title: self.pick(k, ttl), "gray"))
            lay.addLayout(row)
            self._show(t)
        buttons = QHBoxLayout()
        buttons.addWidget(make_button("حفظ", self.save, "success")); buttons.addWidget(make_button("إلغاء", self.reject, "gray")); buttons.addStretch()
        lay.addStretch(1); lay.addLayout(buttons)

    def _show(self, t: str) -> None:
        names = dict(self.options[t])
        chosen = [names[i] for i in self.fixed[t] if i in names]
        hidden = len([i for i in self.fixed[t] if i not in names])
        self.labels[t].setText("، ".join(chosen) if chosen else "— لا أحد —")
        if hidden:
            self.labels[t].setText(self.labels[t].text() + f"   (+{hidden} معطَّل محفوظ)")
        self.labels[t].setWordWrap(True)

    def pick(self, t: str, title: str) -> None:
        shown = {i for i, _n in self.options[t]}
        dlg = MultiSelectDialog(self, f"ثابتون: {title}", self.options[t], [i for i in self.fixed[t] if i in shown])
        if dlg.exec():
            keep_hidden = [i for i in self.fixed[t] if i not in shown]           # المعطَّل المحفوظ لا يضيع بتعديل القائمة
            self.fixed[t] = list(dlg.selected_ids) + keep_hidden
            self._show(t)

    @safe
    def save(self) -> None:
        sv.set_fixed_targets(self.fixed)
        info(self, "تم حفظ التوزيعات الثابتة. ستظهر محددة مسبقًا في كل توزيعة إلكترونية جديدة.")
        self.accept()


class ListsPage(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("page")
        self.panels = [LookupPanel("entity", "الجهات"), LookupPanel("branch", "القيادة/الأفرع"),
                       LookupPanel("department", "الأقسام"), LookupPanel("person", "طاقم السفينة"),
                       LookupPanel("voyage_crew", "طاقم السفينة أثناء طلعات الإبحار"),
                       LookupPanel("company", "الشركات (الزيارات)"), LookupPanel("visit_type", "توصيفات الزيارات"),
                       LookupPanel("voyage_category", "بنود طلعات الإبحار"), LookupPanel("position", "الأعمال الإضافية")]
        tabs = QTabWidget()
        for panel in self.panels:
            tabs.addTab(panel, panel.title)
        layout = QVBoxLayout(self); layout.setContentsMargins(18, 12, 18, 12); layout.setSpacing(10)
        head = QHBoxLayout(); head.addWidget(page_title("إدارة القوائم"), 1)
        head.addWidget(make_button("التوزيعات الثابتة...", lambda: FixedTargetsDialog(self.window()).exec(), "gray"))
        layout.addLayout(head)
        layout.addWidget(QLabel("التعطيل بدل الحذف: العنصر المعطّل يختفي من الاختيارات الجديدة وتبقى المكاتبات "
                                "القديمة محتفظة باسمه. كل قسم يتبع فرعًا (حدّده من تعديل القسم). "
                                "«طاقم السفينة» هو قائمة الأشخاص: منهم الضباط المختصون والمسؤولون ومستلمو التوزيعات الإلكترونية في نماذج المكاتبات. "
                                "«طاقم السفينة أثناء طلعات الإبحار» قائمة منفصلة يُختار منها المشاركون في الطلعات فقط (ويمكن إتاحة الشخص في القائمتين من نافذة تعديله). "
                                "لكل شخص أعمال إضافية متعددة تظهر في «الأعمال الإضافية» أيضًا. "
                                "الأعمال الإضافية يُوجَّه إليها التوزيع الإلكتروني، ويُحدَّد الأفراد المصرّح لهم بها (والتغيير يحفظ التاريخ)."))
        layout.addWidget(tabs, 1)

    def refresh(self) -> None:
        for panel in self.panels:
            panel.refresh()


# ---------------------------------------------------------------- صفحة النسخ الاحتياطي
REFRESH_TIP = ("تحديث: يعيد تحميل أحدث البيانات من قاعدة البيانات ويُعيد حساب الأرقام. "
               "استخدمه لترى ما أضافه أو غيّره مستخدمون آخرون (البرنامج يحدّث نفسه كل 45 ثانية أيضًا). اختصاره F5.")


class BackupPage(QWidget):
    """النسخ الاحتياطي الكامل (ملف zip يُحفظ في أي مكان) والاستعادة، ومكان الملفات، والمتصلون الآن."""
    restored = Signal()
    saved = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("page")
        self.status = QLabel(); self.status.setWordWrap(True); self.status.setObjectName("sectionTitle")
        self.include_files = QCheckBox("تضمين الملفات المنسوخة داخل البرنامج (data/attachments)")
        self.include_files.setToolTip("الروابط نفسها (الهايبر لينك) تدخل في النسخة دائمًا")
        self.include_files.setChecked(True)

        # ---- بطاقة النسخ
        backup_card = make_card(); bl = QVBoxLayout(backup_card); bl.setContentsMargins(18, 14, 18, 14); bl.setSpacing(10)
        head = QLabel("نسخة احتياطية كاملة"); head.setObjectName("sectionTitle")
        explain = QLabel("تُحفظ كل البيانات في ملف واحد (zip): المكاتبات والإشارات، المرفقات وروابطها (الهايبر لينك)، الجهات والأفرع والأقسام والضباط، "
                         "المستخدمون، وسجل العمليات. احفظه على فلاشة أو جهاز آخر؛ وإذا حُذف البرنامج أو أُعيد تنزيله تستعيد منه كل شيء.")
        explain.setWordWrap(True)
        row = FlowLayout(None, 0, 8, 6)                       # الأزرار تلتف على الشاشات الضيقة
        row.addWidget(make_button("💾  حفظ نسخة احتياطية في مكان آخر...", self.export_backup, "success"))
        row.addWidget(make_button("🔒  حفظ نسخة مشفّرة (.csbak)...", self.export_encrypted_backup, "success"))
        btn_restore = make_button("⟲  استعادة من ملف نسخة احتياطية...", self.restore_archive, "danger")
        btn_restore.setEnabled(security.can("restore"))
        btn_restore.setToolTip("الاستعادة تستبدل كل البيانات الحالية، لذلك هي للمدير فقط")
        row.addWidget(btn_restore)
        bl.addWidget(head); bl.addWidget(explain); bl.addWidget(self.include_files); bl.addLayout(row)
        row2 = FlowLayout(None, 0, 8, 6)
        row2.addWidget(make_button("نسخة سريعة داخل البرنامج", self.make_backup, "gray"))
        btn_folder = make_button("استعادة من مجلد نسخة قديمة", self.restore_folder, "gray")
        btn_folder.setEnabled(security.can("restore"))
        row2.addWidget(btn_folder)
        bl.addLayout(row2)

        # ---- أماكن الملفات
        paths_card = make_card(); form = QFormLayout(paths_card); form.setContentsMargins(18, 14, 18, 14)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)              # المسارات الطويلة تنزل تحت اسمها بدل قص الصفحة
        self.storage = QLabel(); self.storage.setWordWrap(True)
        from . import database as db
        for name, path in [("قاعدة البيانات", db.DB_PATH), ("المرفقات المنسوخة", db.ATTACH_DIR),
                           ("النسخ الاحتياطية داخل البرنامج", db.BACKUP_DIR), ("ملفات Excel", db.EXPORT_DIR),
                           ("سجلات الأخطاء (ملف لكل مستخدم)", db.LOG_DIR), ("الإعدادات", db.SETTINGS_PATH)]:
            value = QLabel(str(path)); value.setLayoutDirection(Qt.LayoutDirection.LeftToRight); value.setWordWrap(True)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            lab = QLabel(name); lab.setObjectName("fieldLabel")
            form.addRow(lab, value)
        lab = QLabel("وضع التخزين"); lab.setObjectName("fieldLabel"); form.addRow(lab, self.storage)

        # ---- المتصلون الآن
        users_card = make_card(); ul = QVBoxLayout(users_card); ul.setContentsMargins(18, 14, 18, 14)
        uh = QLabel("المستخدمون المتصلون الآن"); uh.setObjectName("sectionTitle")
        self.sessions = QTableWidget(0, 4)
        self.sessions.setHorizontalHeaderLabels(["المستخدم", "الجهاز", "بدأ في", "آخر نشاط"])
        self.sessions.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.sessions.verticalHeader().setVisible(False)
        self.sessions.setFixedHeight(150)
        self._sessions_ctrl = ui_table.configure_table(self.sessions, "backup_sessions", {0: 140, 1: 180, 2: 155, 3: 155},
                                                       default_sort=(3, True), stretch_last=True)
        ul.addWidget(uh); ul.addWidget(self.sessions)

        layout = QVBoxLayout(self); layout.setContentsMargins(18, 12, 18, 12); layout.setSpacing(10)
        top = QHBoxLayout()
        titles = QVBoxLayout(); titles.setSpacing(0)
        sub = QLabel("احفظ نسخة كاملة كل فترة في مكان خارج البرنامج"); sub.setObjectName("pageSub"); sub.setWordWrap(True)
        titles.addWidget(page_title("النسخ الاحتياطي")); titles.addWidget(sub)
        refresh = make_button("تحديث", self.refresh, "gray"); refresh.setToolTip(REFRESH_TIP)
        top.addLayout(titles, 1); top.addWidget(refresh, 0, Qt.AlignmentFlag.AlignTop)
        body = QVBoxLayout(); body.setContentsMargins(0, 0, 0, 0); body.setSpacing(12)         # محتوى الصفحة يُمرَّر عموديًا على الشاشات القصيرة
        layout.addLayout(top); body.addWidget(self.status); body.addWidget(backup_card)
        # ---- النسخة الأسبوعية التلقائية (خارج مجلد البرنامج)
        weekly_card = make_card(); wl = QVBoxLayout(weekly_card); wl.setContentsMargins(18, 14, 18, 14); wl.setSpacing(8)
        wh = QLabel("نسخة أسبوعية تلقائية"); wh.setObjectName("sectionTitle")
        wexp = QLabel("يأخذ البرنامج نسخة كاملة (zip) من نفسه كل أسبوع تلقائيًا ويحفظها في مجلد خارج البرنامج، فإن حُذف البرنامج "
                      "بمحتوياته تبقى نسختك. تتضمن كل البيانات وروابط المرفقات، وفيها ملف «attachments_links» بمسار كل مرفق.")
        wexp.setWordWrap(True)
        self.weekly_dir = QLabel(); self.weekly_dir.setLayoutDirection(Qt.LayoutDirection.LeftToRight); self.weekly_dir.setWordWrap(True)
        self.weekly_dir.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.weekly_dir.setStyleSheet("font-weight: bold; color: #14284b;")
        self.weekly_status = QLabel(); self.weekly_status.setWordWrap(True)
        wrow = FlowLayout(None, 0, 8, 6)
        wrow.addWidget(make_button("تغيير مكان النسخ الأسبوعية...", self.change_weekly_dir, "gray"))
        wrow.addWidget(make_button("أخذ نسخة أسبوعية الآن", self.weekly_now, "gray"))
        wl.addWidget(wh); wl.addWidget(wexp); wl.addWidget(self.weekly_dir); wl.addWidget(self.weekly_status); wl.addLayout(wrow)
        body.addWidget(weekly_card)

        # ---- النسخ التلقائي اليومي الصامت + قفل الشاشة التلقائي عند الخمول
        auto_card = make_card(); al_auto = QVBoxLayout(auto_card); al_auto.setContentsMargins(18, 14, 18, 14); al_auto.setSpacing(8)
        ah = QLabel("النسخ اليومي التلقائي الصامت وقفل الشاشة عند الخمول"); ah.setObjectName("sectionTitle")
        aexp = QLabel("يأخذ البرنامج نسخة تلقائية صامتة لقاعدة البيانات مرة يوميًا عند أول فتح لأي مستخدم (آمن على السيرفر المشترك)، "
                      "ويقفل الشاشة تلقائيًا بكلمة المرور عند ترك الجهاز بدون استخدام.")
        aexp.setWordWrap(True)
        self.daily_status = QLabel(); self.daily_status.setWordWrap(True)
        arow = QHBoxLayout(); arow.setSpacing(10)
        self.daily_keep_combo = QComboBox()
        for d in sv.AUTO_BACKUP_KEEP_OPTIONS:
            self.daily_keep_combo.addItem(f"آخر {d} يومًا", d)
        self.daily_keep_combo.setMinimumWidth(130)
        self.idle_lock_combo = QComboBox()
        for mins, lbl in sv.IDLE_LOCK_OPTIONS:
            self.idle_lock_combo.addItem(lbl, mins)
        self.idle_lock_combo.setMinimumWidth(185)
        self.idle_lock_combo.setEnabled(security.can("manage_users"))
        arow.addWidget(QLabel("الاحتفاظ بالنسخ اليومية:")); arow.addWidget(self.daily_keep_combo)
        arow.addSpacing(12)
        arow.addWidget(QLabel("قفل الشاشة عند الخمول:")); arow.addWidget(self.idle_lock_combo)
        arow.addWidget(make_button("✔  حفظ الإعدادات", self.save_auto_settings, "success"))
        arow.addWidget(make_button("أخذ نسخة يومية الآن", self.daily_now, "gray"))
        arow.addStretch(1)
        al_auto.addWidget(ah); al_auto.addWidget(aexp); al_auto.addWidget(self.daily_status); al_auto.addLayout(arow)
        body.addWidget(auto_card)

        # ---- صيانة المرفقات ونقل المسارات (فحص الصحة + تصدير Excel + بحث ذكي + التحويل لمسار نسبي + استبدال المسار)
        att_card = make_card(); al = QVBoxLayout(att_card); al.setContentsMargins(18, 14, 18, 14); al.setSpacing(10)
        ah = QLabel("🔧  صيانة المرفقات ونقل المسارات (للمدير)"); ah.setObjectName("sectionTitle")
        aexp = QLabel("لفحص المرفقات المكسورة وتصديرها إلى Excel، أو البحث التلقائي عنها داخل مجلد جديد، أو تحويل مسارات المرفقات إلى مسارات نسبية "
                      "بجانب مجلد البرنامج بحيث تعمل تلقائيًا عند نقل البرنامج ومجلد المرفقات معًا إلى السيرفر الأوفلاين. تُؤخذ نسخة احتياطية تلقائية قبل أي تعديل.")
        aexp.setWordWrap(True)
        arow1 = FlowLayout(None, 0, 8, 6)
        arow1.addWidget(make_button("🔍  فحص صحة المرفقات", self.check_attachments_health, "primary"))
        arow1.addWidget(make_button("📊  تصدير تقرير Excel", self.export_attachments_health, "success"))
        arow1.addWidget(make_button("🔎  بحث ذكي عن المفقودة داخل مجلد...", self.smart_relink_folder, "primary"))
        arow1.addWidget(make_button("🔄  تحويل المرفقات بجانب البرنامج إلى مسار نسبي", self.convert_to_relative, "gray"))
        arow1.addWidget(make_button("📦  تجميع المرفقات الخارجية داخل مجلد المرفقات...", self.collect_external_dialog, "gray"))
        self._last_relink_backup: Path | None = None
        self.btn_undo_relink = make_button("↩  التراجع عن آخر تعديل مسارات", self.undo_last_relink, "danger")
        self.btn_undo_relink.setVisible(False)
        arow1.addWidget(self.btn_undo_relink)

        # شريط فلتر وبحث سريع فوق جدول الصيانة
        afilt = QHBoxLayout(); afilt.setSpacing(8)
        self.att_filter = _combo([("المفقودة فقط", "broken"), ("الخارجية (خارج مجلد المرفقات)", "external"),
                                  ("المسارات المطلقة فقط", "absolute"), ("السليمة فقط", "ok"), ("كل المرفقات", "all")])
        self.att_filter.setMinimumWidth(165)
        self.att_filter.currentIndexChanged.connect(self._render_att_health)
        self.att_search = QLineEdit(); self.att_search.setMinimumHeight(32); self.att_search.setClearButtonEnabled(True)
        self.att_search.setPlaceholderText("ابحث بالرقم أو العنوان أو اسم الملف أو المسار...")
        self.att_search.textChanged.connect(self._render_att_health)
        afilt.addWidget(QLabel("عرض:")); afilt.addWidget(self.att_filter); afilt.addWidget(self.att_search, 1)

        self.att_health_lbl = QLabel("اضغط «فحص صحة المرفقات» لمعرفة حالة كل مرفقات المكاتبات والإشارات والطلعات.")
        self.att_health_lbl.setWordWrap(True); self.att_health_lbl.setObjectName("pageSub")
        self._att_health_data: dict | None = None
        self._att_health_items: list[dict] = []
        self._att_shown_items: list[dict] = []
        self.att_table = QTableWidget(0, 7)
        self.att_table.setHorizontalHeaderLabels(["الوحدة", "الرقم", "العنوان", "اسم المرفق", "نوع المسار", "الحالة", "المسار"])
        self.att_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.att_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.att_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.att_table.setAlternatingRowColors(False); self.att_table.setShowGrid(False)
        self.att_table.verticalHeader().setVisible(False); self.att_table.verticalHeader().setDefaultSectionSize(34)
        self.att_table.setMinimumHeight(290)
        self.att_table.setVisible(False)
        self.att_table.itemDoubleClicked.connect(lambda _it: self._att_open_record())
        self.att_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.att_table.customContextMenuRequested.connect(self._att_context_menu)
        self._att_table_ctrl = ui_table.configure_table(
            self.att_table, "maint_attachments_v2", {0: 82, 1: 72, 2: 180, 3: 145, 4: 105, 5: 88, 6: 290},
            sortable=True, default_sort=None, stretch_last=False, min_width=44, fit_width=True,
        )

        # استبدال بداية المسار القديم بالجديد (مع اكتشاف تلقائي لبادئات المسارات المفقودة)
        rel_lbl = QLabel("تغيير مسار مجلد المرفقات (عند النقل من مكان قديم إلى مكان جديد على السيرفر):")
        rel_lbl.setObjectName("fieldLabel")
        self.detected_roots = QComboBox(); self.detected_roots.setMinimumHeight(32)
        self.detected_roots.addItem("— اختر مسارًا مفقودًا مكتشفًا تلقائيًا (بعد الفحص) —", "")
        self.detected_roots.currentIndexChanged.connect(self._pick_detected_root)
        self.old_prefix = QLineEdit(); self.old_prefix.setMinimumHeight(32)
        self.old_prefix.setPlaceholderText(r"بداية المسار القديم، مثال:  G:\Work\المرفقات")
        self.new_prefix = QLineEdit(); self.new_prefix.setMinimumHeight(32)
        self.new_prefix.setPlaceholderText(r"المسار الجديد، مثال:  \\SERVER\Share\المرفقات  أو  ..\المرفقات")
        self.relink_as_rel = QCheckBox("حفظ كمسار نسبي بجانب مجلد البرنامج (موصى به للنقل)")
        self.relink_as_rel.setChecked(True)
        pgrid = QFormLayout(); pgrid.setSpacing(6)
        pgrid.addRow(QLabel("مسارات مكتشفة:"), self.detected_roots)
        pgrid.addRow(QLabel("المسار القديم:"), self.old_prefix)
        new_row = QHBoxLayout(); new_row.setSpacing(6)
        new_row.addWidget(self.new_prefix, 1)
        new_row.addWidget(make_button("استعراض...", self.browse_new_prefix, "gray"))
        pgrid.addRow(QLabel("المسار الجديد:"), new_row)
        arow2 = FlowLayout(None, 0, 8, 6)
        arow2.addWidget(make_button("👁  معاينة التغيير", lambda: self.relink_prefix(False), "gray"))
        arow2.addWidget(make_button("✔  تطبيق تغيير المسارات", lambda: self.relink_prefix(True), "success"))
        al.addWidget(ah); al.addWidget(aexp); al.addLayout(arow1); al.addLayout(afilt)
        al.addWidget(self.att_health_lbl); al.addWidget(self.att_table)
        al.addWidget(rel_lbl); al.addLayout(pgrid); al.addWidget(self.relink_as_rel); al.addLayout(arow2)
        body.addWidget(att_card)

        # ---- تصفية السجلات القديمة — نقطة بداية جديدة (للمدير فقط عند بدء التشغيل الفعلي)
        cut_card = make_card(); cl = QVBoxLayout(cut_card); cl.setContentsMargins(18, 14, 18, 14); cl.setSpacing(10)
        ch = QLabel("🧹  تصفية السجلات القديمة — نقطة بداية جديدة (للمدير)"); ch.setObjectName("sectionTitle")
        cexp = QLabel(
            "عند استعادة نسخة قديمة أو الانتقال من التشغيل التجريبي إلى التشغيل الفعلي: تقوم هذه الأداة بتعليم السجلات القديمة كمنتهية "
            "(Seen by CO + التوزيعات الإلكترونية + متابعات مركز المتابعة + الإشعارات) فتبدأ العدّادات من صفر، مع بقاء كل المكاتبات "
            "والإشارات والمرفقات محفوظة بالكامل للبحث والأرشيف. أي مكاتبة أو إشارة جديدة تُضاف بعد ذلك تُحسب طبيعيًا.\n"
            "🔒 تُؤخذ نسخة احتياطية تلقائية لقاعدة البيانات قبل التنفيذ مباشرة."
        )
        cexp.setWordWrap(True)
        cdate_row = QHBoxLayout(); cdate_row.setSpacing(10)
        self.cut_all_cb = QCheckBox("تطبيق على جميع السجلات الحالية حتى هذه اللحظة")
        self.cut_all_cb.setChecked(True)
        self.cut_date = QDateEdit(QDate.currentDate()); self.cut_date.setCalendarPopup(True)
        self.cut_date.setDisplayFormat("dd/MM/yyyy"); self.cut_date.setMinimumWidth(135); self.cut_date.setMinimumHeight(32)
        self.cut_date.setEnabled(False)
        self.cut_all_cb.toggled.connect(lambda checked: self.cut_date.setEnabled(not checked))
        cdate_row.addWidget(self.cut_all_cb)
        cdate_row.addSpacing(8)
        cdate_row.addWidget(QLabel("أو حتى تاريخ (شامل):"))
        cdate_row.addWidget(self.cut_date)
        cdate_row.addStretch(1)

        self.cut_seen_cb = QCheckBox("تعليم كل المكاتبات والإشارات القديمة كـ «Seen by CO» (للقائد) و «Seen» (لحسابات الضباط والمستخدمين)")
        self.cut_seen_cb.setChecked(True)
        self.cut_dist_cb = QCheckBox("تأكيد وإغلاق كل التوزيعات الإلكترونية المفتوحة القديمة (تصفير التوزيعات المعلّقة)")
        self.cut_dist_cb.setChecked(True)
        self.cut_fu_cb = QCheckBox("إغلاق كل متابعات مركز المتابعة القديمة (الردود + العرض على الأفرع/الأقسام/الضباط + العرض غير المسند)")
        self.cut_fu_cb.setChecked(True)
        self.cut_notif_cb = QCheckBox("تصفير الإشعارات القديمة لجميع المستخدمين")
        self.cut_notif_cb.setChecked(True)

        self.cut_preview_lbl = QLabel("اضغط «معاينة الأرقام قبل التنفيذ» لرؤية عدد السجلات التي سيتم تصفيتها.")
        self.cut_preview_lbl.setWordWrap(True); self.cut_preview_lbl.setObjectName("pageSub")

        crow = FlowLayout(None, 0, 8, 6)
        crow.addWidget(make_button("🔍  معاينة الأرقام قبل التنفيذ", self.preview_cutover, "primary"))
        crow.addWidget(make_button("🧹  تنفيذ التصفية وبدء التشغيل الفعلي", self.run_cutover, "danger"))

        cl.addWidget(ch); cl.addWidget(cexp); cl.addLayout(cdate_row)
        cl.addWidget(self.cut_seen_cb); cl.addWidget(self.cut_dist_cb); cl.addWidget(self.cut_fu_cb); cl.addWidget(self.cut_notif_cb)
        cl.addWidget(self.cut_preview_lbl); cl.addLayout(crow)
        cut_card.setVisible(security.can("restore"))
        body.addWidget(cut_card)

        body.addWidget(users_card); body.addWidget(paths_card); body.addStretch()
        inner = QWidget(); inner.setObjectName("page"); inner.setLayout(body)
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff); scroll.setWidget(inner)
        layout.addWidget(scroll, 1)

    def refresh(self) -> None:
        st = sv.backup_status()
        days = st["days_since_export"]
        if st["last_export"] is None:
            self.status.setText("⚠ لم تُحفظ أي نسخة احتياطية خارج البرنامج بعد. احفظ واحدة الآن.")
            self.status.setStyleSheet("color: #b91c1c;")
        else:
            late = days is not None and days >= 7
            self.status.setText(f"{'⚠' if late else '✔'} آخر نسخة محفوظة في مكان آخر: {fmt_dt(st['last_export'])} "
                                f"(منذ {days} يوم) — {st['last_export_path']}" + ("   ← يُنصح بأخذ نسخة جديدة" if late else ""))
            self.status.setStyleSheet("color: #b45309;" if late else "color: #15803d;")
        self.weekly_dir.setText(str(st["weekly_dir"]))
        if st["last_weekly"]:
            self.weekly_status.setText(f"✔ آخر نسخة أسبوعية: {fmt_dt(st['last_weekly'])} — {st['last_weekly_path']}")
            self.weekly_status.setStyleSheet("color: #15803d;")
        else:
            self.weekly_status.setText("لم تُؤخذ نسخة أسبوعية بعد (تُؤخذ تلقائيًا عند دخول المدير أو المحرر).")
            self.weekly_status.setStyleSheet("color: #b45309;")
        if st["last_auto"]:
            self.daily_status.setText(f"✔ آخر نسخة يومية تلقائية: {fmt_dt(st['last_auto'])}  •  المحفوظ حاليًا: {st['auto_count']} من أصل {st['auto_keep']} يومًا (داخل data/backups/auto)")
            self.daily_status.setStyleSheet("color: #15803d; font-weight: bold;")
        else:
            self.daily_status.setText(f"تُؤخذ النسخة اليومية تلقائيًا عند أول فتح للبرنامج يوميًا (الاحتفاظ بآخر {st['auto_keep']} يومًا).")
            self.daily_status.setStyleSheet("color: #475569;")
        kidx = self.daily_keep_combo.findData(st["auto_keep"])
        if kidx >= 0:
            self.daily_keep_combo.setCurrentIndex(kidx)
        iidx = self.idle_lock_combo.findData(sv.get_idle_lock_minutes())
        if iidx >= 0:
            self.idle_lock_combo.setCurrentIndex(iidx)
        info_ = sv.storage_info()
        if info_["network"]:
            self.storage.setText("ℹ مجلد البيانات على مسار شبكة: فُعِّل «الوضع الآمن للمشاركة» (قفل بالدور بين الأجهزة) فيعمل أكثر من جهاز "
                                 "بأمان لكن أبطأ قليلًا. الأسرع والأفضل تشغيل البرنامج على السيرفر نفسه عبر Remote Desktop.")
            self.storage.setStyleSheet("color: #b45309; font-weight: bold;")
        else:
            self.storage.setText(f"✔ قرص محلي — وضع {info_['journal_mode'].upper()} (يسمح بعدة مستخدمين على نفس الجهاز/السيرفر)")
            self.storage.setStyleSheet("color: #15803d; font-weight: bold;")
        rows = sv.active_sessions()
        with self._sessions_ctrl.populating():
            self.sessions.setRowCount(len(rows))
            for i, r in enumerate(rows):
                cells = [
                    (r.username, ui_table.sort_key_text(r.username)),
                    (r.host, ui_table.sort_key_text(r.host)),
                    (fmt_dt(r.started_at), ui_table.sort_key_date(r.started_at)),
                    (fmt_dt(r.last_seen), ui_table.sort_key_date(r.last_seen)),
                ]
                for j, (v, sk) in enumerate(cells):
                    self.sessions.setItem(i, j, ui_table.make_item(v, sk))

    @safe
    def save_auto_settings(self) -> None:
        keep = int(self.daily_keep_combo.currentData() or 14)
        sv.set_auto_backup_keep(keep)
        if security.can("manage_users"):
            mins = int(self.idle_lock_combo.currentData() if self.idle_lock_combo.currentData() is not None else 15)
            sv.set_idle_lock_minutes(mins)
        self.refresh()
        toast(self, "تم حفظ إعدادات النسخ اليومي وقفل الشاشة بنجاح")

    @safe
    def daily_now(self) -> None:
        with busy_cursor():
            out = sv.auto_backup(force=True)
        self.refresh()
        info(self, f"تم أخذ النسخة اليومية بنجاح:\n{out}")

    @safe
    def export_backup(self) -> None:
        security.require("backup")
        default = str(Path.home() / f"CorrespondenceBackup_{clock.now():%Y-%m-%d}.zip")
        path, _ = QFileDialog.getSaveFileName(self, "اختر مكان حفظ النسخة الاحتياطية (فلاشة أو جهاز آخر)", default, "نسخة احتياطية (*.zip)")
        if not path:
            return
        with busy_cursor():
            out = sv.export_backup_archive(path, self.include_files.isChecked())
        size = out.stat().st_size / (1024 * 1024)
        info(self, f"تم حفظ النسخة الاحتياطية الكاملة بنجاح ({size:.1f} م.ب)\n{out}")
        self.refresh()
        self.saved.emit()

    @safe
    def export_encrypted_backup(self) -> None:
        security.require("backup")
        pwd, ok = QInputDialog.getText(self, "تشفير النسخة الاحتياطية (AES-256-GCM)",
                                       "أدخل كلمة مرور التشفير (8 أحرف على الأقل — احتفظ بها، لا يمكن الاستعادة بدونها):",
                                       QLineEdit.EchoMode.Password)
        if not ok:
            return
        if len((pwd or "").strip()) < 8:
            raise AppError("كلمة مرور تشفير النسخة الاحتياطية يجب ألا تقل عن 8 أحرف.")
        pwd2, ok2 = QInputDialog.getText(self, "تأكيد كلمة مرور التشفير", "أعد إدخال كلمة مرور التشفير للتأكيد:",
                                         QLineEdit.EchoMode.Password)
        if not ok2:
            return
        if pwd != pwd2:
            raise AppError("كلمتا المرور غير متطابقتين.")
        default = str(Path.home() / f"CorrespondenceBackup_{clock.now():%Y-%m-%d}.csbak")
        path, _ = QFileDialog.getSaveFileName(self, "اختر مكان حفظ النسخة الاحتياطية المشفّرة", default,
                                              "نسخة احتياطية مشفّرة (*.csbak)")
        if not path:
            return
        with busy_cursor():
            out = sv.export_encrypted_backup_archive(path, pwd, self.include_files.isChecked())
        size = out.stat().st_size / (1024 * 1024)
        info(self, f"تم حفظ النسخة الاحتياطية المشفّرة بنجاح ({size:.1f} م.ب)\n{out}")
        self.refresh()
        self.saved.emit()

    @safe
    def change_weekly_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "اختر مجلد النسخ الأسبوعية (خارج مجلد البرنامج)", str(sv.auto_backup_dir().parent))
        if folder:
            sv.set_auto_backup_dir(folder)
            self.refresh()

    @safe
    def weekly_now(self) -> None:
        with busy_cursor():
            out = sv.weekly_backup(force=True)
        info(self, f"تم حفظ النسخة الأسبوعية\n{out}")
        self.refresh(); self.saved.emit()

    @safe
    def restore_archive(self) -> None:
        security.require("restore")
        start_dir = str(BACKUP_DIR) if BACKUP_DIR.exists() and (any(BACKUP_DIR.glob("*.zip")) or any(BACKUP_DIR.glob("*.csbak"))) else str(Path.home())
        path, _ = QFileDialog.getOpenFileName(self, "اختر ملف النسخة الاحتياطية", start_dir,
                                              "نسخة احتياطية (*.zip *.csbak)")
        if not path:
            return
        pwd = ""
        if sv.is_encrypted_backup_file(path):
            pwd, ok = QInputDialog.getText(self, "نسخة احتياطية مشفّرة",
                                           "أدخل كلمة مرور فك تشفير النسخة الاحتياطية (.csbak):",
                                           QLineEdit.EchoMode.Password)
            if not ok:
                return
        m = sv.inspect_backup_archive(path, password=pwd)
        rec = m.get("records", {})
        if not ask(self, f"نسخة بتاريخ {m.get('created_at', '؟')} من الجهاز {m.get('computer', '؟')}\n"
                         f"({rec.get('correspondence', 0)} مكاتبة، {rec.get('signals', 0)} إشارة، {rec.get('users', 0)} مستخدم)\n\n"
                         "سيتم استبدال البيانات الحالية بها (وتُحفظ نسخة أمان من الوضع الحالي تلقائيًا).\nهل تريد المتابعة؟"):
            return
        with busy_cursor():
            sv.restore_from_archive(path, password=pwd)
        info(self, "تمت استعادة النسخة الاحتياطية بنجاح")
        self.restored.emit()

    @safe
    def make_backup(self) -> None:
        with busy_cursor():
            path = sv.quick_backup(self.include_files.isChecked())
        size = path.stat().st_size / (1024 * 1024)
        info(self, f"تم إنشاء نسخة سريعة (ZIP) داخل البرنامج بنجاح ({size:.1f} م.ب)\n{path}")
        self.refresh()

    @safe
    def restore_folder(self) -> None:
        security.require("restore")
        from .database import BACKUP_DIR
        folder = QFileDialog.getExistingDirectory(self, "اختر مجلد النسخة الاحتياطية", str(BACKUP_DIR))
        if not folder:
            return
        if not ask(self, "سيتم استبدال البيانات الحالية بالنسخة المختارة.\n"
                         "(سيتم حفظ نسخة من الوضع الحالي تلقائيًا قبل الاستعادة)\nهل تريد المتابعة؟"):
            return
        with busy_cursor():
            sv.restore_backup(Path(folder))
        info(self, "تمت استعادة النسخة الاحتياطية بنجاح")
        self.restored.emit()

    @safe
    def check_attachments_health(self) -> None:
        with busy_cursor():
            res = sv.check_attachments_health()
            roots = sv.detect_broken_prefixes(res)
        self._att_health_data = res
        self._att_health_items = res["items"]
        rd = res.get("readiness", {})
        self.att_health_lbl.setText(
            f"الإجمالي: {res['total']}   |   🚀 جاهز للنقل (نسبي): {rd.get('ready', 0)}   |   "
            f"🔄 قابل للتحويل النسبي: {rd.get('convertible', 0)}   |   📦 خارجي على الجهاز: {rd.get('external', 0)}   |   ❌ مفقود: {res['broken']}"
        )
        all_ready = (res["broken"] == 0 and rd.get("convertible", 0) == 0 and rd.get("external", 0) == 0)
        self.att_health_lbl.setStyleSheet(
            "color: #15803d; font-weight: bold;" if all_ready else "color: #b91c1c; font-weight: bold;" if res["broken"] else "color: #b45309; font-weight: bold;"
        )
        self.detected_roots.blockSignals(True)
        self.detected_roots.clear()
        self.detected_roots.addItem("— اختر مسارًا مفقودًا مكتشفًا تلقائيًا —" if roots else "— لا توجد مسارات مفقودة مكتشفة —", "")
        for prefix, cnt in roots:
            self.detected_roots.addItem(f"{prefix}   ({cnt} مرفق)", prefix)
        self.detected_roots.blockSignals(False)
        self._render_att_health()

    def _record_relink_backup(self, backup: Path | None) -> None:
        if backup is not None:
            self._last_relink_backup = Path(backup)
            self.btn_undo_relink.setVisible(True)

    @safe
    def undo_last_relink(self) -> None:
        if self._last_relink_backup is None or not self._last_relink_backup.exists():
            info(self, "لا توجد نسخة احتياطية متاحة للتراجع في هذه الجلسة.")
            return
        if not ask(self, f"سيتم التراجع عن آخر عملية تعديل مسارات واستعادة قاعدة البيانات من:\n{self._last_relink_backup}\n\nهل تريد المتابعة؟"):
            return
        with busy_cursor():
            sv.restore_from_archive(self._last_relink_backup)
        self._last_relink_backup = None
        self.btn_undo_relink.setVisible(False)
        info(self, "تم التراجع واستعادة المسارات السابقة بنجاح.")
        self.check_attachments_health()

    @safe
    def collect_external_dialog(self) -> None:
        from .database import BASE_DIR
        default_dest = BASE_DIR.parent / "المرفقات" / "مجمعة_تلقائيا"
        with busy_cursor():
            pre = sv.collect_external_attachments(default_dest, apply=False)
        if pre["matched"] == 0:
            info(self, "لا توجد مرفقات خارجية (على Desktop أو أقراص أخرى) — كل مرفقاتك السليمة موجودة بالفعل داخل/بجانب مجلد البرنامج 👍")
            return
        sample = "\n".join(f"• [{num}] {fn} — {p}" for num, fn, p in pre["sample"][:5])
        if not ask(self, f"تم العثور على {pre['matched']} مرفق موجود خارج مجلد البرنامج ومجلد المرفقات (الحجم الإجمالي: {pre['total_mb']} م.ب).\n"
                         "لو نقلت البرنامج ومجلد المرفقات فقط للسيرفر، هذه الملفات ستظل على الجهاز القديم ولن تفتح.\n\n"
                         f"أمثلة:\n{sample}\n\n"
                         "اضغط «نعم» لاختيار مجلد تجميع (داخل مجلد المرفقات بجانب البرنامج) لنسخ هذه الملفات إليه بأمان دون حذف الأصل، "
                         "ثم ربطها تلقائيًا كمسار نسبي."):
            return
        folder = QFileDialog.getExistingDirectory(self, "اختر مجلد التجميع (داخل مجلد المرفقات بجانب البرنامج)", str(BASE_DIR.parent))
        if not folder:
            return
        with busy_cursor():
            res = sv.collect_external_attachments(folder, apply=True)
        self._record_relink_backup(res.get("backup"))
        info(self, f"تم نسخ {res['copied']} مرفق خارجي وربطها بنجاح (مع بقاء النسخ الأصلية كما هي).\n"
                   f"النسخة الاحتياطية قبل التعديل:\n{res['backup']}")
        self.check_attachments_health()

    def _pick_detected_root(self) -> None:
        val = self.detected_roots.currentData()
        if val:
            self.old_prefix.setText(val)

    def _render_att_health(self) -> None:
        if not self._att_health_items:
            self.att_table.setVisible(False)
            return
        mode = self.att_filter.currentData() or "broken"
        q = textutil.normalize(self.att_search.text())
        rows = []
        for x in self._att_health_items:
            if mode == "broken" and x["status"] != "broken":
                continue
            if mode == "external" and not x.get("external"):
                continue
            if mode == "ok" and x["status"] != "ok":
                continue
            if mode == "absolute" and x["mode"] != "مسار مطلق":
                continue
            if q:
                hay = textutil.normalize(f"{x['unit']} {x['number']} {x['title']} {x['file_name']} {x['stored']} {x['resolved']}")
                if not all(w in hay for w in q.split()):
                    continue
            rows.append(x)
        self._att_shown_items = rows
        self.att_table.setVisible(True)
        with self._att_table_ctrl.populating():
            self.att_table.setRowCount(len(rows))
            for i, x in enumerate(rows):
                st_txt = "✅ سليم" if x["status"] == "ok" else "🌐 رابط" if x["status"] == "url" else "❌ مفقود"
                vals = [x["unit"], x["number"], x["title"], x["file_name"], x["mode"], st_txt, x["resolved"]]
                from . import theme as _thm
                bg_hex = "#fef2f2" if x["status"] == "broken" else "#fffbeb" if x.get("external") else "#f0fdf4" if x["status"] == "ok" else None
                bg = QColor(_thm.adapt_bg(bg_hex)) if bg_hex else None
                tip = f"العنوان: {x['title']}\nالمسار المخزّن: {x['stored']}\nالمسار المحسوب: {x['resolved']}"
                for j, v in enumerate(vals):
                    it = ui_table.make_item(v, ui_table.sort_key_text(v), user_data=i if j == 0 else None)
                    if bg is not None:
                        it.setBackground(bg)
                        if _thm.is_dark():
                            it.setData(_thm._ROLE_ORIG_BG, bg_hex)
                    if j == 5 and x["status"] == "broken":
                        it.setForeground(QColor(_thm.adapt_fg("#b91c1c")))
                    elif j == 5 and x["status"] == "ok":
                        it.setForeground(QColor(_thm.adapt_fg("#15803d")))
                    if j in (2, 3, 6):
                        it.setToolTip(tip)
                    self.att_table.setItem(i, j, it)

    def _att_selected(self) -> dict | None:
        r = self.att_table.currentRow()
        if r < 0 or r >= self.att_table.rowCount():
            return None
        first = self.att_table.item(r, 0)
        idx = first.data(Qt.ItemDataRole.UserRole) if first is not None else r
        if isinstance(idx, int) and 0 <= idx < len(self._att_shown_items):
            return self._att_shown_items[idx]
        return None

    def _att_context_menu(self, pos) -> None:
        idx = self.att_table.indexAt(pos)
        if not idx.isValid():
            return
        self.att_table.selectRow(idx.row())
        item = self._att_selected()
        if item is None:
            return
        menu = QMenu(self)
        menu.addAction("✏  فتح السجل للتعديل", self._att_open_record)
        menu.addAction("📌  استخدام مجلده كـ «مسار قديم»", lambda: self._att_use_as_old_prefix(item))
        menu.addAction("📋  نسخ المسار", lambda: (QApplication.clipboard().setText(item["resolved"]), toast(self, "تم نسخ المسار")))
        menu.exec(self.att_table.viewport().mapToGlobal(pos))

    def _att_use_as_old_prefix(self, item: dict) -> None:
        raw = (item.get("resolved") or item.get("stored") or "").strip()
        if not raw:
            return
        is_win = (len(raw) >= 2 and raw[1] == ":") or raw.startswith("\\\\")
        if is_win:
            import ntpath
            folder = ntpath.dirname(raw.replace("/", "\\"))
        else:
            folder = str(Path(raw).parent)
        if folder:
            self.old_prefix.setText(folder)
            toast(self, "تم نسخ مجلد المرفق في خانة «المسار القديم»")

    @safe
    def _att_open_record(self) -> None:
        item = self._att_selected()
        if item is None:
            return
        if item["kind"] == "voyage":
            from .ui_voyages import VoyageDialog
            if VoyageDialog(self.window(), item["record_id"]).exec():
                self.check_attachments_health()
            return
        if CorrespondenceDialog(self.window(), item["record_id"], item["kind"]).exec():
            self.check_attachments_health()

    @safe
    def export_attachments_health(self) -> None:
        with busy_cursor():
            path = sv.export_attachments_health(self._att_health_data)
        if ask(self, f"تم تصدير تقرير صيانة المرفقات (Excel) بنجاح:\n{path}\n\nهل تريد فتح الملف الآن؟"):
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    @safe
    def smart_relink_folder(self) -> None:
        from .database import BASE_DIR
        folder = QFileDialog.getExistingDirectory(self, "اختر مجلد المرفقات للبحث التلقائي عن الملفات المفقودة", str(BASE_DIR.parent))
        if not folder:
            return
        to_rel = self.relink_as_rel.isChecked()
        with busy_cursor():
            pre = sv.smart_relink_in_folder(folder, to_relative=to_rel, apply=False)
        if pre["broken_total"] == 0:
            info(self, "لا توجد مرفقات مفقودة حاليًا! كل المرفقات سليمة 👍")
            return
        if pre["matched"] == 0:
            info(self, f"تم فحص {pre['scanned_files']} ملف داخل المجلد ولم تُعثر على مطابقات مؤكدة للمرفقات المفقودة ({pre['broken_total']}).\n"
                       + (f"ملفات متكررة الاسم (تُركت للأمان): {pre['ambiguous']}" if pre["ambiguous"] else ""))
            return
        sample = "\n".join(f"• {dst}" for _src, dst in pre["sample"][:5])
        msg = (f"تم فحص {pre['scanned_files']} ملف داخل المجلد:\n"
               f"✅ تم العثور على مطابقة مؤكدة لـ {pre['matched']} مرفق مفقود (مع حسم الأسماء المتكررة بالمجلد الأب).\n"
               f"⚠ ملفات ما زالت متكررة الاسم (تُركت بدون تعديل للأمان): {pre['ambiguous']}\n"
               f"❌ لم يُعثر عليها بعد: {pre['not_found']}\n\n"
               f"أمثلة للملفات التي سيتم ربطها:\n{sample}\n\n"
               "سيتم حفظ نسخة احتياطية سريعة تلقائيًا ثم ربط الملفات المكتشفة. هل تريد المتابعة؟")
        if not ask(self, msg):
            return
        with busy_cursor():
            res = sv.smart_relink_in_folder(folder, to_relative=to_rel, apply=True)
        self._record_relink_backup(res.get("backup"))
        info(self, f"تم إصلاح وربط {res['matched']} مرفق مفقود بنجاح.\n"
                   f"النسخة الاحتياطية قبل التعديل:\n{res['backup']}")
        self.check_attachments_health()

    @safe
    def convert_to_relative(self) -> None:
        with busy_cursor():
            pre = sv.convert_attachments_to_relative(apply=False)
        if pre["matched"] == 0:
            info(self, "لا توجد مرفقات ذات مسار مطلق داخل مجلد البرنامج أو بجانبه تحتاج إلى تحويل.\n"
                       "إذا كانت المرفقات بمسار قديم مختلف، استخدم «تغيير مسار مجلد المرفقات» أو «بحث ذكي داخل مجلد».")
            return
        if not ask(self, f"تم العثور على {pre['matched']} مرفق بجانب/داخل مجلد البرنامج (منها {pre['exists_after']} موجود فعليًا).\n"
                         "سيتم تحويلها إلى مسارات نسبية (تعمل تلقائيًا عند نقل البرنامج ومجلد المرفقات معًا لأي سيرفر أو جهاز)، "
                         "مع حفظ نسخة احتياطية سريعة تلقائيًا قبل التنفيذ.\n\nهل تريد المتابعة؟"):
            return
        with busy_cursor():
            res = sv.convert_attachments_to_relative(apply=True)
        self._record_relink_backup(res.get("backup"))
        info(self, f"تم تحويل {res['matched']} مرفق إلى مسارات نسبية بنجاح.\n"
                   f"النسخة الاحتياطية قبل التعديل:\n{res['backup']}")
        self.check_attachments_health()

    def browse_new_prefix(self) -> None:
        from .database import BASE_DIR
        folder = QFileDialog.getExistingDirectory(self, "اختر مجلد المرفقات الجديد", str(BASE_DIR.parent))
        if folder:
            self.new_prefix.setText(folder)

    @safe
    def relink_prefix(self, apply: bool) -> None:
        old_p, new_p = self.old_prefix.text().strip(), self.new_prefix.text().strip()
        to_rel = self.relink_as_rel.isChecked()
        with busy_cursor():
            pre = sv.relink_attachments_prefix(old_p, new_p, to_relative=to_rel, apply=False)
        if pre["matched"] == 0:
            info(self, "لم يطابق أي مرفق بداية المسار القديم المكتوبة.\nاختر أحد «المسارات المكتشفة» أو انسخ المسار من الجدول.")
            return
        sample_lines = "\n".join(f"• {'✅' if ok else '❌'} {dst}" for _src, dst, ok in pre["sample"][:5])
        msg = (f"المرفقات المطابقة: {pre['matched']}\n"
               f"✅ موجود فعليًا في المسار الجديد: {pre['exists_after']}\n"
               f"❌ غير موجود في المسار الجديد: {pre['missing_after']}\n"
               + (f"\nأمثلة للمسارات بعد التعديل:\n{sample_lines}" if sample_lines else ""))
        if not apply:
            info(self, "معاينة التغيير (لم يُعدَّل شيء بعد):\n\n" + msg)
            return
        if not ask(self, msg + "\n\nسيتم حفظ نسخة احتياطية سريعة تلقائيًا ثم تطبيق التغيير على قاعدة البيانات.\nهل تريد المتابعة؟"):
            return
        with busy_cursor():
            res = sv.relink_attachments_prefix(old_p, new_p, to_relative=to_rel, apply=True)
        self._record_relink_backup(res.get("backup"))
        info(self, f"تم تحديث {res['matched']} مرفق بنجاح (موجود فعليًا: {res['exists_after']}).\n"
                   f"النسخة الاحتياطية قبل التعديل:\n{res['backup']}")
        self.check_attachments_health()

    def _cutover_opts(self) -> dict:
        until_d = None if self.cut_all_cb.isChecked() else self.cut_date.date().toPython()
        return {
            "until_date": until_d,
            "mark_seen": self.cut_seen_cb.isChecked(),
            "close_distributions": self.cut_dist_cb.isChecked(),
            "close_followup": self.cut_fu_cb.isChecked(),
            "clear_notifications": self.cut_notif_cb.isChecked(),
        }

    @safe
    def preview_cutover(self) -> None:
        opts = self._cutover_opts()
        if not any((opts["mark_seen"], opts["close_distributions"], opts["close_followup"], opts["clear_notifications"])):
            info(self, "اختر بندًا واحدًا على الأقل للمعاينة.")
            return
        with busy_cursor():
            p = sv.preview_baseline_cutover(**opts)
        scope_txt = "جميع السجلات الحالية حتى الآن" if not p["until_date"] else f"السجلات حتى تاريخ {p['until_date']}"
        total_fu = p["pending_tasks"] + p["pending_unassigned_responses"] + p["pending_unassigned_presentations"]
        summary = (
            f"نطاق المعاينة: {scope_txt}\n"
            f"• Seen by CO (القائد): {p['unseen_correspondence']} مكاتبة + {p['unseen_signals']} إشارة\n"
            f"• Seen لحسابات الضباط والمستخدمين: {p.get('officers_unseen_marks', 0)} سجل/حساب سينتقل من «الجديد» إلى «Seen»\n"
            f"• التوزيعات الإلكترونية المعلّقة: {p['pending_distributions']} توزيعة\n"
            f"• مركز المتابعة: {total_fu} بند ({p['pending_tasks']} مهمة عرض/رد + {p['pending_unassigned_responses']} رد غير مسند + {p['pending_unassigned_presentations']} عرض غير مسند)\n"
            f"• إشعارات المستخدمين: {p['users_notifications_cleared']} حساب"
        )
        self.cut_preview_lbl.setText(summary)
        self.cut_preview_lbl.setStyleSheet("color: #14284b; font-weight: bold;")

    @safe
    def run_cutover(self) -> None:
        opts = self._cutover_opts()
        if not any((opts["mark_seen"], opts["close_distributions"], opts["close_followup"], opts["clear_notifications"])):
            info(self, "اختر بندًا واحدًا على الأقل لتنفيذ التصفية.")
            return
        with busy_cursor():
            p = sv.preview_baseline_cutover(**opts)
        total_seen = p["unseen_correspondence"] + p["unseen_signals"] + p.get("officers_unseen_marks", 0)
        total_fu = p["pending_tasks"] + p["pending_unassigned_responses"] + p["pending_unassigned_presentations"]
        if total_seen == 0 and p["pending_distributions"] == 0 and total_fu == 0 and p["users_notifications_cleared"] == 0:
            info(self, "لا توجد أي سجلات قديمة مفتوحة ضمن الخيارات المحددة — كل شيء مُصفَّر بالفعل.")
            return
        scope_txt = "جميع السجلات الحالية حتى الآن" if not p["until_date"] else f"السجلات حتى تاريخ {p['until_date']}"
        confirm_msg = (
            f"سيتم تنفيذ تصفية بداية التشغيل الفعلي على ({scope_txt}):\n\n"
            f"• تعليم Seen by CO (للقائد): {p['unseen_correspondence']} مكاتبة و {p['unseen_signals']} إشارة\n"
            f"• نقل السجلات القديمة من «الجديد» إلى «Seen» لحسابات الضباط: {p.get('officers_unseen_marks', 0)} علامة\n"
            f"• تأكيد وإغلاق التوزيعات الإلكترونية: {p['pending_distributions']} توزيعة معلّقة\n"
            f"• إغلاق بنود مركز المتابعة: {total_fu} بند (عروض وردود ومهام معلّقة)\n"
            f"• تصفير الإشعارات القديمة لـ {p['users_notifications_cleared']} مستخدم\n\n"
            f"✔ لن يتم حذف أي مكاتبة أو إشارة أو مرفق — كل البيانات تبقى محفوظة للبحث.\n"
            f"🔒 سيتم حفظ نسخة احتياطية تلقائية لقاعدة البيانات قبل التنفيذ مباشرة.\n\n"
            f"هل أنت متأكد من تنفيذ التصفية الآن؟"
        )
        if not ask(self, confirm_msg):
            return
        with busy_cursor():
            res = sv.apply_baseline_cutover(**opts)
        fu_done = res["tasks_closed"] + res["responses_closed"] + res["presentations_unassigned_closed"]
        done_msg = (
            f"تمت تصفية السجلات القديمة بنجاح! 🎉\n\n"
            f"• Seen by CO (للقائد): {res['seen_correspondence']} مكاتبة + {res['seen_signals']} إشارة\n"
            f"• Seen لحسابات الضباط والمستخدمين: {res.get('officers_seen_added', 0)} علامة مضافة\n"
            f"• التوزيعات الإلكترونية المغلقة: {res['distributions_closed']}\n"
            f"• بنود مركز المتابعة المغلقة: {fu_done}\n"
            f"• إشعارات المستخدمين المُصفّرة: {res['users_notifications_cleared']} حساب\n\n"
            f"النسخة الاحتياطية المحفوظة قبل التصفية:\n{res['backup']}"
        )
        self.cut_preview_lbl.setText("✔ تمت تصفية السجلات القديمة بنجاح — جميع العدّادات القديمة أصبحت صفرًا.")
        self.cut_preview_lbl.setStyleSheet("color: #15803d; font-weight: bold;")
        info(self, done_msg)
        self.restored.emit()


class _IdleActivityFilter(QObject):
    """يرصد نشاط المستخدم (ماوس/لوحة مفاتيح) لتصفير عدّاد الخمول دون أي عبء على الأداء."""
    _EVENTS = (QEvent.Type.MouseButtonPress, QEvent.Type.KeyPress, QEvent.Type.Wheel, QEvent.Type.MouseMove)

    def __init__(self, parent: QObject, on_activity):
        super().__init__(parent)
        self._on_activity = on_activity
        self._last_ping = 0.0

    def eventFilter(self, _obj, event) -> bool:      # noqa: N802
        if event.type() in self._EVENTS:
            now = time.monotonic()
            if now - self._last_ping >= 1.0:
                self._last_ping = now
                self._on_activity()
        return False


class LockScreenDialog(QDialog):
    """شاشة قفل أنيقة لحماية البيانات عند الخمول أو القفل اليدوي (تفتح بكلمة مرور الحساب الحالي دون فقد الشاشة المفتوحة)."""
    SWITCH_USER = 2

    def __init__(self, parent=None, reason: str = "بسبب عدم النشاط"):
        super().__init__(parent)
        self.setWindowTitle("قفل الشاشة — " + BRAND_SHIP)
        self.setModal(True)
        self.setMinimumSize(460, 295)
        self.resize(470, 305)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowType.WindowCloseButtonHint & ~Qt.WindowType.WindowContextHelpButtonHint)
        me = security.current()
        who = f"{me.full_name} ({me.username})" if me and me.full_name else (me.username if me else "")

        root = QVBoxLayout(self); root.setContentsMargins(0, 0, 0, 0); root.setSpacing(0)
        hdr = QFrame()
        hdr.setObjectName("lockHdr")
        hdr.setStyleSheet("QFrame#lockHdr { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #0f2547, stop:1 #1e3a6d); "
                          "border-bottom: 3px solid #d4a017; }")
        hl = QVBoxLayout(hdr); hl.setContentsMargins(20, 16, 20, 14); hl.setSpacing(4)
        t1 = QLabel("🔒  تم قفل الشاشة لحماية البيانات")
        t1.setAlignment(Qt.AlignmentFlag.AlignCenter)
        t1.setStyleSheet("QLabel { color: #ffd27a; font-size: 16px; font-weight: bold; background: transparent; border: none; }")
        t2 = QLabel(f"{BRAND_SHIP}  •  {reason}")
        t2.setAlignment(Qt.AlignmentFlag.AlignCenter)
        t2.setStyleSheet("QLabel { color: #cbd5e1; font-size: 12px; background: transparent; border: none; }")
        hl.addWidget(t1); hl.addWidget(t2)
        root.addWidget(hdr)

        body = QWidget(); bl = QVBoxLayout(body); bl.setContentsMargins(22, 16, 22, 18); bl.setSpacing(10)
        user_lbl = QLabel(f"👤  الحساب الحالي:  {who}")
        user_lbl.setWordWrap(True)
        user_lbl.setStyleSheet("QLabel { font-weight: bold; color: #0f2547; font-size: 13px; border: none; background: transparent; }")
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw.setPlaceholderText("أدخل كلمة المرور لفتح الشاشة...")
        self.pw.setMinimumHeight(36)
        self.pw.returnPressed.connect(self._unlock)
        self.err = QLabel("")
        self.err.setStyleSheet("QLabel { color: #b91c1c; font-weight: bold; font-size: 12px; }")
        self.err.setVisible(False)
        btn_open = make_button("🔓  فتح الشاشة", self._unlock, "primary")
        btn_open.setMinimumHeight(36)
        btn_switch = make_button("تبديل المستخدم / تسجيل الخروج", self._switch_user, "gray")
        bl.addWidget(user_lbl)
        bl.addWidget(self.pw)
        bl.addWidget(self.err)
        bl.addWidget(btn_open)
        bl.addWidget(btn_switch)
        root.addWidget(body)
        self.pw.setFocus()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            event.ignore()
            return
        super().keyPressEvent(event)

    def reject(self) -> None:
        # لا يُغلق القفل إلا بكلمة المرور الصحيحة أو تبديل المستخدم
        return

    def _unlock(self) -> None:
        if sv.verify_current_password(self.pw.text()):
            self.accept()
            return
        self.err.setText("كلمة المرور غير صحيحة. حاول مرة أخرى.")
        self.err.setVisible(True)
        self.pw.clear()
        self.pw.setFocus()

    def _switch_user(self) -> None:
        self.done(self.SWITCH_USER)


# ---------------------------------------------------------------- النافذة الرئيسية
class MainWindow(QMainWindow):
    _backup_done = Signal()
    _badges_ready = Signal(dict, list)

    def __init__(self):
        super().__init__()
        from .ui_admin import AuditPage, ChangePasswordDialog, UsersPage
        from .ui_dashboard import DashboardPage, NotificationsPage, PendingPage

        self._password_dialog = ChangePasswordDialog
        user = security.current()
        self.setWindowTitle(f"{BRAND_TITLE} — {BRAND_SHIP}   |   المستخدم: {user.full_name or user.username}")
        self.setWindowIcon(app_icon())
        screen = QApplication.primaryScreen()
        avail = screen.availableGeometry() if screen is not None else None            # لا تتجاوز النافذة شاشة اللاب توب
        self.resize(min(1250, avail.width() - 20) if avail else 1250, min(740, avail.height() - 40) if avail else 740)
        self.setMinimumSize(780, 500)

        self.home = DashboardPage()
        self._page_factories: dict[str, object] = {}
        self._built_pages: dict[str, QWidget] = {"لوحة المعلومات": self.home}
        self._page_sigs: dict[str, tuple] = {}
        self._nav_gen: int = 0

        def _make_list(kind: str):
            p = ListPage(kind)
            p.changed.connect(self._update_badges)
            return p

        def _make_pending():
            p = PendingPage()
            p.changed.connect(self.refresh_all)
            p.open_distribution.connect(self.open_distribution_view)
            return p

        def _make_notify():
            p = NotificationsPage()
            p.unread_changed.connect(self._update_badges)
            return p

        def _make_visits():
            from .ui_visits import VisitsPage
            return VisitsPage()

        def _make_voyages():
            from .ui_voyages import VoyagesPage
            return VoyagesPage()

        def _make_dist():
            from .ui_distribution import ElectronicDistributionsPage
            return ElectronicDistributionsPage()

        def _make_bundle():
            from .ui_bundle import BundleExportPage
            return BundleExportPage()

        def _make_backup():
            p = BackupPage()
            p.restored.connect(self.after_restore)
            p.saved.connect(lambda: self._update_backup_note())
            return p

        # ترتيب القائمة الجانبية: لوحة المعلومات، مركز المتابعة، التوزيعات الإلكترونية، المكاتبات، الإشارات، الزيارات، طلعات الإبحار، الإشعارات،
        # استخراج ونسخ ملفاتي (متاحة لكل الحسابات)، ثم (حسب الصلاحية) إدارة القوائم، النسخ الاحتياطي، المستخدمون، سجل الأحداث
        specs: list[tuple[str, object]] = [
            ("لوحة المعلومات", None),
            ("مركز المتابعة", _make_pending),
            ("التوزيعات الإلكترونية", _make_dist),
            ("المكاتبات والبحث", lambda: _make_list("correspondence")),
            ("الإشارات والبحث", lambda: _make_list("signal")),
            ("الزيارات", _make_visits),
            ("طلعات الإبحار", _make_voyages),
            ("الإشعارات", _make_notify),
            ("استخراج ونسخ ملفاتي", _make_bundle),
        ]
        if security.can("manage_lists"):
            specs.append(("إدارة القوائم", ListsPage))
        if security.can("backup"):
            specs.append(("النسخ الاحتياطي", _make_backup))
        if security.can("manage_users"):
            specs.append(("المستخدمون", UsersPage))
        if security.can("view_audit"):
            specs.append(("سجل الأحداث", AuditPage))

        self.pages: list[tuple[str, QWidget]] = []
        for name, factory in specs:
            if name in self._built_pages:
                self.pages.append((name, self._built_pages[name]))
            else:
                self._page_factories[name] = factory
                self.pages.append((name, QWidget()))

        self.sidebar = QListWidget(); self.sidebar.setObjectName("sidebar")
        icons = {"لوحة المعلومات": "📊", "المكاتبات والبحث": "📨", "الإشارات والبحث": "📡", "مركز المتابعة": "✅",
                 "إدارة القوائم": "🗂", "النسخ الاحتياطي": "💾", "المستخدمون": "👥", "سجل الأحداث": "🧾", "الإشعارات": "🔔",
                 "استخراج ونسخ ملفاتي": "📦", "الزيارات": "🏢", "طلعات الإبحار": "⚓", "التوزيعات الإلكترونية": "📬"}
        self.icons = icons
        self.sidebar.addItems([f"{icons.get(name, '•')}   {name}" for name, _page in self.pages])
        title = QWidget(); title.setObjectName("brandBox")
        tl = QVBoxLayout(title); tl.setContentsMargins(10, 10, 10, 8); tl.setSpacing(2)
        logo = logo_label(72)                                   # شعار متوازن لا يدفع القائمة للأسفل
        if logo:
            tl.addWidget(logo, 0, Qt.AlignmentFlag.AlignHCenter)
        tl.addWidget(brand_header(0, 14, light=True, show_ship=False))
        who = QLabel(f"👤  {user.full_name or user.username}\n{security.ROLES.get(user.role, user.role)}")
        who.setAlignment(Qt.AlignmentFlag.AlignCenter)
        who.setStyleSheet("color: #ffd27a; font-weight: bold; font-size: 12px; padding: 5px 6px; background: #0b1730;")
        side = QWidget(); side.setObjectName("sidebarBox"); side.setFixedWidth(230)
        sl = QVBoxLayout(side); sl.setContentsMargins(0, 0, 0, 0); sl.setSpacing(0)
        # زر الطي يطفو في زاوية الهيدر عند التوسيع (بلا ترحيل للأسفل)، ويظهر في شريط علوي مدمج فقط عند الطي
        self._side_collapsed_top = QWidget(); self._side_collapsed_top.setObjectName("brandBox")
        self._side_collapsed_top.setFixedHeight(44)
        self._side_collapsed_top.setVisible(False)
        self.btn_sidebar_toggle = make_button("☰", self.toggle_sidebar, "side")
        self.btn_sidebar_toggle.setFixedSize(32, 30)
        self.btn_sidebar_toggle.setStyleSheet(
            "QPushButton { background: rgba(255,255,255,0.10); color: #e2e8f0; border: 1px solid rgba(255,255,255,0.18); "
            "border-radius: 8px; padding: 0; font-size: 15px; }"
            "QPushButton:hover { background: rgba(255,255,255,0.20); }"
        )
        self.btn_sidebar_toggle.setToolTip("طي / توسيع القائمة الجانبية")
        self.btn_sidebar_toggle.setParent(side)
        sl.addWidget(self._side_collapsed_top); sl.addWidget(title); sl.addWidget(self.sidebar, 1); sl.addWidget(who)
        credit = QLabel(f"{DEVELOPER}\n{COPYRIGHT}"); credit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        credit.setWordWrap(True)
        credit.setStyleSheet("color: #9fb2d3; font-size: 10px; padding: 4px 4px; background: #0b1730;")
        bottom = QVBoxLayout(); bottom.setContentsMargins(8, 6, 8, 6); bottom.setSpacing(5)
        self.backup_note = make_button("", self.goto_backup, "side")
        self.backup_note.setVisible(False)
        self._btn_pw = make_button("تغيير كلمة المرور", self.change_password, "side")
        self._btn_logout = make_button("تسجيل الخروج", self.logout, "sideLogout")
        bottom.addWidget(self.backup_note)
        bottom.addWidget(self._btn_pw)
        bottom.addWidget(self._btn_logout)
        bottom.addWidget(credit)
        sl.addLayout(bottom)
        self._side_box, self._side_title, self._side_who, self._side_credit = side, title, who, credit
        self._side_counts: dict[str, int] = {}
        self._sidebar_collapsed = bool(_state_get("layout", "sidebar_collapsed", False))

        self.stack = QStackedWidget()
        for _name, page in self.pages:
            self.stack.addWidget(page)
        self.sidebar.currentRowChanged.connect(self.change_page)
        self.home.open_module.connect(lambda k: self.goto_page("المكاتبات والبحث" if k == "correspondence" else "الإشارات والبحث"))
        self.home.open_visits.connect(self.open_visits_view)
        self.home.open_dist_pending.connect(self.open_distributions_pending)
        self.home.open_voyages.connect(self.open_voyages_view)

        # شريط علوي: اسم المستخدم الحالي ودوره + جرس الإشعارات
        topbar = QFrame(); topbar.setObjectName("topbar")
        topbar.setStyleSheet("QFrame#topbar { background: #ffffff; border-bottom: 1px solid #e2e8f0; }")
        # الصف الأول (يمين ← يسار): بطاقة الحساب، الشخص، الفرع، الأعمال الإضافية (Chips)، [تنبيه الارتباط]، الإشعارات. الصف الثاني: نطاق العرض في المنتصف.
        # النصوص الطويلة تُقتطع بتلميح بدل أن تتداخل؛ وتعدد الأعمال الإضافية لا يزيد الارتفاع (AccountStrip).
        from .ui_account_bar import AccountStrip
        tb = QVBoxLayout(topbar); tb.setContentsMargins(14, 6, 14, 6); tb.setSpacing(4)
        self.account_strip = AccountStrip()
        self.account_chip = self.account_strip.account                              # بطاقة الحساب (للتوافق مع الاختبارات)
        self.account_warn = make_button("⚠ ارتباط الحساب يحتاج مراجعة", self.show_account_warnings, "gray")
        self.account_warn.setStyleSheet(
            "QPushButton { background: #fffbeb; color: #b45309; border: 1px solid #fcd34d; "
            "border-radius: 10px; padding: 4px 12px; font-weight: bold; font-size: 12px; }"
            "QPushButton:hover { background: #fef3c7; }"
        )
        self.account_warn.setVisible(False)
        self.account_warnings: list[str] = []
        self.btn_theme_top = make_button("🌙", self._toggle_theme, "gray")
        self.btn_theme_top.setToolTip("الوضع الحالي: نهاري — اضغط للتحويل إلى الوضع الليلي (Night Mode)")
        self.btn_theme_top.setFixedSize(36, 32)
        self.btn_online = make_button("🟢 1", self._show_online_popup, "gray")
        self.btn_online.setToolTip("الحسابات المتصلة الآن على البرنامج (اضغط أو قف للعرض)")
        self.btn_online.setFixedHeight(32)
        self.btn_online.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.btn_online.setStyleSheet(
            "QPushButton { background: #ecfdf5; color: #065f46; border: 1px solid #6ee7b7; "
            "border-radius: 8px; padding: 2px 8px; font-weight: bold; font-size: 12px; }"
            "QPushButton:hover { background: #d1fae5; }"
        )
        self.btn_refresh_top = make_button("🔄  تحديث", self.refresh_all, "gray")
        self.btn_refresh_top.setToolTip("تحديث بيانات الصفحة الحالية والإشعارات والعدّادات (F5)")
        self.btn_refresh_top.setFixedHeight(32); self.btn_refresh_top.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.btn_lock_top = make_button("🔒", lambda: self.lock_screen("قفل يدوي"), "gray")
        self.btn_lock_top.setToolTip("قفل الشاشة فورًا لحماية البيانات (Ctrl+L)")
        self.btn_lock_top.setFixedSize(36, 32)
        self.bell = make_button("🔔  الإشعارات", self.goto_notifications, "gray")
        self.bell.setToolTip("المكاتبات والإشارات الجديدة والردود التي تمت")
        from .ui_scope import ScopeToggle, follow_scope
        self.scope = ScopeToggle()                       # زر نطاق العرض الوحيد: ظاهر في كل الشاشات وتتبعه كل الصفحات (follow_scope)
        self._badge_generate = True
        self._badge_timer = QTimer(self); self._badge_timer.setSingleShot(True); self._badge_timer.setInterval(120)
        self._badge_timer.timeout.connect(self._run_scheduled_badges)
        follow_scope(self, lambda _m: self._schedule_badges(generate=False))
        self.bell.setFixedHeight(32); self.bell.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        row1 = QHBoxLayout(); row1.setSpacing(6)
        row1.addWidget(self.account_strip, 1); row1.addWidget(self.account_warn); row1.addWidget(self.btn_online); row1.addWidget(self.btn_theme_top); row1.addWidget(self.btn_refresh_top); row1.addWidget(self.btn_lock_top); row1.addWidget(self.bell)
        for _top_btn in (self.account_warn, self.btn_online, self.btn_theme_top, self.btn_refresh_top, self.btn_lock_top, self.bell):
            row1.setAlignment(_top_btn, Qt.AlignmentFlag.AlignTop)
        scope_box = QFrame(); scope_box.setObjectName("scopeBox")                    # بدون إطار مزدوج حول SegmentBar
        scope_box.setStyleSheet("QFrame#scopeBox { background: transparent; border: none; }")
        sb = QHBoxLayout(scope_box); sb.setContentsMargins(0, 2, 0, 0); sb.addWidget(self.scope)
        row2 = QHBoxLayout(); row2.addStretch(1); row2.addWidget(scope_box); row2.addStretch(1)
        tb.addLayout(row1); tb.addLayout(row2)
        self._update_account_bar()
        right = QWidget(); rl = QVBoxLayout(right); rl.setContentsMargins(0, 0, 0, 0); rl.setSpacing(0)
        rl.addWidget(topbar); rl.addWidget(self.stack, 1)
        central = QWidget(); row = QHBoxLayout(central); row.setContentsMargins(0, 0, 0, 0); row.setSpacing(0)
        row.addWidget(side); row.addWidget(right, 1)
        self.setCentralWidget(central)
        self._backup_done.connect(self._update_backup_note, Qt.ConnectionType.QueuedConnection)
        self._badges_busy = False
        self._badges_rerun: bool | None = None
        self._ping_busy = False
        self._badges_ready.connect(self._apply_badges_result, Qt.ConnectionType.QueuedConnection)

        QShortcut(QKeySequence("Ctrl+N"), self, activated=lambda: self.current_list().add_item())
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self.focus_search)
        QShortcut(QKeySequence("Ctrl+E"), self, activated=lambda: self.current_list().export())
        QShortcut(QKeySequence("F5"), self, activated=self.refresh_all)
        QShortcut(QKeySequence("Ctrl+L"), self, activated=lambda: self.lock_screen("قفل يدوي"))

        self.sidebar.setCurrentRow(0)
        self._apply_sidebar_state()
        self._start_background_services()
        from . import theme
        _dark_init = theme.load_saved_theme()
        theme.apply_to_window(self, _dark_init)
        self._sync_theme_button(_dark_init)

    def _ensure_index(self, index: int) -> QWidget:
        """يبني الصفحة الكسولة عند أول فتح أو وصول لها ويستبدلها مكان الـ placeholder في QStackedWidget."""
        name, widget = self.pages[index]
        if name in self._built_pages:
            return self._built_pages[name]
        factory = self._page_factories.pop(name, None)
        if factory is None:
            return widget
        real = factory()
        from . import theme
        theme.apply_scoped_style(real, theme.is_dark())
        self._built_pages[name] = real
        self.pages[index] = (name, real)
        cur = self.stack.currentIndex()
        self.stack.removeWidget(widget)
        widget.deleteLater()
        self.stack.insertWidget(index, real)
        if cur == index:
            self.stack.setCurrentIndex(index)
        return real

    def _ensure_page(self, name: str) -> QWidget | None:
        for i, (n, _w) in enumerate(self.pages):
            if n == name:
                return self._ensure_index(i)
        return None

    @property
    def list_page(self):
        return self._ensure_page("المكاتبات والبحث")

    @property
    def signals_page(self):
        return self._ensure_page("الإشارات والبحث")

    @property
    def pending_page(self):
        return self._ensure_page("مركز المتابعة")

    @property
    def notify_page(self):
        return self._ensure_page("الإشعارات")

    @property
    def visits_page(self):
        return self._ensure_page("الزيارات")

    @property
    def voyages_page(self):
        return self._ensure_page("طلعات الإبحار")

    @property
    def distributions_page(self):
        return self._ensure_page("التوزيعات الإلكترونية")

    @property
    def lists_page(self):
        return self._ensure_page("إدارة القوائم")

    @property
    def backup_page(self):
        return self._ensure_page("النسخ الاحتياطي")

    def toggle_sidebar(self) -> None:
        """طي أو توسيع القائمة الجانبية وحفظ اختيار المستخدم."""
        self._sidebar_collapsed = not self._sidebar_collapsed
        _state_set("layout", "sidebar_collapsed", self._sidebar_collapsed)
        self._apply_sidebar_state()

    def _apply_sidebar_state(self) -> None:
        collapsed = self._sidebar_collapsed
        w = 64 if collapsed else 230
        self._side_box.setFixedWidth(w)
        self._side_collapsed_top.setVisible(collapsed)
        self._side_title.setVisible(not collapsed)
        self._side_who.setVisible(not collapsed)
        self._side_credit.setVisible(not collapsed)
        self._btn_pw.setText("🔑" if collapsed else "تغيير كلمة المرور")
        self._btn_pw.setToolTip("تغيير كلمة المرور")
        self._btn_logout.setText("⏻" if collapsed else "تسجيل الخروج")
        self._btn_logout.setToolTip("تسجيل الخروج")
        # موضع زر الطي: في منتصف الشريط عند الطي، وفي الزاوية العلوية بجانب الشعار عند التوسيع بدون دفع العناصر للأسفل
        self.btn_sidebar_toggle.move((w - self.btn_sidebar_toggle.width()) // 2 if collapsed else w - self.btn_sidebar_toggle.width() - 8, 8)
        self.btn_sidebar_toggle.raise_()
        self._render_sidebar_items()

    def _render_sidebar_items(self) -> None:
        collapsed = self._sidebar_collapsed
        for i, (name, _p) in enumerate(self.pages):
            n = self._side_counts.get(name, 0)
            ico = self.icons.get(name, "•")
            item = self.sidebar.item(i)
            item.setToolTip(f"{name} ({n})" if n else name)
            if collapsed:
                item.setText(f"{ico}•" if n else ico)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            else:
                item.setText(f"{ico}   {name}" + (f"   🔴 {n}" if n else ""))
                # نعيد المحاذاة الافتراضية للنظام (RTL للعربي تلقائيًا، بدون إجبار AlignRight اللي بيعكسها Qt في RTL)
                item.setData(Qt.ItemDataRole.TextAlignmentRole, None)

    # ------------------------------------------------------------ جلسات وتحديث تلقائي ونسخ احتياطي
    def _start_background_services(self) -> None:
        """يسجّل جلسة هذا المستخدم (لمعرفة المتصلين)، ويحدّث البيانات كل 45 ثانية، وينبّه لو لا توجد نسخة احتياطية حديثة."""
        try:
            sv.session_start()
        except Exception:
            log.exception("تعذّر تسجيل الجلسة")
        self._last_activity = time.monotonic()
        self._idle_timed_out = False
        app_inst = QApplication.instance()
        if app_inst is not None:
            self._idle_filter = _IdleActivityFilter(self, self._mark_activity)
            app_inst.installEventFilter(self._idle_filter)
        else:
            self._idle_filter = None
        is_net = sv.storage_info()["network"]
        self.ping_timer = QTimer(self); self.ping_timer.setInterval(120_000 if is_net else 60_000)
        self.ping_timer.timeout.connect(self._ping)
        self.ping_timer.start()
        self.refresh_timer = QTimer(self); self.refresh_timer.setInterval(90_000 if is_net else 60_000)
        self.refresh_timer.timeout.connect(self.auto_refresh)
        self.refresh_timer.start()
        from . import database as _db
        self._last_db_sig = _db.db_signature()
        self._last_notif_sig = self._last_db_sig
        self.notif_timer = QTimer(self); self.notif_timer.setInterval(15_000 if is_net else 8_000)
        self.notif_timer.timeout.connect(self._poll_notifications_silent)
        self.notif_timer.start()
        self._locked = False
        QTimer.singleShot(500, self, self._run_startup_backups)
        self._update_backup_note()
        QTimer.singleShot(120, self, self._update_badges)
        if sv.storage_info()["network"]:
            QTimer.singleShot(800, self, lambda: info(self, "ملاحظة: مجلد البيانات على مسار شبكة، فتم تفعيل «الوضع الآمن للمشاركة» "
                                                            "(قفل بالدور بين الأجهزة) ليعمل أكثر من جهاز بأمان، لكنه أبطأ قليلًا.\n"
                                                            "الأسرع والأفضل تشغيل البرنامج على السيرفر نفسه عبر Remote Desktop."))

    @staticmethod
    def _idle_timeout_seconds() -> int:
        mins = sv.get_idle_lock_minutes()
        return mins * 60 if mins > 0 else 0

    def _mark_activity(self) -> None:
        if not getattr(self, "_locked", False):
            self._last_activity = time.monotonic()

    def lock_screen(self, reason: str = "قفل يدوي") -> None:
        """قفل الشاشة بطبقة تغطية كاملة (دون إخفاء centralWidget حتى لا يتشوه التخطيط أو تتكرر القائمة الجانبية) وتوسيط نافذة كلمة المرور."""
        if getattr(self, "_locked", False) or self._idle_timed_out:
            return
        self._locked = True
        overlay = QFrame(self)
        overlay.setObjectName("lockOverlay")
        overlay.setStyleSheet("QFrame#lockOverlay { background: #0b1220; border: none; }")
        overlay.setGeometry(self.rect())
        overlay.raise_()
        overlay.show()
        try:
            dlg = LockScreenDialog(self, reason=reason)
            dlg.adjustSize()
            if self.isVisible() and not self.isMinimized():
                center = self.frameGeometry().center()
            else:
                scr = QApplication.primaryScreen()
                center = scr.availableGeometry().center() if scr else self.rect().center()
            dlg.move(center.x() - dlg.width() // 2, center.y() - dlg.height() // 2)
            res = dlg.exec()
        finally:
            overlay.hide()
            overlay.setParent(None)
            overlay.deleteLater()
            self._locked = False
        if res == LockScreenDialog.SWITCH_USER:
            self._idle_timed_out = True
            for timer in (getattr(self, "ping_timer", None), getattr(self, "refresh_timer", None), getattr(self, "notif_timer", None)):
                if timer is not None:
                    timer.stop()
            self._end_session()
            sv.logout()
            QApplication.exit(RESTART_CODE)
            return
        cw = self.centralWidget()
        if cw is not None:
            cw.updateGeometry()
            cw.update()
        self.update()
        self._last_activity = time.monotonic()

    def _check_idle_timeout(self) -> bool:
        """قفل الشاشة تلقائيًا عند انتهاء مهلة الخمول (الافتراضي 15 دقيقة، قابل للتعديل من النسخ الاحتياطي)."""
        if self._idle_timed_out or getattr(self, "_locked", False):
            return True
        limit = self._idle_timeout_seconds()
        if limit <= 0:
            return False
        if time.monotonic() - self._last_activity <= limit:
            return False
        self.lock_screen("بسبب عدم النشاط")
        return self._idle_timed_out

    def _run_startup_backups(self) -> None:
        """تشغيل النسخ اليومي التلقائي الصامت (لأي مستخدم عند أول فتح يوميًا) والأسبوعي (لمن له صلاحية) في خيط خلفي."""
        can_weekly = security.can("backup")
        def _worker() -> None:
            try:
                sv.auto_backup(silent_any_user=True)
            except Exception:
                log.exception("تعذّر أخذ النسخة اليومية التلقائية")
            if can_weekly:
                try:
                    sv.weekly_backup()
                except Exception:
                    log.exception("تعذّر أخذ النسخة الأسبوعية التلقائية")
            try:
                self._backup_done.emit()
            except RuntimeError:
                pass
        threading.Thread(target=_worker, name="startup-backup", daemon=True).start()

    def _ping(self) -> None:
        if self._check_idle_timeout():
            return
        if self._ping_busy:
            return
        self._ping_busy = True

        def _worker() -> None:
            try:
                sv.session_ping()
            except Exception:
                log.exception("تعذّر تحديث الجلسة")
            finally:
                self._ping_busy = False

        threading.Thread(target=_worker, name="session-ping", daemon=True).start()

    def _update_backup_note(self) -> None:
        if not security.can("backup"):
            return
        days = sv.backup_status()["days_since_export"]
        if days is None or days >= 7:
            self.backup_note.setText("⚠ لا توجد نسخة احتياطية حديثة — اضغط للحفظ" if days is None
                                     else f"⚠ آخر نسخة منذ {days} يوم — اضغط للحفظ")
            self.backup_note.setVisible(True)
        else:
            self.backup_note.setVisible(False)

    def _schedule_badges(self, generate: bool = False) -> None:
        if generate:
            self._badge_generate = True
        self._badge_timer.start()

    def _run_scheduled_badges(self) -> None:
        gen = self._badge_generate
        self._badge_generate = False
        self._update_badges(generate=gen)

    def _update_badges(self, generate: bool = True) -> None:
        """حساب أعداد «الجديد» والمتأخرات والإشعارات والمتصلين في خيط خلفي حتى لا يتجمّد البرنامج أبدًا على السيرفر المشترك."""
        if self._badges_busy:
            self._badges_rerun = bool(self._badges_rerun or generate)
            return
        self._badges_busy = True
        tracks_unseen = _tracks_unseen()

        def _worker() -> None:
            try:
                if generate:
                    try:
                        from . import visits
                        from . import voyages
                        with perf.measure("توليد تنبيهات الزيارات والطلعات"):
                            visits.generate_notices()              # تنبيهات الزيارات (اقتراب الموعد / حلوله / بلا تقرير) باسم «النظام»
                            voyages.generate_notices()             # تنبيهات الطلعات (قريبة / تحتاج استكمال)
                    except Exception:
                        log.exception("تعذّر توليد تنبيهات الزيارات")
                counts: dict[str, int] = {}
                if tracks_unseen:
                    with perf.measure("عدّاد الجديد (Seen)"):
                        counts["المكاتبات والبحث"] = reports.seen_counts(reports.Filters(scoped=True), "correspondence")["unseen"]
                        counts["الإشارات والبحث"] = reports.seen_counts(reports.Filters(scoped=True), "signal")["unseen"]
                with perf.measure("عدّاد التوزيعات المتأخرة"):
                    from . import distribution
                    counts["التوزيعات الإلكترونية"] = distribution.late_count()
                with perf.measure("عدّاد متأخرات مركز المتابعة"):
                    from . import dist_notes as _dn, distribution as _dist, visits as _vs, voyages as _vo
                    _open_items, _done_items = reports.follow_up(reports.Filters(scoped=True), honor_view_as=False)
                    _n_records = len({(i["kind"], i["record_id"]) for i in _open_items})
                    _n_visits = sum(1 for v in _vs.in_view_scope(_vs.list_visits(), honor_view_as=False)
                                    if v["state"]["key"] == _vs.NEEDS_REPORT)
                    _n_voyages = sum(1 for d in _vo.in_view_scope(_vo.list_voyages(with_links=False), honor_view_as=False)
                                     if _vo.needs_followup(d))
                    _n_dist = len(_dist.group_followup(_dist.pending_followup(honor_view_as=False)))
                    _n_notes = _dn.followup_notes(status="pending", honor_view_as=False)["counts"].get("pending", 0)
                    counts["مركز المتابعة"] = _n_records + _n_visits + _n_voyages + _n_dist + _n_notes
                with perf.measure("عدّاد الإشعارات"):
                    counts["الإشعارات"] = sv.notification_count()
                try:
                    sessions = sv.active_sessions_details()
                except Exception:
                    sessions = []
                try:
                    self._badges_ready.emit(counts, sessions)
                except RuntimeError:
                    pass
            except Exception:
                log.exception("تعذّر تحديث العدادات")
            finally:
                self._badges_busy = False

        threading.Thread(target=_worker, name="update-badges", daemon=True).start()

    def _apply_badges_result(self, counts: dict, sessions: list) -> None:
        self._side_counts = counts
        self._render_sidebar_items()
        n = counts.get("الإشعارات", 0)
        self.bell.setText(f"🔔  الإشعارات" + (f"  ({n})" if n else ""))
        self._render_online_indicator(sessions)
        if self._badges_rerun is not None:
            gen = self._badges_rerun
            self._badges_rerun = None
            self._update_badges(generate=gen)

    def _render_online_indicator(self, sessions: list[dict]) -> list[dict]:
        cnt = len(sessions)
        self.btn_online.setText(f"🟢 {cnt}")
        if sessions:
            lines = ["المتصلون الآن على البرنامج:"]
            for s in sessions:
                br = f" — {s['branch']}" if s["branch"] else ""
                me_tag = " (أنت)" if s["is_me"] else ""
                host = f" [{s['host']}]" if s["host"] else ""
                lines.append(f"• {s['full_name']}{br}{me_tag}{host}")
            self.btn_online.setToolTip("\n".join(lines))
        else:
            self.btn_online.setToolTip("لا يوجد متصلون حاليًا")
        return sessions

    def _update_online_indicator(self) -> list[dict]:
        """تحديث عدّاد وتلميح «المتصلون الآن» فوق الشاشة بجانب زر التحديث والقفل."""
        try:
            sessions = sv.active_sessions_details()
        except Exception:
            sessions = []
        return self._render_online_indicator(sessions)

    def _sync_theme_button(self, dark: bool) -> None:
        self.btn_theme_top.setText("☀️" if dark else "🌙")
        self.btn_theme_top.setToolTip(
            "الوضع الحالي: ليلي (Night Mode) — اضغط للتحويل إلى الوضع النهاري"
            if dark else
            "الوضع الحالي: نهاري — اضغط للتحويل إلى الوضع الليلي (Night Mode)"
        )

    @safe
    def _toggle_theme(self) -> None:
        from . import theme
        dark = theme.set_dark_mode(not theme.is_dark())
        self._sync_theme_button(dark)
        toast(self, "تم تفعيل الوضع الليلي (Night Mode)" if dark else "تم التبديل إلى الوضع النهاري", "info")

    @safe
    def _show_online_popup(self) -> None:
        """عرض قائمة مختصرة بالحسابات المتصلة الآن عند الضغط على زر «المتصلون»."""
        from . import theme
        sessions = self._update_online_indicator()
        menu = QMenu(self)
        if theme.is_dark():
            menu.setStyleSheet(
                "QMenu { background: #131d31; border: 1px solid #334155; border-radius: 8px; padding: 6px; font-size: 13px; }"
                "QMenu::item { padding: 6px 14px; color: #f1f5f9; }"
                "QMenu::item:disabled { color: #6ee7b7; font-weight: bold; }"
            )
        else:
            menu.setStyleSheet(
                "QMenu { background: #ffffff; border: 1px solid #cbd5e1; border-radius: 8px; padding: 6px; font-size: 13px; }"
                "QMenu::item { padding: 6px 14px; color: #0f172a; }"
                "QMenu::item:disabled { color: #065f46; font-weight: bold; }"
            )
        hdr = menu.addAction(f"🟢  المتصلون الآن ({len(sessions)})")
        hdr.setEnabled(False)
        menu.addSeparator()
        if not sessions:
            empty = menu.addAction("لا يوجد متصلون حاليًا")
            empty.setEnabled(False)
        else:
            for s in sessions:
                br = f"  ({s['branch']})" if s["branch"] else ""
                me_tag = "  • أنت" if s["is_me"] else ""
                host = f"  [{s['host']}]" if s["host"] else ""
                act = menu.addAction(f"👤  {s['full_name']}{br}{me_tag}{host}")
                act.setEnabled(False)
        menu.exec(self.btn_online.mapToGlobal(self.btn_online.rect().bottomRight()))

    def open_visits_view(self, target: str) -> None:
        """من مؤشر في لوحة المعلومات: قائمة الزيارات المرتبطة به (تبويب) أو زيارة بعينها (visit:<id>)."""
        if target.startswith("visit:"):
            self.open_visit(int(target.split(":", 1)[1]))
            return
        for i, (name, _page) in enumerate(self.pages):
            if name == "الزيارات":
                page = self._ensure_index(i)
                self.sidebar.setCurrentRow(i)
                page.show_segment(target)

    def open_voyages_view(self, target: str) -> None:
        """من مؤشر في لوحة المعلومات: إحصاءات الطلعات (stats) أو قائمة الطلعات بحالة معيّنة."""
        for i, (name, _page) in enumerate(self.pages):
            if name == "طلعات الإبحار":
                page = self._ensure_index(i)
                self.sidebar.setCurrentRow(i)
                page.show_target(target)

    def open_visit(self, visit_id: int) -> None:
        """يفتح صفحة الزيارات مع إبراز زيارة معيّنة وسجلاتها (من الإشعارات أو مركز المتابعة)."""
        for i, (name, _page) in enumerate(self.pages):
            if name == "الزيارات":
                page = self._ensure_index(i)
                self.sidebar.setCurrentRow(i)
                page.show_visit(visit_id)

    def open_distribution_view(self, kind: str, number: str) -> None:
        """من مركز المتابعة إلى «التوزيعات الإلكترونية» على السجل نفسه (بحسب رقمه ونوعه، وكل الحالات)."""
        self.goto_page("التوزيعات الإلكترونية")
        self.distributions_page.show_record(kind, number)

    def open_distributions_pending(self) -> None:
        """من بطاقة «توزيعات إلكترونية متأخرة» في لوحة المعلومات: صفحة التوزيعات بمرشّح غير المؤكَّد."""
        self.goto_page("التوزيعات الإلكترونية")
        self.distributions_page.bar.set_value("pending")

    def goto_page(self, name: str) -> None:
        """يفتح صفحة بالاسم (لا بالرقم) كي لا يتأثر بترتيب القائمة الجانبية."""
        for i, (n, _p) in enumerate(self.pages):
            if n == name:
                self._ensure_index(i)
                self.sidebar.setCurrentRow(i)

    def goto_notifications(self) -> None:
        for i, (name, _p) in enumerate(self.pages):
            if name == "الإشعارات":
                self._ensure_index(i)
                self.sidebar.setCurrentRow(i)

    def goto_backup(self) -> None:
        for i, (name, _p) in enumerate(self.pages):
            if name == "النسخ الاحتياطي":
                self._ensure_index(i)
                self.sidebar.setCurrentRow(i)

    def auto_refresh(self) -> None:
        """تحديث الصفحة المفتوحة تلقائيًا لرؤية ما غيّره الآخرون فقط عندما تتغير قاعدة البيانات فعليًا (بلا حمل فارغ على السيرفر)."""
        if QApplication.activeModalWidget() is not None or not self.isActiveWindow():
            return
        from . import database as _db
        sig = _db.db_signature()
        if sig == getattr(self, "_last_db_sig", None):
            return
        self._last_db_sig = sig
        self._page_sigs.clear()
        idx = self.sidebar.currentRow()
        if idx < 0 or idx >= len(self.pages):
            return
        page = self._ensure_index(idx)
        if isinstance(page, ListPage) and page.search_box.hasFocus():
            return
        try:
            name = self.pages[idx][0]
            if hasattr(page, "refresh"):
                with perf.measure(f"تحديث تلقائي لصفحة «{name}»"):
                    page.refresh()
                self._page_sigs[name] = self._current_page_sig()
            self._update_backup_note()
            self._update_badges()
            self._update_account_bar()
        except Exception:
            log.exception("فشل التحديث التلقائي")

    def _end_session(self) -> None:
        flt = getattr(self, "_idle_filter", None)
        app_inst = QApplication.instance()
        if flt is not None and app_inst is not None:
            try:
                app_inst.removeEventFilter(flt)
            except RuntimeError:
                pass
            self._idle_filter = None
        try:
            sv.session_end()
        except Exception:
            log.exception("تعذّر إنهاء الجلسة")

    def _poll_notifications_silent(self) -> None:
        """تحديث لحظي صامت (بدون صوت) لجرس الإشعارات والشارات وصفحة الإشعارات فور تغيّر القاعدة (فحص بصمة الملف فقط دون حمل)."""
        if QApplication.activeModalWidget() is not None:
            return
        from . import database as _db
        sig = _db.db_signature()
        if sig == getattr(self, "_last_notif_sig", None):
            return
        self._last_notif_sig = sig
        self._page_sigs.clear()
        self._update_badges(generate=False)
        idx = self.sidebar.currentRow()
        if 0 <= idx < len(self.pages) and self.pages[idx][0] == "الإشعارات":
            page = self.pages[idx][1]
            if hasattr(page, "refresh"):
                page.refresh()
                self._page_sigs["الإشعارات"] = self._current_page_sig()

    def closeEvent(self, event) -> None:       # noqa: N802
        for timer in (getattr(self, "ping_timer", None), getattr(self, "refresh_timer", None), getattr(self, "notif_timer", None)):
            if timer is not None:
                timer.stop()
        self._end_session()
        super().closeEvent(event)

    @staticmethod
    def _current_page_sig() -> tuple:
        from . import database as _db
        va = viewscope.view_as_info()
        return (_db.db_signature(), viewscope.get_mode(), va["id"] if va else None)

    def change_page(self, index: int) -> None:
        if index < 0 or index >= len(self.pages):
            return
        name = self.pages[index][0]
        was_built = name in self._built_pages
        page = self._ensure_index(index)
        self.stack.setCurrentIndex(index)
        self._nav_gen += 1
        gen = self._nav_gen
        if not hasattr(page, "refresh"):
            return
        cur_sig = self._current_page_sig()
        # إذا كانت الصفحة مبنية مسبقًا ولم تتغير قاعدة البيانات ولا نطاق العرض: انتقال فوري في < 5ms بدون إعادة استعلام
        if was_built and self._page_sigs.get(name) == cur_sig:
            return
        # تأجيل التحديث لدورة الحدث التالية (0ms) حتى يظهر الانتقال فورًا، وتُلغى التحديثات الوسطية عند التنقل السريع
        def _do_refresh() -> None:
            if gen != self._nav_gen:
                return
            try:
                now_sig = self._current_page_sig()
                if was_built and self._page_sigs.get(name) == now_sig:
                    return
                with perf.measure(f"فتح صفحة «{name}»"):
                    page.refresh()
                self._page_sigs[name] = self._current_page_sig()
            except Exception:
                log.exception("تعذّر تحديث صفحة «%s»", name)
        QTimer.singleShot(0, _do_refresh)

    def current_list(self) -> "ListPage":
        """صفحة السجلات المفتوحة الآن (الإشارات لو كنت فيها، وإلا المكاتبات)."""
        page = self.pages[self.sidebar.currentRow()][1]
        return page if isinstance(page, ListPage) else self.list_page

    def focus_search(self) -> None:
        page = self.pages[self.sidebar.currentRow()][1]
        if not isinstance(page, ListPage):   # من أي صفحة أخرى: افتح المكاتبات
            self.goto_page("المكاتبات والبحث")
            page = self.list_page
        page.search_box.setFocus()

    def _update_account_bar(self) -> None:
        """يعرض بيانات الحساب من الربط الفعلي، ويُظهر زر التنبيه لو الارتباط ناقص (التعديل للمدير فقط من «المستخدمون»)."""
        try:
            data = viewscope.account_info()
        except Exception:
            log.exception("تعذّر قراءة بيانات الحساب")
            return
        self.account_strip.update_from(data, security.ROLES.get(data["role"], data["role"]), textutil.account_line(data))
        self.account_warnings = data["warnings"]
        self.account_warn.setVisible(bool(self.account_warnings))
        self.account_warn.setFixedHeight(34)
        self._fit_account_warn()

    def _fit_account_warn(self) -> None:
        """زر مراجعة الارتباط: نصه كامل على الشاشات الواسعة، وأيقونة فقط (بتلميح) على الضيقة حتى لا يضيّق بطاقات الشريط."""
        wide = self.width() >= 1150
        self.account_warn.setText("⚠  ارتباط الحساب يحتاج مراجعة" if wide else "⚠")
        self.account_warn.setToolTip("ارتباط الحساب (الشخص/الفرع) ناقص، فلن يظهر لك كل ما تتوقعه في «ما يخص حسابي فقط». اضغط للتفاصيل.")

    def resizeEvent(self, event) -> None:                # noqa: N802
        super().resizeEvent(event)
        if hasattr(self, "account_warn"):
            self._fit_account_warn()

    def show_account_warnings(self) -> None:
        info(self, "\n\n".join(self.account_warnings))

    def refresh_all(self) -> None:
        self._page_sigs.clear()
        self._update_account_bar()
        idx = self.sidebar.currentRow()
        if 0 <= idx < len(self.pages):
            name, page = self.pages[idx]
            if hasattr(page, "refresh"):
                page.refresh()
                self._page_sigs[name] = self._current_page_sig()
        self._update_badges()

    @safe
    def change_password(self) -> None:
        self._password_dialog(self).exec()

    @safe
    def logout(self) -> None:
        if ask(self, "هل تريد تسجيل الخروج؟"):
            self._end_session()
            sv.logout()
            QApplication.exit(RESTART_CODE)

    def after_restore(self) -> None:
        info(self, "بعد الاستعادة تتغير الحسابات حسب النسخة المستعادة، لذلك سيُطلب منك تسجيل الدخول من جديد.")
        self._end_session()
        sv.logout()
        QApplication.exit(RESTART_CODE)
