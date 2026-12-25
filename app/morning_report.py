"""التقرير الصباحي (موقف متأخرات المركب للقائد):
تجميع شامل ومُقسّم حسب:
1) الأفرع   2) الأقسام   3) الضباط   4) الأعمال الإضافية
مع تمييز واضح بالألوان لنوع كل بند متأخر: رد / عرض / توزيعة إلكترونية / زيارة تحتاج متابعة أو تقرير.
البيانات مأخوذة مباشرة من أنظمة المتابعة الرسمية (reports.follow_up + distribution.pending_followup + visits)."""
from __future__ import annotations

from html import escape
from pathlib import Path

from . import clock, distribution, reports, security, services as sv, visits as vs, workflow

GROUPS = (
    ("branch", "🏢  الأفرع", "الفرع"),
    ("department", "🗂  الأقسام", "القسم"),
    ("person", "👤  الضباط", "الضابط"),
    ("position", "⭐  الأعمال الإضافية", "العمل الإضافي"),
)

# ألوان مميزة لكل نوع متأخر (نص + خلفية فاتحة للجدول والتقرير المطبوع)
TYPE_META = {
    "reply":   {"label": "رد",     "icon": "↩", "fg": "#c2410c", "bg": "#fff7ed", "border": "#fdba74"},
    "present": {"label": "عرض",    "icon": "👁", "fg": "#6d28d9", "bg": "#f5f3ff", "border": "#c4b5fd"},
    "dist":    {"label": "توزيعة", "icon": "📬", "fg": "#0369a1", "bg": "#f0f9ff", "border": "#7dd3fc"},
    "visit":   {"label": "زيارة",  "icon": "🏢", "fg": "#b45309", "bg": "#fffbeb", "border": "#fcd34d"},
}

KIND_LABELS = {"correspondence": "مكاتبة", "signal": "إشارة", "visit": "زيارة"}


