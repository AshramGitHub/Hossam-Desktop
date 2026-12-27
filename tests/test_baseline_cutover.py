import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

TMP = tempfile.mkdtemp(prefix="cutover_test_")
os.environ.setdefault("CORRESPONDENCE_DATA_DIR", str(Path(TMP) / "data"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import clock, database as db, distribution as dist, reports, security, services as sv  # noqa: E402
from tests import scopehelper  # noqa: E402

ATT = [{"name": "مرفق", "link": "https://example.com/a.pdf", "description": ""}]
PW = "Admin#123456"


class TestBaselineCutover(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sv.init_app()

    def setUp(self):
        scopehelper.see_all(self)
        with db.Session() as s, s.begin():
            db.Base.metadata.drop_all(db.engine)
            db.Base.metadata.create_all(db.engine)
        sv.create_first_admin("admin", "مدير النظام", PW)
        ok, msg = sv.authenticate("admin", PW)
        self.assertTrue(ok, msg)
        self.branch_id = sv.lookup_add("branch", "فرع العمليات")
        self.viewer_id = sv.create_user("viewer1", "مشاهد تجريبي", PW, role="viewer", branch_id=self.branch_id)

    def tearDown(self):
        security.logout()

    def _seed_record(self, kind: str, rec_date: date, number: str, *, with_task: bool = True, unassigned_pres: bool = False):
        data = {
            "type": "وارد",
            "number": number,
            "code": "",
            "date": rec_date,
            "title": f"موضوع {number}",
            "subject": "",
            "department_id": None,
            "origin_entity_id": None,
            "recipient_entity_id": None,
            "receiving_entity_id": None,
            "is_copy": False,
            "received_at": clock.now(),
            "status": "جديدة",
            "importance": "عادية",
            "confidentiality": "عادية",
            "employee": "",
            "notes": "",
            "response_required": True,
            "presentation_required": True,
        }
        rec_id = sv.save(
            data,
            None,
            ATT,
            [],
            kind,
            targets={"branch": [self.branch_id]},
            tasks={"present": {"branch": [self.branch_id]}, "response": {"branch": [self.branch_id]}} if with_task else {},
        )
        if unassigned_pres:
            with db.Session() as s, s.begin():
                R = db.KINDS[kind]["record"]
                r = s.get(R, rec_id)
                r.presentation_required = True
        return rec_id

    def test_cutover_by_date_and_full_then_new_records_work(self):
        old_d = date(2025, 12, 1)
        new_d = date(2026, 12, 26)

        c_old = self._seed_record("correspondence", old_d, "101", with_task=True)
        s_old = self._seed_record("signal", old_d, "201", with_task=False, unassigned_pres=True)
        c_new = self._seed_record("correspondence", new_d, "301", with_task=True)

        # معاينة حتى نهاية 2025 فقط
        pre = sv.preview_baseline_cutover(until_date=date(2025, 12, 31))
        self.assertEqual(pre["unseen_correspondence"], 1)
        self.assertEqual(pre["unseen_signals"], 1)
        self.assertEqual(pre["pending_distributions"], 2)
        self.assertGreaterEqual(pre["pending_tasks"], 1)
        self.assertEqual(pre["pending_unassigned_presentations"], 1)

        # تطبيق حتى نهاية 2025
        res = sv.apply_baseline_cutover(until_date=date(2025, 12, 31))
        self.assertTrue(res["applied"])
        self.assertTrue(Path(res["backup"]).is_dir())
        self.assertEqual(res["seen_correspondence"], 1)
        self.assertEqual(res["seen_signals"], 1)
        self.assertEqual(res["distributions_closed"], 2)

        # السجلات القديمة ما زالت موجودة بالكامل في البحث ولم تُحذف
        with db.Session() as s:
            r_old = s.get(db.Correspondence, c_old)
            r_new = s.get(db.Correspondence, c_new)
            sig_old = s.get(db.Signal, s_old)
            self.assertFalse(r_old.is_deleted)
            self.assertTrue(r_old.seen_by_co)
            self.assertTrue(sig_old.seen_by_co)
            self.assertFalse(r_new.seen_by_co)  # السجل الأحدث لم يُمس

        # التوزيعات المعلّقة المتبقية هي للسجل الجديد فقط
        rem_dist = dist.pending_followup()
        self.assertEqual(len(rem_dist), 1)
        self.assertEqual(rem_dist[0]["record_id"], c_new)

        # الآن تصفية كاملة لكل السجلات حتى الآن
        res2 = sv.apply_baseline_cutover(until_date=None)
        self.assertEqual(res2["seen_correspondence"], 1)
        self.assertEqual(res2["distributions_closed"], 1)

        # الآن كل شيء = 0
        self.assertEqual(len(dist.pending_followup()), 0)
        pending_fu, _done_fu = reports.follow_up(reports.Filters())
        self.assertEqual(len(pending_fu), 0)
        pre_after = sv.preview_baseline_cutover(until_date=None)
        self.assertEqual(pre_after["unseen_correspondence"], 0)
        self.assertEqual(pre_after["unseen_signals"], 0)
        self.assertEqual(pre_after["pending_distributions"], 0)
        self.assertEqual(pre_after["pending_tasks"], 0)

        # إضافة سجل جديد بعد التصفية يُحسب طبيعيًا 100%
        c_live = self._seed_record("correspondence", date(2026, 12, 26), "401", with_task=True)
        self.assertEqual(len(dist.pending_followup()), 1)
        self.assertEqual(dist.pending_followup()[0]["record_id"], c_live)
        pending_live, _ = reports.follow_up(reports.Filters())
        self.assertGreaterEqual(len(pending_live), 1)

        # التحقق من حساب الضابط (viewer1) في نطاق «ما يخص حسابي فقط»: القديم كله في Seen والجديد 1 فقط (c_live)
        from app import viewscope
        ok, msg = sv.authenticate("viewer1", PW)
        self.assertTrue(ok, msg)
        viewscope.set_mode(viewscope.MINE)
        vc = reports.seen_counts(reports.Filters(), "correspondence")
        self.assertEqual(vc["unseen"], 1)  # c_live فقط
        self.assertEqual(vc["seen"], 2)    # c_old و c_new صارا في Seen
        vs = reports.seen_counts(reports.Filters(), "signal")
        self.assertEqual(vs["unseen"], 0)
        self.assertEqual(vs["seen"], 1)

        # غير المدير لا يملك الصلاحية
        with self.assertRaises(security.PermissionDenied):
            sv.preview_baseline_cutover()
        with self.assertRaises(security.PermissionDenied):
            sv.apply_baseline_cutover()


if __name__ == "__main__":
    unittest.main()
