"""
core/data_access.py — ชั้นเข้าถึงข้อมูลแบบ scoped ด้วย UUID (parameterized เท่านั้น)

รวมการอ่านข้อมูลที่ผูกกับเจ้าของ (ownership) ไว้ที่เดียว เพื่อ:
  - บังคับใช้ user_uuid เป็นคีย์เจ้าของที่ถูกต้อง (authoritative)
  - ใช้ parameterized SQL เสมอ (ไม่ต่อสตริง input เข้า SQL)
  - ทดสอบการ scope ต่อผู้ใช้ได้ (unit test)

หมายเหตุ: การเชื่อมต่อเป็น PostgreSQL ตรง (direct connection) แอปจึงยังต้องกรอง
user_uuid ในโค้ดเอง — RLS จะเป็นด่านสุดท้ายหลังเปิดใช้ในเฟสถัดไป (ดูรายงาน).
"""

import re

from core.db import read_sql


# ---------------------------------------------------------------------------
#  income_type — โค้ดมาตราเป็นค่าที่ถูกต้อง (canonical)
# ---------------------------------------------------------------------------
_CODE_RE = re.compile(r"40\(\d+\)")


def canonical_income_code(value):
    """แปลงค่า income_type ให้เป็นรหัสมาตรา canonical เช่น '40(8)'.

    รองรับทุกรูปแบบที่อาจอยู่ในฐานข้อมูล:
      - รหัสอยู่แล้ว: '40(8)'            -> '40(8)'
      - ป้ายเต็ม (legacy): '40(8) ธุรกิจ/ค้าขาย' -> '40(8)'
      - None / ค่าว่าง / ไม่รู้จัก        -> None
    ทำให้ตรรกะภาษี (ภ.ง.ด.94 / VAT) ไม่พลาดหรือจัดประเภทผิดอีกต่อไป.
    """
    if value is None:
        return None
    m = _CODE_RE.search(str(value))
    return m.group(0) if m else None


# ---------------------------------------------------------------------------
#  การอ่านข้อมูลแบบ scoped ด้วย user_uuid
# ---------------------------------------------------------------------------
def fetch_user_transactions(conn, user_uuid, txn_type=None):
    """คืนธุรกรรมของผู้ใช้ (ตาม user_uuid) — กรองประเภทได้ผ่าน txn_type"""
    if txn_type is None:
        return read_sql(
            "SELECT * FROM transactions WHERE user_uuid=? ORDER BY txn_date DESC, id DESC",
            conn, params=(str(user_uuid),),
        )
    return read_sql(
        "SELECT * FROM transactions WHERE user_uuid=? AND txn_type=? ORDER BY txn_date DESC, id DESC",
        conn, params=(str(user_uuid), txn_type),
    )


def fetch_user_inventory(conn, user_uuid):
    return read_sql(
        "SELECT * FROM inventory WHERE user_uuid=? ORDER BY move_date, id",
        conn, params=(str(user_uuid),),
    )


def fetch_user_consult(conn, user_uuid):
    return read_sql(
        "SELECT * FROM consult_requests WHERE user_uuid=?",
        conn, params=(str(user_uuid),),
    )


def count_user_transactions(conn, user_uuid):
    df = read_sql(
        "SELECT COUNT(*) AS c FROM transactions WHERE user_uuid=?",
        conn, params=(str(user_uuid),),
    )
    return int(df.iloc[0]["c"]) if not df.empty else 0


# ---------------------------------------------------------------------------
#  ค่าใช้จ่ายกิจการ (biz_expenses) — ต้องมี user_uuid (NOT NULL FK -> profiles)
# ---------------------------------------------------------------------------
def insert_biz_expense(conn, admin_uuid, exp_date, category, description, amount):
    """บันทึกค่าใช้จ่ายกิจการโดยระบุ user_uuid = UUID ของแอดมินที่ล็อกอิน (คอลัมน์ NOT NULL ใน production)"""
    conn.execute(
        "INSERT INTO biz_expenses (exp_date, category, description, amount, user_uuid) VALUES (?,?,?,?,?)",
        (exp_date, category, description, float(amount), str(admin_uuid)),
    )
    conn.commit()


# ---------------------------------------------------------------------------
#  PDPA — ลบข้อมูลของผู้ใช้ให้ครบทุกตารางที่ผูกด้วย UUID (จัดการเป้าหมายร่วมอย่างระวัง)
# ---------------------------------------------------------------------------
# ตารางที่ผู้ใช้เป็นเจ้าของเดี่ยว (ลบทั้งหมด)
OWNED_TABLES = ["transactions", "wallets", "inventory", "mascot",
                "payments", "consult_requests", "feedback"]


def delete_user_data(conn, user_uuid):
    """ลบข้อมูลของผู้ใช้ตาม user_uuid ให้ครบทุกตารางที่ผูกด้วย UUID — แบบ ATOMIC.

    ทำทุกคำสั่งในทรานแซกชันเดียว:
      - ถ้าทุกคำสั่งสำเร็จ → commit และคืนจำนวนคำสั่ง
      - ถ้าคำสั่งใดล้มเหลว → rollback ทั้งหมด และ raise (ไม่กลืน exception ในขั้นตอนลบ)
        เพื่อให้ UI ไม่รายงานว่าสำเร็จ และข้อมูลคงเดิมเหมือนก่อนเริ่มลบ

    ความหมายการลบ (คงตาม V2 ที่อนุมัติแล้ว):
      - ตารางเจ้าของเดี่ยว (OWNED_TABLES): ลบทั้งหมด
      - partners: ลบความสัมพันธ์ที่ผู้ใช้เกี่ยวข้อง (owner หรือ partner)
      - shared_goals ที่ผู้ใช้ 'เป็นเจ้าของ': ลบ
      - shared_goals ที่ผู้ใช้ 'เป็นคู่' (ไม่ใช่เจ้าของ): ถอนตัว (partner_uuid=NULL) คงเป้าหมายของเจ้าของไว้
    ไม่แตะ biz_expenses, auth.users, public.profiles และไม่ใช้ service_role.
    """
    u = str(user_uuid)
    ops = [(f"DELETE FROM {t} WHERE user_uuid=?", (u,)) for t in OWNED_TABLES]
    ops.append(("DELETE FROM partners WHERE owner_uuid=? OR partner_uuid=?", (u, u)))
    ops.append(("DELETE FROM shared_goals WHERE owner_uuid=?", (u,)))
    ops.append(("UPDATE shared_goals SET partner_uuid=NULL WHERE partner_uuid=? AND owner_uuid<>?", (u, u)))

    try:
        for sql, params in ops:
            conn.execute(sql, params)   # ไม่ครอบ try/except ในขั้นตอนลบ — ถ้าล้มเหลวให้เด้งออก
        conn.commit()
    except Exception:
        conn.rollback()                 # ย้อนทั้งหมด (ถ้า rollback เองล้มเหลว ให้ error เด้งต่อ ไม่กลืน)
        raise
    return len(ops)
