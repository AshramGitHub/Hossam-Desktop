"""صفحة «استخراج ونسخ ملفاتي»: متاحة لأي حساب لتجميع ونسخ مكاتباته وإشاراته ومرفقاتها على جنب في مجلد منظم."""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout,
                               QLabel, QLineEdit, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import bundle_export as be
from .ui import DateRangeFilter, busy_cursor, fmt, info, make_button, page_title, safe, toast


class BundleExportPage(QWidget):
    """استخراج ونسخ المكاتبات والإشارات ومرفقاتها (حسب نطاق الحساب أو جهة أو شركة/جهة زيارة) إلى مجلد خارجي."""

    def __init__(self):
        super().__init__()
        self.setObjectName("page")
        self._last_output: str = ""
        self._pos_checks: list[tuple[int, QCheckBox]] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 12, 18, 12)
        root.setSpacing(10)

        # الهيدر
        top = QHBoxLayout()
        titles = QVBoxLayout(); titles.setSpacing(2)
        titles.addWidget(page_title("📦  استخراج ونسخ ملفاتي"))
        sub = QLabel(
            "جمّع وانسخ المكاتبات والإشارات ومرفقاتها وفهرس Excel في مجلد مستقل (حسب فرعك أو عملك الإضافي أو كشخص، "
            "أو حسب جهة معينة، أو مكاتبات شركة/جهة مرتبطة بزيارة) دون التأثير على بيانات البرنامج."
        )
        sub.setObjectName("pageSub"); sub.setWordWrap(True)
        titles.addWidget(sub)
        top.addLayout(titles, 1)
        self.btn_open_last = make_button("📂  فتح آخر مجلد استخراج", self._open_last_dir, "gray")
        self.btn_open_last.setVisible(False)
        top.addWidget(self.btn_open_last)
        root.addLayout(top)

        # بطاقة خيارات النطاق والفلاتر
        card = QFrame(); card.setObjectName("card")
        cl = QVBoxLayout(card); cl.setContentsMargins(14, 10, 14, 10); cl.setSpacing(8)

        # 1) نطاق الحساب
        s_hdr = QLabel("1) نطاق الاستخراج:"); s_hdr.setObjectName("sectionTitle")
        cl.addWidget(s_hdr)
        self.cb_use_scope = QCheckBox("حصر الاستخراج في نطاق حسابي فقط (إلغاء العلامة يسمح بالتجميع العام بالجهة أو الشركة/الزيارة)")
        self.cb_use_scope.setChecked(True)
        self.cb_use_scope.toggled.connect(self._on_scope_mode_changed)
        cl.addWidget(self.cb_use_scope)

        self.scope_box = QWidget()
        self.scope_row = QHBoxLayout(self.scope_box); self.scope_row.setContentsMargins(12, 0, 0, 0); self.scope_row.setSpacing(14)
        self.cb_branch = QCheckBox("فرعي")
        self.cb_dept = QCheckBox("قسمي")
        self.cb_person = QCheckBox("كشخص")
        for cb in (self.cb_branch, self.cb_dept, self.cb_person):
            cb.toggled.connect(self.refresh_preview)
            self.scope_row.addWidget(cb)
        self.pos_host = QWidget()
        self.pos_lay = QHBoxLayout(self.pos_host); self.pos_lay.setContentsMargins(0, 0, 0, 0); self.pos_lay.setSpacing(10)
        self.scope_row.addWidget(self.pos_host)
        self.scope_row.addStretch()
        cl.addWidget(self.scope_box)

        # 2) فلاتر التصفية
        f_hdr = QLabel("2) فلاتر التصفية (اختياري — تعمل مع نطاق الحساب أو بدونه):"); f_hdr.setObjectName("sectionTitle")
        cl.addWidget(f_hdr)

        row1 = QHBoxLayout(); row1.setSpacing(10)
        self.f_kind = QComboBox()
        for lbl, val in (("كل السجلات (مكاتبات + إشارات)", "all"), ("المكاتبات فقط", "correspondence"), ("الإشارات فقط", "signal")):
            self.f_kind.addItem(lbl, val)
        self.f_type = QComboBox()
        for lbl, val in (("الكل (وارد + صادر)", ""), ("وارد فقط", "وارد"), ("صادر فقط", "صادر")):
            self.f_type.addItem(lbl, val)
        self.f_entity = QComboBox(); self.f_entity.setMinimumWidth(180)
        self.f_company = QComboBox(); self.f_company.setMinimumWidth(180)
        self.f_ventity = QComboBox(); self.f_ventity.setMinimumWidth(180)

        for lbl, w in (
            ("نوع السجل", self.f_kind),
            ("الاتجاه", self.f_type),
            ("جهة معينة (مرسلة/وارد إليها)", self.f_entity),
            ("شركة مرتبطة بزيارة", self.f_company),
            ("جهة عامة مرتبطة بزيارة", self.f_ventity),
        ):
            b = QVBoxLayout(); b.setSpacing(2)
            l = QLabel(lbl); l.setObjectName("fieldLabel")
            b.addWidget(l); b.addWidget(w)
            row1.addLayout(b, 1)
        cl.addLayout(row1)

        row2 = QHBoxLayout(); row2.setSpacing(10)
        self.f_dates = DateRangeFilter("الفترة:")
        self.f_search = QLineEdit(); self.f_search.setPlaceholderText("بحث بالرقم أو العنوان أو الموضوع (اختياري)...")
        self.f_search.setMinimumHeight(34)
        self.btn_preview = make_button("🔎  معاينة السجلات", self.refresh_preview, "primary")
        self.btn_clear = make_button("مسح الفلاتر", self._clear_filters, "gray")
        row2.addWidget(self.f_dates, 1)
        row2.addWidget(self.f_search, 1)
        row2.addWidget(self.btn_preview)
        row2.addWidget(self.btn_clear)
        cl.addLayout(row2)

        for c in (self.f_kind, self.f_type, self.f_entity, self.f_company, self.f_ventity):
            c.currentIndexChanged.connect(lambda *_a: self.refresh_preview())
        self.f_dates.changed.connect(self.refresh_preview)
        self.f_search.returnPressed.connect(self.refresh_preview)
        root.addWidget(card)

        # شريط الملخص + خيارات التصدير + زر الاستخراج
        act = QHBoxLayout(); act.setSpacing(10)
        self.summary_lbl = QLabel("اضغط «معاينة السجلات» لعرض النتيجة.")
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
        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels([
            "النوع", "الاتجاه", "الرقم", "التاريخ", "العنوان", "الجهة المرسلة", "الموجهة/الوارد إليها", "المرفقات"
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

        # تهيئة نطاق الحساب
        has_any_scope = False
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
                has_any_scope = True
            else:
                cb.setVisible(False)
                cb.setChecked(False)
            cb.blockSignals(False)

        while self.pos_lay.count():
            w = self.pos_lay.takeAt(0).widget()
            if w:
                w.deleteLater()
        self._pos_checks.clear()
        for p in opts["positions"]:
            cb = QCheckBox(f"عمل إضافي: {p['name']}")
            cb.setChecked(True)
            cb.toggled.connect(self.refresh_preview)
            self.pos_lay.addWidget(cb)
            self._pos_checks.append((p["id"], cb))
            has_any_scope = True

        self.cb_use_scope.blockSignals(True)
        self.cb_use_scope.setChecked(has_any_scope)
        self.cb_use_scope.setEnabled(has_any_scope)
        if not has_any_scope:
            self.cb_use_scope.setText("هذا الحساب غير مرتبط بفرع/شخص — الاستخراج يعمل بالبحث والفلاتر العامة")
        self.cb_use_scope.blockSignals(False)
        self.scope_box.setVisible(has_any_scope and self.cb_use_scope.isChecked())

        for combo, first, items in (
            (self.f_entity, "— كل الجهات —", opts["entities"]),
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
        self.refresh_preview()

    def _clear_filters(self) -> None:
        for c in (self.f_kind, self.f_type, self.f_entity, self.f_company, self.f_ventity):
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
            "kind": self.f_kind.currentData() or "all",
            "rec_type": self.f_type.currentData() or "",
            "entity_id": self.f_entity.currentData(),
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
            vals = [
                r["kind_label"], r["type"], r["number"], fmt(r["date"]),
                r["title"], r["origin_entity"] or "—", r["directed_entity"] or "—", att_txt,
            ]
            for c, v in enumerate(vals):
                item = QTableWidgetItem(str(v))
                if c in (0, 1, 2, 3, 7):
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
