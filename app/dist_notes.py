"""نظام ملاحظات التوزيع الإلكتروني المستقلة (مرتبطة بالمكاتبات والإشارات والتوزيع الإلكتروني القائم)."""
from __future__ import annotations

from sqlalchemy import select

from . import clock, security
from .database import (Branch, Department, DistNote, DistNoteAck, DistNoteRevision, DistNoteTarget,
                       KINDS, Person, Position, Session)
from .security import AppError, require

TARGET_TYPES = ("branch", "department", "person", "position")
TARGET_LABELS = {"branch": "فرع", "department": "قسم", "person": "ضابط", "position": "عمل إضافي"}
_MODELS = {"branch": Branch, "department": Department, "person": Person, "position": Position}


def _clean_targets(raw: dict | None) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {t: [] for t in TARGET_TYPES}
    if not isinstance(raw, dict):
        return out
    for t in TARGET_TYPES:
        seen: set[int] = set()
        for val in (raw.get(t) or []):
            try:
                iv = int(val)
            except (TypeError, ValueError):
                continue
            if iv > 0 and iv not in seen:
                seen.add(iv)
                out[t].append(iv)
    return out


def _ordered_target_names(s, targets: dict[str, list[int]]) -> dict[str, list[str]]:
    """أسماء المستلمين مرتّبة حسب الترتيب المعتمد في إدارة القوائم (الأفرع ثم الأقسام ثم الضباط ثم الأعمال الإضافية)."""
    branches = {b.id: b for b in s.scalars(select(Branch)).all()}

    def _bkey(b):
        if b is None:
            return (2, 0, "")
        bo = b.sort_order or 0
        return (1 if bo == 0 else 0, bo, b.name or "")

    out: dict[str, list[str]] = {}
    if targets.get("branch"):
        rows = [branches[i] for i in targets["branch"] if i in branches]
        rows.sort(key=_bkey)
        out["branch"] = [b.name for b in rows]
    if targets.get("department"):
        rows = list(s.scalars(select(Department).where(Department.id.in_(targets["department"]))).all())
        rows.sort(key=lambda d: (_bkey(branches.get(d.branch_id)), d.name or ""))
        out["department"] = [d.name for d in rows]
    if targets.get("person"):
        rows = list(s.scalars(select(Person).where(Person.id.in_(targets["person"]))).all())
        rows.sort(key=lambda p: (_bkey(branches.get(p.branch_id)), p.name or ""))
        out["person"] = [p.label for p in rows]
    if targets.get("position"):
        rows = list(s.scalars(select(Position).where(Position.id.in_(targets["position"]))).all())
        rows.sort(key=lambda p: (1 if (p.sort_order or 0) == 0 else 0, p.sort_order or 0, p.name or ""))
        out["position"] = [p.name for p in rows]
    return out


def format_targets_summary(targets: dict[str, list[int]]) -> str:
    """ملخص نصي مقروء لمستلمي الملاحظة وفق الترتيب المعتمد في إدارة القوائم."""
    clean = _clean_targets(targets)
    if not any(clean.values()):
        return "لم يُحدَّد مستلمون"
    with Session() as s:
        named = _ordered_target_names(s, clean)
    parts = []
    for t, lbl in (("branch", "الأفرع"), ("department", "الأقسام"), ("person", "الضباط"), ("position", "الأعمال الإضافية")):
        if named.get(t):
            parts.append(f"{lbl}: {'، '.join(named[t])}")
    return " | ".join(parts) if parts else "لم يُحدَّد مستلمون"


