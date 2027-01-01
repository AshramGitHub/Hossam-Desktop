"""صفحة «استخراج ونسخ ملفاتي»: متاحة لأي حساب لتجميع ونسخ مكاتباته وإشاراته ومرفقاتها في مجلدات منظمة."""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QFrame, QGridLayout,
                               QHBoxLayout, QLabel, QLineEdit, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import bundle_export as be
from .ui import DateRangeFilter, busy_cursor, fmt, info, make_button, page_title, safe, toast


class BundleExportPage(QWidget):
    """استخراج ونسخ المكاتبات والإشارات ومرفقاتها في مجلدات منظمة (الأفرع / الأقسام / الضباط / الأعمال الإضافية ← مكاتبات/إشارات ← وارد/صادر)."""

    def __init__(self):
        super().__init__()
        self.setObjectName("page")
        self._last_output: str = ""
        self._pos_checks: list[tuple[int, QCheckBox]] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 10, 16, 10)
        root.setSpacing(8)

        # الهيدر
        top = QHBoxLayout()
        titles = QVBoxLayout(); titles.setSpacing(2)
        titles.addWidget(page_title("📦  استخراج ونسخ ملفاتي"))
        sub = QLabel(
            "استخرج وانسخ المكاتبات والإشارات ومرفقاتها وفهرس Excel في مجلدات مقسّمة تلقائيًا "
            "(الفرع / القسم / الضابط / العمل الإضافي ← مكاتبات وإشارات ← وارد وصادر) دون المساس بأصل البيانات."
        )
        sub.setObjectName("pageSub"); sub.setWordWrap(True)
        titles.addWidget(sub)
        top.addLayout(titles, 1)
        self.btn_open_last = make_button("📂  فتح آخر مجلد استخراج", self._open_last_dir, "gray")
        self.btn_open_last.setVisible(False)
        top.addWidget(self.btn_open_last)
        root.addLayout(top)

        # بطاقة خيارات النطاق والفلاتر (بشبكة متجاوبة لا تخرج عن حدود الشاشة)
        card = QFrame(); card.setObjectName("card")
        cl = QVBoxLayout(card); cl.setContentsMargins(12, 8, 12, 8); cl.setSpacing(7)

        # 1) نطاق الحساب
        s_hdr = QLabel("1) نطاق الاستخراج:"); s_hdr.setObjectName("sectionTitle")
        cl.addWidget(s_hdr)
        self.cb_use_scope = QCheckBox("حصر الاستخراج في نطاق حسابي فقط (إلغاء العلامة يفتح فلاتر الأفرع والأقسام والضباط والأعمال الإضافية)")
        self.cb_use_scope.setChecked(True)
        self.cb_use_scope.toggled.connect(self._on_scope_mode_changed)
        cl.addWidget(self.cb_use_scope)

        # مربعات نطاق الحساب في Grid (تلتف تلقائيًا كل 3 عناصر حتى لا تتجاوز الشاشة)
        self.scope_box = QWidget()
        self.scope_grid = QGridLayout(self.scope_box)
        self.scope_grid.setContentsMargins(8, 2, 8, 2)
        self.scope_grid.setHorizontalSpacing(14)
        self.scope_grid.setVerticalSpacing(4)
        self.cb_branch = QCheckBox("فرعي")
        self.cb_dept = QCheckBox("قسمي")
        self.cb_person = QCheckBox("كشخص")
        for cb in (self.cb_branch, self.cb_dept, self.cb_person):
            cb.toggled.connect(self.refresh_preview)
        cl.addWidget(self.scope_box)

        # فلاتر الأفرع/الأقسام/الضباط/الأعمال الإضافية (تظهر عند إلغاء «حصر الاستخراج في نطاق حسابي فقط»)
        self.global_targets_box = QWidget()
        gt_grid = QGridLayout(self.global_targets_box)
        gt_grid.setContentsMargins(0, 2, 0, 2); gt_grid.setHorizontalSpacing(10); gt_grid.setVerticalSpacing(4)
        self.f_branch = QComboBox()
        self.f_dept = QComboBox()
        self.f_person = QComboBox()
        self.f_position = QComboBox()
        for col, (lbl, w) in enumerate((
            ("الفرع", self.f_branch),
            ("القسم", self.f_dept),
            ("الضابط / الشخص", self.f_person),
            ("العمل الإضافي", self.f_position),
        )):
            l = QLabel(lbl); l.setObjectName("fieldLabel")
            gt_grid.addWidget(l, 0, col)
            gt_grid.addWidget(w, 1, col)
            gt_grid.setColumnStretch(col, 1)
        self.global_targets_box.setVisible(False)
        cl.addWidget(self.global_targets_box)

        # 2) فلاتر التصفية التفصيلية
        f_hdr = QLabel("2) فلاتر التصفية (الجهات المفصولة + الزيارات + النوع والفترة):"); f_hdr.setObjectName("sectionTitle")
        cl.addWidget(f_hdr)

        fgrid = QGridLayout(); fgrid.setContentsMargins(0, 0, 0, 0); fgrid.setHorizontalSpacing(10); fgrid.setVerticalSpacing(5)
        self.f_kind = QComboBox()
        for lbl, val in (("كل السجلات (مكاتبات + إشارات)", "all"), ("المكاتبات فقط", "correspondence"), ("الإشارات فقط", "signal")):
            self.f_kind.addItem(lbl, val)
        self.f_type = QComboBox()
        for lbl, val in (("الكل (وارد + صادر)", ""), ("وارد فقط", "وارد"), ("صادر فقط", "صادر")):
            self.f_type.addItem(lbl, val)
        self.f_origin = QComboBox()
        self.f_directed = QComboBox()
        self.f_recipient = QComboBox()
        self.f_receiving = QComboBox()
        self.f_company = QComboBox()
        self.f_ventity = QComboBox()

        row1_items = [
            ("نوع السجل", self.f_kind),
            ("الاتجاه", self.f_type),
            ("شركة مرتبطة بزيارة", self.f_company),
            ("جهة عامة مرتبطة بزيارة", self.f_ventity),
        ]
        row2_items = [
            ("الجهة الوارد منها", self.f_origin),
            ("الجهة الوارد إليها", self.f_directed),
            ("الجهة الصادر إليها", self.f_recipient),
            ("الجهة المستلمة فعليًا", self.f_receiving),
        ]
        for col, (lbl, w) in enumerate(row1_items):
            l = QLabel(lbl); l.setObjectName("fieldLabel")
            fgrid.addWidget(l, 0, col); fgrid.addWidget(w, 1, col)
            fgrid.setColumnStretch(col, 1)
        for col, (lbl, w) in enumerate(row2_items):
            l = QLabel(lbl); l.setObjectName("fieldLabel")
            fgrid.addWidget(l, 2, col); fgrid.addWidget(w, 3, col)
        cl.addLayout(fgrid)

        row3 = QHBoxLayout(); row3.setSpacing(8)
        self.f_dates = DateRangeFilter("الفترة:")
        self.f_search = QLineEdit(); self.f_search.setPlaceholderText("بحث بالرقم أو العنوان أو الموضوع (اختياري)...")
        self.f_search.setMinimumHeight(32)
        self.btn_preview = make_button("🔎  معاينة", self.refresh_preview, "primary")
        self.btn_clear = make_button("مسح الفلاتر", self._clear_filters, "gray")
        row3.addWidget(self.f_dates, 1)
        row3.addWidget(self.f_search, 1)
        row3.addWidget(self.btn_preview)
        row3.addWidget(self.btn_clear)
        cl.addLayout(row3)

        for c in (
            self.f_branch, self.f_dept, self.f_person, self.f_position,
            self.f_kind, self.f_type, self.f_origin, self.f_directed,
            self.f_recipient, self.f_receiving, self.f_company, self.f_ventity,
        ):
            c.currentIndexChanged.connect(lambda *_a: self.refresh_preview())
        self.f_dates.changed.connect(self.refresh_preview)
        self.f_search.returnPressed.connect(self.refresh_preview)
        root.addWidget(card)

        # شريط الملخص + خيارات التصدير + زر الاستخراج
        act = QHBoxLayout(); act.setSpacing(10)
        self.summary_lbl = QLabel("اضغط «معاينة» لعرض النتيجة.")
        self.summary_lbl.setStyleSheet("font-weight: bold; color: #1e3a8a; font-size: 13px;")
        self.cb_attachments = QCheckBox("نسخ ملفات المرفقات")
        self.cb_attachments.setChecked(True)
        self.cb_excel = QCheckBox("إنشاء فهرس Excel")
        self.cb_excel.setChecked(True)
        self.btn_export = make_button("📦  استخراج ونسخ إلى مجلد...", self._run_export, "success")
        act.addWidget(self.summary_lbl, 1)
        act.addWidget(self.cb_attachments)
        act.addWidget(self.cb_excel)
        act.addWidget(self.btn_export)
        root.addLayout(act)

        # جدول المعاينة
        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels([
            "النوع", "الاتجاه", "الرقم", "التاريخ", "العنوان",
            "الوارد منها", "الوارد/الصادر إليها", "التصنيف (المجلد)", "المرفقات"
        ])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setStretchLastSection(True)
        root.addWidget(self.table, 1)

        self._load_options()
        self.refresh_preview()

    def _load_options(self) -> None:
        opts = be.account_bundle_options()

        # إعادة ترتيب مربعات نطاق الحساب داخل Grid (3 أعمدة في كل صف)
        while self.scope_grid.count():
            item = self.scope_grid.takeAt(0)
            w = item.widget()
            if w and w not in (self.cb_branch, self.cb_dept, self.cb_person):
                w.deleteLater()
        self._pos_checks.clear()

        active_cbs: list[QCheckBox] = []
        for cb, item, prefix in (
            (self.cb_branch, opts["branch"], "فرعي"),
            (self.cb_dept, opts["department"], "قسمي"),
            (self.cb_person, opts["person"], "كشخص"),
        ):
            cb.blockSignals(True)
            if item:
                cb.setText(f"{prefix}: {item['name']}")
                cb.setVisible(True)
                cb.setChecked(True)
                active_cbs.append(cb)
            else:
                cb.setVisible(False)
                cb.setChecked(False)
            cb.blockSignals(False)

        for p in opts["positions"]:
            cb = QCheckBox(f"عمل إضافي: {p['name']}")
            cb.setChecked(True)
            cb.toggled.connect(self.refresh_preview)
            self._pos_checks.append((p["id"], cb))
            active_cbs.append(cb)

        for idx, cb in enumerate(active_cbs):
            self.scope_grid.addWidget(cb, idx // 3, idx % 3)

        has_any_scope = bool(active_cbs)
        self.cb_use_scope.blockSignals(True)
        self.cb_use_scope.setChecked(has_any_scope)
        self.cb_use_scope.setEnabled(has_any_scope)
        if not has_any_scope:
            self.cb_use_scope.setText("هذا الحساب غير مرتبط بفرع/شخص — يمكنك التصفية بأي فرع أو قسم أو ضابط أو عمل إضافي أو جهة أدناه")
        self.cb_use_scope.blockSignals(False)
        self.scope_box.setVisible(has_any_scope and self.cb_use_scope.isChecked())
        self.global_targets_box.setVisible(not self.cb_use_scope.isChecked())

        for combo, first, items in (
            (self.f_branch, "— كل الأفرع —", opts["branches"]),
            (self.f_dept, "— كل الأقسام —", opts["departments"]),
            (self.f_person, "— كل الضباط/الأشخاص —", opts["persons"]),
            (self.f_position, "— كل الأعمال الإضافية —", opts["all_positions"]),
            (self.f_origin, "— كل الجهات —", opts["entities"]),
            (self.f_directed, "— كل الجهات —", opts["entities"]),
            (self.f_recipient, "— كل الجهات —", opts["entities"]),
            (self.f_receiving, "— كل الجهات —", opts["entities"]),
            (self.f_company, "— كل الشركات —", opts["companies"]),
            (self.f_ventity, "— كل جهات الزيارات العامة —", opts["visit_entities"]),
        ):
            cur = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(first, None)
            for it in items:
                combo.addItem(it["name"], it["id"])
            idx = combo.findData(cur)
            combo.setCurrentIndex(idx if idx >= 0 else 0)
            combo.blockSignals(False)

    def _on_scope_mode_changed(self, checked: bool) -> None:
        self.scope_box.setVisible(checked)
        self.global_targets_box.setVisible(not checked)
        self.refresh_preview()

    def _clear_filters(self) -> None:
        for c in (
            self.f_branch, self.f_dept, self.f_person, self.f_position,
            self.f_kind, self.f_type, self.f_origin, self.f_directed,
            self.f_recipient, self.f_receiving, self.f_company, self.f_ventity,
        ):
            c.blockSignals(True); c.setCurrentIndex(0); c.blockSignals(False)
        self.f_dates.clear()
        self.f_search.clear()
        self.refresh_preview()

    def current_filters(self) -> dict:
        d_from, d_to = self.f_dates.values()
        return {
            "use_account_scope": self.cb_use_scope.isChecked(),
            "include_branch": self.cb_branch.isChecked(),
            "include_department": self.cb_dept.isChecked(),
            "include_person": self.cb_person.isChecked(),
            "position_ids": [pid for pid, cb in self._pos_checks if cb.isChecked()],
            "branch_id": self.f_branch.currentData(),
            "department_id": self.f_dept.currentData(),
            "person_id": self.f_person.currentData(),
            "position_id": self.f_position.currentData(),
            "kind": self.f_kind.currentData() or "all",
            "rec_type": self.f_type.currentData() or "",
            "origin_entity_id": self.f_origin.currentData(),
            "directed_entity_id": self.f_directed.currentData(),
            "recipient_entity_id": self.f_recipient.currentData(),
            "receiving_entity_id": self.f_receiving.currentData(),
            "visit_company_id": self.f_company.currentData(),
            "visit_entity_id": self.f_ventity.currentData(),
            "date_from": d_from,
            "date_to": d_to,
            "text": self.f_search.text().strip(),
        }

    @safe
    def refresh(self) -> None:
        self._load_options()
        self.refresh_preview()

    @safe
    def refresh_preview(self) -> None:
        data = be.preview_bundle(self.current_filters())
        recs = data["records"]
        self.summary_lbl.setText(
            f"المطابق: {data['total_records']} سجل  (مكاتبات: {data['correspondence_count']} | إشارات: {data['signal_count']})   •   "
            f"ملفات جاهزة للنسخ: {data['copyable_files']}"
            + (f"   |   غير موجودة: {data['missing_files']}" if data["missing_files"] else "")
            + (f"   |   روابط: {data['url_links']}" if data["url_links"] else "")
        )
        self.btn_export.setEnabled(bool(recs))
        self.table.setRowCount(len(recs))
        for i, r in enumerate(recs):
            ok_cnt = sum(1 for a in r["attachments"] if a["status"] == "file")
            miss_cnt = sum(1 for a in r["attachments"] if a["status"] == "missing")
            att_txt = f"{ok_cnt} ملف" + (f" (⚠ {miss_cnt} مفقود)" if miss_cnt else "") if r["attachments"] else "—"
            to_ent = r.get("directed_entity") or r.get("recipient_entity") or r.get("receiving_entity") or "—"
            buckets_txt = " | ".join(f"{br}: {bn}" for br, bn in (r.get("buckets") or []))
            vals = [
                r["kind_label"], r["type"], r["number"], fmt(r["date"]),
                r["title"], r["origin_entity"] or "—", to_ent, buckets_txt, att_txt,
            ]
            for c, v in enumerate(vals):
                item = QTableWidgetItem(str(v))
                if c in (0, 1, 2, 3, 8):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(i, c, item)
        self.table.resizeColumnsToContents()

    @safe
    def _run_export(self) -> None:
        dest = QFileDialog.getExistingDirectory(self, "اختر المجلد الذي تريد استخراج ونسخ الملفات إليه")
        if not dest:
            return
        with busy_cursor():
            res = be.export_bundle(
                self.current_filters(),
                dest,
                include_attachments=self.cb_attachments.isChecked(),
                include_excel=self.cb_excel.isChecked(),
            )
        self._last_output = res["output_dir"]
        self.btn_open_last.setVisible(True)
        toast(self.window(), f"تم استخراج {res['total_records']} سجل ونسخ {res['copied_files']} ملف بنجاح")
        msg = (
            f"تم الاستخراج والنسخ بنجاح إلى:\n{res['output_dir']}\n\n"
            f"• إجمالي السجلات: {res['total_records']} (مكاتبات: {res['correspondence_count']} | إشارات: {res['signal_count']})\n"
            f"• الملفات المنسوخة: {res['copied_files']}\n"
        )
        if res["missing_count"]:
            msg += f"• ملفات غير موجودة لم تُنسخ: {res['missing_count']} (مذكورة في تقرير_النسخ.txt)\n"
        info(self, msg, "تم الاستخراج بنجاح")

    def _open_last_dir(self) -> None:
        if self._last_output and Path(self._last_output).exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.fspath(self._last_output)))