def collect(scoped: bool = False) -> dict:
    """يجمع متأخرات المركب مقسّمة إلى 4 جداول (الأفرع / الأقسام / الضباط / الأعمال الإضافية) بنفس ترتيب إدارة القوائم."""
    security.require("view")
    now = clock.now()

    # تجهيز القوائم المرجعية بالترتيب الرسمي من إدارة القوائم
    branches_map = {b.id: b.name for b in sv.lookup_list("branch", active_only=False)}
    tables: dict[str, dict[int, dict]] = {}
    ordered_ids: dict[str, list[int]] = {}
    for gtype, _title, _one in GROUPS:
        objs = sv.lookup_list(gtype, active_only=False)
        ordered_ids[gtype] = [o.id for o in objs]
        tmap: dict[int, dict] = {}
        for o in objs:
            extra = ""
            if gtype in ("department", "person") and getattr(o, "branch_id", None):
                extra = branches_map.get(o.branch_id, "")
            tmap[o.id] = {
                "id": o.id, "name": getattr(o, "label", o.name), "extra": extra,
                "active": bool(getattr(o, "is_active", True)),
                "reply": 0, "present": 0, "dist": 0, "visit": 0, "total": 0,
                "items": [], "_seen": set(),
            }
        tables[gtype] = tmap

    def _add(gtype: str, tid: int | None, item_type: str, dedup_key: tuple, item: dict) -> None:
        if gtype not in tables or not tid:
            return
        row = tables[gtype].get(tid)
        if row is None:
            return
        full_key = (item_type, dedup_key)
        if full_key in row["_seen"]:
            return
        row["_seen"].add(full_key)
        row[item_type] += 1
        row["total"] += 1
        row["items"].append(item)

    # 1) الردود وحالات العرض المفتوحة (من مركز المتابعة)
    open_items, _done = reports.follow_up(reports.Filters(scoped=scoped), honor_view_as=scoped)
    for it in open_items:
        tt, tid = it.get("target_type"), it.get("target_id")
        if tt not in tables or not tid:
            continue
        is_reply = (it.get("purpose") == "response" or it.get("category") == "الرد" or str(it.get("category", "")).startswith("رد من"))
        itype = "reply" if is_reply else "present"
        since = it.get("since")
        age_sec = max((now - since).total_seconds(), 0.0) if since else 0.0
        _add(tt, tid, itype, (it["kind"], it["record_id"]), {
            "type": itype,
            "type_label": TYPE_META[itype]["label"],
            "kind": it["kind"],
            "kind_label": KIND_LABELS.get(it["kind"], it["kind"]),
            "record_id": it["record_id"],
            "number": str(it.get("number") or ""),
            "title": it.get("title") or "",
            "wait_text": it.get("overdue") or (workflow.fmt_duration(now - since) if since else ""),
            "age_sec": age_sec,
            "state_label": it.get("state_label") or "",
        })

    # 2) التوزيعات الإلكترونية غير المؤكّدة
    dist_pending = distribution.pending_followup(honor_view_as=scoped) if scoped else _all_pending_dist()
    for r in dist_pending:
        tt, tid = r.get("target_type"), r.get("target_id")
        if tt not in tables or not tid:
            continue
        wt = r.get("waiting_for")
        age_sec = max(wt.total_seconds(), 0.0) if wt else 0.0
        _add(tt, tid, "dist", (r["kind"], r["record_id"]), {
            "type": "dist",
            "type_label": TYPE_META["dist"]["label"],
            "kind": r["kind"],
            "kind_label": r.get("kind_label") or KIND_LABELS.get(r["kind"], ""),
            "record_id": r["record_id"],
            "number": str(r.get("number") or ""),
            "title": r.get("title") or "",
            "wait_text": workflow.fmt_duration(wt) if wt else "لحظات",
            "age_sec": age_sec,
            "state_label": r.get("reason") or r.get("state_label") or "لم يؤكّد الاطلاع",
        })

    # 3) الزيارات التي تحتاج تقرير نجاح / متابعة
    all_visits = vs.list_visits()
    if scoped:
        all_visits = vs.in_view_scope(all_visits, honor_view_as=True)
    for v in all_visits:
        if not vs.needs_followup(v):
            continue
        targets: list[tuple[str, int]] = []
        owner = v.get("report_owner")
        if owner and owner.get("type") in tables and owner.get("id"):
            targets.append((owner["type"], owner["id"]))
        for t in v.get("targets", []):
            if t.get("type") in tables and t.get("id"):
                targets.append((t["type"], t["id"]))
        if v.get("responsible_person_id"):
            targets.append(("person", v["responsible_person_id"]))
        if not targets:
            continue
        days_late = max((now.date() - v["end_date"]).days, 0) if v["state"]["key"] == vs.NEEDS_REPORT else 0
        wait_txt = f"متأخر {days_late} يوم" if days_late else v["state"]["label"]
        item = {
            "type": "visit",
            "type_label": TYPE_META["visit"]["label"],
            "kind": "visit",
            "kind_label": "زيارة",
            "record_id": v["id"],
            "number": str(v["id"]),
            "title": f"{v['company']} — {v['subject']}",
            "wait_text": wait_txt,
            "age_sec": float(days_late * 86400),
            "state_label": v["state"]["label"],
        }
        for tt, tid in targets:
            _add(tt, tid, "visit", ("visit", v["id"]), item)

    # تجهيز الجداول الأربعة النهائية بنفس ترتيب إدارة القوائم
    sections: dict[str, list[dict]] = {}
    totals = {"reply": 0, "present": 0, "dist": 0, "visit": 0, "total": 0}
    for gtype, _title, _one in GROUPS:
        rows = []
        for oid in ordered_ids[gtype]:
            r = tables[gtype][oid]
            r.pop("_seen", None)
            if not r["active"] and r["total"] == 0:
                continue
            r["items"].sort(key=lambda x: -x["age_sec"])
            rows.append(r)
        sections[gtype] = rows

    # إجمالي عام للمركب (بلا تكرار عبر السجلات)
    totals["reply"] = sum(1 for it in open_items if (it.get("purpose") == "response" or it.get("category") == "الرد" or str(it.get("category", "")).startswith("رد من")))
    totals["present"] = len(open_items) - totals["reply"]
    totals["dist"] = len(dist_pending)
    totals["visit"] = sum(1 for v in all_visits if vs.needs_followup(v))
    totals["total"] = totals["reply"] + totals["present"] + totals["dist"] + totals["visit"]

    me = security.current()
    return {
        "generated_at": now,
        "by": (me.full_name or me.username) if me else "",
        "scoped": scoped,
        "totals": totals,
        "sections": sections,
    }


def _all_pending_dist() -> list[dict]:
    """كل التوزيعات الإلكترونية غير المؤكدة على مستوى المركب (بغض النظر عن وضع «ما يخص حسابي» الحالي)."""
    from . import viewscope
    me = security.current()
    if me is None:
        return []
    old_mode = viewscope.get_mode()
    if old_mode == viewscope.ALL:
        return distribution.pending_followup(honor_view_as=False)
    # لو الحساب غير مدير يرى نطاقه؛ لو مدير في وضع mine نعيد الاستدعاء على وضع ALL لعرض كامل المركب
    return distribution.pending_followup(honor_view_as=False) if me.role != "admin" else _admin_all_pending_dist()


