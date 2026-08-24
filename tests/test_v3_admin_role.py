"""V3 Blocker 2: admin authz อ่าน role 'สด' จาก DB เสมอ + fail closed + เพิกถอนได้ทันที"""
import unittest

import core.auth_service as auth


class FakeSt:
    def __init__(self, session_state=None, secrets=None):
        self.session_state = session_state if session_state is not None else {}
        self.secrets = secrets if secrets is not None else {}
        self.query_params = {}


class BaseT(unittest.TestCase):
    def setUp(self):
        self._st = auth.st
        self._uuid = auth.get_current_user_uuid
        self._prof = auth.get_profile_by_uuid
        auth.st = FakeSt(session_state={})
        auth.get_current_user_uuid = lambda: "UID-1"          # session ผ่านการตรวจแล้ว

    def tearDown(self):
        auth.st = self._st
        auth.get_current_user_uuid = self._uuid
        auth.get_profile_by_uuid = self._prof

    def _profile_returns(self, prof):
        auth.get_profile_by_uuid = lambda uid: (dict(prof) if prof else None)


class TestAdminFreshRole(BaseT):
    def test_admin_allowed_when_role_admin(self):
        self._profile_returns({"id": "UID-1", "role": "admin", "plan": "free"})
        self.assertTrue(auth.require_admin())
        self.assertTrue(auth.is_admin())

    def test_revocation_without_logout(self):
        # เริ่มเป็น admin (มี cache) จากนั้น DB เปลี่ยนเป็น user -> ต้องถูกปฏิเสธทันที
        auth.st.session_state["auth_profile"] = {"id": "UID-1", "role": "admin", "plan": "free"}
        self._profile_returns({"id": "UID-1", "role": "user", "plan": "free"})
        self.assertFalse(auth.require_admin())      # ใช้ role สด ไม่ใช่ cache
        self.assertFalse(auth.is_admin())

    def test_fail_closed_on_profile_refresh_error(self):
        # จำลอง DB ล่ม/ไม่พบโปรไฟล์ -> get_profile คืน None -> ต้องปฏิเสธ และล้าง cache
        auth.st.session_state["auth_profile"] = {"id": "UID-1", "role": "admin", "plan": "free"}
        self._profile_returns(None)
        self.assertFalse(auth.require_admin())
        self.assertIsNone(auth.get_current_profile())
        self.assertNotIn("auth_profile", auth.st.session_state)

    def test_normal_user_denied(self):
        self._profile_returns({"id": "UID-1", "role": "user", "plan": "premium"})
        self.assertFalse(auth.require_admin())

    def test_role_and_plan_independent(self):
        self._profile_returns({"id": "UID-1", "role": "user", "plan": "premium"})
        self.assertFalse(auth.is_admin())
        self.assertEqual(auth.current_plan(), "premium")
        self._profile_returns({"id": "UID-1", "role": "admin", "plan": "free"})
        # ล้าง cache ให้ current_plan อ่านสด
        auth.st.session_state.pop("auth_profile", None)
        self.assertTrue(auth.is_admin())
        self.assertEqual(auth.current_plan(), "free")

    def test_unauthenticated_denied(self):
        auth.get_current_user_uuid = lambda: None
        self._profile_returns({"id": "UID-1", "role": "admin"})
        self.assertFalse(auth.require_admin())


if __name__ == "__main__":
    unittest.main()