def save_record_notes(s, kind: str, record_id: int, items: list[dict] | None, actor_username: str) -> dict:
    """حفظ ملاحظات التوزيع الإلكتروني لمكاتبة أو إشارة داخل نفس معاملة الحفظ (sv.save).
    كل عنصر في items: {"id": int|None, "text": str, "targets": {"branch": [...], "department": [...], "person": [...], "position": [...]}}.
    لا يمس التوزيع الإلكتروني الأساسي ولا المرفقات."""
    if items is None:
        return {"added": 0, "updated": 0, "removed": 0}
    if kind not in KINDS:
        raise AppError("نوع سجل غير معروف.")
    now = clock.now()
    existing = {
        n.id: n
        for n in s.scalars(select(DistNote).where(
            DistNote.kind == kind, DistNote.record_id == record_id, DistNote.is_deleted.is_(False)
        )).all()
    }
    kept_ids: set[int] = set()
    added = updated = removed = 0

    for item in items:
        txt = str((item or {}).get("text") or "").strip()
        clean_t = _clean_targets((item or {}).get("targets"))
        if not txt:
            raise AppError("نص ملاحظة التوزيع الإلكتروني لا يمكن أن يكون فارغًا.")
        if not any(clean_t.values()):
            raise AppError("يجب تحديد مستلم واحد على الأقل لكل ملاحظة توزيع إلكتروني.")

        nid = item.get("id")
        if nid and nid in existing:
            note = existing[nid]
            kept_ids.add(nid)
            cur_t = {
                (t.target_type, t.target_id): t
                for t in s.scalars(select(DistNoteTarget).where(DistNoteTarget.note_id == nid)).all()
            }
            want = {(tt, tid) for tt, ids in clean_t.items() for tid in ids}
            text_changed = note.text != txt
            targets_changed = set(cur_t.keys()) != want
            if text_changed or targets_changed:
                old_txt = note.text
                if text_changed:
                    note.text = txt
                    note.is_edited = True
                    note.version = (note.version or 1) + 1
                note.updated_by = actor_username
                note.updated_at = now
                for pair, row in list(cur_t.items()):
                    if pair not in want:
                        s.delete(row)
                for tt, tid in want:
                    if (tt, tid) not in cur_t:
                        s.add(DistNoteTarget(note_id=nid, target_type=tt, target_id=tid, assigned_at=now))
                s.add(DistNoteRevision(
                    note_id=nid, version=note.version, old_text=old_txt, new_text=note.text,
                    is_major=bool(text_changed), edited_by=actor_username, edited_at=now,
                    details="تعديل من شاشة السجل" + (" (تغيير المستلمين)" if targets_changed else ""),
                ))
                updated += 1
        else:
            import json
            from .database import AuditLog, User
            note = DistNote(
                kind=kind, record_id=record_id, text=txt, version=1, is_edited=False,
                created_by=actor_username, created_at=now,
            )
            s.add(note)
            s.flush()
            target_pairs: list[list] = []
            for tt, ids in clean_t.items():
                for tid in ids:
                    s.add(DistNoteTarget(note_id=note.id, target_type=tt, target_id=tid, assigned_at=now))
                    target_pairs.append([tt, tid])
            actor_u = s.scalars(select(User).where(User.username == actor_username)).first() if actor_username else None
            s.add(AuditLog(
                timestamp=now,
                user_id=actor_u.id if actor_u is not None else None,
                username=actor_username,
                action="dist_note_add",
                entity=kind,
                entity_id=record_id,
                details=json.dumps({
                    "رقم الملاحظة": note.id,
                    "الملاحظة": txt[:140],
                    "الأهداف": target_pairs,
                }, ensure_ascii=False),
            ))
            added += 1

    for old_id, note in existing.items():
        if old_id not in kept_ids:
            note.is_deleted = True
            note.updated_by = actor_username
            note.updated_at = now
            removed += 1

    return {"added": added, "updated": updated, "removed": removed}


def _user_display_map(s, usernames: set[str]) -> dict[str, str]:
    """يحوّل أسماء المستخدمين إلى «الاسم الكامل (الفرع)» لعرض مُرسِل/معدِّل الملاحظة بوضوح في كل الواجهات."""
    from .database import User
    clean = {u for u in usernames if u}
    if not clean:
        return {}
    users = list(s.scalars(select(User).where(User.username.in_(clean))).all())
    pids = {u.person_id for u in users if u.person_id}
    persons = {p.id: p for p in s.scalars(select(Person).where(Person.id.in_(pids))).all()} if pids else {}
    bids = {u.branch_id for u in users if u.branch_id} | {p.branch_id for p in persons.values() if p.branch_id}
    branches = {b.id: b.name for b in s.scalars(select(Branch).where(Branch.id.in_(bids))).all()} if bids else {}
    out: dict[str, str] = {}
    for u in users:
        p = persons.get(u.person_id) if u.person_id else None
        name = (p.label if p is not None else None) or u.full_name or u.username
        bid = u.branch_id or (p.branch_id if p is not None else None)
        bname = branches.get(bid, "") if bid else ""
        out[u.username] = f"{name} ({bname})" if bname else name
    return out