def _admin_all_pending_dist() -> list[dict]:
    from . import viewscope
    with viewscope.request_view_as(None):
        orig = viewscope.get_mode
        viewscope.get_mode = lambda: viewscope.ALL
        try:
            return distribution.pending_followup(honor_view_as=False)
        finally:
            viewscope.get_mode = orig


def export_excel(data: dict, only_with_delays: bool = True) -> Path:
    """تصدير التقرير الصباحي إلى Excel (ملخص المركب + 4 أوراق: الأفرع، الأقسام، الضباط، الأعمال الإضافية)."""
    security.require("view")
    pd = reports._pd()
    t = data["totals"]
    summary = pd.DataFrame([
        {"البيان": "تاريخ ووقت البيان", "القيمة": data["generated_at"].strftime("%d/%m/%Y %H:%M")},
        {"البيان": "إجمالي المتأخرات على المركب", "القيمة": t["total"]},
        {"البيان": "↩ ردود مفتوحة", "القيمة": t["reply"]},
        {"البيان": "👁 حالات عرض مفتوحة", "القيمة": t["present"]},
        {"البيان": "📬 توزيعات إلكترونية لم يُؤكَّد اطلاعها", "القيمة": t["dist"]},
        {"البيان": "🏢 زيارات تحتاج تقرير/متابعة", "القيمة": t["visit"]},
    ])
    sheets = {"ملخص المركب": summary}
    sheet_names = {"branch": "الأفرع", "department": "الأقسام", "person": "الضباط", "position": "الأعمال الإضافية"}
    for gtype, _title, one in GROUPS:
        rows = data["sections"].get(gtype, [])
        if only_with_delays:
            rows = [r for r in rows if r["total"] > 0]
        recs = []
        for idx, r in enumerate(rows, 1):
            row_d = {
                "#": idx,
                one: r["name"],
                "الإجمالي": r["total"],
                "↩ ردود": r["reply"],
                "👁 عرض": r["present"],
                "📬 توزيعات": r["dist"],
                "🏢 زيارات": r["visit"],
            }
            if gtype in ("department", "person"):
                row_d["الفرع"] = r["extra"] or "—"
            recs.append(row_d)
        cols = ["#", one] + (["الفرع"] if gtype in ("department", "person") else []) + ["الإجمالي", "↩ ردود", "👁 عرض", "📬 توزيعات", "🏢 زيارات"]
        sheets[sheet_names[gtype]] = pd.DataFrame(recs, columns=cols) if recs else pd.DataFrame(columns=cols)
    path = reports._unique_path("التقرير_الصباحي_موقف_المركب")
    reports._write(path, sheets)
    reports._audit_export("morning_report", t["total"], path)
    return path


