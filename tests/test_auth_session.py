"""V2: ทดสอบการแยก Supabase client ต่อ session + การตรวจ session จริง + reset guards"""
import unittest

import core.auth_service as auth


class FakeSt:
    """แทน streamlit.st สำหรับทดสอบ (session_state/secrets/query_params)"""
    def __init__(self, session_state=None, secrets=None, query_params=None):
        self.session_state = session_state if session_state is not None else {}
        self.secrets = secrets if secrets is not None else {}
        self.query_params = query_params if query_params is not None else {}


class _AuthObj:
    """ปลอม client.auth"""
    def __init__(self, set_session=None):
        self._set_session = set_session

    def set_session(self, at, rt):
        if self._set_session is None:
            raise RuntimeError("invalid session")
        return self._set_session(at, rt)

    def get_user(self):
        return None

    def sign_out(self):
        return None


class _Client:
    def __init__(self, auth_obj):
        self.auth = auth_obj


def _sess(access, refresh):
    return type("S", (), {"access_token": access, "refresh_token": refresh})()


def _user(uid):
    return type("U", (), {"id": uid})()


class BaseAuthTest(unittest.TestCase):
    def setUp(self):
        self._orig_st = auth.st
        self._orig_factory = auth._create_supabase_client

    def tearDown(self):
        auth.st = self._orig_st
        auth._create_supabase_client = self._orig_factory


class TestClientIsolation(BaseAuthTest):
    def test_client_is_per_session(self):
        secrets = {"SUPABASE_URL": "https://x.supabase.co", "SUPABASE_ANON_KEY": "anon"}
        made = []
        auth._create_supabase_client = lambda url, anon: made.append(1) or object()

        sess_a = {}
        auth.st = FakeSt(session_state=sess_a, secrets=secrets)
        c1 = auth._get_client()
        c2 = auth._get_client()
        self.assertIs(c1, c2)                      # session เดียวกัน -> client เดียวกัน
        self.assertEqual(len(made), 1)             # สร้างครั้งเดียว

        sess_b = {}                                # อีก session -> client คนละตัว
        auth.st = FakeSt(session_state=sess_b, secrets=secrets)
        c3 = auth._get_client()
        self.assertIsNot(c1, c3)
        self.assertEqual(len(made), 2)
        self.assertIn("_sb_client", sess_a)
        self.assertIn("_sb_client", sess_b)


class TestSessionValidity(BaseAuthTest):
    def _setup(self, session_state, client):
        secrets = {"SUPABASE_URL": "https://x.supabase.co", "SUPABASE_ANON_KEY": "anon"}
        auth.st = FakeSt(session_state=session_state, secrets=secrets)
        auth._get_client = lambda: client  # bypass factory
        self.addCleanup(lambda: setattr(auth, "_get_client", self._orig_getclient))

    def setUp(self):
        super().setUp()
        self._orig_getclient = auth._get_client

    def test_invalid_session_clears_identity(self):
        ss = {"auth_uuid": "OLD", "auth_access_token": "a", "auth_refresh_token": "r",
              "_auth_v_ts": 0}
        self._setup(ss, _Client(_AuthObj(set_session=None)))  # set_session raises
        self.assertIsNone(auth.get_current_user_uuid())
        self.assertNotIn("auth_uuid", ss)
        self.assertNotIn("auth_access_token", ss)

    def test_presence_of_uuid_alone_is_insufficient(self):
        ss = {"auth_uuid": "OLD", "_auth_v_ts": 0}  # ไม่มี token
        self._setup(ss, _Client(_AuthObj(set_session=lambda a, r: None)))
        self.assertIsNone(auth.get_current_user_uuid())
        self.assertFalse(auth.is_authenticated())
        self.assertNotIn("auth_uuid", ss)

    def test_valid_session_returns_server_uuid_and_refreshes(self):
        ss = {"auth_uuid": "OLD", "auth_access_token": "a", "auth_refresh_token": "r",
              "_auth_v_ts": 0}
        def _ok(at, rt):
            return type("R", (), {"session": _sess("new-a", "new-r"), "user": _user("SERVER-UID")})()
        self._setup(ss, _Client(_AuthObj(set_session=_ok)))
        uid = auth.get_current_user_uuid()
        self.assertEqual(uid, "SERVER-UID")            # ตัวตนมาจาก token ที่ตรวจ ไม่ใช่ค่าที่ client ส่ง
        self.assertEqual(ss["auth_access_token"], "new-a")
        self.assertEqual(ss["auth_refresh_token"], "new-r")


class TestResetDisabledV3(BaseAuthTest):
    """V3: ฟีเจอร์รีเซ็ตรหัสผ่านสาธารณะถูกปิดทั้งหมด (ไม่ส่งอีเมล/ไม่รับ code)"""

    def test_reset_feature_unavailable(self):
        auth.st = FakeSt(secrets={"SUPABASE_URL": "u", "SUPABASE_ANON_KEY": "a",
                                  "SUPABASE_RESET_REDIRECT_URL": "https://app/reset"})
        self.assertFalse(auth.reset_available())

    def test_send_reset_disabled_and_no_network_call(self):
        # แม้ตั้งค่าครบ ก็ต้องไม่ส่งอีเมล และต้องไม่เรียก client เลย
        called = {"n": 0}
        auth._get_client = lambda: called.__setitem__("n", called["n"] + 1)
        try:
            auth.st = FakeSt(secrets={"SUPABASE_URL": "u", "SUPABASE_ANON_KEY": "a",
                                      "SUPABASE_RESET_REDIRECT_URL": "https://app/reset"})
            ok, _ = auth.send_password_reset("a@b.com")
            self.assertFalse(ok)
            self.assertEqual(called["n"], 0)   # ไม่มีการเรียก Supabase client
        finally:
            pass

    def test_recovery_code_not_accepted(self):
        # แม้ URL มี ?code=... ก็ต้องไม่ถือเป็นเส้นทางรีเซ็ต
        auth.st = FakeSt(secrets={"SUPABASE_URL": "u", "SUPABASE_ANON_KEY": "a"},
                         query_params={"code": "abc123"})
        self.assertFalse(auth.has_recovery_code())

    def test_complete_reset_disabled(self):
        auth.st = FakeSt(secrets={"SUPABASE_URL": "u", "SUPABASE_ANON_KEY": "a"},
                         query_params={"code": "abc123"})
        ok, _ = auth.complete_password_reset("longenough8")
        self.assertFalse(ok)

    def test_source_has_no_active_reset_email_or_exchange(self):
        import os
        path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "core", "auth_service.py")
        with open(path, "r", encoding="utf-8") as f:
            src = f.read()
        # ต้องไม่มีการเรียก API เหล่านี้จริงในเส้นทางสาธารณะ
        self.assertNotIn(".reset_password_for_email(", src)
        self.assertNotIn(".exchange_code_for_session(", src)


if __name__ == "__main__":
    unittest.main()