def list_record_notes(kind: str, record_id: int) -> list[dict]:
    """جلب ملاحظات التوزيع الإلكتروني النشطة لسجل محدد مع مستلميها مرتّبين."""
    require("view")
    if kind not in KINDS:
        raise AppError("نوع سجل غير معروف.")
    with Session() as s:
        notes = list(s.scalars(select(DistNote).where(
            DistNote.kind == kind, DistNote.record_id == record_id, DistNote.is_deleted.is_(False)
        ).order_by(DistNote.id)).all())
        if not notes:
            return []
        nids = [n.id for n in notes]
        sender_map = _user_display_map(s, {n.created_by for n in notes if n.created_by})
        t_by_note: dict[int, dict[str, list[int]]] = {nid: {t: [] for t in TARGET_TYPES} for nid in nids}
        for row in s.scalars(select(DistNoteTarget).where(DistNoteTarget.note_id.in_(nids))).all():
            if row.target_type in TARGET_TYPES:
                t_by_note[row.note_id][row.target_type].append(row.target_id)
        out: list[dict] = []
        for n in notes:
            tdict = t_by_note[n.id]
            named = _ordered_target_names(s, tdict)
            parts = []
            for t, lbl in (("branch", "الأفرع"), ("department", "الأقسام"), ("person", "الضباط"), ("position", "الأعمال الإضافية")):
                if named.get(t):
                    parts.append(f"{lbl}: {'، '.join(named[t])}")
            out.append({
                "id": n.id,
                "kind": n.kind,
                "record_id": n.record_id,
                "text": n.text,
                "version": n.version,
                "is_edited": bool(n.is_edited),
                "created_by": n.created_by,
                "created_by_display": sender_map.get(n.created_by, n.created_by or "—"),
                "created_at": n.created_at,
                "updated_by": n.updated_by,
                "updated_at": n.updated_at,
                "targets": tdict,
                "targets_summary": " | ".join(parts),
            })
        return out


# ---------------------------------------------------------------- واجهة المستلم وتأكيد الاطلاع والفهم + مركز المتابعة
def _target_name_map(s, targets: list[DistNoteTarget]) -> dict[tuple[str, int], str]:
    by_type: dict[str, set[int]] = {}
    for t in targets:
        by_type.setdefault(t.target_type, set()).add(t.target_id)
    out: dict[tuple[str, int], str] = {}
    for tt, ids in by_type.items():
        M = _MODELS.get(tt)
        if M is None or not ids:
            continue
        for obj in s.scalars(select(M).where(M.id.in_(ids))).all():
            out[(tt, obj.id)] = getattr(obj, "label", None) or obj.name
    return out


def _actor_display_name(s, user) -> str:
    if user.person_id:
        p = s.get(Person, user.person_id)
        if p is not None:
            return p.label
    return user.full_name or user.username


