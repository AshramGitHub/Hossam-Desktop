"""واجهة «التقرير الصباحي — بيان متأخرات المركب» المدمجة داخل مركز المتابعة:
- عرض بصري متكامل بألوان قيادية متناسقة (كحلي + ذهبي + 4 ألوان متمايزة للردود والعرض والتوزيعات والزيارات).
- 5 بطاقات إحصائية تفاعلية (اضغط على أي بطاقة لتصفية الجدول والتفاصيل حسب نوع المتأخر فورًا).
- 4 تبويبات (الأفرع / الأقسام / الضباط / الأعمال الإضافية) وجدول تفاصيل تفاعلي يدعم الفتح بالضغط المزدوج.
- نافذة تخصيص PDF لاختيار الأقسام والأنواع والتفاصيل المطلوب ظهورها في التقرير المطبوع بدقة."""
from __future__ import annotations

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QSplitter, QTableWidget, QVBoxLayout, QWidget)

from . import morning_report as mr, textutil, ui_table
from .ui import (SegmentBar, _state_get, _state_set, ask, busy_cursor, info, make_button, make_card,
                 open_record_attachments, safe)


class _KpiCard(QFrame):
    """بطاقة مؤشر إحصائي قابلة للضغط لتصفية التقرير حسب نوع المتأخر."""
    clicked = Signal(str)

    def __init__(self, key: str, title: str, value: int, fg: str, bg: str, border: str, accent: str):
        super().__init__()
        self.key = key
        self._fg, self._bg, self._border, self._accent = fg, bg, border, accent
        self._active = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("اضغط للتصفية حسب هذا النوع (أو لإلغاء التصفية)")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(10)
        self._val = QLabel(str(value))
        self._val.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._val.setStyleSheet(f"font-size: 22px; font-weight: bold; color: {fg}; background: transparent; border: none;")
        self._lbl = QLabel(title)
        self._lbl.setStyleSheet("font-size: 12.5px; font-weight: bold; color: #334155; background: transparent; border: none;")
        self._lbl.setWordWrap(True)
        lay.addWidget(self._val)
        lay.addWidget(self._lbl, 1)
        self.set_active(False)

    def set_value(self, value: int) -> None:
        self._val.setText(str(value))

    def set_active(self, active: bool) -> None:
        self._active = active
        if active:
            self.setStyleSheet(
                f"QFrame {{ background: {self._bg}; border: 2px solid {self._accent}; "
                f"border-right: 5px solid {self._accent}; border-radius: 10px; }}"
            )
        else:
            self.setStyleSheet(
                f"QFrame {{ background: #ffffff; border: 1px solid #e2e8f0; "
                f"border-right: 5px solid {self._accent}; border-radius: 10px; }}"
                f"QFrame:hover {{ background: {self._bg}; border-color: {self._border}; }}"
            )

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.key)
            event.accept()
            return
        super().mousePressEvent(event)


