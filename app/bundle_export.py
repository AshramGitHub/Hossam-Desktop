"""استخراج ونسخ المكاتبات والإشارات ومرفقاتها لأي حساب (حسب نطاق الحساب: فرع/قسم/شخص/عمل إضافي، أو جهة، أو شركة/جهة زيارة)."""
from __future__ import annotations

import json
import re
import shutil
from datetime import date
from pathlib import Path

from sqlalchemy import select

from . import attachment_store as astore, clock, textutil, visits as vs
from .database import (KINDS, Attachment, AuditLog, Branch, Company, Department, DistNote, DistNoteTarget,
                       DistributionEvent, Entity, Person, Position, PositionPerson, Presentation, RecordEntity,
                       RecordTarget, Session, User, Visit, VisitEntity, VisitRecord)
from .security import AppError, require

_BAD_CHARS = re.compile(r'[\\/:*?"<>|\r\n\t]+')


def _safe_name(text: str, max_len: int = 55) -> str:
    cleaned = _BAD_CHARS.sub("_", (text or "").strip()).strip(". ")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return (cleaned[:max_len].strip(". ") or "بدون_اسم")


def _is_url(target: str) -> bool:
    low = (target or "").strip().lower()
    return low.startswith(("http://", "https://", "mailto:"))


def account_bundle_options() -> dict:
    """يرجع بيانات نطاق الحساب الحالي + القوائم المساعدة للفلترة (الجهات، شركات الزيارات، جهات الزيارات العامة)."""
    me = require("view")
    with Session() as s:
        user = s.get(User, me.id)
        branch = department = person = None
        positions: list[dict] = []
        if user is not None:
            p = s.get(Person, user.person_id) if user.person_id else None
            if p is not None:
                person = {"id": p.id, "name": p.label}
            bid = user.branch_id or (p.branch_id if p is not None else None)
            if bid:
                b = s.get(Branch, bid)
                if b is not None:
                    branch = {"id": b.id, "name": b.name}
            did = getattr(user, "department_id", None) or (p.department_id if p is not None else None)
            if did:
                d = s.get(Department, did)
                if d is not None:
                    department = {"id": d.id, "name": d.name}
            if p is not None:
                pos_ids = [
                    r.position_id
                    for r in s.scalars(select(PositionPerson).where(PositionPerson.person_id == p.id)).all()
                ]
                if pos_ids:
                    pos_rows = list(s.scalars(select(Position).where(Position.id.in_(pos_ids))).all())
                    pos_rows.sort(key=lambda x: (1 if (x.sort_order or 0) == 0 else 0, x.sort_order or 0, x.name or ""))
                    positions = [{"id": x.id, "name": x.name} for x in pos_rows]

        entities = [
            {"id": e.id, "name": e.name + ("" if e.is_active else " (معطّل)")}
            for e in s.scalars(select(Entity).order_by(Entity.sort_order, Entity.name)).all()
        ]
        companies = [
            {"id": c.id, "name": c.name + ("" if c.is_active else " (معطّل)")}
            for c in s.scalars(select(Company).order_by(Company.name)).all()
        ]
        visit_entities = [
            {"id": ve.id, "name": ve.name + ("" if ve.is_active else " (معطّل)")}
            for ve in s.scalars(select(VisitEntity).order_by(VisitEntity.name)).all()
        ]
        return {
            "username": me.username,
            "full_name": me.full_name or me.username,
            "branch": branch,
            "department": department,
            "person": person,
            "positions": positions,
            "entities": entities,
            "companies": companies,
            "visit_entities": visit_entities,
        }


