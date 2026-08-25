"""
core/auth.py — LEGACY (ปิดใช้งานแล้ว)

ระบบยืนยันตัวตนแบบรหัสผ่านเดิม (public.users.pw_hash) ถูกแทนที่ด้วย Supabase Auth
ในไฟล์ core/auth_service.py แล้ว. ฟังก์ชัน login/register/reset เดิมถูก "ปิด" ไว้เพื่อ:
  - ไม่ให้มีการอ่าน/เขียน pw_hash เพื่อยืนยันตัวตนอีกต่อไป
  - กำจัดพฤติกรรมรีเซ็ตรหัสผ่านที่ไม่ปลอดภัย (สร้างรหัส plaintext แล้วส่งอีเมล)

คงไว้เฉพาะ send_email() ซึ่งยังใช้ส่งอีเมลยืนยันการชำระเงินฝั่งแอดมิน.
"""
import streamlit as st
from datetime import datetime

# NOTE: get_conn/read_sql ไม่จำเป็นสำหรับ auth อีกต่อไป (คงไว้เผื่อโมดูลอื่นอ้างอิง)
from core.db import get_conn, read_sql  # noqa: F401

_DISABLED_MSG = ("ระบบเข้าสู่ระบบเดิมถูกปิดใช้งานแล้ว — ตอนนี้ใช้ Supabase Auth "
                 "(core/auth_service.py) กรุณาเข้าสู่ระบบด้วยอีเมลและรหัสผ่าน")


def register_user(username, password, email=""):
    """DISABLED — ใช้ core.auth_service.sign_up() แทน (Supabase Auth)"""
    return False, _DISABLED_MSG

# =====================================================================
#  ระบบส่งอีเมล (ผ่าน Gmail SMTP — ฟรี)
# =====================================================================
def send_email(to_email, subject, body):
    """ส่งอีเมลผ่าน Gmail SMTP คืน (สำเร็จ, ข้อความ)"""
    try:
        gmail_user = st.secrets.get("GMAIL_USER", "")
        gmail_pw = st.secrets.get("GMAIL_APP_PASSWORD", "")
    except Exception:
        gmail_user = gmail_pw = ""
    if not gmail_user or not gmail_pw:
        return False, "ยังไม่ได้ตั้งค่าอีเมลผู้ส่ง (GMAIL_USER / GMAIL_APP_PASSWORD ใน Secrets)"
    if not to_email:
        return False, "ไม่มีอีเมลผู้รับ"
    try:
        import smtplib
        from email.mime.text import MIMEText
        from email.mime.multipart import MIMEMultipart

        msg = MIMEMultipart()
        msg["From"] = f"เงินไทย <{gmail_user}>"
        msg["To"] = to_email
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain", "utf-8"))

        server = smtplib.SMTP("smtp.gmail.com", 587, timeout=20)
        server.starttls()
        server.login(gmail_user, gmail_pw)
        server.send_message(msg)
        server.quit()
        return True, "ส่งอีเมลสำเร็จ"
    except Exception as e:
        return False, f"ส่งอีเมลไม่สำเร็จ: {str(e)[:100]}"

def reset_password_by_email(username):
    """DISABLED — พฤติกรรมเดิม (สร้างรหัส plaintext + เขียนทับ pw_hash + ส่งอีเมล) ถูกยกเลิก
    ด้วยเหตุผลด้านความปลอดภัย. ใช้ core.auth_service.send_password_reset() (Supabase Auth) แทน.

    ฟังก์ชันนี้จะ "ไม่" แตะฐานข้อมูลและ "ไม่" ส่งอีเมลใด ๆ อีกต่อไป — คืนข้อความปิดใช้งานเท่านั้น.
    """
    return False, _DISABLED_MSG


def login_user(username, password):
    """DISABLED — ใช้ core.auth_service.sign_in() แทน (Supabase Auth)"""
    return False, _DISABLED_MSG