class MorningPdfOptionsDialog(QDialog):
    """نافذة تخصيص محتوى التقرير الصباحي (PDF) لاختيار ما يظهر بالضبط في الملف المطبوع."""

    def __init__(self, parent, *, current_group: str, active_type: str | None, only_delayed: bool,
                 selected_row: dict | None = None):
        super().__init__(parent)
        self.current_group = current_group
        self.selected_row = selected_row
        self.setWindowTitle("تخصيص تقرير PDF — التقرير الصباحي")
        self.setMinimumWidth(520)

        saved = _state_get("morning_pdf_opts", "default", {}) or {}
        saved_groups = saved.get("groups") or [g[0] for g in mr.GROUPS]
        saved_types = [active_type] if active_type else (saved.get("types") or list(mr.ALL_TYPES))

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 14)
        root.setSpacing(12)

        hdr = QLabel("📕  اختر ما تريد إظهاره في ملف PDF")
        hdr.setStyleSheet("font-size: 16px; font-weight: bold; color: #0f2547;")
        sub = QLabel("تحكّم في الأقسام وأنواع المتأخرات والتفاصيل التي تظهر في النسخة المطبوعة.")
        sub.setStyleSheet("color: #64748b; font-size: 12px;")
        root.addWidget(hdr); root.addWidget(sub)

        # ---- 1) الأقسام الظاهرة
        g_card = make_card()
        gl = QVBoxLayout(g_card); gl.setContentsMargins(14, 10, 14, 10); gl.setSpacing(8)
        g_top = QHBoxLayout()
        g_lbl = QLabel("1) الأقسام المطلوب إظهارها:")
        g_lbl.setStyleSheet("font-weight: bold; color: #0f2547;")
        btn_cur = make_button("التبويب الحالي فقط", self._pick_current_group, "gray")
        btn_all = make_button("تحديد الكل", self._pick_all_groups, "gray")
        g_top.addWidget(g_lbl, 1); g_top.addWidget(btn_cur); g_top.addWidget(btn_all)
        gl.addLayout(g_top)

        g_grid = QGridLayout(); g_grid.setSpacing(8)
        self.group_checks: dict[str, QCheckBox] = {}
        for i, (k, title, _one) in enumerate(mr.GROUPS):
            cb = QCheckBox(title)
            cb.setChecked(k in saved_groups)
            cb.setStyleSheet("font-weight: bold; color: #1e293b;")
            self.group_checks[k] = cb
            g_grid.addWidget(cb, i // 2, i % 2)
        gl.addLayout(g_grid)

        self.chk_selected_only = QCheckBox()
        if selected_row is not None:
            self.chk_selected_only.setText(f"تصدير الجهة المختارة حاليًا فقط: «{selected_row['name']}»")
            self.chk_selected_only.setStyleSheet("color: #0f2547; font-weight: bold; margin-top: 4px;")
            self.chk_selected_only.toggled.connect(self._toggle_selected_only)
            gl.addWidget(self.chk_selected_only)
        else:
            self.chk_selected_only.setVisible(False)
        root.addWidget(g_card)

        # ---- 2) أنواع المتأخرات الظاهرة
        t_card = make_card()
        tl = QVBoxLayout(t_card); tl.setContentsMargins(14, 10, 14, 10); tl.setSpacing(8)
        t_lbl = QLabel("2) أنواع المتأخرات المطلوب إظهارها:")
        t_lbl.setStyleSheet("font-weight: bold; color: #0f2547;")
        tl.addWidget(t_lbl)
        t_row = QHBoxLayout(); t_row.setSpacing(10)
        self.type_checks: dict[str, QCheckBox] = {}
        for tk in mr.ALL_TYPES:
            m = mr.TYPE_META[tk]
            cb = QCheckBox(f"{m['icon']}  {m['label']}")
            cb.setChecked(tk in saved_types)
            cb.setStyleSheet(
                f"QCheckBox {{ background: {m['bg']}; color: {m['fg']}; border: 1px solid {m['border']}; "
                f"border-radius: 8px; padding: 4px 10px; font-weight: bold; }}"
            )
            self.type_checks[tk] = cb
            t_row.addWidget(cb)
        tl.addLayout(t_row)
        root.addWidget(t_card)

        # ---- 3) خيارات التنسيق والتفاصيل
        o_card = make_card()
        ol = QVBoxLayout(o_card); ol.setContentsMargins(14, 10, 14, 10); ol.setSpacing(6)
        o_lbl = QLabel("3) خيارات العرض والتفاصيل:")
        o_lbl.setStyleSheet("font-weight: bold; color: #0f2547;")
        ol.addWidget(o_lbl)
        self.chk_kpis = QCheckBox("إظهار بطاقات الملخص الإحصائي أعلى التقرير")
        self.chk_kpis.setChecked(bool(saved.get("show_kpis", True)))
        self.chk_only_delayed = QCheckBox("عرض من عليه متأخرات فقط (إخفاء الصفوف الصفرية)")
        self.chk_only_delayed.setChecked(bool(saved.get("only_with_delays", only_delayed)))
        self.chk_details = QCheckBox("إرفاق جدول تفاصيل البنود المتأخرة تحت كل جهة (الموضوع، الرقم، مدة الانتظار)")
        self.chk_details.setChecked(bool(saved.get("include_details", False)))
        self.chk_sig = QCheckBox("إظهار خانة الإعداد والاعتماد (توقيع القائد) أسفل التقرير")
        self.chk_sig.setChecked(bool(saved.get("show_signature", True)))
        for cb in (self.chk_kpis, self.chk_only_delayed, self.chk_details, self.chk_sig):
            ol.addWidget(cb)

        title_row = QHBoxLayout()
        title_row.addWidget(QLabel("عنوان فرعي / ملاحظة:"))
        self.custom_title = QLineEdit(str(saved.get("custom_title", "")))
        self.custom_title.setPlaceholderText("مثال: بيان التمام الصباحي — للعرض على السيد القائد (اختياري)")
        self.custom_title.setMinimumHeight(30)
        title_row.addWidget(self.custom_title, 1)
        ol.addLayout(title_row)
        root.addWidget(o_card)

        # ---- أزرار التنفيذ
        foot = QHBoxLayout()
        foot.addStretch(1)
        foot.addWidget(make_button("إلغاء", self.reject, "gray"))
        btn_go = make_button("📕  تصدير PDF الآن", self._confirm, "primary")
        btn_go.setDefault(True)
        foot.addWidget(btn_go)
        root.addLayout(foot)

    def _pick_current_group(self) -> None:
        self.chk_selected_only.setChecked(False)
        for k, cb in self.group_checks.items():
            cb.setChecked(k == self.current_group)

    def _pick_all_groups(self) -> None:
        self.chk_selected_only.setChecked(False)
        for cb in self.group_checks.values():
            cb.setChecked(True)

    def _toggle_selected_only(self, on: bool) -> None:
        for cb in self.group_checks.values():
            cb.setEnabled(not on)
        if on:
            self.chk_details.setChecked(True)

    def _confirm(self) -> None:
        if not self.chk_selected_only.isChecked() and not any(cb.isChecked() for cb in self.group_checks.values()):
            info(self, "اختر قسمًا واحدًا على الأقل لإظهاره في التقرير.")
            return
        if not any(cb.isChecked() for cb in self.type_checks.values()):
            info(self, "اختر نوعًا واحدًا على الأقل من المتأخرات.")
            return
        _state_set("morning_pdf_opts", "default", {
            "groups": [k for k, cb in self.group_checks.items() if cb.isChecked()],
            "types": [k for k, cb in self.type_checks.items() if cb.isChecked()],
            "show_kpis": self.chk_kpis.isChecked(),
            "only_with_delays": self.chk_only_delayed.isChecked(),
            "include_details": self.chk_details.isChecked(),
            "show_signature": self.chk_sig.isChecked(),
            "custom_title": self.custom_title.text().strip(),
        })
        self.accept()

    def options(self) -> dict:
        sel_only = (self.current_group, self.selected_row["id"]) if (self.chk_selected_only.isChecked() and self.selected_row) else None
        return {
            "groups": [k for k, cb in self.group_checks.items() if cb.isChecked()],
            "types": [k for k, cb in self.type_checks.items() if cb.isChecked()],
            "only_with_delays": self.chk_only_delayed.isChecked(),
            "show_kpis": self.chk_kpis.isChecked(),
            "include_details": self.chk_details.isChecked(),
            "selected_only": sel_only,
            "custom_title": self.custom_title.text().strip(),
            "show_signature": self.chk_sig.isChecked(),
        }


class MorningReportView(QWidget):
    """عرض «التقرير الصباحي — موقف متأخرات المركب» مدمجًا مباشرة داخل مركز المتابعة."""
    back_requested = Signal()

    def __init__(self, parent=None, *, scoped: bool = False, show_back: bool = True):
        super().__init__(parent)
        self.scoped = scoped
        self.data: dict = {}
        self._shown_rows: list[dict] = []
        self._detail_items: list[dict] = []
        self._active_type: str | None = None
        self._kpi_cards: dict[str, _KpiCard] = {}

        # ---- 1) شريط العنوان القيادي المدمج (كحلي + ذهبي)
        banner = QFrame()
        banner.setObjectName("morningBanner")
        banner.setStyleSheet(
            "QFrame#morningBanner { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #0f2547, stop:1 #1b3864);"
            " border-radius: 12px; border-bottom: 3px solid #d4a017; }"
        )
        bl = QHBoxLayout(banner)
        bl.setContentsMargins(16, 10, 16, 10)
        bl.setSpacing(10)

        titles = QVBoxLayout(); titles.setSpacing(2)
        t_lbl = QLabel("☀  التقرير الصباحي — بيان متأخرات المركب")
        t_lbl.setStyleSheet("color: #ffd27a; font-size: 17px; font-weight: bold; background: transparent;")
        self.sub = QLabel("بيان شامل مقسّم حسب الأفرع والأقسام والضباط والأعمال الإضافية — اضغط على أي مؤشر للتصفية أو أي صف لعرض تفاصيله.")
        self.sub.setStyleSheet("color: #cbd5e1; font-size: 12px; background: transparent;")
        self.sub.setWordWrap(True)
        titles.addWidget(t_lbl); titles.addWidget(self.sub)
        bl.addLayout(titles, 1)

        btn_pdf = QPushButton("📕  تصدير PDF (مخصّص)")
        btn_pdf.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_pdf.setStyleSheet(
            "QPushButton { background: #d4a017; color: #0f2547; border: none; border-radius: 8px; "
            "padding: 7px 14px; font-weight: bold; font-size: 12.5px; }"
            "QPushButton:hover { background: #e8b931; }"
        )
        btn_pdf.clicked.connect(self.export_pdf)

        btn_xls = QPushButton("📊  Excel")
        btn_xls.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_xls.setStyleSheet(
            "QPushButton { background: rgba(255,255,255,0.14); color: #ffffff; border: 1px solid rgba(255,255,255,0.28); "
            "border-radius: 8px; padding: 7px 12px; font-weight: bold; font-size: 12.5px; }"
            "QPushButton:hover { background: rgba(255,255,255,0.24); }"
        )
        btn_xls.clicked.connect(self.export_excel)

        btn_ref = QPushButton("🔄  تحديث")
        btn_ref.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_ref.setStyleSheet(btn_xls.styleSheet())
        btn_ref.clicked.connect(self.refresh)

        bl.addWidget(btn_pdf); bl.addWidget(btn_xls); bl.addWidget(btn_ref)
        if show_back:
            btn_back = QPushButton("←  العودة لبطاقات المتابعة")
            btn_back.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_back.setStyleSheet(
                "QPushButton { background: rgba(15,23,42,0.35); color: #f8fafc; border: 1px solid rgba(255,255,255,0.22); "
                "border-radius: 8px; padding: 7px 12px; font-weight: bold; font-size: 12px; }"
                "QPushButton:hover { background: rgba(15,23,42,0.55); }"
            )
            btn_back.clicked.connect(self.back_requested.emit)
            bl.addWidget(btn_back)

        # ---- 2) بطاقات المؤشرات التفاعلية الـ 5
        self.kpi_row = QHBoxLayout(); self.kpi_row.setSpacing(10)
        kpi_defs = [
            ("all", "إجمالي المتأخرات", "#b91c1c", "#fef2f2", "#fca5a5", "#dc2626"),
            *[(tk, f"{mr.TYPE_META[tk]['icon']}  {mr.TYPE_META[tk]['label']}",
               mr.TYPE_META[tk]["fg"], mr.TYPE_META[tk]["bg"], mr.TYPE_META[tk]["border"], mr.TYPE_META[tk]["accent"])
              for tk in mr.ALL_TYPES],
        ]
        for key, title, fg, bg, border, accent in kpi_defs:
            card = _KpiCard(key, title, 0, fg, bg, border, accent)
            card.clicked.connect(self._on_kpi_clicked)
            self._kpi_cards[key] = card
            self.kpi_row.addWidget(card, 1)
        self._kpi_cards["all"].set_active(True)

        # ---- 3) بطاقة التبويبات الأربعة + شريط البحث والتصفية المدمج
        ctrl_card = make_card()
        cl = QVBoxLayout(ctrl_card); cl.setContentsMargins(12, 8, 12, 8); cl.setSpacing(8)
        self.segments = SegmentBar([(k, title) for k, title, _one in mr.GROUPS], "branch")
        self.segments.changed.connect(self._render_group)

        bar = QHBoxLayout(); bar.setSpacing(10)
        self.only_delayed = QCheckBox("عرض من عليه متأخرات فقط")
        self.only_delayed.setChecked(True)
        self.only_delayed.setStyleSheet("font-weight: bold; color: #1e293b;")
        self.only_delayed.toggled.connect(self._render_group)

        self.search = QLineEdit(); self.search.setMinimumHeight(32); self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText("ابحث بالاسم أو الفرع...")
        self.search.textChanged.connect(self._render_group)

        self.type_badge = QPushButton()
        self.type_badge.setCursor(Qt.CursorShape.PointingHandCursor)
        self.type_badge.setVisible(False)
        self.type_badge.clicked.connect(lambda: self._on_kpi_clicked("all"))

        bar.addWidget(self.only_delayed)
        bar.addWidget(self.type_badge)
        bar.addWidget(self.search, 1)
        cl.addWidget(self.segments)
        cl.addLayout(bar)

        # ---- 4) الجدول الرئيسي داخل بطاقة نظيفة
        main_card = make_card()
        ml = QVBoxLayout(main_card); ml.setContentsMargins(10, 8, 10, 8); ml.setSpacing(4)
        self.table = QTableWidget(0, 8)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(False); self.table.setShowGrid(False)
        self.table.verticalHeader().setVisible(False); self.table.verticalHeader().setDefaultSectionSize(38)
        self.table.setStyleSheet(
            "QTableWidget { border: none; background: #ffffff; selection-background-color: #dbeafe; selection-color: #0f172a; }"
            "QTableWidget::item { border-bottom: 1px solid #f1f5f9; padding: 4px 6px; }"
            "QHeaderView::section { background: #f1f5f9; color: #0f2547; font-weight: bold; border: none; "
            "border-bottom: 2px solid #cbd5e1; padding: 7px 6px; }"
        )
        self.table.itemSelectionChanged.connect(self._render_details)
        self._table_ctrl = ui_table.configure_table(
            self.table, "morning_report_main",
            {0: 44, 1: 240, 2: 150, 3: 88, 4: 88, 5: 88, 6: 96, 7: 88},
            sortable=True, default_sort=None, stretch_last=False, min_width=44, fit_width=True,
        )
        ml.addWidget(self.table, 1)

        # ---- 5) بطاقة التفاصيل السفلية التفاعلية (ضغطتان لفتح السجل/المرفق)
        det_card = make_card()
        dl = QVBoxLayout(det_card); dl.setContentsMargins(12, 8, 12, 8); dl.setSpacing(6)
        det_head = QHBoxLayout()
        self.detail_title = QLabel("اختر صفًا من الجدول أعلاه لعرض تفاصيل البنود المتأخرة عليه")
        self.detail_title.setStyleSheet("font-size: 13.5px; font-weight: bold; color: #0f2547;")
        det_hint = QLabel("💡 ضغطتان على أي بند لفتح المرفق / التفاصيل")
        det_hint.setStyleSheet("color: #64748b; font-size: 11.5px;")
        det_head.addWidget(self.detail_title, 1); det_head.addWidget(det_hint)

        self.detail_table = QTableWidget(0, 6)
        self.detail_table.setHorizontalHeaderLabels(["النوع", "الوحدة", "الرقم", "الموضوع / العنوان", "مدة الانتظار", "الحالة"])
        self.detail_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.detail_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.detail_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.detail_table.setAlternatingRowColors(False); self.detail_table.setShowGrid(False)
        self.detail_table.verticalHeader().setVisible(False); self.detail_table.verticalHeader().setDefaultSectionSize(34)
        self.detail_table.setStyleSheet(self.table.styleSheet())
        self.detail_table.cellDoubleClicked.connect(self._open_detail_row)
        self._detail_ctrl = ui_table.configure_table(
            self.detail_table, "morning_report_detail",
            {0: 96, 1: 84, 2: 84, 3: 360, 4: 130, 5: 170},
            sortable=True, default_sort=None, stretch_last=False, min_width=44, fit_width=True,
        )
        dl.addLayout(det_head); dl.addWidget(self.detail_table, 1)

        split = QSplitter(Qt.Orientation.Vertical)
        split.setHandleWidth(8)
        split.addWidget(main_card); split.addWidget(det_card)
        split.setStretchFactor(0, 3); split.setStretchFactor(1, 2)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(banner)
        lay.addLayout(self.kpi_row)
        lay.addWidget(ctrl_card)
        lay.addWidget(split, 1)

    def _on_kpi_clicked(self, key: str) -> None:
        if key == "all" or self._active_type == key:
            self._active_type = None
        else:
            self._active_type = key
        for k, card in self._kpi_cards.items():
            card.set_active((self._active_type is None and k == "all") or (self._active_type == k))
        if self._active_type:
            m = mr.TYPE_META[self._active_type]
            self.type_badge.setText(f"تصفية: {m['icon']} {m['label']}  ✕")
            self.type_badge.setStyleSheet(
                f"QPushButton {{ background: {m['bg']}; color: {m['fg']}; border: 1px solid {m['border']}; "
                f"border-radius: 12px; padding: 3px 10px; font-size: 12px; font-weight: bold; }}"
                f"QPushButton:hover {{ border-color: {m['accent']}; }}"
            )
            self.type_badge.setVisible(True)
        else:
            self.type_badge.setVisible(False)
        self._render_group()

    @safe
    def refresh(self) -> None:
        with busy_cursor():
            self.data = mr.collect(scoped=self.scoped)
        dt = self.data["generated_at"].strftime("%d/%m/%Y — %H:%M")
        self.sub.setText(f"تاريخ ووقت البيان: {dt}  •  اضغط على أي مؤشر للتصفية بالنوع، أو اختر أي صف لعرض تفاصيل متأخراته.")
        t = self.data["totals"]
        self._kpi_cards["all"].set_value(t["total"])
        for tk in mr.ALL_TYPES:
            self._kpi_cards[tk].set_value(t[tk])
        self.segments.set_counts({
            k: sum(1 for r in self.data["sections"].get(k, []) if r["total"] > 0)
            for k, _title, _one in mr.GROUPS
        })
        self._render_group()

    def _selected_row_data(self) -> dict | None:
        r = self.table.currentRow()
        if 0 <= r < self.table.rowCount():
            first = self.table.item(r, 0)
            idx = first.data(Qt.ItemDataRole.UserRole) if first is not None else r
            if isinstance(idx, int) and 0 <= idx < len(self._shown_rows):
                return self._shown_rows[idx]
        return None

    def _render_group(self) -> None:
        if not self.data:
            return
        gtype = self.segments.value()
        one_label = dict((k, o) for k, _t, o in mr.GROUPS).get(gtype, "الاسم")
        has_branch = gtype in ("department", "person")
        self.table.setHorizontalHeaderLabels(["#", one_label, "الفرع", "الإجمالي", "↩ ردود", "👁 عرض", "📬 توزيعات", "🏢 زيارات"])
        self.table.setColumnHidden(2, not has_branch)

        q = textutil.normalize(self.search.text())
        only = self.only_delayed.isChecked()
        at = self._active_type
        rows = []
        for r in self.data["sections"].get(gtype, []):
            metric = r[at] if at else r["total"]
            if only and metric == 0:
                continue
            if q:
                hay = textutil.normalize(f"{r['name']} {r['extra']}")
                if not all(w in hay for w in q.split()):
                    continue
            rows.append(r)
        self._shown_rows = rows
        bold = QFont(); bold.setBold(True)
        center = Qt.AlignmentFlag.AlignCenter

        with self._table_ctrl.populating():
            self.table.setRowCount(len(rows))
            for i, r in enumerate(rows):
                cells = [
                    (str(i + 1), ui_table.sort_key_num(i + 1), center, "#64748b", None, False),
                    (r["name"], ui_table.sort_key_text(r["name"]), None, "#0f172a", None, True),
                    (r["extra"] or "—", ui_table.sort_key_text(r["extra"]), None, "#475569", None, False),
                    (str(r["total"]) if r["total"] else "0", ui_table.sort_key_num(r["total"]), center,
                     "#b91c1c" if r["total"] else "#15803d", "#fef2f2" if r["total"] else "#f0fdf4", True),
                    (str(r["reply"]) if r["reply"] else "—", ui_table.sort_key_num(r["reply"]), center,
                     mr.TYPE_META["reply"]["fg"] if r["reply"] else "#cbd5e1", mr.TYPE_META["reply"]["bg"] if r["reply"] else None, bool(r["reply"])),
                    (str(r["present"]) if r["present"] else "—", ui_table.sort_key_num(r["present"]), center,
                     mr.TYPE_META["present"]["fg"] if r["present"] else "#cbd5e1", mr.TYPE_META["present"]["bg"] if r["present"] else None, bool(r["present"])),
                    (str(r["dist"]) if r["dist"] else "—", ui_table.sort_key_num(r["dist"]), center,
                     mr.TYPE_META["dist"]["fg"] if r["dist"] else "#cbd5e1", mr.TYPE_META["dist"]["bg"] if r["dist"] else None, bool(r["dist"])),
                    (str(r["visit"]) if r["visit"] else "—", ui_table.sort_key_num(r["visit"]), center,
                     mr.TYPE_META["visit"]["fg"] if r["visit"] else "#cbd5e1", mr.TYPE_META["visit"]["bg"] if r["visit"] else None, bool(r["visit"])),
                ]
                for j, (txt, sk, align, fg, bg, is_bold) in enumerate(cells):
                    it = ui_table.make_item(txt, sk, align, user_data=i if j == 0 else None)
                    if fg:
                        it.setForeground(QColor(fg))
                    if bg:
                        it.setBackground(QColor(bg))
                    if is_bold:
                        it.setFont(bold)
                    self.table.setItem(i, j, it)
        if rows:
            self.table.selectRow(0)
        self._render_details()

    def _render_details(self) -> None:
        row = self._selected_row_data()
        if row is None:
            self._detail_items = []
            self.detail_title.setText("لا توجد بنود متأخرة مطابقة لعرض تفاصيلها.")
            self.detail_table.setRowCount(0)
            return
        items = [it for it in row["items"] if (self._active_type is None or it["type"] == self._active_type)]
        self._detail_items = items
        self.detail_title.setText(
            f"تفاصيل متأخرات «{row['name']}» ({len(items)} بند)"
            + (f"  —  ↩ ردود: {row['reply']}  |  👁 عرض: {row['present']}  |  📬 توزيعات: {row['dist']}  |  🏢 زيارات: {row['visit']}" if items else "  —  ✔ لا توجد متأخرات")
        )
        bold = QFont(); bold.setBold(True)
        with self._detail_ctrl.populating():
            self.detail_table.setRowCount(len(items))
            for i, it in enumerate(items):
                m = mr.TYPE_META[it["type"]]
                type_txt = f"{m['icon']}  {m['short']}"
                vals = [
                    (type_txt, ui_table.sort_key_text(type_txt)),
                    (it["kind_label"], ui_table.sort_key_text(it["kind_label"])),
                    (it["number"], ui_table.sort_key_text(it["number"])),
                    (it["title"], ui_table.sort_key_text(it["title"])),
                    (it["wait_text"] or "—", ui_table.sort_key_num(it["age_sec"])),
                    (it["state_label"], ui_table.sort_key_text(it["state_label"])),
                ]
                for j, (txt, sk) in enumerate(vals):
                    cell = ui_table.make_item(txt, sk, Qt.AlignmentFlag.AlignCenter if j in (0, 1, 2) else None,
                                              user_data=i if j == 0 else None)
                    cell.setBackground(QColor(m["bg"]))
                    if j == 0:
                        cell.setForeground(QColor(m["fg"])); cell.setFont(bold)
                    self.detail_table.setItem(i, j, cell)

    @safe
    def _open_detail_row(self, row_idx: int, _col: int = 0) -> None:
        first = self.detail_table.item(row_idx, 0)
        idx = first.data(Qt.ItemDataRole.UserRole) if first is not None else row_idx
        if not isinstance(idx, int) or not (0 <= idx < len(self._detail_items)):
            return
        it = self._detail_items[idx]
        if it["kind"] == "visit":
            win = self.window()
            if hasattr(win, "open_visit"):
                win.open_visit(it["record_id"])
            return
        open_record_attachments(self.window(), it["record_id"], it["kind"])

    @safe
    def export_excel(self) -> None:
        if not self.data:
            self.refresh()
        with busy_cursor():
            path = mr.export_excel(self.data, only_with_delays=self.only_delayed.isChecked())
        if ask(self, f"تم تصدير التقرير الصباحي (Excel) بنجاح:\n{path}\n\nهل تريد فتح الملف الآن؟"):
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    @safe
    def export_pdf(self) -> None:
        if not self.data:
            self.refresh()
        dlg = MorningPdfOptionsDialog(
            self.window(),
            current_group=self.segments.value(),
            active_type=self._active_type,
            only_delayed=self.only_delayed.isChecked(),
            selected_row=self._selected_row_data(),
        )
        if not dlg.exec():
            return
        opts = dlg.options()
        with busy_cursor():
            path = mr.export_pdf(self.data, **opts)
        if ask(self, f"تم تصدير التقرير الصباحي (PDF) بالمحتوى المحدّد بنجاح:\n{path}\n\nهل تريد فتح الملف الآن؟"):
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


class MorningReportDialog(QDialog):
    """غلاف اختياري للتوافق فقط؛ العرض الأساسي مدمج مباشرة داخل مركز المتابعة (MorningReportView)."""

    def __init__(self, parent=None, scoped: bool = False):
        super().__init__(parent)
        self.setWindowTitle("☀  التقرير الصباحي — بيان متأخرات المركب")
        self.resize(1160, 740)
        self.view = MorningReportView(self, scoped=scoped, show_back=False)
        lay = QVBoxLayout(self); lay.setContentsMargins(14, 12, 14, 12)
        lay.addWidget(self.view, 1)
        self.view.refresh()
