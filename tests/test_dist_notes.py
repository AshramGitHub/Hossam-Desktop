"""اختبارات شاملة لنظام ملاحظات التوزيع الإلكتروني (المراحل 2 إلى 5):
الترحيل v31، الإضافة المتعددة بمستلمين مستقلين، عزل الرؤية، تأكيد المجموعة بحساب واحد،
مركز المتابعة والمتأخرات، التعديل بعد التوزيع بصلاحيات المحرر/المدير فقط، التعديل الجوهري،
إعادة التأكيد مع حفظ السجل التاريخي، وفتح الواجهات."""
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

TMP = tempfile.mkdtemp(prefix="dist_notes_test_")
os.environ.setdefault("CORRESPONDENCE_DATA_DIR", str(Path(TMP) / "data"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402
from app import clock, database as db, dist_notes as dn, distribution as dist, migrations, security, services as sv, viewscope  # noqa: E402

ATT = [{"name": "مرفق.pdf", "link": "https://example.com/a.pdf", "description": ""}]
PW = "Pass#123456"


class TestDistNotesFull(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sv.init_app()

    def setUp(self):
        with db.Session() as s, s.begin():
            db.Base.metadata.drop_all(db.engine)
            db.Base.metadata.create_all(db.engine)
        sv.create_first_admin("admin", "مدير النظام", PW)
        assert sv.authenticate("admin", PW)[0]
        viewscope.set_mode(viewscope.ALL)

        self.b1 = sv.lookup_add("branch", "فرع العمليات")
        self.b2 = sv.lookup_add("branch", "فرع الإمداد")
        self.p1 = sv.lookup_add("person", "ضابط أول", self.b1, in_both=True)
        self.p2 = sv.lookup_add("person", "ضابط ثان", self.b1, in_both=True)
        self.pos1 = sv.lookup_add("position", "الأمن")
        sv.set_position_holders(self.pos1, [self.p1, self.p2])

        sv.create_user("editor1", "محرر النظام", PW, "editor", branch_id=self.b1)
        sv.create_user("u_b1_a", "حساب ضابط أول", PW, "viewer", person_id=self.p1, branch_id=self.b1)
        sv.create_user("u_b1_b", "حساب ضابط ثان", PW, "viewer", person_id=self.p2, branch_id=self.b1)
        sv.create_user("u_b2", "حساب فرع الإمداد", PW, "viewer", branch_id=self.b2)

    def tearDown(self):
        security.logout()

    def _make_record(self, kind="correspondence", number="901", notes_payload=None):
        return sv.save(
            {
                "type": "وارد", "number": number, "code": "", "date": clock.now().date(),
                "title": f"موضوع {number}", "subject": "", "department_id": None,
                "origin_entity_id": None, "recipient_entity_id": None, "receiving_entity_id": None,
                "is_copy": False, "received_at": clock.now(), "status": "جديدة",
                "importance": "عادية", "confidentiality": "عادية", "employee": "", "notes": "ملاحظة أرشيفية قديمة",
            },
            None, ATT, [], kind,
            targets={"branch": [self.b1, self.b2]},
            dist_notes=notes_payload,
        )

    def test_01_migration_v30_to_v31(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            migrations.backup_database(db.DB_PATH, p / "src")
            mig_db = p / "v30.db"
            (p / "src" / "correspondence.db").replace(mig_db)
            conn = sqlite3.connect(mig_db)
            for tbl in ("dist_note_revisions", "dist_note_acks", "dist_note_targets", "dist_notes"):
                conn.execute(f"DROP TABLE IF EXISTS {tbl}")
            conn.execute("PRAGMA user_version = 30")
            conn.commit()
            conn.close()

            bak = migrations.run(mig_db, p / "baks")
            self.assertIsNotNone(bak)
            conn = sqlite3.connect(mig_db)
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], migrations.LATEST)
            for tbl in ("dist_notes", "dist_note_targets", "dist_note_acks", "dist_note_revisions"):
                self.assertIsNotNone(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tbl,)).fetchone())
            conn.close()

    def test_02_lifecycle_group_ack_followup_edit_major_and_permissions(self):
        rid = self._make_record("correspondence", "901", [
            {"text": "ملاحظة لفرع العمليات", "targets": {"branch": [self.b1]}},
            {"text": "ملاحظة لفرع الإمداد", "targets": {"branch": [self.b2]}},
        ])
        # التوزيع الأساسي والمرفقات والملاحظات القديمة لم تتأثر
        self.assertEqual(len(dist.pending_followup()), 2)
        self.assertEqual(sv.get(rid, "correspondence").notes, "ملاحظة أرشيفية قديمة")

        # 1) ضابط أول (فرع العمليات) يرى ملاحظة فرعه فقط ويؤكدها
        assert sv.authenticate("u_b1_a", PW)[0]
        viewscope.set_mode(viewscope.MINE)
        v1 = dn.visible_notes_for_record("correspondence", rid)
        self.assertEqual(len(v1), 1)
        note1_id = v1[0]["id"]
        self.assertTrue(v1[0]["can_ack"])
        res_ack = dn.acknowledge_note(note1_id)
        self.assertEqual(res_ack["confirmed"], 1)

        # 2) ضابط ثان (نفس الفرع): الملاحظة مؤكدة للمجموعة بحساب ضابط أول فقط دون تسجيل ضابط ثان
        assert sv.authenticate("u_b1_b", PW)[0]
        viewscope.set_mode(viewscope.MINE)
        v1b = dn.visible_notes_for_record("correspondence", rid)
        self.assertEqual(len(v1b), 1)
        self.assertTrue(v1b[0]["all_confirmed"])
        self.assertFalse(v1b[0]["can_ack"])
        with db.Session() as s:
            acks = list(s.scalars(select(db.DistNoteAck).where(db.DistNoteAck.note_id == note1_id)).all())
            self.assertEqual(len(acks), 1)
            self.assertEqual(acks[0].username, "u_b1_a")

        # 3) المشاهد يُمنع من تعديل الملاحظة
        with self.assertRaises(security.PermissionDenied):
            dn.edit_note(note1_id, "محاولة تعديل مشاهد", {"branch": [self.b1]})

        # 4) المحرر يعدّل تعديلًا بسيطًا (غير جوهري): تظهر علامة معدّلة دون إلغاء التأكيد
        assert sv.authenticate("editor1", PW)[0]
        r_minor = dn.edit_note(note1_id, "ملاحظة لفرع العمليات.", {"branch": [self.b1]}, is_major=False)
        self.assertTrue(r_minor["changed"])
        self.assertFalse(r_minor["is_major"])
        self.assertEqual(r_minor["version"], 1)
        assert sv.authenticate("u_b1_b", PW)[0]
        v_after_minor = dn.visible_notes_for_record("correspondence", rid)[0]
        self.assertTrue(v_after_minor["is_edited"])
        self.assertTrue(v_after_minor["all_confirmed"])

        # 5) المحرر يعدّل تعديلًا جوهريًا: ترتفع النسخة إلى v2 وتُطلب إعادة التأكيد مع حفظ تأكيد v1 في السجل
        assert sv.authenticate("editor1", PW)[0]
        r_major = dn.edit_note(note1_id, "تعديل جوهري: تنفيذ فوري قبل الظهر", {"branch": [self.b1]}, is_major=True)
        self.assertTrue(r_major["is_major"])
        self.assertEqual(r_major["version"], 2)

        assert sv.authenticate("u_b1_b", PW)[0]
        v_after_major = dn.visible_notes_for_record("correspondence", rid)[0]
        self.assertFalse(v_after_major["all_confirmed"])
        self.assertTrue(v_after_major["can_ack"])

        # ضابط ثان يؤكد النسخة الجديدة v2 -> السجل التاريخي يحتفظ بتأكيد v1 (ضابط أول) + تأكيد v2 (ضابط ثان)
        res_ack2 = dn.acknowledge_note(note1_id)
        self.assertEqual(res_ack2["confirmed"], 1)
        hist = dn.note_history(note1_id)
        self.assertEqual(len(hist["revisions"]), 2)
        self.assertEqual(len(hist["acks"]), 2)
        self.assertEqual({a["version"] for a in hist["acks"]}, {1, 2})

        # 6) مركز المتابعة + التأخير على ملاحظة فرع الإمداد غير المؤكدة
        assert sv.authenticate("u_b2", PW)[0]
        viewscope.set_mode(viewscope.MINE)
        fu_now = dn.followup_notes("pending", honor_view_as=True)
        self.assertEqual(fu_now["counts"]["pending"], 1)
        fu_late = dn.followup_notes("overdue", now=clock.now() + timedelta(days=30), honor_view_as=True)
        self.assertEqual(fu_late["counts"]["overdue"], 1)

        # التوزيع الأساسي لم يتأثر بتعديلات الملاحظة
        assert sv.authenticate("admin", PW)[0]
        viewscope.set_mode(viewscope.ALL)
        self.assertEqual(len(dist.pending_followup()), 2)

    def test_03_ui_dialogs_smoke(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from app import ui, ui_dashboard, ui_distribution

        app = QApplication.instance() or QApplication([])
        _ = app
        rid = self._make_record("signal", "S-10", [{"text": "ملاحظة إشارة", "targets": {"branch": [self.b1]}}])
        nid = dn.list_record_notes("signal", rid)[0]["id"]

        d1 = ui.CorrespondenceDialog(None, rid, "signal")
        self.assertEqual(len(d1.dist_notes_box.payload()), 1)
        d2 = ui_distribution.EditDistNoteDialog(None, nid)
        self.assertEqual(d2.note_id, nid)
        d3 = ui_distribution.DistNoteHistoryDialog(None, nid)
        self.assertIsNotNone(d3)
        dp = ui_distribution.ElectronicDistributionsPage(embedded=True, initial_status="all")
        dp.refresh()
        pp = ui_dashboard.PendingPage()
        pp.refresh(force=True)
        pp.segments.set_value("notes")
        pp._render_current()
        self.assertFalse(pp.notes_view.isHidden())


if __name__ == "__main__":
    unittest.main()
