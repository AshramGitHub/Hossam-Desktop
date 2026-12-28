"""واجهة «التقرير الصباحي — بيان متأخرات المركب» المدمجة داخل مركز المتابعة:
- عرض بصري متكامل بألوان قيادية متناسقة (كحلي + ذهبي + 4 ألوان متمايزة للردود والعرض والتوزيعات والزيارات).
- 5 بطاقات إحصائية تفاعلية (اضغط على أي بطاقة لتصفية الجدول والتفاصيل حسب نوع المتأخر فورًا).
- 4 تبويبات (الأفرع / الأقسام / الضباط / الأعمال الإضافية) وجدول تفاصيل تفاعلي يدعم الفتح بالضغط المزدوج.
- نافذة تخصيص PDF لاختيار الأقسام والأنواع والتفاصيل المطلوب ظهورها في التقرير المطبوع بدقة."""
from __future__ import annotations

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QScrollArea, QStackedWidget, QTableWidget, QVBoxLayout, QWidget)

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
        btn_prev = make_button("👁  معاينة التقرير", self._preview, "gray")
        foot.addWidget(btn_prev)
        foot.addStretch(1)
        foot.addWidget(make_button("إلغاء", self.reject, "gray"))
        btn_go = make_button("📕  تصدير PDF الآن", self._confirm, "primary")
        btn_go.setDefault(True)
        foot.addWidget(btn_go)
        root.addLayout(foot)
        self._data: dict | None = None

    def set_data(self, data: dict) -> None:
        self._data = data

    def _preview(self) -> None:
        if not self._data:
            return
        if not self.chk_selected_only.isChecked() and not any(cb.isChecked() for cb in self.group_checks.values()):
            info(self, "اختر قسمًا واحدًا على الأقل لمعاينته.")
            return
        if not any(cb.isChecked() for cb in self.type_checks.values()):
            info(self, "اختر نوعًا واحدًا على الأقل من المتأخرات.")
            return
        from PySide6.QtWidgets import QTextBrowser
        prev = QDialog(self)
        prev.setWindowTitle("معاينة التقرير الصباحي قبل التصدير (PDF)")
        prev.resize(920, 680)
        br = QTextBrowser(prev)
        br.setHtml(mr.build_html(self._data, **self.options()))
        pl = QVBoxLayout(prev); pl.setContentsMargins(12, 12, 12, 12)
        pl.addWidget(br, 1)
        bf = QHBoxLayout(); bf.addStretch(1); bf.addWidget(make_button("إغلاق المعاينة", prev.accept, "gray"))
        pl.addLayout(bf)
        prev.exec()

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
    """عرض «التقرير الصباحي — موقف متأخرات المركب» مدمجًا مباشرة داخل مركز المتابعة بتخطيط جانبي واسع (جدول الجهات + تفاصيل الجهة كاملة جنبًا لجنب)."""
    back_requested = Signal()

    def __init__(self, parent=None, *, scoped: bool = False, show_back: bool = True):
        super().__init__(parent)
        self.scoped = scoped
        self.data: dict = {}
        self._shown_rows: list[dict] = []
        self._detail_items: list[dict] = []
        self._active_type: str | None = None
        self._kpi_cards: dict[str, _KpiCard] = {}

        # ---- 1) شريط العنوان القيادي المضغوط (سطر واحد أنيق: كحلي + ذهبي)
        banner = QFrame()
        banner.setObjectName("morningBanner")
        banner.setStyleSheet(
            "QFrame#morningBanner { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #0f2547, stop:1 #1b3864);"
            " border-radius: 10px; border-bottom: 3px solid #d4a017; }"
        )
        bl = QHBoxLayout(banner)
        bl.setContentsMargins(14, 7, 14, 7)
        bl.setSpacing(10)

        t_lbl = QLabel("☀  التقرير الصباحي")
        t_lbl.setStyleSheet("color: #ffd27a; font-size: 16px; font-weight: bold; background: transparent;")
        self.sub = QLabel("بيان متأخرات المركب")
        self.sub.setStyleSheet("color: #cbd5e1; font-size: 12px; background: transparent;")
        bl.addWidget(t_lbl)
        bl.addWidget(self.sub, 1)

        btn_pdf = QPushButton("📕  تصدير PDF (مخصّص)")
        btn_pdf.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_pdf.setStyleSheet(
            "QPushButton { background: #d4a017; color: #0f2547; border: none; border-radius: 7px; "
            "padding: 6px 13px; font-weight: bold; font-size: 12px; }"
            "QPushButton:hover { background: #e8b931; }"
        )
        btn_pdf.clicked.connect(self.export_pdf)

        btn_xls = QPushButton("📊  Excel")
        btn_xls.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_xls.setStyleSheet(
            "QPushButton { background: rgba(255,255,255,0.14); color: #ffffff; border: 1px solid rgba(255,255,255,0.28); "
            "border-radius: 7px; padding: 6px 11px; font-weight: bold; font-size: 12px; }"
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
                "QPushButton { background: rgba(15,23,42,0.38); color: #f8fafc; border: 1px solid rgba(255,255,255,0.24); "
                "border-radius: 7px; padding: 6px 11px; font-weight: bold; font-size: 12px; }"
                "QPushButton:hover { background: rgba(15,23,42,0.58); }"
            )
            btn_back.clicked.connect(self.back_requested.emit)
            bl.addWidget(btn_back)

        # ---- 2) بطاقات المؤشرات التفاعلية الـ 5 (مضغوطة وأنيقة)
        self.kpi_row = QHBoxLayout(); self.kpi_row.setSpacing(8)
        kpi_defs = [
            ("all", "إجمالي المتأخرات", "#b91c1c", "#fef2f2", "#fca5a5", "#dc2626"),
            *[(tk, f"{mr.TYPE_META[tk]['icon']}  {mr.TYPE_META[tk]['label']}",
               mr.TYPE_META[tk]["fg"], mr.TYPE_META[tk]["bg"], mr.TYPE_META[tk]["border"], mr.TYPE_META[tk]["accent"])
              for tk in mr.ALL_TYPES],
        ]
        for key, title, fg, bg, border, accent in kpi_defs:
            card = _KpiCard(key, title, 0, fg, bg, border, accent)
            card.setMaximumHeight(48)
            card.clicked.connect(self._on_kpi_clicked)
            self._kpi_cards[key] = card
            self.kpi_row.addWidget(card, 1)
        self._kpi_cards["all"].set_active(True)

        # ---- 3) شريط واحد مدمج: التبويبات الـ 4 + خيار المتأخرين فقط + البحث
        ctrl_card = make_card()
        cl = QHBoxLayout(ctrl_card); cl.setContentsMargins(10, 6, 10, 6); cl.setSpacing(10)
        self.segments = SegmentBar([(k, title) for k, title, _one in mr.GROUPS], "branch")
        self.segments.changed.connect(self._render_group)

        self.only_delayed = QCheckBox("متأخرون فقط")
        self.only_delayed.setChecked(True)
        self.only_delayed.setToolTip("عرض من عليه متأخرات فقط")
        self.only_delayed.setStyleSheet("font-weight: bold; color: #1e293b;")
        self.only_delayed.toggled.connect(self._render_group)

        self.type_badge = QPushButton()
        self.type_badge.setCursor(Qt.CursorShape.PointingHandCursor)
        self.type_badge.setVisible(False)
        self.type_badge.clicked.connect(lambda: self._on_kpi_clicked("all"))

        self.search = QLineEdit(); self.search.setMinimumHeight(30); self.search.setMaximumWidth(240)
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText("🔎 ابحث بالاسم أو الفرع...")
        self.search.textChanged.connect(self._render_group)

        cl.addWidget(self.segments)
        cl.addStretch(1)
        cl.addWidget(self.type_badge)
        cl.addWidget(self.only_delayed)
        cl.addWidget(self.search)

        # ---- 4) جداول الجهات (جدول مستقل لكل تبويب بلا أي أعمدة مخفية أو فراغات، مع حفظ ترتيب وعرض الأعمدة لكل تبويب)
        self.main_card = make_card()
        ml = QVBoxLayout(self.main_card); ml.setContentsMargins(12, 10, 12, 10); ml.setSpacing(6)
        m_head = QHBoxLayout()
        self.main_title = QLabel("📋  بيان الجهات")
        self.main_title.setStyleSheet("font-size: 14px; font-weight: bold; color: #0f2547;")
        hint_cols = QLabel("اسحب عنوان أي عمود لتغيير مكانه أو حافته لتغيير عرضه (يُحفظ تلقائيًا)")
        hint_cols.setStyleSheet("color: #64748b; font-size: 11.5px;")
        btn_jump = make_button("⬇  الانتقال للتفاصيل", self._scroll_to_details, "gray")
        m_head.addWidget(self.main_title)
        m_head.addWidget(hint_cols, 1)
        m_head.addWidget(btn_jump)
        ml.addLayout(m_head)

        table_qss = (
            "QTableWidget { border: 1px solid #e2e8f0; border-radius: 6px; background: #ffffff; "
            "selection-background-color: #dbeafe; selection-color: #0f172a; gridline-color: #f1f5f9; }"
            "QTableWidget::item { border-bottom: 1px solid #e2e8f0; border-left: 1px solid #f1f5f9; padding: 4px 6px; }"
            "QHeaderView::section { background: #16315c; color: #ffffff; font-weight: bold; border: none; "
            "border-left: 1px solid rgba(255,255,255,0.18); border-bottom: 2px solid #d4a017; "
            "padding: 7px 6px; font-size: 12.5px; }"
            "QHeaderView::section:hover { background: #1e4278; }"
        )
        self.table_stack = QStackedWidget()
        self._tables: dict[str, QTableWidget] = {}
        self._table_ctrls: dict[str, object] = {}
        for gtype, _gtitle, one_label in mr.GROUPS:
            has_branch = gtype in ("department", "person")
            headers = (["#", one_label, "الفرع", "الإجمالي", "↩ ردود", "👁 عرض", "📬 توزيعات", "📝 ملاحظات", "🏢 زيارات"]
                       if has_branch else
                       ["#", one_label, "الإجمالي", "↩ ردود", "👁 عرض", "📬 توزيعات", "📝 ملاحظات", "🏢 زيارات"])
            widths = ({0: 46, 1: 215, 2: 145, 3: 82, 4: 78, 5: 78, 6: 88, 7: 88, 8: 78}
                      if has_branch else
                      {0: 46, 1: 280, 2: 90, 3: 84, 4: 84, 5: 94, 6: 94, 7: 84})
            tbl = QTableWidget(0, len(headers))
            tbl.setHorizontalHeaderLabels(headers)
            tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
            tbl.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
            tbl.setAlternatingRowColors(False); tbl.setShowGrid(False)
            tbl.verticalHeader().setVisible(False); tbl.verticalHeader().setDefaultSectionSize(36)
            tbl.setStyleSheet(table_qss)
            tbl.itemSelectionChanged.connect(self._render_details)
            ctrl = ui_table.configure_table(
                tbl, f"morning_main_{gtype}_v5", widths,
                sortable=True, default_sort=None, stretch_last=False, min_width=40, fit_width=True,
            )
            self._tables[gtype] = tbl
            self._table_ctrls[gtype] = ctrl
            self.table_stack.addWidget(tbl)
        self.table = self._tables["branch"]
        ml.addWidget(self.table_stack)

        # ---- 5) بطاقة تفاصيل الجهة المختارة (أسفلها مباشرة بعرض 100% كامل وانسيابي)
        self.det_card = make_card()
        dl = QVBoxLayout(self.det_card); dl.setContentsMargins(12, 10, 12, 10); dl.setSpacing(6)
        det_head = QHBoxLayout(); det_head.setSpacing(8)
        self.detail_title = QLabel("اختر جهة من الجدول أعلاه لعرض تفاصيل متأخراتها بالكامل")
        self.detail_title.setStyleSheet("font-size: 14px; font-weight: bold; color: #0f2547;")
        self.detail_title.setWordWrap(True)
        btn_top = make_button("⬆  أعلى الصفحة", lambda: self.scroll.verticalScrollBar().setValue(0), "gray")
        det_head.addWidget(self.detail_title, 1)
        det_head.addWidget(btn_top)

        self.detail_table = QTableWidget(0, 6)
        self.detail_table.setHorizontalHeaderLabels(["النوع", "الوحدة", "الرقم", "الموضوع / العنوان", "مدة الانتظار", "الحالة"])
        self.detail_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.detail_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.detail_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.detail_table.setAlternatingRowColors(False); self.detail_table.setShowGrid(False)
        self.detail_table.verticalHeader().setVisible(False); self.detail_table.verticalHeader().setDefaultSectionSize(36)
        self.detail_table.setStyleSheet(table_qss)
        self.detail_table.cellDoubleClicked.connect(self._open_detail_row)
        self._detail_ctrl = ui_table.configure_table(
            self.detail_table, "morning_detail_v4",
            {0: 98, 1: 86, 2: 92, 3: 420, 4: 135, 5: 175},
            sortable=True, default_sort=None, stretch_last=False, min_width=44, fit_width=True,
        )
        det_hint = QLabel("💡 ضغطتان على أي بند لفتح المرفق أو تفاصيل الزيارة مباشرةً")
        det_hint.setStyleSheet("color: #64748b; font-size: 11.5px;")
        dl.addLayout(det_head)
        dl.addWidget(self.detail_table)
        dl.addWidget(det_hint)

        # ---- تخطيط عمودي انسيابي بعرض الشاشة الكامل داخل QScrollArea
        scroll_body = QWidget()
        scroll_body.setObjectName("page")
        sbl = QVBoxLayout(scroll_body)
        sbl.setContentsMargins(0, 2, 0, 14)
        sbl.setSpacing(10)
        sbl.addLayout(self.kpi_row)
        sbl.addWidget(self.main_card)
        sbl.addWidget(self.det_card)
        sbl.addStretch(1)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidget(scroll_body)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lay.addWidget(banner)
        lay.addWidget(ctrl_card)
        lay.addWidget(self.scroll, 1)

    @staticmethod
    def _autosize_table(tbl: QTableWidget, row_h: int = 36, min_rows: int = 3, max_rows: int = 16) -> int:
        """يضبط ارتفاع الجدول تلقائيًا حسب عدد صفوفه ليكون العرض انسيابيًا بدون ضغط."""
        n = max(min(tbl.rowCount(), max_rows), min_rows)
        hdr = tbl.horizontalHeader().height() or 38
        h = hdr + n * row_h + 12
        tbl.setMinimumHeight(h)
        tbl.setMaximumHeight(h)
        return h

    def _scroll_to_details(self) -> None:
        self.scroll.ensureWidgetVisible(self.det_card, 0, 24)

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
        self.sub.setText(f"•  {dt}  •  اضغط على أي مؤشر للتصفية بالنوع، أو اختر أي جهة لعرض كافة تفاصيلها أسفل الجدول")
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
        group_map = {k: (t, o) for k, t, o in mr.GROUPS}
        g_title, _one_label = group_map.get(gtype, ("الجهات", "الاسم"))
        has_branch = gtype in ("department", "person")
        tbl = self._tables[gtype]
        ctrl = self._table_ctrls[gtype]
        self.table = tbl
        self.table_stack.setCurrentWidget(tbl)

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
        self.main_title.setText(f"{g_title} ({len(rows)})")
        bold = QFont(); bold.setBold(True)
        center = Qt.AlignmentFlag.AlignCenter

        with ctrl.populating():
            tbl.setRowCount(len(rows))
            for i, r in enumerate(rows):
                row_bg = "#ffffff" if i % 2 == 0 else "#f8fafc"
                cells = [
                    (str(i + 1), ui_table.sort_key_num(i + 1), center, "#64748b", "#f1f5f9" if i % 2 else "#f8fafc", False),
                    (r["name"], ui_table.sort_key_text(r["name"]), None, "#0f172a", row_bg, True),
                ]
                if has_branch:
                    cells.append((r["extra"] or "—", ui_table.sort_key_text(r["extra"]), None, "#334155", row_bg, False))
                cells.extend([
                    (str(r["total"]) if r["total"] else "0", ui_table.sort_key_num(r["total"]), center,
                     "#991b1b" if r["total"] else "#166534", "#fee2e2" if r["total"] else "#dcfce7", True),
                    (str(r["reply"]) if r["reply"] else "—", ui_table.sort_key_num(r["reply"]), center,
                     "#c2410c" if r["reply"] else "#cbd5e1", "#ffedd5" if r["reply"] else row_bg, bool(r["reply"])),
                    (str(r["present"]) if r["present"] else "—", ui_table.sort_key_num(r["present"]), center,
                     "#5b21b6" if r["present"] else "#cbd5e1", "#ede9fe" if r["present"] else row_bg, bool(r["present"])),
                    (str(r["dist"]) if r["dist"] else "—", ui_table.sort_key_num(r["dist"]), center,
                     "#0369a1" if r["dist"] else "#cbd5e1", "#e0f2fe" if r["dist"] else row_bg, bool(r["dist"])),
                    (str(r.get("note", 0)) if r.get("note") else "—", ui_table.sort_key_num(r.get("note", 0)), center,
                     "#b45309" if r.get("note") else "#cbd5e1", "#fef3c7" if r.get("note") else row_bg, bool(r.get("note"))),
                    (str(r["visit"]) if r["visit"] else "—", ui_table.sort_key_num(r["visit"]), center,
                     "#0f766e" if r["visit"] else "#cbd5e1", "#ccfbf1" if r["visit"] else row_bg, bool(r["visit"])),
                ])
                for j, (txt, sk, align, fg, bg, is_bold) in enumerate(cells):
                    it = ui_table.make_item(txt, sk, align, user_data=i if j == 0 else None)
                    if fg:
                        it.setForeground(QColor(fg))
                    if bg:
                        it.setBackground(QColor(bg))
                    if is_bold:
                        it.setFont(bold)
                    tbl.setItem(i, j, it)
        h = self._autosize_table(tbl, row_h=36, min_rows=3, max_rows=14)
        self.table_stack.setMinimumHeight(h)
        self.table_stack.setMaximumHeight(h)
        ctrl._fit()
        if rows:
            tbl.selectRow(0)
        self._render_details()

    def _render_details(self) -> None:
        row = self._selected_row_data()
        if row is None:
            self._detail_items = []
            self.detail_title.setText("لا توجد بنود متأخرة مطابقة لعرض تفاصيلها.")
            self.detail_table.setRowCount(0)
            self._autosize_table(self.detail_table, row_h=36, min_rows=2, max_rows=18)
            return
        items = [it for it in row["items"] if (self._active_type is None or it["type"] == self._active_type)]
        self._detail_items = items
        self.detail_title.setText(
            f"📌  تفاصيل متأخرات «{row['name']}» ({len(items)} بند)"
            + (f"  —  ↩ ردود: {row['reply']}  |  👁 عرض: {row['present']}  |  📬 توزيعات: {row['dist']}  |  📝 ملاحظات: {row.get('note', 0)}  |  🏢 زيارات: {row['visit']}" if items else "  —  ✔ لا توجد متأخرات")
        )
        bold = QFont(); bold.setBold(True)
        with self._detail_ctrl.populating():
            self.detail_table.setRowCount(len(items))
            for i, it in enumerate(items):
                m = mr.TYPE_META[it["type"]]
                type_txt = f"{m['icon']}  {m['short']}"
                row_bg = "#ffffff" if i % 2 == 0 else "#f8fafc"
                vals = [
                    (type_txt, ui_table.sort_key_text(type_txt), m["fg"], m["bg"], True),
                    (it["kind_label"], ui_table.sort_key_text(it["kind_label"]), "#334155", row_bg, False),
                    (it["number"], ui_table.sort_key_text(it["number"]), "#0f2547", row_bg, True),
                    (it["title"], ui_table.sort_key_text(it["title"]), "#0f172a", row_bg, False),
                    (it["wait_text"] or "—", ui_table.sort_key_num(it["age_sec"]), "#b45309", "#fffbeb" if it["age_sec"] >= 7 * 86400 else row_bg, True),
                    (it["state_label"], ui_table.sort_key_text(it["state_label"]), m["fg"], row_bg, False),
                ]
                for j, (txt, sk, fg, bg, is_bold) in enumerate(vals):
                    cell = ui_table.make_item(txt, sk, Qt.AlignmentFlag.AlignCenter if j in (0, 1, 2, 4) else None,
                                              user_data=i if j == 0 else None)
                    cell.setForeground(QColor(fg))
                    cell.setBackground(QColor(bg))
                    if is_bold:
                        cell.setFont(bold)
                    self.detail_table.setItem(i, j, cell)
        self._autosize_table(self.detail_table, row_h=36, min_rows=3, max_rows=20)
        self._detail_ctrl._fit()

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
        dlg.set_data(self.data)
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
