"""V3 Blocker 3: delete_user_data ต้อง ATOMIC — สำเร็จทั้งหมดหรือ rollback ทั้งหมด (ไม่กลืน error)"""
import sqlite3
import unittest

from core.data_access import delete_user_data, OWNED_TABLES

A = "aaaaaaaa-0000-0000-0000-000000000000"

_TABLE_DDL = {
    "transactions": "CREATE TABLE transactions (id INTEGER PRIMARY KEY, amount REAL, user_uuid TEXT)",
    "wallets": "CREATE TABLE wallets (id INTEGER PRIMARY KEY, name TEXT, user_uuid TEXT)",
    "inventory": "CREATE TABLE inventory (id INTEGER PRIMARY KEY, product TEXT, user_uuid TEXT)",
    "mascot": "CREATE TABLE mascot (user_uuid TEXT PRIMARY KEY, coins INTEGER)",
    "payments": "CREATE TABLE payments (id INTEGER PRIMARY KEY, amount REAL, user_uuid TEXT)",
    "consult_requests": "CREATE TABLE consult_requests (id INTEGER PRIMARY KEY, detail TEXT, user_uuid TEXT)",
    "feedback": "CREATE TABLE feedback (id INTEGER PRIMARY KEY, message TEXT, user_uuid TEXT)",
    "partners": "CREATE TABLE partners (id INTEGER PRIMARY KEY, owner_uuid TEXT, partner_uuid TEXT)",
    "shared_goals": "CREATE TABLE shared_goals (id INTEGER PRIMARY KEY, goal_name TEXT, owner_uuid TEXT, partner_uuid TEXT)",
}


def _db(include=None):
    include = include if include is not None else list(_TABLE_DDL.keys())
    conn = sqlite3.connect(":memory:")
    for t in include:
        conn.execute(_TABLE_DDL[t])
    # ใส่ข้อมูลของ A ในตารางเจ้าของเดี่ยวที่ถูกสร้าง
    if "transactions" in include:
        conn.execute("INSERT INTO transactions (amount, user_uuid) VALUES (10, ?)", (A,))
        conn.execute("INSERT INTO transactions (amount, user_uuid) VALUES (20, ?)", (A,))
    if "wallets" in include:
        conn.execute("INSERT INTO wallets (name, user_uuid) VALUES ('w', ?)", (A,))
    conn.commit()
    return conn


class TestAtomicDelete(unittest.TestCase):
    def test_success_commits(self):
        conn = _db()
        n = delete_user_data(conn, A)
        self.assertEqual(n, len(OWNED_TABLES) + 3)  # owned + partners + delete-goals + detach-goals
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM transactions WHERE user_uuid=?", (A,)).fetchone()[0], 0)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM wallets WHERE user_uuid=?", (A,)).fetchone()[0], 0)
        conn.close()

    def test_failure_rolls_back_everything(self):
        # ไม่มีตาราง shared_goals -> คำสั่งช่วงท้ายจะล้มเหลว -> ต้อง rollback การลบก่อนหน้าทั้งหมด
        conn = _db(include=[t for t in _TABLE_DDL if t != "shared_goals"])
        before_txn = conn.execute("SELECT COUNT(*) FROM transactions WHERE user_uuid=?", (A,)).fetchone()[0]
        before_wal = conn.execute("SELECT COUNT(*) FROM wallets WHERE user_uuid=?", (A,)).fetchone()[0]
        self.assertEqual(before_txn, 2)

        with self.assertRaises(sqlite3.Error):   # ต้อง raise (ไม่กลืน exception)
            delete_user_data(conn, A)

        # ไม่มีการลบบางส่วนหลงเหลือ — ข้อมูลคงเดิมทั้งหมด
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM transactions WHERE user_uuid=?", (A,)).fetchone()[0], before_txn)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM wallets WHERE user_uuid=?", (A,)).fetchone()[0], before_wal)
        conn.close()

    def test_no_swallowed_exception_source(self):
        # ยืนยันในซอร์ส: ขั้นตอนลบไม่มี except Exception: pass
        import inspect
        from core import data_access
        src = inspect.getsource(data_access.delete_user_data)
        self.assertNotIn("pass", src)             # ไม่มีการกลืน exception
        self.assertIn("rollback", src)            # มี rollback บนความล้มเหลว
        self.assertIn("raise", src)               # และ re-raise


if __name__ == "__main__":
    unittest.main()