def _scope_record_keys(s, wanted_targets: set[tuple[str, int]], kinds: list[str]) -> set[tuple[str, int]]:
    """كل السجلات (kind, record_id) المرتبطة بأي هدف في wanted_targets عبر التوزيع أو العرض/الرد أو ملاحظات التوزيع أو القسم."""
    if not wanted_targets:
        return set()
    by_type: dict[str, set[int]] = {}
    for tt, tid in wanted_targets:
        by_type.setdefault(tt, set()).add(tid)

    keys: set[tuple[str, int]] = set()
    for tt, ids in by_type.items():
        if not ids:
            continue
        for k, rid in s.execute(
            select(RecordTarget.kind, RecordTarget.record_id).where(
                RecordTarget.kind.in_(kinds), RecordTarget.target_type == tt, RecordTarget.target_id.in_(ids)
            )
        ).all():
            keys.add((k, rid))
        for k, rid in s.execute(
            select(Presentation.kind, Presentation.record_id).where(
                Presentation.kind.in_(kinds), Presentation.target_type == tt, Presentation.target_id.in_(ids)
            )
        ).all():
            keys.add((k, rid))
        for k, rid in s.execute(
            select(DistributionEvent.kind, DistributionEvent.record_id).where(
                DistributionEvent.kind.in_(kinds), DistributionEvent.target_type == tt, DistributionEvent.target_id.in_(ids)
            )
        ).all():
            keys.add((k, rid))
        for k, rid in s.execute(
            select(DistNote.kind, DistNote.record_id)
            .join(DistNoteTarget, DistNoteTarget.note_id == DistNote.id)
            .where(
                DistNote.kind.in_(kinds), DistNote.is_deleted.is_(False),
                DistNoteTarget.target_type == tt, DistNoteTarget.target_id.in_(ids),
            )
        ).all():
            keys.add((k, rid))

    dept_ids = by_type.get("department", set())
    if dept_ids:
        for k in kinds:
            R = KINDS[k]["record"]
            for rid in s.scalars(select(R.id).where(R.is_deleted.is_(False), R.department_id.in_(dept_ids))).all():
                keys.add((k, rid))
    return keys


def _visit_record_keys(s, visitor_kind: str, visitor_id: int, kinds: list[str]) -> tuple[set[tuple[str, int]], dict[tuple[str, int], list[str]]]:
    """كل السجلات (kind, record_id) المرتبطة بزيارات شركة معينة أو جهة عامة معينة."""
    visits = list(s.scalars(select(Visit).where(Visit.is_deleted.is_(False))).all())
    matched_vids: dict[int, str] = {}
    companies = {c.id: c.name for c in s.scalars(select(Company)).all()}
    ventities = {e.id: e.name for e in s.scalars(select(VisitEntity)).all()}
    for v in visits:
        vk = (getattr(v, "visitor_kind", None) or "company").strip().lower()
        if vk != visitor_kind:
            continue
        if visitor_id in vs._parse_visitor_ids(v) or (vk == "company" and v.company_id == visitor_id):
            matched_vids[v.id] = f"{vs._visitor_display(s, v, companies, ventities)} ({v.start_date})"
    if not matched_vids:
        return set(), {}
    links = list(s.scalars(select(VisitRecord).where(
        VisitRecord.visit_id.in_(list(matched_vids)), VisitRecord.kind.in_(kinds)
    )).all())
    keys: set[tuple[str, int]] = set()
    vlabels: dict[tuple[str, int], list[str]] = {}
    for l in links:
        key = (l.kind, l.record_id)
        keys.add(key)
        lbl = matched_vids.get(l.visit_id, "")
        if lbl and lbl not in vlabels.setdefault(key, []):
            vlabels[key].append(lbl)
    return keys, vlabels