def _build_note_views(s, notes: list[DistNote], me, *, honor_view_as: bool = False, now=None) -> list[dict]:
    """بناء عرض تفصيلي للملاحظات مع حالة التأكيد الفعلي لكل هدف، مقيَّدًا بنطاق الحساب عند الحاجة."""
    if not notes:
        return []
    from datetime import timedelta
    from . import distribution as dist, viewscope
    from .database import User

    now = now or clock.now()
    due_td = timedelta(days=dist.due_days())
    scope = viewscope.visible_scope(s, me, honor_view_as)
    viewing_other = bool(honor_view_as and viewscope.view_as_info() is not None)
    user = s.get(User, me.id)
    my_scope = viewscope.account_scope(s, user) if (user is not None and user.is_active and not viewing_other) else frozenset()

    nids = [n.id for n in notes]
    sender_map = _user_display_map(s, {n.created_by for n in notes if n.created_by})
    all_targets = list(s.scalars(select(DistNoteTarget).where(DistNoteTarget.note_id.in_(nids))).all())
    all_acks = list(s.scalars(select(DistNoteAck).where(DistNoteAck.note_id.in_(nids))).all())
    names = _target_name_map(s, all_targets)

    t_by_note: dict[int, list[DistNoteTarget]] = {}
    for t in all_targets:
        t_by_note.setdefault(t.note_id, []).append(t)

    # (note_id, note_version, target_type, target_id) -> DistNoteAck
    ack_map: dict[tuple[int, int, str, int], DistNoteAck] = {
        (a.note_id, a.note_version, a.target_type, a.target_id): a for a in all_acks
    }
    # خريطة السجلات لعرض اسم ورقم المكاتبة/الإشارة المرتبطة
    rec_map: dict[tuple[str, int], object] = {}
    for k, spec in KINDS.items():
        rids = {n.record_id for n in notes if n.kind == k}
        if rids:
            R = spec["record"]
            for r in s.scalars(select(R).where(R.id.in_(rids), R.is_deleted.is_(False))).all():
                rec_map[(k, r.id)] = r

    out: list[dict] = []
    for n in notes:
        rec = rec_map.get((n.kind, n.record_id))
        if rec is None:
            continue
        ntargets = t_by_note.get(n.id, [])
        is_outgoing = (n.created_by or "") == me.username and not viewing_other
        if scope is not None and not is_outgoing:
            ntargets = [t for t in ntargets if (t.target_type, t.target_id) in scope]
            if not ntargets:
                continue

        since = n.updated_at if (n.version > 1 and n.updated_at) else n.created_at
        details: list[dict] = []
        confirmed_cnt = overdue_cnt = 0
        my_pending: list[tuple[str, int]] = []
        my_confirmed_by: list[str] = []

        for t in ntargets:
            ack = ack_map.get((n.id, n.version, t.target_type, t.target_id))
            is_conf = ack is not None
            base_time = max(since, t.assigned_at) if (since and t.assigned_at) else (since or t.assigned_at)
            is_late = (not is_conf) and (base_time is not None) and ((now - base_time) >= due_td)
            is_mine = (t.target_type, t.target_id) in my_scope
            if is_conf:
                confirmed_cnt += 1
                if is_mine:
                    my_confirmed_by.append(ack.actor_name or ack.username)
            else:
                if is_late:
                    overdue_cnt += 1
                if is_mine:
                    my_pending.append((t.target_type, t.target_id))
            details.append({
                "target_type": t.target_type,
                "target_id": t.target_id,
                "target_label": TARGET_LABELS.get(t.target_type, t.target_type),
                "target_name": names.get((t.target_type, t.target_id), "(محذوف)"),
                "confirmed": is_conf,
                "confirmed_by": (ack.actor_name or ack.username) if ack else "",
                "confirmed_username": ack.username if ack else "",
                "confirmed_at": ack.at if ack else None,
                "confirmed_comment": (getattr(ack, "comment", "") or "") if ack else "",
                "overdue": is_late,
                "mine": is_mine,
            })

        total_t = len(details)
        all_conf = total_t > 0 and confirmed_cnt == total_t
        status_key = "confirmed" if all_conf else ("overdue" if overdue_cnt > 0 else "pending")
        can_edit_note = (me.role in ("admin", "editor") or (n.created_by or "") == me.username) and not viewing_other
        out.append({
            "id": n.id,
            "kind": n.kind,
            "kind_label": KINDS[n.kind]["one"],
            "record_id": n.record_id,
            "record_number": rec.number,
            "record_type": rec.type,
            "record_title": rec.title,
            "record_date": rec.date,
            "text": n.text,
            "version": n.version,
            "is_edited": bool(n.is_edited),
            "is_outgoing": is_outgoing,
            "created_by": n.created_by,
            "created_by_display": sender_map.get(n.created_by, n.created_by or "—"),
            "created_at": n.created_at,
            "updated_by": n.updated_by,
            "updated_at": n.updated_at,
            "targets": details,
            "total_targets": total_t,
            "confirmed_count": confirmed_cnt,
            "pending_count": total_t - confirmed_cnt,
            "overdue_count": overdue_cnt,
            "all_confirmed": all_conf,
            "is_overdue": overdue_cnt > 0,
            "status": status_key,
            "can_ack": bool(my_pending) and not viewing_other,
            "can_edit": can_edit_note,
            "my_pending_targets": my_pending,
            "my_confirmed_by": list(dict.fromkeys(my_confirmed_by)),
        })
    return out


def visible_notes_for_record(kind: str, record_id: int, honor_view_as: bool = False) -> list[dict]:
    """ملاحظات سجل محدد الموجهة للحساب الحالي فقط (أو الصادرة منه، أو كل ملاحظات السجل في وضع «عرض جميع البيانات»)."""
    me = require("view")
    if kind not in KINDS:
        return []
    with Session() as s:
        notes = list(s.scalars(select(DistNote).where(
            DistNote.kind == kind, DistNote.record_id == record_id, DistNote.is_deleted.is_(False)
        ).order_by(DistNote.id)).all())
        return _build_note_views(s, notes, me, honor_view_as=honor_view_as)


