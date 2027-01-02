"""واجهة التوزيعات الإلكترونية: صفحة واحدة (مستقلة، وتُضمَّن كما هي في قسم «التوزيعات الإلكترونية» بمركز المتابعة) لعرض المستلمين وحالاتهم وفتح
المرفق ثم تأكيد الاطلاع. كل فحص الصلاحية في distribution.py (طبقة الخدمات)؛ الواجهة تعرض فقط."""
from __future__ import annotations

from datetime import timedelta

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QFrame, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
                               QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import dist_rules, distribution, security, services as sv, status_style, ui_table, workflow
from .ui import (ActiveFiltersBar, DateRangeFilter, FlowLayout, SegmentBar, _combo, ask, color_item, fmt_dt, info, make_button, make_card, page_title, safe)

# أحمر حتى تأكيد الاطلاع (فتح المرفق وحده ليس تأكيدًا)، ثم أخضر
STATUS_COLORS = {s: status_style.review_color(s) for s in (dist_rules.NEW, dist_rules.OPENED, dist_rules.CONFIRMED)}


# ====================================================================== صفحة «التوزيعات الإلكترونية» (المرحلة 3)
KIND_STYLE = {"correspondence": ("📨  مكاتبة", "#1e40af", "#dbeafe"), "signal": ("📡  إشارة", "#0f766e", "#ccfbf1")}
LATE_RED = status_style.RED


class TimelineDialog(QDialog):
    """السجل الزمني لمستلم واحد (للقراءة فقط): الإضافة، فتح المرفق، تأكيد الاطلاع (الحساب والشخص الفعلي)، الإزالة/التعديل."""
    COLS = ["الوقت", "الحدث", "الحساب", "الشخص الفعلي", "المرفق"]

    def __init__(self, parent, title: str, entries: list[dict]):
        super().__init__(parent)
        self.setWindowTitle("السجل الزمني للمستلم")
        self.resize(860, 420)
        table = QTableWidget(len(entries), len(self.COLS))
        table.setHorizontalHeaderLabels(self.COLS)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setAlternatingRowColors(True); table.verticalHeader().setVisible(False)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for i, e in enumerate(entries):
            for j, text in enumerate([fmt_dt(e["at"]), e["label"], e["account"] or "—", e["actor"] or "—", e["attachment"] or "—"]):
                item = QTableWidgetItem(text)
                if j == 1:
                    color_item(item, {"confirmed": status_style.GREEN, "removed": status_style.GRAY}.get(e["event"], "#1e40af"))
                table.setItem(i, j, item)
        self.table = table
        head = QLabel(title); head.setObjectName("sectionTitle"); head.setWordWrap(True)
        note = QLabel("السجل للقراءة فقط ولا يمكن تعديله أو محوه. فتح المرفق حدث مستقل عن تأكيد الاطلاع."); note.setStyleSheet("color: #475569;")
        lay = QVBoxLayout(self); lay.addWidget(head); lay.addWidget(note); lay.addWidget(table, 1)
        lay.addWidget(make_button("إغلاق", self.accept, "gray"))


def style_pcard(frame: QFrame, color: str) -> None:
    """نمط البطاقة الموحّد في مركز المتابعة (نفس بطاقات الردود والعروض والزيارات والطلعات): إطار فاتح وشريط ملوّن على اليمين."""
    frame.setObjectName("pcard")
    frame.setStyleSheet(f"QFrame#pcard {{ background: #ffffff; border: 1px solid #e2e8f0; border-right: 6px solid {color}; border-radius: 12px; }}")


def pill(text: str, bg: str, fg: str = "white") -> QLabel:
    """شارة صغيرة مدوّرة (نوع السجل / الحالة / العدد) بنفس نمط شارات بقية البطاقات."""
    lab = QLabel(text)
    lab.setStyleSheet(f"background: {bg}; color: {fg}; border-radius: 9px; padding: 1px 9px; font-weight: bold;")
    return lab


def overall_state(st: dict) -> tuple[str, str]:
    """حالة التوزيعة كلها (نص ولون) من مؤشرات مستلميها الفعّالين: لا مفهوم تأخر ولا مهلة، والتأكيد وحده ينهيها."""
    if not st["total"]:
        return "ملغاة/معدّلة", status_style.GRAY
    if not st["pending"]:
        return "✔ تم تأكيد الاطلاع", status_style.GREEN
    return f"⏳ بانتظار التأكيد ({st['pending']})", LATE_RED


class _ClickHead(QWidget):
    """رأس الكارت القابل للضغط: ضغطة واحدة = فتح المرفق وتسجيل الاطلاع (الأزرار داخله تستهلك ضغطاتها بنفسها)."""
    clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, event) -> None:          # noqa: N802
        hit = event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint())
        super().mouseReleaseEvent(event)
        if hit:
            # إرسال الإشارة في الدورة التالية حتى لا يُحذف الكارت وهو ما زال داخل حدث الماوس
            QTimer.singleShot(0, self, self.clicked.emit)


