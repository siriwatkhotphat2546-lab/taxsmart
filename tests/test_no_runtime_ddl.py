"""V2: production Postgres path ต้องไม่รัน CREATE/ALTER — ตรวจแบบอ่านอย่างเดียวเท่านั้น"""
import inspect
import unittest

import core.db as db


class TestNoRuntimeDDL(unittest.TestCase):
    def test_get_conn_pg_path_does_not_call_create_tables_pg(self):
        src = inspect.getsource(db.get_conn)
        self.assertNotIn("_create_tables_pg", src)
        self.assertIn("_verify_pg_schema", src)

    def test_verify_uses_read_only_query_no_ddl(self):
        vsrc = inspect.getsource(db._verify_pg_schema).upper()
        self.assertNotIn("CREATE TABLE", vsrc)
        self.assertNotIn("ALTER TABLE", vsrc)
        self.assertIn("INFORMATION_SCHEMA", vsrc)  # อ่าน metadata อย่างเดียว

    def test_structural_pg_startup_verifies_not_creates(self):
        # จำลอง USE_PG=True แล้วยืนยันว่า get_conn เรียก verify (อ่าน) ไม่เรียก create (DDL)
        saved = {
            "USE_PG": db.USE_PG,
            "ready": db._PG_TABLES_READY,
            "verify": db._verify_pg_schema,
            "engine": getattr(db, "_engine", None),
            "wrapper": db._PGConnWrapper,
        }
        calls = {"verify": 0}
        try:
            db.USE_PG = True
            db._PG_TABLES_READY = False
            db._verify_pg_schema = lambda: calls.__setitem__("verify", calls["verify"] + 1)

            class _Eng:
                def connect(self):
                    return object()
            db._engine = _Eng()
            db._PGConnWrapper = lambda conn: conn

            db.get_conn()
            self.assertEqual(calls["verify"], 1)
        finally:
            db.USE_PG = saved["USE_PG"]
            db._PG_TABLES_READY = saved["ready"]
            db._verify_pg_schema = saved["verify"]
            if saved["engine"] is not None:
                db._engine = saved["engine"]
            db._PGConnWrapper = saved["wrapper"]


if __name__ == "__main__":
    unittest.main()
