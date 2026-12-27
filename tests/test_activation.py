import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import activation


class TestLocationActivation(unittest.TestCase):
    def test_activation_flow_tamper_and_copy_to_another_drive(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            # 1) غير مفعّل في البداية
            with mock.patch.object(activation, "_volume_serial_for_path", return_value="WINVOL-AABBCCDD"):
                self.assertFalse(activation.is_activated(d))

                # 2) رقم سري خطأ يُرفض
                ok, msg = activation.activate("000000", d)
                self.assertFalse(ok)
                self.assertFalse(activation.is_activated(d))

                # 3) الرقم السري الصحيح يفعّل الموقع
                ok, msg = activation.activate("9092026", d)
                self.assertTrue(ok, msg)
                self.assertTrue(activation.is_activated(d))

                # 4) أي جهاز آخر يفتح من نفس الشير (نفس Volume Serial للسيرفر) يفتح مباشرة
                self.assertTrue(activation.is_activated(d))

            # 5) نسخ الفولدر مع activation.lic على فلاشة أو جهاز آخر (Volume Serial مختلف) -> يرفض التشغيل فورًا!
            with mock.patch.object(activation, "_volume_serial_for_path", return_value="WINVOL-11223344"):
                self.assertFalse(activation.is_activated(d))

                # 6) محاولة العبث بملف activation.lic لتغيير البصمة يدويًا -> التوقيع يرفضها!
                lic_p = activation.license_path(d)
                data = json.loads(lic_p.read_text(encoding="utf-8"))
                data["fp"] = activation.location_fingerprint(d)["fp"]
                lic_p.write_text(json.dumps(data), encoding="utf-8")
                self.assertFalse(activation.is_activated(d))


if __name__ == "__main__":
    unittest.main()
