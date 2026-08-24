"""ทดสอบว่าพฤติกรรมรีเซ็ตรหัสผ่านแบบเดิม (ส่ง plaintext) ถูกปิดแล้ว"""
import os
import unittest

import core.auth as legacy


class TestLegacyAuthDisabled(unittest.TestCase):
    def test_reset_returns_disabled_without_side_effects(self):
        ok, msg = legacy.reset_password_by_email("anyone")
        self.assertFalse(ok)
        self.assertIn("Supabase", msg)

    def test_login_disabled(self):
        ok, _ = legacy.login_user("anyone", "whatever")
        self.assertFalse(ok)

    def test_register_disabled(self):
        ok, _ = legacy.register_user("anyone", "whatever", "a@b.com")
        self.assertFalse(ok)

    def test_password_hashing_helpers_removed(self):
        # ต้องไม่มีตัวช่วยแฮชรหัสผ่านเดิมให้เรียกใช้เพื่อ auth อีก
        self.assertFalse(hasattr(legacy, "_hash_password"))
        self.assertFalse(hasattr(legacy, "_verify_password"))

    def test_send_email_still_present(self):
        # ยังต้องมี send_email สำหรับงานอีเมลฝั่งแอดมิน
        self.assertTrue(hasattr(legacy, "send_email"))

    def test_source_no_plaintext_password_email(self):
        # ยืนยันในซอร์ส: ไม่มีการประกอบอีเมลที่ส่ง "รหัสผ่านใหม่" แบบ plaintext อีกต่อไป
        path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "core", "auth.py")
        with open(path, "r", encoding="utf-8") as f:
            src = f.read()
        self.assertNotIn("รหัสผ่านใหม่ของคุณคือ", src)
        self.assertNotIn("token_urlsafe", src)


if __name__ == "__main__":
    unittest.main()
