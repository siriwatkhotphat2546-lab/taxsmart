"""V3 Blocker 4: admin ใช้ตัวช่วยลบเดียวกับ PDPA + ไม่ลบ auth/profile + มีการ์ดสิทธิ์"""
import os
import sqlite3
import unittest

from core.data_access import delete_user_data

A = "aaaaaaaa-0000-0000-0000-000000000000"


def _read(path_parts):
    p = os.path.join(os.path.dirname(os.path.dirname(__file__)), *path_parts)
    with open(p, "r", encoding="utf-8") as f:
        return f.read()


class TestAdminUsesSharedHelper(unittest.TestCase):
    def setUp(self):
        self.admin_src = _read(["tabs", "admin.py"])

    def test_admin_calls_shared_delete_helper(self):
        self.assertIn("from core.data_access import", self.admin_src)
        self.assertIn("delete_user_data", self.admin_src)

    def test_no_manual_deletion_loop(self):
        # ไม่มีลูปลบเองแบบเดิม (ป้องกันเส้นทางลบสองทางเบี่ยงกัน)
        self.assertNotIn("for _tbl in", self.admin_src)
        self.assertNotIn('DELETE FROM {_tbl}', self.admin_src)

    def test_admin_rechecks_require_admin_before_delete(self):
        self.assertIn("require_admin()", self.admin_src)

    def test_self_delete_guard_present(self):
        self.assertIn("ADMIN_UUID", self.admin_src)

    def test_wording_is_clear_not_delete_account(self):
        # ต้องใช้คำว่า 'ล้างข้อมูล' และไม่อ้างว่าลบบัญชี Auth
        self.assertIn("ล้างข้อมูล", self.admin_src)

    def test_helper_does_not_touch_profiles_or_auth(self):
        # พฤติกรรม: delete_user_data ไม่แตะ profiles (บัญชี/โปรไฟล์ต้องคงอยู่)
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE profiles (id TEXT PRIMARY KEY, role TEXT)")
        for t, ddl in {
            "transactions": "CREATE TABLE transactions (id INTEGER PRIMARY KEY, amount REAL, user_uuid TEXT)",
            "wallets": "CREATE TABLE wallets (id INTEGER PRIMARY KEY, name TEXT, user_uuid TEXT)",
            "inventory": "CREATE TABLE inventory (id INTEGER PRIMARY KEY, product TEXT, user_uuid TEXT)",
            "mascot": "CREATE TABLE mascot (user_uuid TEXT PRIMARY KEY, coins INTEGER)",
            "payments": "CREATE TABLE payments (id INTEGER PRIMARY KEY, amount REAL, user_uuid TEXT)",
            "consult_requests": "CREATE TABLE consult_requests (id INTEGER PRIMARY KEY, detail TEXT, user_uuid TEXT)",
            "feedback": "CREATE TABLE feedback (id INTEGER PRIMARY KEY, message TEXT, user_uuid TEXT)",
            "partners": "CREATE TABLE partners (id INTEGER PRIMARY KEY, owner_uuid TEXT, partner_uuid TEXT)",
            "shared_goals": "CREATE TABLE shared_goals (id INTEGER PRIMARY KEY, owner_uuid TEXT, partner_uuid TEXT)",
        }.items():
            conn.execute(ddl)
        conn.execute("INSERT INTO profiles (id, role) VALUES (?, 'user')", (A,))
        conn.execute("INSERT INTO transactions (amount, user_uuid) VALUES (5, ?)", (A,))
        conn.commit()

        delete_user_data(conn, A)

        # ข้อมูลการใช้งานถูกลบ แต่ profiles (บัญชี/โปรไฟล์) ยังอยู่
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM transactions WHERE user_uuid=?", (A,)).fetchone()[0], 0)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM profiles WHERE id=?", (A,)).fetchone()[0], 1)
        conn.close()

    def test_helper_sql_excludes_profiles_and_auth(self):
        # ตรวจเฉพาะ 'คำสั่ง SQL' (ไม่รวม docstring) ว่าไม่มีการแตะ profiles/auth.users
        from core import data_access
        import inspect
        src = inspect.getsource(data_access.delete_user_data)
        doc = data_access.delete_user_data.__doc__ or ""
        code_only = src.replace(doc, "")  # ตัด docstring ออก
        self.assertNotIn("profiles", code_only)
        self.assertNotIn("auth.users", code_only)
        self.assertNotIn("FROM users", code_only)


if __name__ == "__main__":
    unittest.main()