def build_html(data: dict, only_with_delays: bool = True, selected_group: str | None = None) -> str:
    """HTML عربي RTL ملوّن جاهز للطباعة أو التصدير إلى PDF للعرض الصباحي على القائد."""
    t = data["totals"]
    dt = data["generated_at"].strftime("%d/%m/%Y — %H:%M")
    parts = [
        "<!DOCTYPE html><html dir='rtl' lang='ar'><head><meta charset='utf-8'><style>"
        "body{font-family:'Segoe UI',Tahoma,Arial;color:#0f172a;font-size:12px;margin:16px;}"
        "h1{color:#0f2547;font-size:20px;margin:0 0 4px 0;text-align:center;}"
        ".sub{color:#475569;text-align:center;margin:0 0 14px 0;font-size:12px;}"
        ".kpis{width:100%;border-collapse:separate;border-spacing:8px;margin-bottom:14px;}"
        ".kpi{border:1px solid #cbd5e1;border-radius:8px;padding:8px;text-align:center;}"
        ".kpi b{font-size:18px;display:block;}"
        "h2{color:#14284b;font-size:15px;border-bottom:2px solid #d4af37;padding-bottom:4px;margin:16px 0 8px 0;}"
        "table.tbl{width:100%;border-collapse:collapse;margin-bottom:12px;}"
        "table.tbl th{background:#0f2547;color:white;padding:6px 8px;text-align:right;font-size:12px;}"
        "table.tbl td{border:1px solid #e2e8f0;padding:5px 8px;font-size:12px;}"
        ".b-reply{background:#fff7ed;color:#c2410c;font-weight:bold;text-align:center;}"
        ".b-present{background:#f5f3ff;color:#6d28d9;font-weight:bold;text-align:center;}"
        ".b-dist{background:#f0f9ff;color:#0369a1;font-weight:bold;text-align:center;}"
        ".b-visit{background:#fffbeb;color:#b45309;font-weight:bold;text-align:center;}"
        ".b-tot{background:#fef2f2;color:#b91c1c;font-weight:bold;text-align:center;}"
        ".zero{color:#94a3b8;text-align:center;}"
        "</style></head><body>",
        "<h1>☀ التقرير الصباحي — بيان متأخرات المركب</h1>",
        f"<p class='sub'>سجم القدير — تاريخ البيان: {escape(dt)}</p>",
        "<table class='kpis'><tr>"
        f"<td class='kpi' style='background:#fef2f2;color:#b91c1c;'><b>{t['total']}</b>إجمالي المتأخرات</td>"
        f"<td class='kpi' style='background:#fff7ed;color:#c2410c;'><b>{t['reply']}</b>↩ ردود</td>"
        f"<td class='kpi' style='background:#f5f3ff;color:#6d28d9;'><b>{t['present']}</b>👁 عرض</td>"
        f"<td class='kpi' style='background:#f0f9ff;color:#0369a1;'><b>{t['dist']}</b>📬 توزيعات</td>"
        f"<td class='kpi' style='background:#fffbeb;color:#b45309;'><b>{t['visit']}</b>🏢 زيارات</td>"
        "</tr></table>",
    ]
    groups = [g for g in GROUPS if selected_group is None or g[0] == selected_group]
    for gtype, title, one in groups:
        rows = data["sections"].get(gtype, [])
        if only_with_delays:
            rows = [r for r in rows if r["total"] > 0]
        parts.append(f"<h2>{escape(title)} ({len(rows)})</h2>")
        if not rows:
            parts.append("<p style='color:#15803d;font-weight:bold;'>✔ لا توجد متأخرات في هذا القسم.</p>")
            continue
        has_branch = gtype in ("department", "person")
        parts.append("<table class='tbl'><thead><tr><th>#</th><th>" + escape(one) + "</th>"
                     + ("<th>الفرع</th>" if has_branch else "")
                     + "<th style='text-align:center;'>الإجمالي</th><th style='text-align:center;'>↩ ردود</th>"
                     "<th style='text-align:center;'>👁 عرض</th><th style='text-align:center;'>📬 توزيعات</th>"
                     "<th style='text-align:center;'>🏢 زيارات</th></tr></thead><tbody>")
        for idx, r in enumerate(rows, 1):
            def _cell(val: int, cls: str) -> str:
                return f"<td class='{cls}'>{val}</td>" if val else "<td class='zero'>—</td>"
            parts.append(
                f"<tr><td>{idx}</td><td><b>{escape(r['name'])}</b></td>"
                + (f"<td>{escape(r['extra'] or '—')}</td>" if has_branch else "")
                + _cell(r["total"], "b-tot") + _cell(r["reply"], "b-reply")
                + _cell(r["present"], "b-present") + _cell(r["dist"], "b-dist") + _cell(r["visit"], "b-visit")
                + "</tr>"
            )
        parts.append("</tbody></table>")
    parts.append("</body></html>")
    return "".join(parts)


def export_pdf(data: dict, only_with_delays: bool = True, selected_group: str | None = None) -> Path:
    """تصدير التقرير الصباحي إلى PDF عربي RTL ملوّن جاهز للطباعة والعرض على القائد."""
    security.require("view")
    from PySide6.QtGui import QPageLayout, QPageSize, QTextDocument
    from PySide6.QtPrintSupport import QPrinter
    path = reports._unique_path("التقرير_الصباحي_موقف_المركب").with_suffix(".pdf")
    if path.exists():
        path = path.with_name(f"التقرير_الصباحي_موقف_المركب_{clock.now():%Y-%m-%d_%H%M%S}.pdf")
    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    printer.setOutputFileName(str(path))
    printer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    printer.setPageOrientation(QPageLayout.Orientation.Portrait)
    doc = QTextDocument()
    doc.setHtml(build_html(data, only_with_delays=only_with_delays, selected_group=selected_group))
    doc.print_(printer)
    reports._audit_export("morning_report_pdf", data["totals"]["total"], path)
    return path
