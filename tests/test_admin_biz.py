"""V2: biz_expenses insert ต้องมี user_uuid (production เป็น NOT NULL FK -> profiles)"""
import sqlite3
import unittest

from core.data_access import insert_biz_expense

ADMIN_UUID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"


class TestBizExpenseUserUuid(unittest.TestCase):
    def test_insert_includes_admin_uuid(self):
        conn = sqlite3.connect(":memory:")
        # จำลอง production: user_uuid NOT NULL
        conn.execute("CREATE TABLE biz_expenses (id INTEGER PRIMARY KEY, exp_date TEXT, "
                     "category TEXT, description TEXT, amount REAL, user_uuid TEXT NOT NULL)")
        insert_biz_expense(conn, ADMIN_UUID, "2569-01-01", "ค่าโดเมน", "renew", 500)
        row = conn.execute("SELECT user_uuid, amount FROM biz_expenses").fetchone()
        self.assertEqual(row[0], ADMIN_UUID)
        self.assertEqual(row[1], 500.0)
        conn.close()

    def test_not_null_constraint_would_reject_missing_uuid(self):
        # พิสูจน์ว่าถ้าไม่ใส่ user_uuid จะถูก NOT NULL ปฏิเสธ (บั๊กเดิม)
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE biz_expenses (id INTEGER PRIMARY KEY, exp_date TEXT, "
                     "category TEXT, description TEXT, amount REAL, user_uuid TEXT NOT NULL)")
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO biz_expenses (exp_date, category, description, amount) "
                         "VALUES (?,?,?,?)", ("2569-01-01", "x", "", 1))
            conn.commit()
        conn.close()


if __name__ == "__main__":
    unittest.main()