def visible_notes_for_records(keys: list[tuple[str, int]], honor_view_as: bool = False) -> dict[tuple[str, int], list[dict]]:
    """جلب ملاحظات مجموعة سجلات دفعة واحدة (استعلام واحد بدل N+1 على الشبكة SMB) وتجميعها حسب (kind, record_id)."""
    me = require("view")
    by_kind: dict[str, set[int]] = {}
    for k, rid in keys:
        if k in KINDS and rid is not None:
            by_kind.setdefault(k, set()).add(int(rid))
    if not by_kind:
        return {}
    from sqlalchemy import and_, or_
    conds = [and_(DistNote.kind == k, DistNote.record_id.in_(list(ids))) for k, ids in by_kind.items()]
    with Session() as s:
        notes = list(s.scalars(select(DistNote).where(
            DistNote.is_deleted.is_(False), or_(*conds)
        ).order_by(DistNote.id)).all())
        views = _build_note_views(s, notes, me, honor_view_as=honor_view_as)
    grouped: dict[tuple[str, int], list[dict]] = {}
    for v in views:
        grouped.setdefault((v["kind"], v["record_id"]), []).append(v)
    return grouped


def acknowledge_note(note_id: int, comment: str = "") -> dict:
    """تأكيد الاطلاع والفهم على ملاحظة توزيع إلكتروني (للنسخة الحالية) مع إمكانية إضافة تعليق اختياري للمُرسِل.
    تأكيد حساب واحد تابع للفرع أو القسم أو العمل الإضافي يكفي لتأكيد المجموعة كلها مع حفظ الحساب الفعلي المؤكِّد فقط."""
    from . import viewscope
    from .database import AuditLog, User
    import json

    me = require("view")
    now = clock.now()
    clean_comment = str(comment or "").strip()
    with Session() as s, s.begin():
        user = s.get(User, me.id)
        if user is None or not user.is_active:
            raise security.PermissionDenied("الحساب غير مفعّل.")
        if viewscope.view_as_info() is not None:
            raise AppError("وضع «عرض حساب شخص» للمشاهدة فقط — لا يمكن تأكيد الاطلاع نيابةً عن حساب آخر.")
        note = s.get(DistNote, note_id)
        if note is None or note.is_deleted:
            raise AppError("الملاحظة غير موجودة.")
        my_scope = viewscope.account_scope(s, user)
        if not my_scope:
            raise AppError("حسابك غير مرتبط بشخص أو فرع لتأكيد الاطلاع.")
        targets = [
            t for t in s.scalars(select(DistNoteTarget).where(DistNoteTarget.note_id == note_id)).all()
            if (t.target_type, t.target_id) in my_scope
        ]
        if not targets:
            raise AppError("هذه الملاحظة غير موجّهة لحسابك.")
        existing = {
            (a.target_type, a.target_id)
            for a in s.scalars(select(DistNoteAck).where(
                DistNoteAck.note_id == note_id, DistNoteAck.note_version == note.version
            )).all()
        }
        actor_name = _actor_display_name(s, user)
        confirmed = 0
        for t in targets:
            if (t.target_type, t.target_id) in existing:
                continue
            s.add(DistNoteAck(
                note_id=note.id,
                note_version=note.version,
                target_type=t.target_type,
                target_id=t.target_id,
                user_id=user.id,
                username=user.username,
                actor_name=actor_name,
                person_id=user.person_id,
                branch_id=user.branch_id,
                at=now,
                comment=clean_comment,
            ))
            confirmed += 1
        if confirmed == 0:
            return {"confirmed": 0, "already": True, "actor": actor_name, "comment": clean_comment}
        audit_det = {
            "رقم الملاحظة": note.id, "النسخة": note.version,
            "الأهداف المؤكَّدة": confirmed, "المؤكِّد": actor_name,
            "مرسل الملاحظة": note.created_by or "",
        }
        s.add(AuditLog(
            timestamp=now, user_id=user.id, username=user.username,
            action="dist_note_ack", entity=note.kind, entity_id=note.record_id,
            details=json.dumps(audit_det, ensure_ascii=False),
        ))
        if clean_comment:
            s.add(AuditLog(
                timestamp=now, user_id=user.id, username=user.username,
                action="dist_note_comment", entity=note.kind, entity_id=note.record_id,
                details=json.dumps({
                    "رقم الملاحظة": note.id, "النسخة": note.version,
                    "المؤكِّد": actor_name, "مرسل الملاحظة": note.created_by or "",
                    "التعليق": clean_comment[:300],
                }, ensure_ascii=False),
            ))
        return {"confirmed": confirmed, "already": False, "actor": actor_name, "comment": clean_comment}


