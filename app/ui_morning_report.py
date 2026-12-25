"""واجهة «التقرير الصباحي — بيان متأخرات المركب للقائد»:
4 تبويبات (الأفرع / الأقسام / الضباط / الأعمال الإضافية) مع تمييز بالألوان لنوع كل متأخر (رد / عرض / توزيعة / زيارة)،
وجدول تفاصيل تفاعلي عند اختيار أي صف، مع تصدير PDF و Excel جاهز للعرض الصباحي."""
from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QSplitter, QTableWidget, QVBoxLayout, QWidget)

from . import morning_report as mr, textutil, ui_table
from .ui import SegmentBar, ask, busy_cursor, make_button, make_card, page_title, safe


class MorningReportDialog(QDialog):
    """نافذة التقرير الصباحي (موقف متأخرات المركب) للقائد."""

    def __init__(self, parent=None, scoped: bool = False):
        super().__init__(parent)
        self.scoped = scoped
        self.data: dict = {}
        self._shown_rows: list[dict] = []
        self.setWindowTitle("☀  التقرير الصباحي — بيان متأخرات المركب")
        self.resize(1160, 740)
        self.setMinimumSize(860, 560)

        # ---- الرأس + بطاقات الملخص الملوّنة
        top = QHBoxLayout()
        titles = QVBoxLayout(); titles.setSpacing(0)
        self.sub = QLabel("بيان شامل بمتأخرات المركب مقسّم حسب الأفرع والأقسام والضباط والأعمال الإضافية — اضغط على أي صف لعرض تفاصيل متأخراته.")
        self.sub.setObjectName("pageSub"); self.sub.setWordWrap(True)
        titles.addWidget(page_title("☀  التقرير الصباحي — موقف المركب")); titles.addWidget(self.sub)
        top.addLayout(titles, 1)
        top.addWidget(make_button("📕  تصدير PDF للطباعة", self.export_pdf, "primary"))
        top.addWidget(make_button("📊  تصدير Excel", self.export_excel, "success"))
        top.addWidget(make_button("🔄  تحديث", self.refresh, "gray"))

        self.kpi_row = QHBoxLayout(); self.kpi_row.setSpacing(10)

        # ---- التبويبات الأربعة + خيارات التصفية
        self.segments = SegmentBar([(k, title) for k, title, _one in mr.GROUPS], "branch")
        self.segments.changed.connect(self._render_group)

        bar = QHBoxLayout(); bar.setSpacing(10)
        self.only_delayed = QCheckBox("عرض من عليه متأخرات فقط")
        self.only_delayed.setChecked(True)
        self.only_delayed.toggled.connect(self._render_group)
        self.search = QLineEdit(); self.search.setMinimumHeight(32); self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText("ابحث بالاسم أو الفرع...")
        self.search.textChanged.connect(self._render_group)
        bar.addWidget(self.only_delayed); bar.addWidget(self.search, 1)

        # ---- مفتاح الألوان
        legend = QHBoxLayout(); legend.setSpacing(8)
        legend.addWidget(QLabel("دليل الألوان:"))
        for key in ("reply", "present", "dist", "visit"):
            m = mr.TYPE_META[key]
            pill = QLabel(f" {m['icon']}  {m['label']} ")
            pill.setStyleSheet(f"background: {m['bg']}; color: {m['fg']}; border: 1px solid {m['border']}; "
                               f"border-radius: 10px; padding: 2px 10px; font-weight: bold; font-size: 12px;")
            legend.addWidget(pill)
        legend.addStretch(1)

        # ---- الجدول الرئيسي (الأفرع / الأقسام / الضباط / الأعمال الإضافية)
        self.table = QTableWidget(0, 8)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(False); self.table.setShowGrid(False)
        self.table.verticalHeader().setVisible(False); self.table.verticalHeader().setDefaultSectionSize(36)
        self.table.itemSelectionChanged.connect(self._render_details)
        self._table_ctrl = ui_table.configure_table(
            self.table, "morning_report_main",
            {0: 46, 1: 230, 2: 150, 3: 88, 4: 88, 5: 88, 6: 96, 7: 88},
            sortable=True, default_sort=None, stretch_last=False, min_width=44, fit_width=True,
        )

        # ---- جدول التفاصيل السفلي للصف المختار
        det_box = QWidget(); dl = QVBoxLayout(det_box); dl.setContentsMargins(0, 4, 0, 0); dl.setSpacing(6)
        self.detail_title = QLabel("اختر صفًا من الجدول أعلاه لعرض تفاصيل البنود المتأخرة عليه")
        self.detail_title.setObjectName("sectionTitle")
        self.detail_table = QTableWidget(0, 6)
        self.detail_table.setHorizontalHeaderLabels(["النوع", "الوحدة", "الرقم", "الموضوع / العنوان", "مدة الانتظار", "الحالة"])
        self.detail_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.detail_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.detail_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.detail_table.setAlternatingRowColors(False); self.detail_table.setShowGrid(False)
        self.detail_table.verticalHeader().setVisible(False); self.detail_table.verticalHeader().setDefaultSectionSize(32)
        self._detail_ctrl = ui_table.configure_table(
            self.detail_table, "morning_report_detail",
            {0: 95, 1: 85, 2: 85, 3: 360, 4: 130, 5: 170},
            sortable=True, default_sort=None, stretch_last=False, min_width=44, fit_width=True,
        )
        dl.addWidget(self.detail_title); dl.addWidget(self.detail_table, 1)

        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(self.table); split.addWidget(det_box)
        split.setStretchFactor(0, 3); split.setStretchFactor(1, 2)

        foot = QHBoxLayout(); foot.addStretch(1)
        foot.addWidget(make_button("إغلاق", self.accept, "gray"))

        lay = QVBoxLayout(self); lay.setContentsMargins(16, 12, 16, 12); lay.setSpacing(8)
        lay.addLayout(top); lay.addLayout(self.kpi_row); lay.addWidget(self.segments)
        lay.addLayout(bar); lay.addLayout(legend); lay.addWidget(split, 1); lay.addLayout(foot)

        self.refresh()

    @staticmethod
    def _kpi_card(title: str, value: int, fg: str, bg: str, border: str) -> QFrame:
        c = QFrame()
        c.setStyleSheet(f"QFrame {{ background: {bg}; border: 1px solid {border}; border-radius: 10px; }}")
        l = QVBoxLayout(c); l.setContentsMargins(10, 6, 10, 6); l.setSpacing(0)
        v = QLabel(str(value)); v.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.setStyleSheet(f"font-size: 22px; font-weight: bold; color: {fg}; border: none; background: transparent;")
        t = QLabel(title); t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        t.setStyleSheet(f"font-size: 12px; font-weight: bold; color: {fg}; border: none; background: transparent;")
        l.addWidget(v); l.addWidget(t)
        return c

    @safe
    def refresh(self) -> None:
        with busy_cursor():
            self.data = mr.collect(scoped=self.scoped)
        dt = self.data["generated_at"].strftime("%d/%m/%Y — %H:%M")
        self.sub.setText(f"تاريخ ووقت البيان: {dt} — اضغط على أي فرع أو قسم أو ضابط أو عمل إضافي لعرض تفاصيل متأخراته.")
        while self.kpi_row.count():
            w = self.kpi_row.takeAt(0).widget()
            if w:
                w.hide(); w.setParent(None); w.deleteLater()
        t = self.data["totals"]
        self.kpi_row.addWidget(self._kpi_card("إجمالي المتأخرات", t["total"], "#b91c1c", "#fef2f2", "#fecaca"), 1)
        for key, title in (("reply", "↩  ردود"), ("present", "👁  عرض"), ("dist", "📬  توزيعات"), ("visit", "🏢  زيارات")):
            m = mr.TYPE_META[key]
            self.kpi_row.addWidget(self._kpi_card(title, t[key], m["fg"], m["bg"], m["border"]), 1)
        # عدادات التبويبات = عدد الجهات التي عليها متأخرات في كل قسم
        self.segments.set_counts({
            k: sum(1 for r in self.data["sections"].get(k, []) if r["total"] > 0)
            for k, _title, _one in mr.GROUPS
        })
        self._render_group()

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
        rows = []
        for r in self.data["sections"].get(gtype, []):
            if only and r["total"] == 0:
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
                    (str(i + 1), ui_table.sort_key_num(i + 1), center, None, None, False),
                    (r["name"], ui_table.sort_key_text(r["name"]), None, None, None, True),
                    (r["extra"] or "—", ui_table.sort_key_text(r["extra"]), None, None, None, False),
                    (str(r["total"]) if r["total"] else "0", ui_table.sort_key_num(r["total"]), center,
                     "#b91c1c" if r["total"] else "#15803d", "#fef2f2" if r["total"] else "#f0fdf4", True),
                    (str(r["reply"]) if r["reply"] else "—", ui_table.sort_key_num(r["reply"]), center,
                     mr.TYPE_META["reply"]["fg"] if r["reply"] else "#94a3b8", mr.TYPE_META["reply"]["bg"] if r["reply"] else None, bool(r["reply"])),
                    (str(r["present"]) if r["present"] else "—", ui_table.sort_key_num(r["present"]), center,
                     mr.TYPE_META["present"]["fg"] if r["present"] else "#94a3b8", mr.TYPE_META["present"]["bg"] if r["present"] else None, bool(r["present"])),
                    (str(r["dist"]) if r["dist"] else "—", ui_table.sort_key_num(r["dist"]), center,
                     mr.TYPE_META["dist"]["fg"] if r["dist"] else "#94a3b8", mr.TYPE_META["dist"]["bg"] if r["dist"] else None, bool(r["dist"])),
                    (str(r["visit"]) if r["visit"] else "—", ui_table.sort_key_num(r["visit"]), center,
                     mr.TYPE_META["visit"]["fg"] if r["visit"] else "#94a3b8", mr.TYPE_META["visit"]["bg"] if r["visit"] else None, bool(r["visit"])),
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
        else:
            self._render_details()

    def _render_details(self) -> None:
        r = self.table.currentRow()
        row = None
        if 0 <= r < self.table.rowCount():
            first = self.table.item(r, 0)
            idx = first.data(Qt.ItemDataRole.UserRole) if first is not None else r
            if isinstance(idx, int) and 0 <= idx < len(self._shown_rows):
                row = self._shown_rows[idx]
        if row is None:
            self.detail_title.setText("لا توجد بنود متأخرة لعرض تفاصيلها.")
            self.detail_table.setRowCount(0)
            return
        items = row["items"]
        self.detail_title.setText(
            f"تفاصيل متأخرات «{row['name']}» ({len(items)} بند)"
            + (f"  —  ↩ ردود: {row['reply']}  |  👁 عرض: {row['present']}  |  📬 توزيعات: {row['dist']}  |  🏢 زيارات: {row['visit']}" if items else "  —  ✔ لا توجد متأخرات")
        )
        bold = QFont(); bold.setBold(True)
        with self._detail_ctrl.populating():
            self.detail_table.setRowCount(len(items))
            for i, it in enumerate(items):
                m = mr.TYPE_META[it["type"]]
                type_txt = f"{m['icon']}  {m['label']}"
                vals = [
                    (type_txt, ui_table.sort_key_text(type_txt)),
                    (it["kind_label"], ui_table.sort_key_text(it["kind_label"])),
                    (it["number"], ui_table.sort_key_text(it["number"])),
                    (it["title"], ui_table.sort_key_text(it["title"])),
                    (it["wait_text"] or "—", ui_table.sort_key_num(it["age_sec"])),
                    (it["state_label"], ui_table.sort_key_text(it["state_label"])),
                ]
                for j, (txt, sk) in enumerate(vals):
                    cell = ui_table.make_item(txt, sk, Qt.AlignmentFlag.AlignCenter if j in (0, 1, 2) else None)
                    cell.setBackground(QColor(m["bg"]))
                    if j == 0:
                        cell.setForeground(QColor(m["fg"])); cell.setFont(bold)
                    self.detail_table.setItem(i, j, cell)

    @safe
    def export_excel(self) -> None:
        with busy_cursor():
            path = mr.export_excel(self.data, only_with_delays=self.only_delayed.isChecked())
        if ask(self, f"تم تصدير التقرير الصباحي (Excel) بنجاح:\n{path}\n\nهل تريد فتح الملف الآن؟"):
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    @safe
    def export_pdf(self) -> None:
        with busy_cursor():
            path = mr.export_pdf(self.data, only_with_delays=self.only_delayed.isChecked())
        if ask(self, f"تم تصدير التقرير الصباحي (PDF) جاهزًا للطباعة بنجاح:\n{path}\n\nهل تريد فتح الملف الآن؟"):
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
