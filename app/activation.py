"""حماية التفعيل حسب الموقع (القرص/السيرفر) للعمل بدون إنترنت 100%.

آلية العمل:
- أول تشغيل للبرنامج في موقع جديد (سيرفر أو جهاز) يطلب الرقم السري للتفعيل لمرة واحدة فقط.
- يُحفظ ملف تفعيل موقّع تشفيريًا (data/activation.lic) مربوط ببصمة القرص (Volume Serial Number).
- على السيرفر المشترك (SMB/Share): السيرفر نفسه وكل الأجهزة التي تفتح الأيقونة من الشير تقرأ
  نفس Volume Serial Number الخاص بقرص السيرفر ← فتفتح جميع الأجهزة تلقائيًا دون طلب الرقم مرة أخرى.
- إذا نُسخ البرنامج على فلاشة أو جهاز آخر (حتى مع ملف data/activation.lic): تتغير بصمة القرص فورًا
  ← فيرفض البرنامج التشغيل ويطلب الرقم السري من جديد.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import platform
import time
from datetime import datetime
from pathlib import Path

from . import database as db

_PIN_SALT = b"sajm_alqadeer_909_act_salt_v1"
_PIN_ITERS = 120_000
# التشفير الأحادي للرقم السري (لا يُخزَّن الرقم كنص صريح أبدًا)
_PIN_HASH = "9258a2e0ea4e8c8889c8476e5c4a679175636ff73bbd5478a4eb4ca433e4a5e0"
_SIGN_KEY = hashlib.sha256((_PIN_HASH + "|sajm909_lic_sign_v1").encode("utf-8")).digest()


def compute_pin_hash(pin: str) -> str:
    """حساب التشفير الأحادي لأي رقم سري جديد (لو أراد المطوّر تغييره لاحقًا)."""
    return hashlib.pbkdf2_hmac("sha256", pin.strip().encode("utf-8"), _PIN_SALT, _PIN_ITERS).hex()


def verify_pin(pin: str) -> bool:
    """التحقق من الرقم السري بطريقة مقاومة لهجمات التوقيت."""
    cand = compute_pin_hash(pin or "")
    return hmac.compare_digest(cand, _PIN_HASH)


def _volume_serial_for_path(path: Path) -> str:
    """جلب الرقم التسلسلي للقرص (أو الشير على السيرفر).
    على ويندوز: GetVolumeInformationW يرجع نفس VolumeSerialNumber سواء من القرص المحلي على السيرفر
    أو من مسار الشبكة المشترك (\\SERVER\\Share\\) على أي جهاز آخر بالشبكة."""
    resolved = path.resolve()
    if os.name == "nt":
        try:
            import ctypes
            anchor = resolved.anchor or str(resolved)
            if not anchor.endswith("\\"):
                anchor += "\\"
            serial = ctypes.c_uint32(0)
            ok = ctypes.windll.kernel32.GetVolumeInformationW(
                ctypes.c_wchar_p(anchor),
                None, 0,
                ctypes.byref(serial),
                None, None,
                None, 0,
            )
            if ok and serial.value:
                return f"WINVOL-{serial.value:08X}"
        except Exception:
            pass
        # احتياطي لو فشل GetVolumeInformationW على نوع شير خاص
        anchor_norm = (resolved.anchor or str(resolved)).rstrip("\\").lower()
        return f"WINANCHOR-{anchor_norm}"

    # لينكس / macOS (بيئة التطوير والاختبارات)
    try:
        st = os.stat(resolved)
        return f"POSIXDEV-{st.st_dev}"
    except OSError:
        return f"POSIXPATH-{resolved}"


def location_fingerprint(target_path: Path | None = None) -> dict:
    """بصمة الموقع الحالي (القرص/السيرفر) + كود مختصر للعرض."""
    base = Path(target_path) if target_path is not None else db.DATA_DIR
    try:
        base.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    vol = _volume_serial_for_path(base)
    fp = hashlib.sha256(f"v1|{vol}".encode("utf-8")).hexdigest()
    short_code = f"LOC-{fp[:8].upper()}"
    return {"fp": fp, "vol": vol, "code": short_code, "path": str(base)}


def license_path(data_dir: Path | None = None) -> Path:
    return (Path(data_dir) if data_dir is not None else db.DATA_DIR) / "activation.lic"


def _sign(fp: str, activated_at: str) -> str:
    msg = f"v1|{fp}|{activated_at}".encode("utf-8")
    return hmac.new(_SIGN_KEY, msg, hashlib.sha256).hexdigest()


def is_activated(data_dir: Path | None = None) -> bool:
    """هل البرنامج مفعّل بشكل سليم وموقّع في هذا الموقع (نفس القرص/السيرفر)؟"""
    if os.environ.get("CORRESPONDENCE_SKIP_ACTIVATION") == "1":
        return True
    p = license_path(data_dir)
    if not p.is_file():
        return False
    try:
        payload = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or payload.get("v") != 1:
            return False
        fp = str(payload.get("fp") or "")
        at = str(payload.get("activated_at") or "")
        sig = str(payload.get("sig") or "")
        if not (fp and at and sig):
            return False
        expected_sig = _sign(fp, at)
        if not hmac.compare_digest(sig, expected_sig):
            return False
        cur = location_fingerprint(data_dir)["fp"]
        return hmac.compare_digest(fp, cur)
    except Exception:
        return False


def activate(pin: str, data_dir: Path | None = None) -> tuple[bool, str]:
    """تفعيل البرنامج في الموقع الحالي باستخدام الرقم السري."""
    if not verify_pin(pin):
        time.sleep(0.35)  # إبطاء محاولات التخمين العشوائي
        return False, "الرقم السري غير صحيح. تواصل مع مطوّر النظام للحصول على رقم التفعيل."
    info = location_fingerprint(data_dir)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    payload = {
        "v": 1,
        "fp": info["fp"],
        "code": info["code"],
        "activated_at": now_str,
        "activated_on": platform.node() or os.environ.get("COMPUTERNAME", ""),
        "sig": _sign(info["fp"], now_str),
    }
    p = license_path(data_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return True, "تم تفعيل البرنامج بنجاح في هذا الموقع."