def followup_notes(status: str = "all", now=None, honor_view_as: bool = False) -> dict:
    """متابعة ملاحظات التوزيع الإلكتروني لمركز المتابعة (تحتاج تأكيد / متأخرة / مؤكدة / صادرة مني / الكل) مع العدّادات."""
    me = require("view")
    with Session() as s:
        notes = list(s.scalars(select(DistNote).where(DistNote.is_deleted.is_(False)).order_by(DistNote.id.desc())).all())
        all_views = _build_note_views(s, notes, me, honor_view_as=honor_view_as, now=now)
    counts = {
        "all": len(all_views),
        "pending": sum(1 for v in all_views if not v["all_confirmed"]),
        "overdue": sum(1 for v in all_views if v["is_overdue"]),
        "confirmed": sum(1 for v in all_views if v["all_confirmed"]),
        "outgoing": sum(1 for v in all_views if v["is_outgoing"]),
    }
    if status == "pending":
        rows = [v for v in all_views if not v["all_confirmed"]]
    elif status == "overdue":
        rows = [v for v in all_views if v["is_overdue"]]
    elif status == "confirmed":
        rows = [v for v in all_views if v["all_confirmed"]]
    elif status == "outgoing":
        rows = [v for v in all_views if v["is_outgoing"]]
    else:
        rows = all_views
    # الأخطر أولًا: المتأخرة، ثم بانتظار التأكيد، ثم المؤكَّدة
    rows.sort(key=lambda v: (0 if v["is_overdue"] else (1 if not v["all_confirmed"] else 2), -(v["id"])))
    return {"rows": rows, "counts": counts}


