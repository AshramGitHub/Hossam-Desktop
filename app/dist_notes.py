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
            note = DistNote(
                kind=kind, record_id=record_id, text=txt, version=1, is_edited=False,
                created_by=actor_username, created_at=now,
            )
            s.add(note)
            s.flush()
            for tt, ids in clean_t.items():
                for tid in ids:
                    s.add(DistNoteTarget(note_id=note.id, target_type=tt, target_id=tid, assigned_at=now))
            added += 1

    for old_id, note in existing.items():
        if old_id not in kept_ids:
            note.is_deleted = True
            note.updated_by = actor_username
            note.updated_at = now
            removed += 1

    return {"added": added, "updated": updated, "removed": removed}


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
                "created_at": n.created_at,
                "updated_by": n.updated_by,
                "updated_at": n.updated_at,
                "targets": tdict,
                "targets_summary": " | ".join(parts),
            })
        return out
