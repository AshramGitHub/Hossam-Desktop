# AGENTS.md — إرشادات العمل على مستودع الديسكتوب المستقل (`Hossam-Desktop`)

- هذا المستودع مخصص **لتطبيق سطح المكتب فقط** (Python + PySide6 + SQLite v29) — **منفصل بالكامل** عن مستودع الويب (`Mohammedhossam202158/Hossam-app-web`).
- تواصل مع المستخدم باللغة العربية الواضحة والمختصرة.
- اقرأ `HANDOFF.md` و`CLAUDE.md` قبل البدء في أي تعديل.
- **قواعد الأمان والاستقرار:**
  - لا تُضعف طبقات الأمان: قفل الدخول (5 محاولات/15 دقيقة)، انتهاء الجلسة بالخمول (30 دقيقة)، سياسة كلمات المرور (8+ أحرف + أرقام)، تشفير `.csbak` (AES-256-GCM)، التحقق من `audit_chain`، وختم DLP في التقارير.
  - لا ترفع أبداً ملفات بيانات أو مؤقتة: `data/`, `logs/`, `storage.json`, `dist/`, `build/`, `.venv/`.
- **التحقق قبل كل Commit / Push:**
  ```bash
  python3 -m unittest tests.test_desktop_gc_stability tests.test_security_hardening tests.test_phase9_notifications_backup tests.test_phase10_tables_ordering tests.test_view_as_account tests.test_topbar_design -v
  ```
- حدّث `HANDOFF.md` قبل كل `git push`.