# ---------------------------------------------------------------- المرحلة 4: تعديل الملاحظات بعد التوزيع + سجل التعديلات
def edit_note(
    note_id: int,
    new_text: str,
    targets: dict[str, list[int]] | None = None,
    *,
    is_major: bool | None = None,
) -> dict:
    """تعديل ملاحظة توزيع إلكتروني بعد توزيعها (للمحرر أو مدير النظام أو الحساب الذي أنشأ الملاحظة فقط).
    - يحفظ النص السابق والجديد والوقت والمعدِّل في dist_note_revisions.
    - التعديل الجوهري (is_major=True، أو تلقائيًا عند تغيّر النص الفعلي إذا كان is_major=None) يرفع رقم النسخة
      فيُطلب من المستلمين إعادة تأكيد الاطلاع والفهم على النسخة الجديدة مع بقاء التأكيدات السابقة محفوظة في السجل.
    - لا يمس أصل المكاتبة/الإشارة ولا التوزيع الإلكتروني الأساسي."""
    import json
    from . import textutil
    from .database import AuditLog

    me = require("view")
    txt = str(new_text or "").strip()
    if not txt:
        raise AppError("نص الملاحظة لا يمكن أن يكون فارغًا.")
    now = clock.now()

    with Session() as s, s.begin():
        note = s.get(DistNote, note_id)
        if note is None or note.is_deleted:
            raise AppError("الملاحظة غير موجودة.")
        if me.role not in ("admin", "editor") and (note.created_by or "") != me.username:
            raise security.PermissionDenied("تعديل الملاحظة متاح فقط لصاحبها الذي أنشأها أو للمحرر أو مدير النظام.")
        cur_rows = list(s.scalars(select(DistNoteTarget).where(DistNoteTarget.note_id == note_id)).all())
        cur_map = {(r.target_type, r.target_id): r for r in cur_rows}

        if targets is not None:
            clean_t = _clean_targets(targets)
            if not any(clean_t.values()):
                raise AppError("يجب تحديد مستلم واحد على الأقل للملاحظة.")
            want = {(tt, tid) for tt, ids in clean_t.items() for tid in ids}
        else:
            want = set(cur_map.keys())

        old_txt = note.text
        text_changed = old_txt != txt
        substantive_change = textutil.normalize(old_txt) != textutil.normalize(txt)
        targets_changed = set(cur_map.keys()) != want
        if not text_changed and not targets_changed:
            return {"id": note.id, "version": note.version, "changed": False, "is_major": False}

        major = bool(is_major) if is_major is not None else bool(substantive_change)
        if text_changed:
            note.text = txt
            note.is_edited = True
        if major:
            note.version = (note.version or 1) + 1
        note.updated_by = me.username
        note.updated_at = now

        added_t = removed_t = 0
        if targets_changed:
            for pair, row in list(cur_map.items()):
                if pair not in want:
                    s.delete(row)
                    removed_t += 1
            for tt, tid in want:
                if (tt, tid) not in cur_map:
                    s.add(DistNoteTarget(note_id=note.id, target_type=tt, target_id=tid, assigned_at=now))
                    added_t += 1

        detail_parts = []
        if major:
            detail_parts.append("تعديل جوهري — يتطلب إعادة تأكيد الاطلاع والفهم")
        elif text_changed:
            detail_parts.append("تعديل نصي بسيط")
        if added_t or removed_t:
            detail_parts.append(f"المستلمون: +{added_t} / -{removed_t}")

        s.add(DistNoteRevision(
            note_id=note.id,
            version=note.version,
            old_text=old_txt,
            new_text=note.text,
            is_major=major,
            edited_by=me.username,
            edited_at=now,
            details=" | ".join(detail_parts),
        ))
        s.add(AuditLog(
            timestamp=now, user_id=me.id, username=me.username,
            action="dist_note_edit", entity=note.kind, entity_id=note.record_id,
            details=json.dumps({
                "رقم الملاحظة": note.id, "النسخة": note.version,
                "تعديل جوهري": "نعم" if major else "لا",
                "التفاصيل": " | ".join(detail_parts),
            }, ensure_ascii=False),
        ))
        return {
            "id": note.id,
            "version": note.version,
            "changed": True,
            "is_major": major,
            "added_targets": added_t,
            "removed_targets": removed_t,
        }


def note_history(note_id: int) -> dict:
    """سجل تعديلات الملاحظة وتأكيدات الاطلاع التاريخية لكل النسخ (لا تُفقد أي تأكيدات سابقة)."""
    require("view")
    with Session() as s:
        note = s.get(DistNote, note_id)
        if note is None:
            raise AppError("الملاحظة غير موجودة.")
        revs = list(s.scalars(select(DistNoteRevision).where(
            DistNoteRevision.note_id == note_id
        ).order_by(DistNoteRevision.id.desc())).all())
        acks = list(s.scalars(select(DistNoteAck).where(
            DistNoteAck.note_id == note_id
        ).order_by(DistNoteAck.note_version.desc(), DistNoteAck.at.desc())).all())
        t_objs = [DistNoteTarget(note_id=note_id, target_type=a.target_type, target_id=a.target_id) for a in acks]
        names = _target_name_map(s, t_objs)
        umap = _user_display_map(s, {note.created_by, note.updated_by} | {r.edited_by for r in revs if r.edited_by})
        return {
            "note": {
                "id": note.id, "text": note.text, "version": note.version, "is_edited": bool(note.is_edited),
                "created_by": note.created_by,
                "created_by_display": umap.get(note.created_by, note.created_by or "—"),
                "created_at": note.created_at,
                "updated_by": note.updated_by, "updated_at": note.updated_at,
            },
            "revisions": [
                {
                    "id": r.id, "version": r.version, "old_text": r.old_text, "new_text": r.new_text,
                    "is_major": bool(r.is_major), "edited_by": r.edited_by,
                    "edited_by_display": umap.get(r.edited_by, r.edited_by or "—"),
                    "edited_at": r.edited_at,
                    "details": r.details,
                }
                for r in revs
            ],
            "acks": [
                {
                    "id": a.id, "version": a.note_version,
                    "target_label": TARGET_LABELS.get(a.target_type, a.target_type),
                    "target_name": names.get((a.target_type, a.target_id), "(محذوف)"),
                    "actor_name": a.actor_name or a.username, "username": a.username, "at": a.at,
                    "comment": getattr(a, "comment", "") or "",
                }
                for a in acks
            ],
        }