def preview_bundle(filters: dict) -> dict:
    """معاينة السجلات والمرفقات المطابقة قبل الاستخراج والنسخ الفعلي."""
    me = require("view")
    kind_flt = (filters.get("kind") or "all").strip()
    kinds = ["correspondence", "signal"] if kind_flt == "all" else [kind_flt]
    rec_type = (filters.get("rec_type") or "").strip()
    entity_id = filters.get("entity_id") or None
    visit_company_id = filters.get("visit_company_id") or None
    visit_entity_id = filters.get("visit_entity_id") or None
    date_from: date | None = filters.get("date_from") or None
    date_to: date | None = filters.get("date_to") or None
    words = textutil.normalize(filters.get("text") or "").split()

    use_scope = bool(filters.get("use_account_scope", True))

    with Session() as s:
        wanted_targets: set[tuple[str, int]] = set()
        if use_scope:
            opts = account_bundle_options()
            if filters.get("include_branch") and opts["branch"]:
                wanted_targets.add(("branch", opts["branch"]["id"]))
            if filters.get("include_department") and opts["department"]:
                wanted_targets.add(("department", opts["department"]["id"]))
            if filters.get("include_person") and opts["person"]:
                wanted_targets.add(("person", opts["person"]["id"]))
            allowed_pos = {p["id"] for p in opts["positions"]}
            for pid in (filters.get("position_ids") or []):
                if pid in allowed_pos:
                    wanted_targets.add(("position", pid))

        allowed_keys: set[tuple[str, int]] | None = None
        if use_scope:
            if not wanted_targets:
                return {
                    "records": [], "correspondence_count": 0, "signal_count": 0,
                    "total_records": 0, "copyable_files": 0, "missing_files": 0, "url_links": 0,
                }
            allowed_keys = _scope_record_keys(s, wanted_targets, kinds)
            if not allowed_keys:
                return {
                    "records": [], "correspondence_count": 0, "signal_count": 0,
                    "total_records": 0, "copyable_files": 0, "missing_files": 0, "url_links": 0,
                }

        visit_labels_by_key: dict[tuple[str, int], list[str]] = {}
        if visit_company_id:
            vkeys, vlbls = _visit_record_keys(s, "company", int(visit_company_id), kinds)
            allowed_keys = vkeys if allowed_keys is None else (allowed_keys & vkeys)
            for k, v in vlbls.items():
                visit_labels_by_key.setdefault(k, []).extend(v)
        if visit_entity_id:
            vkeys, vlbls = _visit_record_keys(s, "entity", int(visit_entity_id), kinds)
            allowed_keys = vkeys if allowed_keys is None else (allowed_keys & vkeys)
            for k, v in vlbls.items():
                visit_labels_by_key.setdefault(k, []).extend(v)

        if allowed_keys is not None and not allowed_keys:
            return {
                "records": [], "correspondence_count": 0, "signal_count": 0,
                "total_records": 0, "copyable_files": 0, "missing_files": 0, "url_links": 0,
            }

        extra_entity_keys: set[tuple[str, int]] = set()
        if entity_id:
            for k, rid in s.execute(
                select(RecordEntity.kind, RecordEntity.record_id).where(
                    RecordEntity.kind.in_(kinds), RecordEntity.entity_id == int(entity_id)
                )
            ).all():
                extra_entity_keys.add((k, rid))

        entities_map = {e.id: e.name for e in s.scalars(select(Entity)).all()}
        matched_records: list[dict] = []

        for k in kinds:
            R = KINDS[k]["record"]
            q = select(R).where(R.is_deleted.is_(False))
            if allowed_keys is not None:
                ids_for_k = [rid for kk, rid in allowed_keys if kk == k]
                if not ids_for_k:
                    continue
                q = q.where(R.id.in_(ids_for_k))
            if rec_type:
                q = q.where(R.type == rec_type)
            if date_from:
                q = q.where(R.date >= date_from)
            if date_to:
                q = q.where(R.date <= date_to)
            rows = list(s.scalars(q.order_by(R.date.desc(), R.id.desc())).all())
            for r in rows:
                if entity_id:
                    eid = int(entity_id)
                    if not (
                        r.origin_entity_id == eid
                        or r.recipient_entity_id == eid
                        or r.receiving_entity_id == eid
                        or getattr(r, "directed_entity_id", None) == eid
                        or (k, r.id) in extra_entity_keys
                    ):
                        continue
                orig_name = entities_map.get(r.origin_entity_id, "") if r.origin_entity_id else ""
                dir_id = getattr(r, "directed_entity_id", None) or r.recipient_entity_id
                dir_name = entities_map.get(dir_id, "") if dir_id else ""
                if words:
                    hay = textutil.normalize(" ".join([
                        str(r.number or ""), str(r.title or ""), str(r.subject or ""),
                        str(r.notes or ""), orig_name, dir_name,
                    ]))
                    if not all(w in hay for w in words):
                        continue
                matched_records.append({
                    "kind": k,
                    "kind_label": KINDS[k]["one"],
                    "id": r.id,
                    "type": r.type or "",
                    "number": str(r.number or ""),
                    "date": r.date,
                    "title": r.title or "",
                    "subject": r.subject or "",
                    "status": r.status or "",
                    "origin_entity": orig_name,
                    "directed_entity": dir_name,
                    "visits": " | ".join(dict.fromkeys(visit_labels_by_key.get((k, r.id), []))),
                    "attachments": [],
                })

        # تحميل المرفقات دفعة واحدة لكل نوع
        copyable = missing = urls = 0
        for k in kinds:
            rids = [m["id"] for m in matched_records if m["kind"] == k]
            if not rids:
                continue
            A = KINDS[k]["attachment"]
            fk_name = KINDS[k]["fk"]
            fk_col = getattr(A, fk_name)
            by_rid: dict[int, list[dict]] = {}
            for att in s.scalars(select(A).where(fk_col.in_(rids)).order_by(A.id)).all():
                try:
                    resolved = astore.target(att)
                except AppError:
                    resolved = att.file_path or ""
                if _is_url(resolved):
                    st = "url"
                    urls += 1
                else:
                    p = Path(resolved) if resolved else None
                    if p is not None and p.is_file():
                        st = "file"
                        copyable += 1
                    else:
                        st = "missing"
                        missing += 1
                by_rid.setdefault(getattr(att, fk_name), []).append({
                    "id": att.id,
                    "name": getattr(att, "name", "") or (Path(resolved).name if resolved else "مرفق"),
                    "resolved": resolved,
                    "status": st,
                })
            for m in matched_records:
                if m["kind"] == k:
                    m["attachments"] = by_rid.get(m["id"], [])

        corr_cnt = sum(1 for m in matched_records if m["kind"] == "correspondence")
        sig_cnt = sum(1 for m in matched_records if m["kind"] == "signal")
        return {
            "records": matched_records,
            "correspondence_count": corr_cnt,
            "signal_count": sig_cnt,
            "total_records": len(matched_records),
            "copyable_files": copyable,
            "missing_files": missing,
            "url_links": urls,
        }


