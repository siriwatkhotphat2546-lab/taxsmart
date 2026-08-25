"""ทดสอบ auth helper: role-based admin, plan แยกจาก role (mock Supabase/โปรไฟล์)"""
import unittest

import core.auth_service as auth


class TestRoleAndPlan(unittest.TestCase):
    def setUp(self):
        # เก็บของเดิมไว้คืนค่า
        self._orig_profile = auth.get_current_profile
        self._orig_isauth = auth.is_authenticated

    def tearDown(self):
        auth.get_current_profile = self._orig_profile
        auth.is_authenticated = self._orig_isauth

    def _patch(self, profile, authed=True):
        auth.get_current_profile = lambda force_refresh=False: profile
        auth.is_authenticated = lambda: authed

    def test_admin_role_is_admin(self):
        self._patch({"id": "u1", "role": "admin", "plan": "free"})
        self.assertTrue(auth.is_admin())
        self.assertTrue(auth.require_admin())

    def test_normal_user_denied_admin(self):
        self._patch({"id": "u2", "role": "user", "plan": "premium"})
        self.assertFalse(auth.is_admin())
        self.assertFalse(auth.require_admin())

    def test_unauthenticated_denied(self):
        self._patch(None, authed=False)
        self.assertFalse(auth.is_admin())
        self.assertFalse(auth.require_admin())

    def test_role_and_plan_independent(self):
        # admin ที่ยังเป็นแพ็กฟรี — role ไม่เท่ากับ "ลูกค้าที่จ่ายเงิน"
        self._patch({"id": "a", "role": "admin", "plan": "free"})
        self.assertTrue(auth.is_admin())
        self.assertEqual(auth.current_plan(), "free")
        # user ธรรมดาที่เป็นพรีเมียม — จ่ายเงินแต่ไม่ใช่แอดมิน
        self._patch({"id": "b", "role": "user", "plan": "premium"})
        self.assertFalse(auth.is_admin())
        self.assertEqual(auth.current_plan(), "premium")

    def test_role_not_from_username(self):
        # แม้ชื่อผู้ใช้มีคำว่า Admin แต่ role='user' ต้องไม่ได้สิทธิ์แอดมิน
        self._patch({"id": "c", "username": "AdminWannabe", "role": "user", "plan": "free"})
        self.assertFalse(auth.is_admin())


class TestSignInGuards(unittest.TestCase):
    def test_signin_requires_fields(self):
        ok, _ = auth.sign_in("", "")
        self.assertFalse(ok)

    def test_signup_min_password(self):
        # ไม่ต้องต่อ Supabase จริง — ตรวจ validation ก่อนเรียก client
        ok, msg = auth.sign_up("a@b.com", "short", "user1")
        self.assertFalse(ok)


if __name__ == "__main__":
    unittest.main()
