"""V2: PDPA delete ต้องลบครบทุกตารางที่ผูกด้วย UUID + จัดการเป้าหมายร่วมอย่างระวัง"""
import os
import sqlite3
import unittest

from core.data_access import delete_user_data, OWNED_TABLES

A = "aaaaaaaa-0000-0000-0000-000000000000"
B = "bbbbbbbb-0000-0000-0000-000000000000"


def _db():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE transactions (id INTEGER PRIMARY KEY, amount REAL, user_uuid TEXT)")
    conn.execute("CREATE TABLE wallets (id INTEGER PRIMARY KEY, name TEXT, user_uuid TEXT)")
    conn.execute("CREATE TABLE inventory (id INTEGER PRIMARY KEY, product TEXT, user_uuid TEXT)")
    conn.execute("CREATE TABLE mascot (user_uuid TEXT PRIMARY KEY, coins INTEGER)")
    conn.execute("CREATE TABLE payments (id INTEGER PRIMARY KEY, amount REAL, user_uuid TEXT)")
    conn.execute("CREATE TABLE consult_requests (id INTEGER PRIMARY KEY, detail TEXT, user_uuid TEXT)")
    conn.execute("CREATE TABLE feedback (id INTEGER PRIMARY KEY, message TEXT, user_uuid TEXT)")
    conn.execute("CREATE TABLE partners (id INTEGER PRIMARY KEY, owner_uuid TEXT, partner_uuid TEXT)")
    conn.execute("CREATE TABLE shared_goals (id INTEGER PRIMARY KEY, goal_name TEXT, owner_uuid TEXT, partner_uuid TEXT)")
    # ข้อมูลของ A ในทุกตารางเจ้าของเดี่ยว
    for t in ("transactions", "wallets", "inventory", "payments", "consult_requests", "feedback"):
        col = "amount" if t in ("transactions", "payments") else ("name" if t == "wallets" else ("product" if t == "inventory" else ("detail" if t == "consult_requests" else "message")))
        conn.execute(f"INSERT INTO {t} ({col}, user_uuid) VALUES (?,?)", (1, A))
        conn.execute(f"INSERT INTO {t} ({col}, user_uuid) VALUES (?,?)", (1, B))
    conn.execute("INSERT INTO mascot (user_uuid, coins) VALUES (?,?)", (A, 10))
    conn.execute("INSERT INTO mascot (user_uuid, coins) VALUES (?,?)", (B, 10))
    # ความสัมพันธ์คู่: A-B
    conn.execute("INSERT INTO partners (owner_uuid, partner_uuid) VALUES (?,?)", (A, B))
    # เป้าหมาย: (1) A เป็นเจ้าของ  (2) B เป็นเจ้าของ มี A เป็นคู่
    conn.execute("INSERT INTO shared_goals (goal_name, owner_uuid, partner_uuid) VALUES (?,?,?)", ("A-owned", A, None))
    conn.execute("INSERT INTO shared_goals (goal_name, owner_uuid, partner_uuid) VALUES (?,?,?)", ("B-owned", B, A))
    conn.commit()
    return conn


class TestPdpaDelete(unittest.TestCase):
    def setUp(self):
        self.conn = _db()

    def tearDown(self):
        self.conn.close()

    def _count(self, table, uuid):
        return self.conn.execute(f"SELECT COUNT(*) FROM {table} WHERE user_uuid=?", (uuid,)).fetchone()[0]

    def test_owned_tables_cleared_for_A_only(self):
        delete_user_data(self.conn, A)
        for t in OWNED_TABLES:
            self.assertEqual(self._count(t, A), 0, f"{t} ของ A ต้องถูกลบ")
            self.assertEqual(self._count(t, B), 1, f"{t} ของ B ต้องคงอยู่")

    def test_partners_relationship_removed(self):
        delete_user_data(self.conn, A)
        n = self.conn.execute("SELECT COUNT(*) FROM partners WHERE owner_uuid=? OR partner_uuid=?", (A, A)).fetchone()[0]
        self.assertEqual(n, 0)

    def test_owned_goal_deleted_partner_goal_detached(self):
        delete_user_data(self.conn, A)
        # เป้าหมายที่ A เป็นเจ้าของ -> หายไป
        a_owned = self.conn.execute("SELECT COUNT(*) FROM shared_goals WHERE owner_uuid=?", (A,)).fetchone()[0]
        self.assertEqual(a_owned, 0)
        # เป้าหมายที่ B เป็นเจ้าของ (A เป็นคู่) -> ยังอยู่ แต่ถอน A ออก
        row = self.conn.execute("SELECT owner_uuid, partner_uuid FROM shared_goals WHERE goal_name='B-owned'").fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row[0], B)
        self.assertIsNone(row[1])   # partner_uuid ถูกถอนเป็น NULL

    def test_ui_text_matches_implementation(self):
        # ข้อความใน settings.py ต้องระบุหมวดที่ลบจริง (ให้ UI ตรงกับพฤติกรรม)
        path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "tabs", "settings.py")
        with open(path, "r", encoding="utf-8") as f:
            src = f.read()
        for kw in ("กระเป๋าเงิน", "มาสคอต", "การชำระเงิน", "คู่ออม", "เป้าหมายร่วม"):
            self.assertIn(kw, src, f"ข้อความ PDPA ควรระบุ '{kw}'")


if __name__ == "__main__":
    unittest.main()