def export_bundle(
    filters: dict,
    dest_dir: str | Path,
    *,
    include_attachments: bool = True,
    include_excel: bool = True,
) -> dict:
    """ينسخ السجلات المطابقة ومرفقاتها وفهرس Excel إلى مجلد منظم داخل dest_dir دون المساس بأصل البيانات."""
    me = require("view")
    dest = Path(dest_dir)
    if not dest.exists() or not dest.is_dir():
        raise AppError("المجلد المحدد للاستخراج غير موجود.")

    data = preview_bundle(filters)
    records = data["records"]
    if not records:
        raise AppError("لا توجد مكاتبات أو إشارات مطابقة لمعايير التصفية الحالية.")

    now = clock.now()
    stamp = now.strftime("%Y-%m-%d_%H%M%S")
    root = dest / f"تجميع_ملفات_{_safe_name(me.username, 25)}_{stamp}"
    root.mkdir(parents=True, exist_ok=True)

    copied_files = 0
    failed_files: list[str] = []
    url_only: list[str] = []
    excel_rows: list[list[str]] = []

    for rec in records:
        kind_folder = "المكاتبات" if rec["kind"] == "correspondence" else "الإشارات"
        rec_folder_name = _safe_name(f"{rec['type']}_{rec['number']}_{rec['title']}", 65)
        rec_dir = root / kind_folder / rec_folder_name
        copied_names: list[str] = []

        if include_attachments and rec["attachments"]:
            for att in rec["attachments"]:
                if att["status"] == "url":
                    url_only.append(f"{rec['kind_label']} {rec['number']} — {att['name']}: {att['resolved']}")
                    continue
                if att["status"] != "file":
                    failed_files.append(f"{rec['kind_label']} {rec['number']} — {att['name']} (الملف غير موجود: {att['resolved']})")
                    continue
                src = Path(att["resolved"])
                rec_dir.mkdir(parents=True, exist_ok=True)
                base_name = _safe_name(src.stem, 80) + src.suffix
                dst = rec_dir / base_name
                idx = 2
                while dst.exists():
                    dst = rec_dir / f"{_safe_name(src.stem, 75)}_{idx}{src.suffix}"
                    idx += 1
                try:
                    shutil.copy2(src, dst)
                    copied_files += 1
                    copied_names.append(dst.name)
                except OSError as exc:
                    failed_files.append(f"{rec['kind_label']} {rec['number']} — {att['name']} (فشل النسخ: {exc})")

        rel_folder = f"{kind_folder}/{rec_folder_name}" if copied_names else ""
        excel_rows.append([
            rec["kind_label"],
            rec["type"],
            rec["number"],
            rec["date"].strftime("%Y-%m-%d") if rec["date"] else "",
            rec["title"],
            rec["subject"],
            rec["origin_entity"],
            rec["directed_entity"],
            rec["status"],
            rec["visits"],
            str(len(rec["attachments"])),
            " | ".join(copied_names),
            rel_folder,
        ])

    excel_path: Path | None = None
    if include_excel:
        import openpyxl
        from openpyxl.styles import Alignment, Font, PatternFill

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "فهرس السجلات"
        ws.views.sheetView[0].rightToLeft = True
        headers = [
            "النوع", "الاتجاه", "الرقم", "التاريخ", "العنوان", "الموضوع",
            "الجهة المرسلة", "الجهة الموجهة/الوارد إليها", "الحالة", "الزيارات المرتبطة",
            "عدد المرفقات", "الملفات المنسوخة", "المجلد داخل التجميع",
        ]
        ws.append(headers)
        hdr_fill = PatternFill("solid", fgColor="1E3A8A")
        hdr_font = Font(bold=True, color="FFFFFF")
        for cell in ws[1]:
            cell.fill = hdr_fill
            cell.font = hdr_font
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        for row in excel_rows:
            ws.append(row)
        widths = [11, 9, 14, 13, 30, 34, 22, 22, 13, 24, 12, 28, 32]
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w
        excel_path = root / "فهرس_السجلات.xlsx"
        wb.save(excel_path)

    report_lines = [
        f"تقرير استخراج وتجميع الملفات — {now.strftime('%Y-%m-%d %H:%M:%S')}",
        f"الحساب: {me.full_name or me.username} ({me.username})",
        f"إجمالي السجلات: {len(records)} (مكاتبات: {data['correspondence_count']} | إشارات: {data['signal_count']})",
        f"الملفات المنسوخة بنجاح: {copied_files}",
        f"روابط إنترنت (لا تُنسخ كملفات): {len(url_only)}",
        f"ملفات غير موجودة أو تعذر نسخها: {len(failed_files)}",
        "",
    ]
    if url_only:
        report_lines.append("--- روابط الإنترنت ---")
        report_lines.extend(url_only)
        report_lines.append("")
    if failed_files:
        report_lines.append("--- الملفات غير الموجودة / تعذر نسخها ---")
        report_lines.extend(failed_files)
    (root / "تقرير_النسخ.txt").write_text("\n".join(report_lines), encoding="utf-8")

    with Session() as s, s.begin():
        s.add(AuditLog(
            timestamp=now, user_id=me.id, username=me.username,
            action="bundle_export", entity="bundle", entity_id=0,
            details=json.dumps({
                "إجمالي السجلات": len(records),
                "المكاتبات": data["correspondence_count"],
                "الإشارات": data["signal_count"],
                "الملفات المنسوخة": copied_files,
                "المسار": str(root),
            }, ensure_ascii=False),
        ))

    return {
        "output_dir": str(root),
        "excel_path": str(excel_path) if excel_path else "",
        "total_records": len(records),
        "correspondence_count": data["correspondence_count"],
        "signal_count": data["signal_count"],
        "copied_files": copied_files,
        "missing_count": len(failed_files),
        "url_count": len(url_only),
    }
