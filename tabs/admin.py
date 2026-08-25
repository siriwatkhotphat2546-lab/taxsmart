import streamlit as st
import pandas as pd
from datetime import date, datetime

from core.db import get_conn, read_sql
from core.plans import PLANS, get_user_plan
from core.auth import send_email
from core import auth_service
from core.data_access import insert_biz_expense, delete_user_data


def render(ADMIN_UUID, ADMIN_NAME):
    """แดชบอร์ดผู้ดูแล — เข้าถึงได้เฉพาะผู้ใช้ที่ profiles.role == 'admin'
    (การตรวจสิทธิ์ทำที่ app.py ผ่าน auth_service.require_admin()).
    ADMIN_UUID = user_uuid ของแอดมิน (ใช้เป็นเจ้าของค่าใช้จ่ายกิจการ)"""
    st.title("🛠️ แดชบอร์ดผู้ดูแลระบบ")
    st.caption(f"ภาพรวมการใช้งานทั้งระบบ — ผู้ดูแล: {ADMIN_NAME}")

    conn = get_conn()
    all_profiles = read_sql("SELECT id, username, display_name, role, plan, plan_expiry, created_at FROM profiles", conn)
    all_txn = read_sql("SELECT * FROM transactions", conn)
    all_consult = read_sql("SELECT * FROM consult_requests", conn)
    try:
        all_fb = read_sql("SELECT * FROM feedback", conn)
    except Exception:
        all_fb = pd.DataFrame()
    conn.close()

    # แยกลูกค้าจริง (role='user') ออกจากผู้ดูแล — ห้ามนับ admin เป็นลูกค้า
    if not all_profiles.empty and "role" in all_profiles.columns:
        customers = all_profiles[all_profiles["role"].fillna("user") == "user"]
    else:
        customers = all_profiles
    # map uuid -> username (แสดงผลชื่อแทน uuid)
    uuid_to_name = {}
    if not all_profiles.empty:
        for _, r in all_profiles.iterrows():
            uuid_to_name[str(r["id"])] = r.get("username") or str(r["id"])[:8]

    def _name(u):
        return uuid_to_name.get(str(u), str(u)[:8] if u else "-")

    # ===== ตัวเลขสำคัญ (นับเฉพาะลูกค้า role='user') =====
    st.markdown("##### 📊 สถิติรวม")
    a1, a2, a3, a4 = st.columns(4)
    a1.metric("👥 ลูกค้าทั้งหมด (role=user)", f"{len(customers)} คน")
    a2.metric("📒 รายการบันทึก", f"{len(all_txn)} รายการ")
    a3.metric("🤝 คำขอปรึกษา", f"{len(all_consult)} รายการ")
    a4.metric("💬 ข้อความแจ้ง", f"{len(all_fb)} ข้อความ")

    if not all_txn.empty and "user_uuid" in all_txn.columns:
        active_users = all_txn["user_uuid"].nunique()
        st.caption(f"📈 ผู้ใช้ที่มีการบันทึกข้อมูลจริง (Active): {active_users} คน")

    st.divider()

    # ===== รายชื่อผู้ใช้ (จาก public.profiles — ไม่มี pw_hash) =====
    st.markdown("##### 👥 รายชื่อผู้ใช้ทั้งหมด (profiles)")
    if not all_profiles.empty:
        st.dataframe(all_profiles, use_container_width=True, hide_index=True)
    else:
        st.info("ยังไม่มีผู้ใช้")

    # ===== คำขอปรึกษา =====
    st.divider()
    st.markdown("##### 🤝 คำขอปรึกษาจากลูกค้า")
    if not all_consult.empty:
        st.dataframe(all_consult, use_container_width=True, hide_index=True)
    else:
        st.info("ยังไม่มีคำขอปรึกษา")

    if not all_fb.empty:
        st.divider()
        st.markdown("##### 💬 ข้อความแจ้งปัญหา/ข้อเสนอแนะ")
        st.dataframe(all_fb, use_container_width=True, hide_index=True)

    # =====================================================================
    #  💰 ระบบรายได้ — อนุมัติการชำระเงิน + Dashboard รายได้
    # =====================================================================
    st.divider()
    st.markdown("## 💰 ระบบรายได้ (Business Dashboard)")

    conn = get_conn()
    all_pay = read_sql("SELECT * FROM payments", conn)
    try:
        all_exp = read_sql("SELECT * FROM biz_expenses", conn)
    except Exception:
        all_exp = pd.DataFrame()
    conn.close()

    approved = all_pay[all_pay["status"] == "approved"] if not all_pay.empty else pd.DataFrame()
    pending = all_pay[all_pay["status"] == "pending"] if not all_pay.empty else pd.DataFrame()

    total_rev = approved["amount"].sum() if not approved.empty else 0.0
    total_exp = all_exp["amount"].sum() if not all_exp.empty else 0.0
    net_profit = total_rev - total_exp

    # MRR — เฉพาะลูกค้าที่ยังไม่หมดอายุ (ไม่รวม admin)
    mrr = 0.0
    if not customers.empty and "plan" in customers.columns:
        for _, u in customers.iterrows():
            up = u.get("plan", "free")
            if up in ("premium", "consult"):
                exp = u.get("plan_expiry")
                try:
                    if exp and datetime.fromisoformat(str(exp)).date() >= date.today():
                        mrr += PLANS[up]["price"]
                except Exception:
                    pass

    r1, r2, r3, r4 = st.columns(4)
    r1.metric("💵 รายได้รวม", f"{total_rev:,.0f} ฿")
    r2.metric("💸 ค่าใช้จ่ายกิจการ", f"{total_exp:,.0f} ฿")
    r3.metric("📊 กำไรสุทธิ", f"{net_profit:,.0f} ฿")
    r4.metric("🔄 MRR (รายได้ประจำ/เดือน)", f"{mrr:,.0f} ฿")

    # จำนวนสมาชิกแต่ละแพ็ก (เฉพาะลูกค้า role='user')
    st.markdown("##### 👥 สมาชิกแต่ละแพ็กเกจ (เฉพาะลูกค้า)")
    if not customers.empty and "plan" in customers.columns:
        plan_counts = customers["plan"].fillna("free").value_counts()
        pl1, pl2, pl3 = st.columns(3)
        pl1.metric("🆓 ฟรี", f"{plan_counts.get('free', 0)} คน")
        pl2.metric("⭐ พรีเมียม", f"{plan_counts.get('premium', 0)} คน")
        pl3.metric("👑 ที่ปรึกษา", f"{plan_counts.get('consult', 0)} คน")

    # ---------- สลิปรอตรวจสอบ ----------
    st.divider()
    st.markdown(f"##### ⏳ การชำระเงินรอตรวจสอบ ({len(pending)} รายการ)")
    if not pending.empty:
        for _, p in pending.iterrows():
            p_uuid = p.get("user_uuid")
            with st.container():
                pc1, pc2, pc3 = st.columns([2, 2, 1])
                with pc1:
                    st.markdown(f"**{_name(p_uuid)}** — {PLANS.get(p['plan'], {}).get('name', p['plan'])}")
                    st.caption(f"ยอด {p['amount']:,.0f} ฿ · {p['months']} เดือน")
                with pc2:
                    st.caption(f"อ้างอิง: {p['ref_code']}")
                    st.caption(f"{p['slip_note']}")
                with pc3:
                    if st.button("✅ อนุมัติ", key=f"appr_{p['id']}"):
                        # คำนวณวันหมดอายุ
                        exp_date = date.today()
                        m = int(p["months"])
                        y, mo = exp_date.year, exp_date.month + m
                        while mo > 12:
                            mo -= 12; y += 1
                        try:
                            new_exp = date(y, mo, exp_date.day).isoformat()
                        except ValueError:
                            new_exp = date(y, mo, 28).isoformat()
                        c = get_conn()
                        c.execute("UPDATE payments SET status='approved', approved_at=? WHERE id=?",
                                  (datetime.now().isoformat(timespec="seconds"), int(p["id"])))
                        # อัปเดตแพ็กเกจในโปรไฟล์ด้วย user_uuid (คีย์เจ้าของที่ถูกต้อง)
                        if p_uuid:
                            c.execute("UPDATE profiles SET plan=?, plan_expiry=? WHERE id=?",
                                      (p["plan"], new_exp, str(p_uuid)))
                        c.commit(); c.close()
                        get_user_plan.clear()
                        st.success(f"อนุมัติ {_name(p_uuid)} แล้ว (ถึง {new_exp})")
                        st.rerun()
                    if st.button("❌ ปฏิเสธ", key=f"rej_{p['id']}"):
                        c = get_conn()
                        c.execute("UPDATE payments SET status='rejected' WHERE id=?", (int(p["id"]),))
                        c.commit(); c.close()
                        st.rerun()
                st.divider()
    else:
        st.info("ไม่มีรายการรอตรวจสอบ")

    # ---------- แนวโน้มรายได้ ----------
    if not approved.empty:
        st.markdown("##### 📈 แนวโน้มรายได้")
        ap = approved.copy()
        ap["created_at"] = pd.to_datetime(ap["created_at"], errors="coerce")
        ap["เดือน"] = ap["created_at"].dt.to_period("M").astype(str)
        rev_by_month = ap.groupby("เดือน")["amount"].sum()
        st.bar_chart(rev_by_month)

        if len(rev_by_month) >= 2:
            avg_rev = rev_by_month.mean()
            growth = (rev_by_month.iloc[-1] - rev_by_month.iloc[0]) / max(len(rev_by_month)-1, 1)
            st.markdown("**🔮 พยากรณ์กระแสเงินสด 3 เดือนข้างหน้า**")
            f1, f2, f3 = st.columns(3)
            for i, c in enumerate([f1, f2, f3], 1):
                proj = max(0, rev_by_month.iloc[-1] + growth * i)
                c.metric(f"เดือนที่ +{i}", f"{proj:,.0f} ฿")
            st.caption(f"อิงจากค่าเฉลี่ย {avg_rev:,.0f} ฿/เดือน และแนวโน้ม {growth:+,.0f} ฿/เดือน")

    # ---------- บันทึกค่าใช้จ่ายกิจการ ----------
    st.divider()
    st.markdown("##### 💸 ค่าใช้จ่ายของกิจการ (เงินไทย)")
    with st.form("biz_exp_form", clear_on_submit=True):
        e1, e2, e3 = st.columns(3)
        with e1:
            exp_date_in = st.text_input("วันที่ (YYYY-MM-DD)", value=date.today().isoformat())
        with e2:
            exp_cat = st.selectbox("หมวด", ["ค่าเซิร์ฟเวอร์/โฮสติ้ง", "ค่าโดเมน", "ค่าการตลาด/โฆษณา",
                                            "ค่าเครื่องมือ/ซอฟต์แวร์", "ค่าจ้างงาน", "อื่นๆ"])
        with e3:
            exp_amt = st.number_input("จำนวนเงิน (บาท)", min_value=0.0, step=100.0, format="%.2f")
        exp_desc = st.text_input("รายละเอียด (ไม่บังคับ)")
        if st.form_submit_button("บันทึกค่าใช้จ่าย", use_container_width=True):
            if exp_amt > 0:
                c = get_conn()
                # biz_expenses.user_uuid เป็น NOT NULL (FK -> profiles) ใน production → ต้องระบุ UUID แอดมิน
                insert_biz_expense(c, ADMIN_UUID, exp_date_in, exp_cat, exp_desc, float(exp_amt))
                c.close()
                st.success("✅ บันทึกค่าใช้จ่ายแล้ว")
                st.rerun()
            else:
                st.error("กรุณากรอกจำนวนเงิน")

    if not all_exp.empty:
        st.dataframe(all_exp[["exp_date", "category", "description", "amount"]],
                     use_container_width=True, hide_index=True)

    # ===== จัดการผู้ใช้ =====
    st.divider()
    st.markdown("##### ⚙️ จัดการผู้ใช้")
    mg1, mg2 = st.columns(2)

    with mg1:
        st.markdown("**🔑 รีเซ็ตรหัสผ่าน**")
        # V3: ฟีเจอร์รีเซ็ตรหัสผ่านถูกปิดไว้ (ทั้งฝั่งผู้ใช้และแอดมิน) — ดูรายงาน V3
        st.info("🔧 ระบบรีเซ็ตรหัสผ่านกำลังปรับปรุง (จะทำเป็น Auth callback แยกในเฟสถัดไป)")

    with mg2:
        st.markdown("**🗑️ ล้างข้อมูลการใช้งานของผู้ใช้**")
        st.caption("ลบ 'ข้อมูลการใช้งาน' ในแอป (ธุรกรรม/กระเป๋าเงิน/สต็อก/มาสคอต/การชำระเงิน/ปรึกษา/"
                   "ฟีดแบ็ก) + คู่ออม/เป้าหมายร่วม ตาม UUID โดยใช้ตัวช่วยเดียวกับ PDPA. "
                   "ไม่ลบบัญชีเข้าสู่ระบบ (auth.users) และไม่ลบโปรไฟล์ (profiles)")
        # เลือกเป้าหมายจากโปรไฟล์ที่เชื่อถือได้เท่านั้น (role='user') — ไม่รับ UUID ที่ client ส่งเอง
        cust_opts = {}
        if not customers.empty:
            for _, r in customers.iterrows():
                cust_opts[f"{r.get('username')} ({str(r['id'])[:8]})"] = str(r["id"])
        del_label = st.selectbox("เลือกผู้ใช้", ["-"] + list(cust_opts.keys()), key="del_user_sel")
        del_uuid = cust_opts.get(del_label)
        # การ์ด: ห้ามล้างข้อมูลตัวเองผ่านเมนูจัดการลูกค้า (ให้ใช้ PDPA ของตัวเอง)
        if del_uuid and str(del_uuid) == str(ADMIN_UUID):
            st.warning("นี่คือบัญชีของคุณเอง — โปรดใช้เมนู 'ข้อมูล/PDPA' ของตัวเองแทน")
            del_uuid = None

        if st.session_state.get("confirm_del_user") and del_uuid:
            st.error(f"ยืนยันล้างข้อมูลการใช้งานของ {del_label}? (บัญชี Auth/โปรไฟล์จะยังอยู่)")
            d1, d2 = st.columns(2)
            with d1:
                if st.button("✅ ยืนยันล้างข้อมูล", key="confirm_del_yes"):
                    # ตรวจสิทธิ์แอดมิน 'สด' อีกครั้งก่อนลงมือ (กัน role ถูกเพิกถอนระหว่างเปิดหน้า)
                    if not auth_service.require_admin():
                        st.error("สิทธิ์ผู้ดูแลถูกเพิกถอน — ไม่สามารถดำเนินการได้")
                        st.session_state.confirm_del_user = False
                        st.stop()
                    c = get_conn()
                    try:
                        delete_user_data(c, del_uuid)   # ตัวช่วยเดียวกับ PDPA (atomic)
                        cleared_ok = True
                    except Exception as e:
                        cleared_ok = False
                        clear_err = str(e)[:150]
                    finally:
                        c.close()
                    st.session_state.confirm_del_user = False
                    if cleared_ok:
                        st.success(f"✅ ล้างข้อมูลการใช้งานของ {del_label} แล้ว (บัญชี/โปรไฟล์ยังอยู่)")
                    else:
                        st.error(f"❌ ล้างข้อมูลไม่สำเร็จ ข้อมูลถูกคืนสภาพเดิม ({clear_err})")
                    st.rerun()
            with d2:
                if st.button("ยกเลิก", key="confirm_del_no"):
                    st.session_state.confirm_del_user = False
                    st.rerun()
        else:
            if st.button("🗑️ ล้างข้อมูลการใช้งานของผู้ใช้นี้", key="req_del_user", disabled=(del_uuid is None)):
                st.session_state.confirm_del_user = True
                st.rerun()

    st.divider()
    if st.button("← ออกจากโหมดผู้ดูแล กลับหน้าปกติ"):
        st.session_state.is_admin = False
        st.rerun()
    st.stop()
