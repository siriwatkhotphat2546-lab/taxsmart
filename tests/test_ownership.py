"""ทดสอบการ scope ข้อมูลด้วย user_uuid — ผู้ใช้ A ต้องเห็นเฉพาะข้อมูลของ A"""
import sqlite3
import unittest

from core.data_access import (
    fetch_user_transactions,
    count_user_transactions,
    fetch_user_inventory,
)

UUID_A = "11111111-1111-1111-1111-111111111111"
UUID_B = "22222222-2222-2222-2222-222222222222"


def _make_db():
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE transactions (id INTEGER PRIMARY KEY, txn_date TEXT, txn_type TEXT, "
        "income_type TEXT, category TEXT, description TEXT, amount REAL, user_uuid TEXT, "
        "wallet TEXT, is_taxable INTEGER, non_income_type TEXT)"
    )
    conn.execute(
        "CREATE TABLE inventory (id INTEGER PRIMARY KEY, user_uuid TEXT, move_date TEXT, "
        "product TEXT, move_type TEXT, qty REAL, unit_cost REAL)"
    )
    # A: 2 ธุรกรรม / B: 1 ธุรกรรม
    conn.execute("INSERT INTO transactions (txn_date, txn_type, amount, user_uuid) VALUES (?,?,?,?)",
                 ("2569-01-01", "รายรับ", 500000, UUID_A))
    conn.execute("INSERT INTO transactions (txn_date, txn_type, amount, user_uuid) VALUES (?,?,?,?)",
                 ("2569-02-01", "รายจ่าย", 80000, UUID_A))
    conn.execute("INSERT INTO transactions (txn_date, txn_type, amount, user_uuid) VALUES (?,?,?,?)",
                 ("2569-01-15", "รายรับ", 999, UUID_B))
    conn.execute("INSERT INTO inventory (user_uuid, move_date, product, move_type, qty, unit_cost) "
                 "VALUES (?,?,?,?,?,?)", (UUID_A, "2569-01-01", "ของ A", "ซื้อเข้า", 10, 5))
    conn.commit()
    return conn


class TestOwnershipScoping(unittest.TestCase):
    def setUp(self):
        self.conn = _make_db()

    def tearDown(self):
        self.conn.close()

    def test_user_a_sees_only_a(self):
        df = fetch_user_transactions(self.conn, UUID_A)
        self.assertEqual(len(df), 2)
        self.assertTrue((df["user_uuid"] == UUID_A).all())

    def test_user_b_isolated_from_a(self):
        df = fetch_user_transactions(self.conn, UUID_B)
        self.assertEqual(len(df), 1)
        self.assertNotIn(UUID_A, set(df["user_uuid"]))
        self.assertEqual(float(df.iloc[0]["amount"]), 999.0)

    def test_count_is_scoped(self):
        self.assertEqual(count_user_transactions(self.conn, UUID_A), 2)
        self.assertEqual(count_user_transactions(self.conn, UUID_B), 1)
        self.assertEqual(count_user_transactions(self.conn, "no-such-uuid"), 0)

    def test_txn_type_filter_still_scoped(self):
        df = fetch_user_transactions(self.conn, UUID_A, txn_type="รายรับ")
        self.assertEqual(len(df), 1)
        self.assertTrue((df["user_uuid"] == UUID_A).all())

    def test_inventory_scoped(self):
        self.assertEqual(len(fetch_user_inventory(self.conn, UUID_A)), 1)
        self.assertEqual(len(fetch_user_inventory(self.conn, UUID_B)), 0)

    def test_insert_uses_user_uuid_column(self):
        # จำลอง INSERT แบบเดียวกับ tabs/money.py (ต้องมีคอลัมน์ user_uuid)
        self.conn.execute(
            "INSERT INTO transactions (txn_date, txn_type, income_type, category, description, "
            "amount, user_uuid, wallet, is_taxable, non_income_type) VALUES (?,?,?,?,?,?,?,?,?,?)",
            ("2569-03-01", "รายรับ", "40(8)", "ขายของ", "", 1000, UUID_B, "🏦 ธนาคาร", 1, None),
        )
        self.conn.commit()
        self.assertEqual(count_user_transactions(self.conn, UUID_B), 2)
        self.assertEqual(count_user_transactions(self.conn, UUID_A), 2)  # A ไม่ได้รับผลกระทบ


if __name__ == "__main__":
    unittest.main()
