"""استخراج ونسخ المكاتبات والإشارات ومرفقاتها لأي حساب (بتقسيم هرمي منظم حسب الفرع/القسم/الضابط/العمل الإضافي ثم مكاتبات/إشارات ثم وارد/صادر)."""
from __future__ import annotations

import json
import re
import shutil
from datetime import date
from pathlib import Path

from sqlalchemy import select

from . import attachment_store as astore, clock, textutil, visits as vs
from .database import (KINDS, AuditLog, Branch, Company, Department, DistNote, DistNoteTarget,
                       DistributionEvent, Entity, Person, Position, PositionPerson, Presentation, RecordEntity,
                       RecordTarget, Session, User, Visit, VisitEntity, VisitRecord)
from .security import AppError, require

_BAD_CHARS = re.compile(r'[\\/:*?"<>|\r\n\t]+')
_XML_ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")

BUCKET_ROOTS = {
    "branch": "الأفرع",
    "department": "الأقسام",
    "person": "الضباط",
    "position": "الأعمال الإضافية",
}


def _safe_name(text: str, max_len: int = 42) -> str:
    cleaned = _BAD_CHARS.sub("_", (text or "").strip()).strip(". ")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return (cleaned[:max_len].strip(". ") or "بدون_اسم")


def _clean_excel(val) -> str:
    return _XML_ILLEGAL.sub("", str(val or ""))


def _is_url(target: str) -> bool:
    low = (target or "").strip().lower()
    return low.startswith(("http://", "https://", "mailto:"))


def account_bundle_options() -> dict:
    """يرجع بيانات نطاق الحساب الحالي + القوائم المساعدة للفلترة (الأفرع، الأقسام، الضباط، الأعمال الإضافية، الجهات، شركات وجهات الزيارات)."""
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

        branches = [
            {"id": b.id, "name": b.name + ("" if b.is_active else " (معطّل)")}
            for b in sorted(
                s.scalars(select(Branch)).all(),
                key=lambda x: (1 if (x.sort_order or 0) == 0 else 0, x.sort_order or 0, x.name or ""),
            )
        ]
        bmap = {b["id"]: b["name"] for b in branches}
        departments = [
            {"id": d.id, "name": d.name + (f" — {bmap[d.branch_id]}" if d.branch_id in bmap else "") + ("" if d.is_active else " (معطّل)")}
            for d in s.scalars(select(Department).order_by(Department.name)).all()
        ]
        persons = [
            {"id": p.id, "name": p.label + ("" if p.is_active else " (معطّل)")}
            for p in s.scalars(select(Person).order_by(Person.name)).all()
        ]
        all_positions = [
            {"id": x.id, "name": x.name + ("" if x.is_active else " (معطّل)")}
            for x in sorted(
                s.scalars(select(Position)).all(),
                key=lambda x: (1 if (x.sort_order or 0) == 0 else 0, x.sort_order or 0, x.name or ""),
            )
        ]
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
            "branches": branches,
            "departments": departments,
            "persons": persons,
            "all_positions": all_positions,
            "entities": entities,
            "companies": companies,
            "visit_entities": visit_entities,
        }


def _collect_record_targets(s, kinds: list[str], record_keys: set[tuple[str, int]] | None = None) -> dict[tuple[str, int], set[tuple[str, int]]]:
    """يجمع كل الأهداف (branch/department/person/position) المرتبطة بكل سجل (kind, record_id)."""
    out: dict[tuple[str, int], set[tuple[str, int]]] = {}
    valid_types = ("branch", "department", "person", "position")

    def _add(k: str, rid: int, tt: str, tid: int) -> None:
        if tt not in valid_types or not tid:
            return
        key = (k, rid)
        if record_keys is not None and key not in record_keys:
            return
        out.setdefault(key, set()).add((tt, tid))

    for k, rid, tt, tid in s.execute(
        select(RecordTarget.kind, RecordTarget.record_id, RecordTarget.target_type, RecordTarget.target_id)
        .where(RecordTarget.kind.in_(kinds), RecordTarget.target_type.in_(valid_types))
    ).all():
        _add(k, rid, tt, tid)

    for k, rid, tt, tid in s.execute(
        select(Presentation.kind, Presentation.record_id, Presentation.target_type, Presentation.target_id)
        .where(Presentation.kind.in_(kinds), Presentation.target_type.in_(valid_types))
    ).all():
        _add(k, rid, tt, tid)

    for k, rid, tt, tid in s.execute(
        select(DistributionEvent.kind, DistributionEvent.record_id, DistributionEvent.target_type, DistributionEvent.target_id)
        .where(DistributionEvent.kind.in_(kinds), DistributionEvent.target_type.in_(valid_types))
    ).all():
        _add(k, rid, tt, tid)

    for k, rid, tt, tid in s.execute(
        select(DistNote.kind, DistNote.record_id, DistNoteTarget.target_type, DistNoteTarget.target_id)
        .join(DistNoteTarget, DistNoteTarget.note_id == DistNote.id)
        .where(DistNote.kind.in_(kinds), DistNote.is_deleted.is_(False), DistNoteTarget.target_type.in_(valid_types))
    ).all():
        _add(k, rid, tt, tid)

    for k in kinds:
        R = KINDS[k]["record"]
        for rid, did in s.execute(select(R.id, R.department_id).where(R.is_deleted.is_(False), R.department_id.is_not(None))).all():
            _add(k, rid, "department", did)

    return out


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


