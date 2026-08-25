"""ทดสอบการจัดการรหัส income_type แบบ canonical (แก้บั๊ก ภ.ง.ด.94 / VAT)"""
import unittest

from core.data_access import canonical_income_code

# ชุดรหัสที่ตรรกะภาษีใช้ (ต้องเทียบด้วยรหัส ไม่ใช่ป้ายเต็ม)
HALFYEAR_CODES = {"40(5)", "40(6)", "40(7)", "40(8)"}
NON_VAT_CODES = {"40(1)", "40(4)"}


class TestCanonicalIncomeCode(unittest.TestCase):
    def test_plain_code_passthrough(self):
        self.assertEqual(canonical_income_code("40(8)"), "40(8)")
        self.assertEqual(canonical_income_code("40(1)"), "40(1)")

    def test_full_label_extracts_code(self):
        # ป้ายเต็มแบบ legacy ต้องถูกลดรูปเป็นรหัส
        self.assertEqual(canonical_income_code("40(8) ธุรกิจ/ค้าขาย"), "40(8)")
        self.assertEqual(canonical_income_code("40(1) เงินเดือน ค่าจ้าง"), "40(1)")
        self.assertEqual(canonical_income_code("40(4) ดอกเบี้ย/เงินปันผล"), "40(4)")

    def test_none_and_unknown(self):
        self.assertIsNone(canonical_income_code(None))
        self.assertIsNone(canonical_income_code(""))
        self.assertIsNone(canonical_income_code("เงินเดือน"))

    def test_pnd94_classification_codes_and_labels(self):
        # ทั้งรหัสและป้ายเต็มของ 40(8) ต้องเข้าเกณฑ์ ภ.ง.ด.94
        for v in ("40(8)", "40(8) ธุรกิจ/ค้าขาย", "40(5)", "40(6) วิชาชีพอิสระ"):
            self.assertIn(canonical_income_code(v), HALFYEAR_CODES)
        # เงินเดือน 40(1) ต้องไม่เข้าเกณฑ์ ภ.ง.ด.94
        self.assertNotIn(canonical_income_code("40(1) เงินเดือน ค่าจ้าง"), HALFYEAR_CODES)

    def test_vat_exclusion_codes_and_labels(self):
        # 40(1)/40(4) ต้องถูกกันออกจากฐาน VAT — ไม่ว่าจะเก็บเป็นรหัสหรือป้ายเต็ม
        for v in ("40(1)", "40(1) เงินเดือน ค่าจ้าง", "40(4)", "40(4) ดอกเบี้ย/เงินปันผล"):
            self.assertIn(canonical_income_code(v), NON_VAT_CODES)
        # 40(8) ต้องอยู่ในฐาน VAT (ไม่ถูกกันออก)
        self.assertNotIn(canonical_income_code("40(8)"), NON_VAT_CODES)

    def test_legacy_null_rows_not_misclassified(self):
        # แถวเก่าที่ income_type = NULL ต้องไม่ถูกจัดเข้าเกณฑ์ใด ๆ (ไม่พลาด/ไม่เกิน)
        self.assertIsNone(canonical_income_code(None))
        self.assertNotIn(canonical_income_code(None), HALFYEAR_CODES)
        self.assertNotIn(canonical_income_code(None), NON_VAT_CODES)


if __name__ == "__main__":
    unittest.main()