class DistributionGroupCard(QFrame):
    """بطاقة سجل واحد (مكاتبة/إشارة) بنمط بطاقات مركز المتابعة: سطر رأس (النوع، العنوان، عدد المستلمين، الحالة) وسطر مؤشرات،
    وتفتح بزر «المستلمون» لعرض التفاصيل (بالأسماء والجدول والأزرار)."""
    COLS = ["المستلم", "الحالة", "تاريخ الإضافة", "تأكيد الاطلاع", "الحساب المؤكِّد", "مدة الانتظار"]

    def __init__(self, group: dict, expanded: bool = False, on_change=None, view_as: bool = False, notes: list[dict] | None = None):
        super().__init__()
        self.group, self.filled, self.on_change, self.view_as = group, False, on_change or (lambda: None), view_as
        self.key = (group["kind"], group["record_id"])
        label, color, bg = KIND_STYLE[group["kind"]]
        st = group["stats"]
        # في نطاق «ما يخص حسابي فقط»: نعرض حالة الحساب الحالي (تم الاطلاع / لم يتم الاطلاع + مدة التأخير).
        # في نطاق «عرض جميع البيانات» (أو عرض حساب شخص): نعرض الحالة الإجمالية لكل المستلمين حتى لا تظهر «تم الاطلاع» وهناك فرع/مستلم لم يطلع بعد.
        from . import viewscope
        mine = [r for r in group["rows"] if r.get("mine") and r["state"] != dist_rules.CANCELLED] if not view_as else []
        pending_mine = [r for r in mine if r["state"] != dist_rules.CONFIRMED]
        self.is_mine = bool(mine)
        if mine and viewscope.get_mode() != viewscope.ALL:
            state_text, state_color = ("⏳ لم يتم الاطلاع", LATE_RED) if pending_mine else ("✔ تم الاطلاع", status_style.GREEN)
            waits = [r["waiting_for"] for r in pending_mine if r.get("waiting_for")]
            delay = f"متأخر منذ {workflow.fmt_duration(max(waits))}" if waits else ""
            dates = [r["distributed_at"] for r in mine if r.get("distributed_at")]
        else:
            state_text, state_color = overall_state(st)
            delay = ""
            dates = [group["latest"]] if group.get("latest") else []
        when = min(dates) if dates else None
        style_pcard(self, state_color)
        title = QLabel(f"<b>{group['number']}</b> — {group['title']}"); title.setWordWrap(True); title.setStyleSheet("background: transparent; font-size: 15px;")
        self.toggle = QPushButton("▾  المستلمون"); self.toggle.setCheckable(True); self.toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle.toggled.connect(self._set_open)
        self.head = _ClickHead()
        self.head.setToolTip("اضغط لفتح جميع مرفقات السجل وتسجيل اطلاعك تلقائيًا" if self.is_mine else "اضغط لفتح مرفق السجل (مشاهدة فقط: لا يُسجَّل اطلاع)")
        self.head.clicked.connect(self.open_from_card)
        top = QHBoxLayout(self.head); top.setContentsMargins(0, 0, 0, 0); top.setSpacing(8)
        top.addWidget(pill(f"{label} {group['rtype']}", bg, color)); top.addWidget(title, 1)
        if when:
            date_label = QLabel(f"تاريخ التوزيع: {when:%d/%m/%Y}"); date_label.setStyleSheet("color: #475569; background: transparent;")
            top.addWidget(date_label)
        top.addWidget(pill(f"👥 {st['total']} مستلم", "#e0e7ff", "#3730a3")); top.addWidget(pill(state_text, state_color))
        if delay:
            late = QLabel(delay); late.setStyleSheet(f"color: {LATE_RED}; font-weight: bold; background: transparent;")
            top.addWidget(late)
        if notes is None:
            from . import dist_notes as dn
            rec_notes = dn.visible_notes_for_record(group["kind"], group["record_id"], honor_view_as=True)
        else:
            rec_notes = notes
        self._rec_notes = rec_notes
        pending_notes = sum(1 for n in rec_notes if not n["all_confirmed"])
        self.notes_box: QFrame | None = None
        self.notes_toggle: QPushButton | None = None
        if rec_notes:
            n_lbl = f"▾  الملاحظات ({len(rec_notes)}" + (f" • {pending_notes} متأخرة" if pending_notes else " ✔") + ")"
            self.notes_toggle = QPushButton(n_lbl)
            self.notes_toggle.setCheckable(True)
            self.notes_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
            self.notes_toggle.setStyleSheet(
                ("QPushButton { background: #fef3c7; color: #92400e; border: 1px solid #f59e0b; border-radius: 7px; padding: 4px 10px; font-weight: bold; }"
                 "QPushButton:checked { background: #d97706; color: #ffffff; border-color: #b45309; }")
                if pending_notes else
                ("QPushButton { background: #dcfce7; color: #166534; border: 1px solid #86efac; border-radius: 7px; padding: 4px 10px; font-weight: bold; }"
                 "QPushButton:checked { background: #15803d; color: #ffffff; border-color: #166534; }")
            )
            self.notes_toggle.toggled.connect(self._set_notes_open)
            top.addWidget(self.notes_toggle)
        top.addWidget(self.toggle)
        parts = [(f"أكّدوا الاطلاع: {st['confirmed']} / {st['total']}", status_style.GREEN if st["confirmed"] else status_style.GRAY)]
        for text, value in ((f"فتحوا ولم يؤكدوا: {st['opened']}", st["opened"]), (f"لم يفتحوا المرفق: {st['new']}", st["new"])):
            if value:
                parts.append((text, LATE_RED))
        if st["cancelled"]:
            parts.append((f"ملغاة/معدّلة: {st['cancelled']}", status_style.GRAY))
        parts.append((f"نسبة الإنجاز: {st['rate']}٪", status_style.GRAY))
        stats = QLabel("  |  ".join(f'<span style="color:{col}; font-weight:bold;">{text}</span>' for text, col in parts))
        stats.setTextFormat(Qt.TextFormat.RichText); stats.setStyleSheet("background: transparent; font-size: 13px;")
        lay = QVBoxLayout(self); lay.setContentsMargins(12, 6, 12, 6); lay.setSpacing(4)
        self._card_lay = lay
        lay.addWidget(self.head)                             # كارت مختصر: سطر واحد (المستلمون والملاحظات يفتح كل منهما بزر مستقل؛ وبناء الملاحظات عند الفتح فقط)
        self.body = QWidget(); self.body.setVisible(False)
        self.body_lay = QVBoxLayout(self.body); self.body_lay.setContentsMargins(0, 4, 0, 0)
        self.body_lay.addWidget(stats)
        late_names = [r["target_name"] for r in group["rows"] if r["state"] in (dist_rules.NEW, dist_rules.OPENED)]
        if late_names:                             # من لم يؤكد الاطلاع بأسمائهم: في التفاصيل (عند فتح البطاقة) لتقليل ارتفاعها
            warn = QLabel("⏳ بانتظار تأكيد الاطلاع: " + "، ".join(late_names))
            warn.setStyleSheet(f"color: {LATE_RED}; font-weight: bold; background: transparent;"); warn.setWordWrap(True)
            self.body_lay.addWidget(warn)
        lay.addWidget(self.body)
        if expanded:
            self.toggle.setChecked(True)

    def _set_notes_open(self, on: bool) -> None:
        if on and self.notes_box is None and self._rec_notes:
            self.notes_box = self._build_notes_box(self._rec_notes)
            self._card_lay.insertWidget(1, self.notes_box)
            from . import theme
            if theme.is_dark():
                theme.retheme_widget_tree(self.notes_box)
        if self.notes_box is not None:
            self.notes_box.setVisible(on)
        if self.notes_toggle is not None:
            txt = self.notes_toggle.text()
            self.notes_toggle.setText(txt.replace("▾", "▴", 1) if on else txt.replace("▴", "▾", 1))

    def _build_notes_box(self, rec_notes: list[dict]) -> QFrame:
        import html
        box = QFrame()
        box.setStyleSheet("QFrame { background: #fffbeb; border: 1px solid #fcd34d; border-radius: 8px; }")
        bl = QVBoxLayout(box); bl.setContentsMargins(10, 6, 10, 6); bl.setSpacing(6)
        hdr = QLabel("📝  ملاحظات التوزيع الإلكتروني:"); hdr.setStyleSheet("color: #92400e; font-weight: bold; background: transparent; border: none;")
        bl.addWidget(hdr)
        for n in rec_notes:
            row = QHBoxLayout(); row.setSpacing(6)
            ver_tag = f" (نسخة {n['version']})" if n.get("version", 1) > 1 else ""
            edited_tag = f' <span style="background:#fef08a;color:#854d0e;padding:1px 6px;border-radius:4px;">✎ معدّلة{ver_tag}</span>' if n.get("is_edited") else ""
            out_tag = ' <span style="background:#dbeafe;color:#1e40af;padding:1px 6px;border-radius:4px;font-size:11px;">📤 صادرة منك</span>' if n.get("is_outgoing") else ""
            sender = html.escape(n.get("created_by_display") or n.get("created_by") or "—")
            # إظهار مُرسِل الملاحظة (الحساب + الفرع) وأصحاب الملاحظة (المستلمين المحددين لها) وموقف كل واحد منهم بوضوح
            owner_parts = []
            for t in n["targets"]:
                tname = f"{html.escape(t['target_label'])}: {html.escape(t['target_name'])}"
                if t["confirmed"]:
                    who = f" (أكّد: {html.escape(t['confirmed_by'])})" if t["confirmed_by"] else ""
                    cm = f' <span style="color:#0369a1;font-weight:normal;">💬 «{html.escape(t["confirmed_comment"])}»</span>' if t.get("confirmed_comment") else ""
                    owner_parts.append(f'<span style="color:{status_style.GREEN};font-weight:bold;">✔ {tname}{who}</span>{cm}')
                else:
                    col = LATE_RED if t["overdue"] else "#b45309"
                    ic = "⚠" if t["overdue"] else "⏳"
                    owner_parts.append(f'<span style="color:{col};font-weight:bold;">{ic} {tname}</span>')
            owners_html = "  |  ".join(owner_parts)
            txt_lbl = QLabel(
                f"<b>•</b> {html.escape(n['text'])}{out_tag}{edited_tag}"
                f"<br><span style='color:#475569;font-size:12px;'>من: </span>"
                f"<span style='color:#1d4ed8;font-weight:bold;font-size:12px;'>{sender}</span>"
                f"  <span style='color:#94a3b8;'>←</span>  "
                f"<span style='color:#475569;font-size:12px;'>الموجّهة إلى: </span>{owners_html}"
            )
            txt_lbl.setWordWrap(True); txt_lbl.setTextFormat(Qt.TextFormat.RichText)
            txt_lbl.setStyleSheet("background: transparent; border: none; color: #1e293b; font-size: 13px;")
            row.addWidget(txt_lbl, 1)
            if n.get("can_ack"):
                btn_ack = make_button(
                    "✔  تأكيد الاطلاع والفهم",
                    lambda _c=False, nid=n["id"], nt=n["text"], sd=(n.get("created_by_display") or n.get("created_by") or ""): self._ack_note(nid, nt, sd),
                    "success",
                )
                row.addWidget(btn_ack, 0, Qt.AlignmentFlag.AlignTop)
            if n.get("can_edit") and not self.view_as:
                btn_ed = make_button("✏️ تعديل", lambda _c=False, nid=n["id"]: self._edit_note(nid), "gray")
                row.addWidget(btn_ed, 0, Qt.AlignmentFlag.AlignTop)
            btn_hist = make_button("📜", lambda _c=False, nid=n["id"]: DistNoteHistoryDialog(self.window(), nid).exec(), "gray")
            btn_hist.setToolTip("سجل التعديلات وتأكيدات الاطلاع التاريخية")
            row.addWidget(btn_hist, 0, Qt.AlignmentFlag.AlignTop)
            bl.addLayout(row)
        return box

    @safe
    def _edit_note(self, note_id: int) -> None:
        if EditDistNoteDialog(self.window(), note_id).exec() == QDialog.DialogCode.Accepted:
            QTimer.singleShot(0, self.on_change)

    @safe
    def _ack_note(self, note_id: int, note_text: str = "", sender: str = "") -> None:
        from . import dist_notes as dn
        from .ui import toast
        dlg = AckNoteDialog(self.window(), note_text, sender)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        res = dn.acknowledge_note(note_id, comment=dlg.comment)
        if res.get("already"):
            toast(self.window(), "تم تأكيد الاطلاع والفهم على هذه الملاحظة مسبقًا", "info")
        else:
            toast(self.window(), f"تم تأكيد الاطلاع والفهم على الملاحظة ({res.get('actor', '')})")
        QTimer.singleShot(0, self.on_change)

    @safe
    def open_from_card(self) -> None:
        """ضغطة واحدة: لو التوزيعة موجّهة لحسابي:
        - مرفق واحد: يُفتح مباشرةً ويُسجَّل الاطلاع تلقائيًا.
        - أكثر من مرفق: تظهر نافذة اختيار المرفق (لا تُفتح كلها مرة واحدة)، ويُسجَّل الاطلاع تلقائيًا بعد فتح جميع المرفقات واحدًا تلو الآخر.
        غير ذلك: فتح عادي للمشاهدة بلا تسجيل اطلاع."""
        kind, rid = self.group["kind"], self.group["record_id"]
        win = self.window()
        on_change = self.on_change
        if not self.is_mine:
            from .ui import open_record_attachments, toast
            open_record_attachments(win, rid, kind)
            toast(win, "تم فتح المرفق للمشاهدة فقط — هذه التوزيعة غير موجّهة لحسابك المرتبط", "info")
            return
        own = sv.list_attachments(rid, kind)
        if not own:
            info(win, dist_rules.MESSAGES[dist_rules.NO_ATTACHMENT])
            return
        if len(own) > 1:
            from .ui import RecordFilesDialog, _group_title
            RecordFilesDialog(win, [(_group_title(self.group["rtype"], self.group["number"]), own)],
                              distribution_mode=True, kind=kind, record_id=rid, on_change=on_change).exec()
            return
        res = distribution.open_and_confirm(kind, rid)
        sv.record_commander_view(rid, kind)
        if res.get("confirmed"):
            from .ui import toast
            toast(win, "تم فتح المرفق وتأكيد الاطلاع تلقائيًا")
        elif res.get("readonly_skip"):
            from .ui import toast
            toast(win, "تم فتح المرفق (وضع القراءة فقط: لم يُسجَّل التأكيد لعدم وجود صلاحية كتابة على السيرفر)", "info")
        QTimer.singleShot(0, on_change)

    def _set_open(self, on: bool) -> None:
        if on and not self.filled:
            self._fill()
        self.body.setVisible(on)
        self.toggle.setText("▴  إخفاء المستلمين" if on else "▾  المستلمون")

    def _fill(self) -> None:
        self.filled = True
        rows = self.group["rows"]
        self.rows = rows
        table = QTableWidget(len(rows), len(self.COLS))
        table.setHorizontalHeaderLabels(self.COLS)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setAlternatingRowColors(True); table.verticalHeader().setVisible(False); table.verticalHeader().setDefaultSectionSize(34)
        self._table_ctrl = ui_table.configure_table(
            table, "dist_recipients", {0: 210, 1: 165, 2: 145, 3: 145, 4: 190, 5: 125},
            sortable=True, default_sort=None, stretch_last=False, min_width=44, fit_width=True,
        )
        with self._table_ctrl.populating():
            for i, r in enumerate(rows):
                cancelled = r["state"] == dist_rules.CANCELLED
                status = r["state_label"]
                if cancelled and r["cancelled_at"]:
                    status += f" — {fmt_dt(r['cancelled_at'])}"
                account_name = r.get("confirmed_account_name") or r.get("confirmed_by") or r.get("confirmed_account") or "—"
                wait_td = r.get("waiting_for")
                if wait_td is None and r.get("confirmed_at") and r.get("distributed_at"):
                    wait_td = max(r["confirmed_at"] - r["distributed_at"], timedelta(0))
                if wait_td is None:
                    wait_text, wait_sec = "—", -1.0
                else:
                    wait_sec = max(wait_td.total_seconds(), 0.0)
                    if wait_sec < 3600:
                        mins = int(wait_sec // 60)
                        wait_text = f"{mins} دقيقة" if mins >= 1 else "أقل من دقيقة"
                    else:
                        wait_text = workflow.fmt_duration(wait_td)
                cells = [
                    (f"{r['target_label']}: {r['target_name']}", ui_table.sort_key_text(f"{r['target_label']}: {r['target_name']}")),
                    (status, ui_table.sort_key_text(status)),
                    (fmt_dt(r["distributed_at"]) or "—", ui_table.sort_key_date(r["distributed_at"])),
                    (fmt_dt(r["confirmed_at"]) if r["confirmed_at"] else "—", ui_table.sort_key_date(r["confirmed_at"])),
                    (account_name, ui_table.sort_key_text(account_name)),
                    (wait_text, ui_table.sort_key_num(wait_sec)),
                ]
                for j, (text, sk) in enumerate(cells):
                    item = ui_table.make_item(text, sk, user_data=i if j == 0 else None)
                    if j == 1:
                        color_item(item, status_style.GRAY if cancelled else status_style.review_color(r["state"]))
                    table.setItem(i, j, item)
        table.setMinimumHeight(min(360, 46 + 34 * len(rows)))
        table.itemDoubleClicked.connect(lambda _it: self.show_timeline())
        table.itemSelectionChanged.connect(self._update_buttons)
        self.table = table
        self.body_lay.addWidget(table)
        self.btn_record = make_button("📄  فتح المكاتبة / الإشارة", self.open_record, "gray")
        self.btn_open = make_button("📎  فتح مرفق محدد", self.open_attachment, "gray")
        self.btn_confirm = make_button("✅  تأكيد الاطلاع", self.confirm, "success")
        self.btn_timeline = make_button("📜  السجل الزمني", self.show_timeline, "gray")
        acts = QHBoxLayout()
        for b in (self.btn_record, self.btn_open, self.btn_timeline):
            acts.addWidget(b)
        self.btn_confirm.setVisible(False)           # التأكيد صار تلقائيًا بالضغط على الكارت (الزر محفوظ للتوافق ومخفي)
        acts.addStretch(1)
        self.body_lay.addLayout(acts)
        self._update_buttons()

    def _selected(self, silent: bool = False):
        row = self.table.currentRow() if self.filled else -1
        if 0 <= row < self.table.rowCount():
            first = self.table.item(row, 0)
            idx = first.data(Qt.ItemDataRole.UserRole) if first is not None else row
            if isinstance(idx, int) and 0 <= idx < len(self.rows):
                return self.rows[idx]
        if not silent:
            info(self, "اختر مستلمًا من الجدول أولًا.")
        return None

    def _update_buttons(self) -> None:
        r = self._selected(silent=True)
        self.btn_record.setEnabled(r is not None); self.btn_timeline.setEnabled(r is not None)
        self.btn_open.setEnabled(bool(r and r["has_attachments"]))
        self.btn_confirm.setEnabled(bool(r and r["can_confirm"]))
        tip = ""
        if r and not r["can_confirm"] and r["state"] != dist_rules.CANCELLED:
            tip = ("تم التأكيد مسبقًا." if r["state"] == dist_rules.CONFIRMED else
                   "لا يمكنك التأكيد نيابة عن غيرك: يؤكد صاحب التوزيعة (فرده/فرعه/عمله الإضافي)." if not r["mine"] else
                   "لا يوجد مرفق للسجل." if not r["has_attachments"] else "افتح المرفق من البرنامج أولًا ثم أكّد الاطلاع.")
        self.btn_confirm.setToolTip(tip)

    @safe
    def open_record(self) -> None:
        r = self._selected()
        if r:
            from .ui import CorrespondenceDialog
            CorrespondenceDialog(self.window(), r["record_id"], r["kind"]).exec()
            self.on_change()

    @safe
    def open_attachment(self) -> None:
        r = self._selected()
        if not r:
            return
        if not r["mine"]:                       # مشاهدة فقط (خارج نطاق الحساب): فتح عادي لا يُسجَّل كاطلاع
            from .ui import open_record_attachments
            open_record_attachments(self.window(), r["record_id"], r["kind"])
            return
        files = distribution.record_attachments(r["kind"], r["record_id"])
        if not files:
            info(self, "لا يوجد مرفق لهذا السجل.")
            return
        if len(files) > 1:
            own = sv.list_attachments(r["record_id"], r["kind"])
            from .ui import RecordFilesDialog, _group_title
            RecordFilesDialog(self.window(), [(_group_title(self.group["rtype"], self.group["number"]), own)],
                              distribution_mode=True, kind=r["kind"], record_id=r["record_id"], on_change=self.on_change).exec()
            return
        att = files[0]
        win = self.window()
        on_change = self.on_change
        distribution.open_distribution_attachment(r["kind"], r["record_id"], att["id"])
        sv.record_commander_view(r["record_id"], r["kind"])
        res = distribution.note_attachment_opened_ui(r["kind"], r["record_id"], att["id"])
        if res:
            from .ui import toast
            if res.get("confirmed"):
                cnt = res.get("total_count", 1)
                toast(win, f"تم فتح جميع المرفقات ({cnt}) وتأكيد الاطلاع تلقائيًا" if cnt > 1 else "تم فتح المرفق وتأكيد الاطلاع تلقائيًا")
            elif res.get("remaining"):
                toast(win, f"تم فتح {res['opened_count']} من {res['total_count']} مرفقات — افتح المتبقية ({res['remaining']}) لتأكيد الاطلاع تلقائيًا", "info")
        QTimer.singleShot(0, on_change)

    @safe
    def confirm(self) -> None:
        r = self._selected()
        if not r:
            return
        if not ask(self, f"تأكيد اطلاعك على «{r['title'] if 'title' in r else self.group['title']}» (موجّهة إلى {r['target_label']}: {r['target_name']})؟\n"
                         "يُسجَّل اسمك والوقت ولا يمكن التراجع."):
            return
        res = distribution.confirm_distribution(r["kind"], r["record_id"], r["target_type"], r["target_id"])
        info(self, f"تم تأكيد الاطلاع بواسطة {res['by']}.")
        self.on_change()

    @safe
    def show_timeline(self) -> None:
        row = self.table.currentRow()
        if row < 0:
            info(self, "اختر مستلمًا من الجدول أولًا.")
            return
        r = self.rows[row]
        entries = distribution.target_timeline(r["kind"], r["record_id"], r["target_type"], r["target_id"], honor_view_as=True)
        TimelineDialog(self.window(), f"{r['target_label']}: {r['target_name']} — {self.group['number']} {self.group['title']}", entries).exec()


class ElectronicDistributionsPage(QWidget):
    """«التوزيعات الإلكترونية»: صفحة مستقلة لكل الأدوار. المدير يرى الكل، والمحرر/المشاهد نطاقهما فقط (الحماية في distribution.electronic_page).
    تجميع بحسب السجل، مؤشرات ونسب، فلاتر عملية، وسجل زمني للمساءلة."""
    PAGE = 20

    def __init__(self, embedded: bool = False, initial_status: str = "active"):
        super().__init__()
        self.setObjectName("page")
        self.limit = self.PAGE
        self.embedded = embedded
        self.bar = SegmentBar(list(dist_rules.PAGE_STATUSES.items()), initial_status)
        self.bar.changed.connect(self._reset)
        self.timer = QTimer(self); self.timer.setSingleShot(True); self.timer.setInterval(300); self.timer.timeout.connect(self._reset)
        self.kind = _combo([("المكاتبات والإشارات", ""), ("المكاتبات فقط", "correspondence"), ("الإشارات فقط", "signal")])
        self.number = QLineEdit(); self.number.setPlaceholderText("رقم المكاتبة أو الإشارة")
        self.text = QLineEdit(); self.text.setPlaceholderText("العنوان أو الموضوع")
        self.range = DateRangeFilter("تاريخ التوزيع")
        self.branch, self.department, self.person, self.position = QComboBox(), QComboBox(), QComboBox(), QComboBox()
        for c in (self.kind, self.branch, self.department, self.person, self.position):
            c.setMinimumWidth(170); c.currentIndexChanged.connect(lambda _i: self.timer.start())
        for e in (self.number, self.text):
            e.textChanged.connect(lambda _t: self.timer.start())
        self.range.changed.connect(lambda: self.timer.start())
        self._lists()
        panel = QWidget(); pl = QVBoxLayout(panel); pl.setContentsMargins(0, 0, 0, 0); pl.setSpacing(8)
        for items in ([("الوحدة", self.kind), ("رقم السجل", self.number), ("العنوان / الموضوع", self.text)],
                      [("الفرع", self.branch), ("القسم", self.department), ("الضابط المسؤول", self.person), ("العمل الإضافي", self.position)]):
            row = QHBoxLayout()
            for label, w in items:
                box = QVBoxLayout(); box.setSpacing(3); lab = QLabel(label); lab.setObjectName("fieldLabel"); box.addWidget(lab); box.addWidget(w); row.addLayout(box, 1)
            pl.addLayout(row)
        last = QHBoxLayout(); last.addWidget(self.range); last.addStretch(1); last.addWidget(make_button("مسح الفلاتر", self.clear, "gray"))
        pl.addLayout(last)
        self.panel_card = make_card(); QVBoxLayout(self.panel_card).addWidget(panel); self.panel_card.setVisible(False)
        self.toggle = make_button("🔎  فلاتر", lambda: self.panel_card.setVisible(self.toggle.isChecked()), "gray"); self.toggle.setCheckable(True)
        self.btn_export = make_button("تصدير Excel", self.export, "gray"); self.btn_export.setEnabled(security.can("export"))
        titles = QVBoxLayout(); titles.setSpacing(0)
        sub = QLabel("متابعة الاطلاع والمساءلة: لكل مكاتبة أو إشارة بطاقة بمستلميها وحالة كل مستلم. فتح جميع مرفقات السجل لحسابك يؤكّد الاطلاع تلقائيًا، وتأكيد الاطلاع لا يعني الرد.")
        sub.setObjectName("pageSub"); sub.setWordWrap(True)
        title = page_title("التوزيعات الإلكترونية")
        if embedded:                               # داخل مركز المتابعة: العنوان للقسم هناك، والباقي مطابق للصفحة المستقلة
            title.setVisible(False); sub.setVisible(False)
        titles.addWidget(title); titles.addWidget(sub)
        from .ui_scope import follow_scope
        follow_scope(self, lambda _m: self._reset())    # نطاق العرض الموحّد (الزر في الشريط العلوي المشترك)
        actions = QWidget(); flow = FlowLayout(actions, 0, 8, 6)                              # الأزرار تلتف لو ضاق العرض
        for b in (self.toggle, make_button("تحديث", self._reset, "gray"), self.btn_export):
            flow.addWidget(b)
        top = QHBoxLayout(); top.addLayout(titles, 1); top.addWidget(actions, 0, Qt.AlignmentFlag.AlignTop)
        self.cards = QHBoxLayout()
        self.progress = QProgressBar(); self.progress.setRange(0, 100); self.progress.setMinimumHeight(22); self.progress.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.summary = QLabel(); self.summary.setObjectName("sectionTitle")
        self.body = QVBoxLayout(); self.body.setSpacing(10)
        inner = QWidget(); inner.setObjectName("page"); inner.setLayout(self.body)
        self.scroll = QScrollArea(); self.scroll.setWidgetResizable(True); self.scroll.setFrameShape(QFrame.Shape.NoFrame); self.scroll.setWidget(inner)
        lay = QVBoxLayout(self); lay.setContentsMargins(18, 12, 18, 12); lay.setSpacing(10)
        lay.addLayout(top)
        if not embedded:                                               # داخل مركز المتابعة يظهر الشريط هناك مرة واحدة
            from .ui_scope import ViewAsBanner
            lay.addWidget(ViewAsBanner())
        self.progress.setVisible(False); self.bar.setVisible(False)           # الإحصائيات الثلاث القابلة للضغط تكفي (المرحلة 5)
        self.active_filters = ActiveFiltersBar(self.clear)
        lay.addLayout(self.cards); lay.addWidget(self.progress); lay.addWidget(self.bar); lay.addWidget(self.active_filters); lay.addWidget(self.panel_card)
        lay.addWidget(self.summary); lay.addWidget(self.scroll, 1)

    def _lists(self) -> None:
        def fill(combo, first, kind):
            combo.blockSignals(True); combo.clear(); combo.addItem(first, None)
            for o in sv.lookup_list(kind, False):
                combo.addItem(getattr(o, "label", o.name), o.id)
            combo.blockSignals(False)
        fill(self.branch, "كل الأفرع", "branch"); fill(self.department, "كل الأقسام", "department")
        fill(self.person, "كل الضباط", "person"); fill(self.position, "كل الأعمال الإضافية", "position")

    def filters(self) -> dict:
        d_from, d_to = self.range.values()
        return {"kind": self.kind.currentData() or "", "number": self.number.text().strip(), "text": self.text.text().strip(),
                "date_from": d_from, "date_to": d_to, "branch_id": self.branch.currentData(), "department_id": self.department.currentData(),
                "person_id": self.person.currentData(), "position_id": self.position.currentData(), "status": self.bar.value()}

    def show_record(self, kind: str, number: str) -> None:
        """يعرض سجلًا واحدًا (بنوعه ورقمه) بكل حالاته، للوصول من مركز المتابعة."""
        self.clear()
        for combo, value in ((self.kind, kind),):
            combo.blockSignals(True); combo.setCurrentIndex(max(combo.findData(value), 0)); combo.blockSignals(False)
        self.number.blockSignals(True); self.number.setText(str(number)); self.number.blockSignals(False)
        self.bar.set_value("active", emit=False)
        self._reset()

    def clear(self) -> None:
        for c in (self.kind, self.branch, self.department, self.person, self.position):
            c.blockSignals(True); c.setCurrentIndex(0); c.blockSignals(False)
        for e in (self.number, self.text):
            e.blockSignals(True); e.clear(); e.blockSignals(False)
        self.range.clear()
        self._reset()

    def _reset(self) -> None:
        self.limit = self.PAGE
        self.refresh()

    def _more(self) -> None:
        self.limit += self.PAGE
        self.refresh()

    def _stat(self, key: str, title: str, value, color: str, checked: bool) -> QPushButton:
        """إحصائية قابلة للضغط (تعرض عناصرها): متأخر / تم الاطلاع / الإجمالي — بلا أرقام مكررة أو معقدة."""
        b = QPushButton(f"{value}\n{title}"); b.setCheckable(True); b.setChecked(checked); b.setMinimumHeight(60)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setStyleSheet(f"QPushButton {{ background: #ffffff; border: 1px solid #e2e8f0; border-bottom: 4px solid {color}; border-radius: 10px; "
                        f"font-size: 15px; font-weight: bold; color: {color}; }} QPushButton:checked {{ background: {color}; color: white; }}")
        b.clicked.connect(lambda _c=False, k=key: self.bar.set_value(k))
        return b

    @staticmethod
    def _indicator(title: str, value, color: str) -> QFrame:
        box = make_card(); lay = QVBoxLayout(box); lay.setContentsMargins(10, 8, 10, 8); lay.setSpacing(0)
        n = QLabel(str(value)); n.setAlignment(Qt.AlignmentFlag.AlignCenter); n.setStyleSheet(f"font-size: 26px; font-weight: bold; color: {color}; background: transparent;")
        t = QLabel(title); t.setAlignment(Qt.AlignmentFlag.AlignCenter); t.setStyleSheet("color: #475569; background: transparent;")
        lay.addWidget(n); lay.addWidget(t)
        return box

    def _clear(self) -> None:
        for lay in (self.body, self.cards):
            while lay.count():
                w = lay.takeAt(0).widget()
                if w:
                    w.hide(); w.setParent(None); w.deleteLater()       # يُفصل فورًا (لا ينتظر الحذف المؤجل) فلا تبقى بطاقات قديمة ظاهرة أو قابلة للإيجاد

    @safe
    def refresh(self) -> None:
        chips: list[tuple[str, object]] = []
        for label, combo in (("الوحدة", self.kind), ("الفرع", self.branch), ("القسم", self.department),
                             ("الضابط", self.person), ("العمل الإضافي", self.position)):
            if combo.currentData() not in (None, ""):
                chips.append((f"{label}: {combo.currentText()}", lambda c=combo: c.setCurrentIndex(0)))
        if self.number.text().strip():
            chips.append((f"الرقم: {self.number.text().strip()}", lambda: (self.number.clear(), self._reset())))
        if self.text.text().strip():
            chips.append((f"بحث: {self.text.text().strip()[:24]}", lambda: (self.text.clear(), self._reset())))
        if self.range.combo.currentData() != "all":
            chips.append((f"التاريخ: {self.range.combo.currentText()}", lambda: self.range.set_preset("all")))
        self.active_filters.update_chips(chips, self.toggle)
        data = distribution.electronic_page(self.filters(), honor_view_as=True)           # «عرض حساب شخص» للمدير يسري هنا (رؤية فقط)
        sm, groups, counts = data["summary"], data["groups"], data["counts"]
        keep = {c.key for c in self.findChildren(DistributionGroupCard) if c.toggle.isChecked()}       # يبقى المفتوح مفتوحًا بعد التحديث
        pos = self.scroll.verticalScrollBar().value()
        self._clear()
        self.bar.set_counts({k: counts[k] for k in self.bar.buttons})
        current = self.bar.value()
        for key, title, color in (("active", "إجمالي التوزيعات", "#1e40af"), ("confirmed", "تم الاطلاع", status_style.GREEN), ("pending", "متأخر (لم يتم الاطلاع)", LATE_RED)):
            self.cards.addWidget(self._stat(key, title, counts.get(key, 0), color, current == key), 1)
        self.summary.setText(f"{len(groups)} سجل معروض — تبدأ متابعة كل مستلم من وقت إضافته ولا مهلة للتأكيد" if groups else "")
        if not groups:
            empty = QLabel("لا توجد توزيعات إلكترونية بهذا الاختيار."); empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet("font-size: 18px; color: #64748b; padding: 60px;")
            self.body.addWidget(empty); self.body.addStretch(1)
            return
        page_groups = groups[:self.limit]
        from . import dist_notes as dn, theme
        notes_map = dn.visible_notes_for_records([(g["kind"], g["record_id"]) for g in page_groups], honor_view_as=True)
        self.scroll.setUpdatesEnabled(False)
        try:
            for g in page_groups:
                key = (g["kind"], g["record_id"])
                self.body.addWidget(DistributionGroupCard(
                    g, expanded=key in keep, on_change=self.refresh,
                    view_as=bool(data.get("view_as")), notes=notes_map.get(key, []),
                ))
            if len(groups) > self.limit:
                self.body.addWidget(make_button(f"عرض المزيد ({len(groups) - self.limit})", self._more, "gray"))
            self.body.addStretch(1)
            if theme.is_dark() and self.scroll.widget() is not None:
                theme.retheme_widget_tree(self.scroll.widget())
        finally:
            self.scroll.setUpdatesEnabled(True)
        QTimer.singleShot(0, self, lambda: self.scroll.verticalScrollBar().setValue(pos))

    @safe
    def export(self) -> None:
        status = self.bar.value()
        info(self, f"تم التصدير بنجاح\n{distribution.export_follow_up(status if status in dist_rules.FOLLOW_STATUSES else 'all', honor_view_as=True)}")


class DistNotesFollowupPanel(QWidget):
    """تبويب «📝 ملاحظات التوزيع» داخل مركز المتابعة: يعرض الملاحظات (تحتاج تأكيد / متأخرة / مؤكدة / الكل)
    مع اسم المكاتبة أو الإشارة المرتبطة وحالة كل مستلم وأزرار فتح أصل السجل وتأكيد الاطلاع والفهم."""
    changed = Signal()

    def __init__(self, on_change=None):
        super().__init__()
        self.setObjectName("page")
        self._on_change = on_change or (lambda: None)
        self.bar = SegmentBar([
            ("pending", "⏳  تحتاج تأكيد"),
            ("overdue", "⚠  متأخرة"),
            ("confirmed", "✔  تم التأكيد"),
            ("outgoing", "📤  الملاحظات الصادرة"),
            ("all", "📚  الكل"),
        ], "pending")
        self.bar.changed.connect(self.refresh)
        self.summary = QLabel(); self.summary.setObjectName("sectionTitle")
        self.body = QVBoxLayout(); self.body.setSpacing(8)
        inner = QWidget(); inner.setObjectName("page"); inner.setLayout(self.body)
        self.scroll = QScrollArea(); self.scroll.setWidgetResizable(True); self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidget(inner)
        lay = QVBoxLayout(self); lay.setContentsMargins(0, 4, 0, 0); lay.setSpacing(8)
        lay.addWidget(self.bar); lay.addWidget(self.summary); lay.addWidget(self.scroll, 1)

    @safe
    def refresh(self) -> None:
        import html
        from collections import OrderedDict
        from . import dist_notes as dn
        from .ui import open_record_attachments, toast

        while self.body.count():
            item = self.body.takeAt(0)
            w = item.widget() if item else None
            if w is not None:
                w.hide(); w.setParent(None); w.deleteLater()

        data = dn.followup_notes(status=self.bar.value(), honor_view_as=True)
        counts = data["counts"]
        rows = data["rows"]
        self.bar.set_counts(counts)
        self.summary.setText(
            f"ملاحظات التوزيع الإلكتروني — بانتظار التأكيد: {counts['pending']}  |  متأخرة: {counts['overdue']}  |  تم التأكيد: {counts['confirmed']}"
        )
        if not rows:
            empty = QLabel("لا توجد ملاحظات توزيع إلكتروني في هذا التبويب.")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet("font-size: 16px; color: #64748b; padding: 48px;")
            self.body.addWidget(empty); self.body.addStretch(1)
            return

        # تجميع الملاحظات حسب المكاتبة أو الإشارة حتى لا تتكرر البطاقة لكل ملاحظة
        grouped: OrderedDict[tuple[str, int], list[dict]] = OrderedDict()
        for n in rows:
            grouped.setdefault((n["kind"], n["record_id"]), []).append(n)

        for (kind, rec_id), gnotes in grouped.items():
            first = gnotes[0]
            has_overdue = any(x["is_overdue"] for x in gnotes)
            has_pending = any(not x["all_confirmed"] for x in gnotes)
            pend_cnt = sum(1 for x in gnotes if not x["all_confirmed"])
            border_col = LATE_RED if has_overdue else ("#d97706" if has_pending else status_style.GREEN)

            card = QFrame()
            style_pcard(card, border_col)
            cl = QVBoxLayout(card); cl.setContentsMargins(12, 8, 12, 8); cl.setSpacing(6)

            # رأس واحد للمكاتبة / الإشارة + عدد ملاحظاتها + زر فتح الأصل مرة واحدة
            top = QHBoxLayout(); top.setSpacing(8)
            klbl, kcol, kbg = KIND_STYLE[kind]
            top.addWidget(pill(f"{klbl} {first['record_type']}", kbg, kcol))
            rec_lbl = QLabel(f"<b>{html.escape(str(first['record_number']))}</b> — {html.escape(str(first['record_title']))}")
            rec_lbl.setWordWrap(True); rec_lbl.setStyleSheet("background: transparent; font-size: 14px;")
            top.addWidget(rec_lbl, 1)
            st_txt = (f"✔ {len(gnotes)} ملاحظة مؤكدة" if not has_pending
                      else (f"⚠ {pend_cnt} من {len(gnotes)} متأخرة/بانتظار التأكيد" if has_overdue
                            else f"⏳ {pend_cnt} من {len(gnotes)} بانتظار التأكيد"))
            top.addWidget(pill(st_txt, border_col))
            top.addWidget(make_button(
                f"📎  فتح أصل ال{klbl}",
                lambda _c=False, k=kind, rid=rec_id: self._open_record(k, rid),
                "gray",
            ))
            cl.addLayout(top)

            # قائمة الملاحظات المجمّعة داخل نفس بطاقة المكاتبة/الإشارة
            for n in gnotes:
                n_row_frame = QFrame()
                n_border = status_style.GREEN if n["all_confirmed"] else (LATE_RED if n["is_overdue"] else "#f59e0b")
                n_row_frame.setStyleSheet(
                    f"QFrame {{ background: #f8fafc; border: 1px solid #e2e8f0; border-right: 4px solid {n_border}; border-radius: 7px; }}"
                )
                nl = QVBoxLayout(n_row_frame); nl.setContentsMargins(10, 6, 10, 6); nl.setSpacing(4)

                ver_tag = f" (نسخة {n['version']})" if n.get("version", 1) > 1 else ""
                edited_tag = f' <span style="background:#fef08a;color:#854d0e;padding:1px 6px;border-radius:4px;">✎ معدّلة{ver_tag}</span>' if n.get("is_edited") else ""
                out_tag = ' <span style="background:#dbeafe;color:#1e40af;padding:1px 6px;border-radius:4px;font-size:11px;">📤 صادرة منك</span>' if n.get("is_outgoing") else ""
                sender = html.escape(n.get("created_by_display") or n.get("created_by") or "—")

                t_parts = []
                for t in n["targets"]:
                    tname = f"{html.escape(t['target_label'])}: {html.escape(t['target_name'])}"
                    if t["confirmed"]:
                        who = f" (أكّد: {html.escape(t['confirmed_by'])} — {fmt_dt(t['confirmed_at'])})" if t["confirmed_by"] else ""
                        cm = f' <span style="color:#0369a1;font-weight:normal;">💬 «{html.escape(t["confirmed_comment"])}»</span>' if t.get("confirmed_comment") else ""
                        t_parts.append(f'<span style="color:{status_style.GREEN};font-weight:bold;">✔ {tname}{who}</span>{cm}')
                    else:
                        col = LATE_RED if t["overdue"] else "#b45309"
                        ic = "⚠" if t["overdue"] else "⏳"
                        t_parts.append(f'<span style="color:{col};font-weight:bold;">{ic} {tname}</span>')

                hline = QHBoxLayout(); hline.setSpacing(6)
                txt_lbl = QLabel(
                    f"<b>📝 {html.escape(n['text'])}</b>{out_tag}{edited_tag}"
                    f"<br><span style='color:#475569;font-size:12px;'>من: </span>"
                    f"<span style='color:#1d4ed8;font-weight:bold;font-size:12px;'>{sender}</span>"
                    f"  <span style='color:#94a3b8;'>←</span>  "
                    f"<span style='color:#475569;font-size:12px;'>الموجّهة إلى: </span>{'  |  '.join(t_parts)}"
                )
                txt_lbl.setWordWrap(True); txt_lbl.setTextFormat(Qt.TextFormat.RichText)
                txt_lbl.setStyleSheet("background: transparent; border: none; color: #0f172a; font-size: 13px;")
                hline.addWidget(txt_lbl, 1)

                if n.get("can_ack"):
                    hline.addWidget(make_button(
                        "✔  تأكيد الاطلاع والفهم",
                        lambda _c=False, nid=n["id"], nt=n["text"], sd=(n.get("created_by_display") or n.get("created_by") or ""): self._ack_note(nid, nt, sd),
                        "success",
                    ), 0, Qt.AlignmentFlag.AlignTop)
                if n.get("can_edit"):
                    hline.addWidget(make_button("✏️ تعديل", lambda _c=False, nid=n["id"]: self._edit_note(nid), "gray"), 0, Qt.AlignmentFlag.AlignTop)
                btn_h = make_button("📜 السجل", lambda _c=False, nid=n["id"]: self._open_history(nid), "gray")
                hline.addWidget(btn_h, 0, Qt.AlignmentFlag.AlignTop)
                nl.addLayout(hline)
                cl.addWidget(n_row_frame)

            self.body.addWidget(card)
        self.body.addStretch(1)

    @safe
    def _open_record(self, kind: str, record_id: int) -> None:
        from .ui import open_record_attachments
        open_record_attachments(self.window(), record_id, kind)

    @safe
    def _ack_note(self, note_id: int, note_text: str = "", sender: str = "") -> None:
        from . import dist_notes as dn
        from .ui import toast
        dlg = AckNoteDialog(self.window(), note_text, sender)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        res = dn.acknowledge_note(note_id, comment=dlg.comment)
        toast(self.window(), f"تم تأكيد الاطلاع والفهم على الملاحظة ({res.get('actor', '')})")
        self.refresh()
        self._on_change()
        self.changed.emit()

    @safe
    def _edit_note(self, note_id: int) -> None:
        if EditDistNoteDialog(self.window(), note_id).exec() == QDialog.DialogCode.Accepted:
            self.refresh()
            self._on_change()
            self.changed.emit()

    @safe
    def _open_history(self, note_id: int) -> None:
        DistNoteHistoryDialog(self.window(), note_id).exec()


class EditDistNoteDialog(QDialog):
    """تعديل ملاحظة توزيع إلكتروني بعد التوزيع (للمحرر ومدير النظام فقط) مع خيار التعديل الجوهري."""

    def __init__(self, parent, note_id: int):
        super().__init__(parent)
        from PySide6.QtWidgets import QCheckBox, QFormLayout, QPlainTextEdit
        from sqlalchemy import select
        from . import dist_notes as dn
        from .database import DistNote, DistNoteTarget, Session
        from .ui import MultiSelect

        self.note_id = note_id
        self.setWindowTitle("تعديل ملاحظة التوزيع الإلكتروني")
        self.resize(560, 500)
        with Session() as s:
            note = s.get(DistNote, note_id)
            if note is None or note.is_deleted:
                raise security.AppError("الملاحظة غير موجودة.")
            self._orig_text = note.text
            tmap: dict[str, list[int]] = {t: [] for t in dn.TARGET_TYPES}
            for row in s.scalars(select(DistNoteTarget).where(DistNoteTarget.note_id == note_id)).all():
                if row.target_type in tmap:
                    tmap[row.target_type].append(row.target_id)

        self.txt = QPlainTextEdit()
        self.txt.setPlainText(self._orig_text)
        self.txt.setMinimumHeight(95)

        self.major_cb = QCheckBox("تعديل جوهري — إلزام المستلمين بإعادة تأكيد الاطلاع والفهم على النسخة الجديدة")
        self.major_cb.setToolTip("التأكيدات السابقة تبقى محفوظة في السجل التاريخي ولا تُحذف.")
        self.major_cb.setChecked(False)
        self.txt.textChanged.connect(self._on_text_changed)

        self.branches = MultiSelect("branch", "مستلمو الملاحظة: الأفرع"); self.branches.set_value(tmap["branch"])
        self.departments = MultiSelect("department", "مستلمو الملاحظة: الأقسام"); self.departments.set_value(tmap["department"])
        self.officers = MultiSelect("person", "مستلمو الملاحظة: الضباط"); self.officers.set_value(tmap["person"])
        self.positions = MultiSelect("position", "مستلمو الملاحظة: الأعمال الإضافية"); self.positions.set_value(tmap["position"])

        lay = QVBoxLayout(self)
        lay.addWidget(page_title("✏️  تعديل ملاحظة التوزيع الإلكتروني"))
        l1 = QLabel("نص الملاحظة *"); l1.setObjectName("fieldLabel")
        lay.addWidget(l1); lay.addWidget(self.txt)
        lay.addWidget(self.major_cb)
        form = QFormLayout(); form.setVerticalSpacing(8)
        for lbl, w in (("الأفرع", self.branches), ("الأقسام", self.departments),
                       ("الضباط", self.officers), ("الأعمال الإضافية", self.positions)):
            lb = QLabel(lbl); lb.setObjectName("fieldLabel"); form.addRow(lb, w)
        lay.addLayout(form)

        row = QHBoxLayout()
        row.addWidget(make_button("✔  حفظ التعديل", self.save_edit, "success"))
        row.addWidget(make_button("إلغاء", self.reject, "gray"))
        row.addStretch()
        lay.addLayout(row)

    def _on_text_changed(self) -> None:
        from . import textutil
        changed = textutil.normalize(self.txt.toPlainText().strip()) != textutil.normalize(self._orig_text)
        self.major_cb.setChecked(changed)

    @safe
    def save_edit(self) -> None:
        from . import dist_notes as dn
        from .ui import toast
        targets = {
            "branch": self.branches.value(),
            "department": self.departments.value(),
            "person": self.officers.value(),
            "position": self.positions.value(),
        }
        res = dn.edit_note(self.note_id, self.txt.toPlainText().strip(), targets, is_major=self.major_cb.isChecked())
        if res.get("changed"):
            msg = f"تم حفظ التعديل (النسخة {res['version']} — مطلوب إعادة تأكيد الاطلاع)" if res.get("is_major") else "تم حفظ تعديل الملاحظة"
            toast(self.parent() or self, msg)
        self.accept()


class DistNoteHistoryDialog(QDialog):
    """سجل تعديلات الملاحظة وتأكيدات الاطلاع التاريخية لكل النسخ."""

    def __init__(self, parent, note_id: int):
        super().__init__(parent)
        from . import dist_notes as dn
        self.setWindowTitle("سجل الملاحظة والتأكيدات التاريخية")
        self.resize(740, 500)
        data = dn.note_history(note_id)
        note = data["note"]

        lay = QVBoxLayout(self)
        lay.addWidget(page_title(f"📜  سجل الملاحظة (النسخة الحالية: {note['version']})"))
        sender_lbl = note.get("created_by_display") or note.get("created_by") or "—"
        cur_lbl = QLabel(f"النص الحالي: {note['text']}\nالمُرسِل: {sender_lbl}   |   تاريخ الإنشاء: {fmt_dt(note.get('created_at'))}")
        cur_lbl.setWordWrap(True)
        cur_lbl.setStyleSheet("background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 7px; padding: 8px 10px; font-weight: bold;")
        lay.addWidget(cur_lbl)

        h1 = QLabel(f"سجل التعديلات ({len(data['revisions'])})"); h1.setObjectName("sectionTitle")
        lay.addWidget(h1)
        rev_tbl = QTableWidget(len(data["revisions"]), 5)
        rev_tbl.setHorizontalHeaderLabels(["النسخة", "الوقت", "المعدِّل", "النوع", "النص السابق ← الجديد"])
        rev_tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        rev_tbl.verticalHeader().setVisible(False)
        for i, r in enumerate(data["revisions"]):
            vals = [
                f"v{r['version']}",
                fmt_dt(r["edited_at"]),
                r.get("edited_by_display") or r["edited_by"] or "—",
                "جوهري (إعادة تأكيد)" if r["is_major"] else "تعديل بسيط",
                f"{r['old_text']}  ←  {r['new_text']}" if r["old_text"] != r["new_text"] else (r["details"] or "—"),
            ]
            for c, v in enumerate(vals):
                rev_tbl.setItem(i, c, QTableWidgetItem(v))
        rev_tbl.horizontalHeader().setStretchLastSection(True)
        lay.addWidget(rev_tbl, 1)

        h2 = QLabel(f"سجل تأكيدات الاطلاع والفهم التاريخي ({len(data['acks'])})"); h2.setObjectName("sectionTitle")
        lay.addWidget(h2)
        ack_tbl = QTableWidget(len(data["acks"]), 5)
        ack_tbl.setHorizontalHeaderLabels(["النسخة", "المستلم (الهدف)", "الحساب المؤكِّد", "وقت التأكيد", "تعليق المستلم"])
        ack_tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        ack_tbl.verticalHeader().setVisible(False)
        for i, a in enumerate(data["acks"]):
            for c, v in enumerate([f"v{a['version']}", f"{a['target_label']}: {a['target_name']}", a["actor_name"], fmt_dt(a["at"]), a.get("comment") or "—"]):
                ack_tbl.setItem(i, c, QTableWidgetItem(v))
        ack_tbl.horizontalHeader().setStretchLastSection(True)
        lay.addWidget(ack_tbl, 1)

        row = QHBoxLayout(); row.addStretch(); row.addWidget(make_button("إغلاق", self.accept, "gray"))
        lay.addLayout(row)


class AckNoteDialog(QDialog):
    """نافذة تأكيد الاطلاع والفهم على ملاحظة توزيع إلكتروني مع إمكانية إضافة تعليق اختياري للمُرسِل."""

    def __init__(self, parent, note_text: str = "", sender: str = ""):
        super().__init__(parent)
        self.setWindowTitle("تأكيد الاطلاع والفهم")
        self.resize(500, 290)
        self.comment: str = ""

        lay = QVBoxLayout(self)
        lay.setSpacing(8)
        lay.addWidget(page_title("✔  تأكيد الاطلاع والفهم على الملاحظة"))
        if note_text:
            box = QLabel(f"الملاحظة: {note_text}" + (f"\nالمُرسِل: {sender}" if sender else ""))
            box.setWordWrap(True)
            box.setStyleSheet("background: #fffbeb; border: 1px solid #fcd34d; border-radius: 7px; padding: 8px 10px; color: #1e293b;")
            lay.addWidget(box)

        lbl = QLabel("تعليق أو رد اختياري لمُرسِل الملاحظة (يمكن تركه فارغًا):")
        lbl.setObjectName("fieldLabel")
        self.txt = QPlainTextEdit()
        self.txt.setPlaceholderText("اكتب تعليقك أو ردك هنا إن وجد...")
        self.txt.setFixedHeight(85)
        lay.addWidget(lbl)
        lay.addWidget(self.txt)

        row = QHBoxLayout()
        btn_ok = make_button("✔  تأكيد الاطلاع والفهم", self._confirm, "success")
        btn_ok.setDefault(True)
        row.addWidget(btn_ok)
        row.addWidget(make_button("إلغاء", self.reject, "gray"))
        row.addStretch()
        lay.addLayout(row)

    def _confirm(self) -> None:
        self.comment = self.txt.toPlainText().strip()
        self.accept()