def _target_name_maps(s) -> dict[str, dict[int, str]]:
    return {
        "branch": {b.id: b.name for b in s.scalars(select(Branch)).all()},
        "department": {d.id: d.name for d in s.scalars(select(Department)).all()},
        "person": {p.id: p.label for p in s.scalars(select(Person)).all()},
        "position": {p.id: p.name for p in s.scalars(select(Position)).all()},
    }


def _empty_preview() -> dict:
    return {
        "records": [], "correspondence_count": 0, "signal_count": 0,
        "total_records": 0, "copyable_files": 0, "missing_files": 0, "url_links": 0,
    }


def preview_bundle(filters: dict) -> dict:
    """معاينة السجلات والمرفقات المطابقة قبل الاستخراج والنسخ الفعلي."""
    require("view")
    kind_flt = (filters.get("kind") or "all").strip()
    kinds = ["correspondence", "signal"] if kind_flt == "all" else [kind_flt]
    rec_type = (filters.get("rec_type") or "").strip()

    # فلاتر الجهات المفصولة + دعم entity_id العام للتوافق
    entity_id = filters.get("entity_id") or None
    origin_entity_id = filters.get("origin_entity_id") or None
    directed_entity_id = filters.get("directed_entity_id") or None
    recipient_entity_id = filters.get("recipient_entity_id") or None
    receiving_entity_id = filters.get("receiving_entity_id") or None

    visit_company_id = filters.get("visit_company_id") or None
    visit_entity_id = filters.get("visit_entity_id") or None
    date_from: date | None = filters.get("date_from") or None
    date_to: date | None = filters.get("date_to") or None
    words = textutil.normalize(filters.get("text") or "").split()

    use_scope = bool(filters.get("use_account_scope", True))

    with Session() as s:
        rec_targets = _collect_record_targets(s, kinds)
        tname_maps = _target_name_maps(s)

        # تحديد الأهداف المطلوبة (إما من نطاق الحساب أو من فلاتر الفرع/القسم/الضابط/العمل الإضافي عند إلغاء نطاق الحساب)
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
            if not wanted_targets:
                return _empty_preview()
        else:
            if filters.get("branch_id"):
                wanted_targets.add(("branch", int(filters["branch_id"])))
            if filters.get("department_id"):
                wanted_targets.add(("department", int(filters["department_id"])))
            if filters.get("person_id"):
                wanted_targets.add(("person", int(filters["person_id"])))
            if filters.get("position_id"):
                wanted_targets.add(("position", int(filters["position_id"])))

        allowed_keys: set[tuple[str, int]] | None = None
        if wanted_targets:
            if use_scope:
                # في نطاق الحساب: أي سجل يطابق أي عنصر محدد (فرع أو قسم أو شخص أو عمل إضافي)
                allowed_keys = {k for k, tset in rec_targets.items() if tset & wanted_targets}
            else:
                # في الفلاتر العامة: إذا حدّد المستخدم فرعًا وقسمًا معًا، يطابق السجلات التي تحقق كل الفلاتر المحددة
                allowed_keys = {k for k, tset in rec_targets.items() if wanted_targets.issubset(tset)}
            if not allowed_keys:
                return _empty_preview()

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
            return _empty_preview()

        extra_entity_keys: dict[tuple[str, int], set[tuple[str, int]]] = {}
        if any((entity_id, origin_entity_id, directed_entity_id, recipient_entity_id, receiving_entity_id)):
            for k, rid, role, eid in s.execute(
                select(RecordEntity.kind, RecordEntity.record_id, RecordEntity.role, RecordEntity.entity_id)
                .where(RecordEntity.kind.in_(kinds))
            ).all():
                extra_entity_keys.setdefault((k, rid), set()).add((role or "", eid))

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
                re_pairs = extra_entity_keys.get((k, r.id), set())
                if entity_id:
                    eid = int(entity_id)
                    if not (
                        r.origin_entity_id == eid
                        or r.recipient_entity_id == eid
                        or r.receiving_entity_id == eid
                        or getattr(r, "directed_entity_id", None) == eid
                        or any(x_eid == eid for _role, x_eid in re_pairs)
                    ):
                        continue
                if origin_entity_id:
                    oid = int(origin_entity_id)
                    if r.origin_entity_id != oid and not any(role in ("origin", "from") and x_eid == oid for role, x_eid in re_pairs):
                        continue
                if directed_entity_id:
                    did = int(directed_entity_id)
                    if getattr(r, "directed_entity_id", None) != did and not any(role == "directed" and x_eid == did for role, x_eid in re_pairs):
                        continue
                if recipient_entity_id:
                    rcid = int(recipient_entity_id)
                    if r.recipient_entity_id != rcid and not any(role in ("recipient", "to") and x_eid == rcid for role, x_eid in re_pairs):
                        continue
                if receiving_entity_id:
                    rvid = int(receiving_entity_id)
                    if r.receiving_entity_id != rvid and not any(role == "receiving" and x_eid == rvid for role, x_eid in re_pairs):
                        continue

                orig_name = entities_map.get(r.origin_entity_id, "") if r.origin_entity_id else ""
                dir_id = getattr(r, "directed_entity_id", None)
                dir_name = entities_map.get(dir_id, "") if dir_id else ""
                recip_name = entities_map.get(r.recipient_entity_id, "") if r.recipient_entity_id else ""
                recv_name = entities_map.get(r.receiving_entity_id, "") if r.receiving_entity_id else ""

                if words:
                    hay = textutil.normalize(" ".join([
                        str(r.number or ""), str(r.title or ""), str(r.subject or ""),
                        str(r.notes or ""), orig_name, dir_name, recip_name, recv_name,
                    ]))
                    if not all(w in hay for w in words):
                        continue

                # تحديد المجلدات المستهدفة لهذا السجل (فرع / قسم / ضابط / عمل إضافي)
                tset = rec_targets.get((k, r.id), set())
                effective_targets = (tset & wanted_targets) if wanted_targets else tset
                buckets: list[tuple[str, str]] = []
                for tt in ("branch", "department", "person", "position"):
                    for _t, tid in sorted(x for x in effective_targets if x[0] == tt):
                        bname = tname_maps[tt].get(tid)
                        if bname:
                            buckets.append((BUCKET_ROOTS[tt], bname))
                if not buckets:
                    buckets = [("عام", "سجلات عامة")]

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
                    "recipient_entity": recip_name,
                    "receiving_entity": recv_name,
                    "visits": " | ".join(dict.fromkeys(visit_labels_by_key.get((k, r.id), []))),
                    "buckets": buckets,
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
    """ينسخ السجلات المطابقة ومرفقاتها وفهرس Excel إلى مجلد منظم هرميًا:
    <الأفرع|الأقسام|الضباط|الأعمال الإضافية>/<الاسم>/<مكاتبات|إشارات>/<وارد|صادر>/<السجل>/"""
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
    root = dest / f"تجميع_ملفات_{_safe_name(me.username, 20)}_{stamp}"
    try:
        root.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise AppError(f"تعذر إنشاء مجلد الاستخراج في المسار المحدد ({exc}). اختر مجلدًا آخر لديك صلاحية الكتابة فيه.") from None

    copied_files = 0
    failed_files: list[str] = []
    url_only: list[str] = []
    excel_rows: list[list[str]] = []

    for rec in records:
        kind_folder = "مكاتبات" if rec["kind"] == "correspondence" else "إشارات"
        dir_folder = "وارد" if rec["type"] == "وارد" else ("صادر" if rec["type"] == "صادر" else "أخرى")
        rec_folder_name = _safe_name(f"{rec['number']}_{rec['title']}", 42)
        buckets = rec.get("buckets") or [("عام", "سجلات عامة")]

        rel_folders: list[str] = []
        copied_names: list[str] = []
        reported_missing_for_rec: set[int] = set()

        for b_root, b_name in buckets:
            b_dir = root / _safe_name(b_root, 24) / _safe_name(b_name, 36) / kind_folder / dir_folder / rec_folder_name
            rel_path = f"{_safe_name(b_root, 24)}/{_safe_name(b_name, 36)}/{kind_folder}/{dir_folder}/{rec_folder_name}"

            if include_attachments and rec["attachments"]:
                bucket_copied = False
                for att in rec["attachments"]:
                    if att["status"] == "url":
                        if att["id"] not in reported_missing_for_rec:
                            url_only.append(f"{rec['kind_label']} {rec['number']} — {att['name']}: {att['resolved']}")
                            reported_missing_for_rec.add(att["id"])
                        continue
                    if att["status"] != "file":
                        if att["id"] not in reported_missing_for_rec:
                            failed_files.append(f"{rec['kind_label']} {rec['number']} — {att['name']} (الملف غير موجود: {att['resolved']})")
                            reported_missing_for_rec.add(att["id"])
                        continue
                    src = Path(att["resolved"])
                    try:
                        b_dir.mkdir(parents=True, exist_ok=True)
                        base_name = _safe_name(src.stem, 50) + src.suffix
                        dst = b_dir / base_name
                        idx = 2
                        while dst.exists():
                            dst = b_dir / f"{_safe_name(src.stem, 45)}_{idx}{src.suffix}"
                            idx += 1
                        shutil.copy2(src, dst)
                        copied_files += 1
                        bucket_copied = True
                        if dst.name not in copied_names:
                            copied_names.append(dst.name)
                    except OSError as exc:
                        if att["id"] not in reported_missing_for_rec:
                            failed_files.append(f"{rec['kind_label']} {rec['number']} — {att['name']} (فشل النسخ: {exc})")
                            reported_missing_for_rec.add(att["id"])
                if bucket_copied:
                    rel_folders.append(rel_path)

        excel_rows.append([
            _clean_excel(rec["kind_label"]),
            _clean_excel(rec["type"]),
            _clean_excel(rec["number"]),
            rec["date"].strftime("%Y-%m-%d") if rec["date"] else "",
            _clean_excel(rec["title"]),
            _clean_excel(rec["subject"]),
            _clean_excel(rec["origin_entity"]),
            _clean_excel(rec["directed_entity"]),
            _clean_excel(rec["recipient_entity"]),
            _clean_excel(rec["receiving_entity"]),
            _clean_excel(rec["status"]),
            _clean_excel(rec["visits"]),
            _clean_excel(" | ".join(f"{br}: {bn}" for br, bn in buckets)),
            str(len(rec["attachments"])),
            _clean_excel(" | ".join(copied_names)),
            _clean_excel(" | ".join(rel_folders)),
        ])

    excel_path: Path | None = None
    if include_excel:
        import openpyxl
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "فهرس السجلات"
        ws.views.sheetView[0].rightToLeft = True
        headers = [
            "النوع", "الاتجاه", "الرقم", "التاريخ", "العنوان", "الموضوع",
            "الجهة الوارد منها", "الجهة الوارد إليها", "الجهة الصادر إليها", "الجهة المستلمة فعليًا",
            "الحالة", "الزيارات المرتبطة", "التصنيف (الفرع/القسم/الضابط/العمل الإضافي)",
            "عدد المرفقات", "الملفات المنسوخة", "المجلدات داخل التجميع",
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
        widths = [10, 9, 13, 12, 28, 32, 20, 20, 20, 20, 12, 22, 30, 11, 26, 36]
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = w
        excel_path = root / "فهرس_السجلات.xlsx"
        wb.save(excel_path)

    report_lines = [
        f"تقرير استخراج وتجميع الملفات — {now.strftime('%Y-%m-%d %H:%M:%S')}",
        f"الحساب: {me.full_name or me.username} ({me.username})",
        f"إجمالي السجلات: {len(records)} (مكاتبات: {data['correspondence_count']} | إشارات: {data['signal_count']})",
        f"إجمالي نسخ الملفات المحفوظة في المجلدات: {copied_files}",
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
