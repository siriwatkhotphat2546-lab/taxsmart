"""
core/auth_service.py — ศูนย์กลางการยืนยันตัวตนด้วย Supabase Auth + โปรไฟล์ผู้ใช้

ออกแบบให้เป็นจุดเดียว (single source) สำหรับ:
  - sign_in / sign_up / sign_out ผ่าน Supabase Auth (GoTrue)
  - อ่าน UUID ของผู้ใช้ + โปรไฟล์ (public.profiles) + role + plan
  - ตรวจสิทธิ์ admin/user (role-based, ไม่ใช้ชื่อผู้ใช้)
  - แปลง username <-> uuid สำหรับฟีเจอร์คู่ (partners/shared_goals)
  - กู้รหัสผ่านด้วย Supabase Auth (ลิงก์ + ตั้งรหัสใหม่) — ไม่มี plaintext

ความปลอดภัยที่บังคับใช้ (V2):
  - Supabase client แยกต่อ session (เก็บใน st.session_state) ไม่แชร์ทั่วโลก
    เพราะ Auth client มี state ที่เปลี่ยนแปลงได้ (session/token) ห้ามใช้ร่วมกันข้ามผู้ใช้
  - ไม่เชื่อว่ามี auth_uuid ใน session แล้วแปลว่าล็อกอินอยู่ — ต้อง "ตรวจ session จริง"
    กับ Supabase (set_session/get_user) และรีเฟรช/ล้าง state เมื่อหมดอายุ/ไม่ถูกต้อง
  - UUID ที่ใช้เป็นตัวตน มาจาก token ที่ตรวจแล้ว (server-side) ไม่ใช่ค่าที่ client ส่งมา

หมายเหตุ: Supabase Data API (PostgREST) ปิดอยู่ → อ่าน profiles ผ่าน direct PG (core.db)
Secrets (อ่านชื่อเท่านั้น): SUPABASE_URL, SUPABASE_ANON_KEY,
  SUPABASE_RESET_REDIRECT_URL (ต้องมีจึงจะเปิดปุ่มรีเซ็ตรหัสผ่าน)
"""

import time

import streamlit as st

from core.db import get_conn, read_sql

_VALIDATE_TTL = 120  # วินาที — จำกัดจำนวนครั้งที่เรียกตรวจ session กับ Supabase


# ---------------------------------------------------------------------------
#  การตั้งค่า / secrets
# ---------------------------------------------------------------------------
def _get_secret(name):
    try:
        val = st.secrets.get(name, None)
    except Exception:
        val = None
    return val or None


def supabase_configured():
    return bool(_get_secret("SUPABASE_URL") and _get_secret("SUPABASE_ANON_KEY"))


def reset_enabled():
    """เปิดปุ่มรีเซ็ตรหัสผ่านเฉพาะเมื่อมี Redirect URL (ลิงก์ต้องกลับมาหน้า reset ของแอป)"""
    return bool(supabase_configured() and _get_secret("SUPABASE_RESET_REDIRECT_URL"))


# ---------------------------------------------------------------------------
#  Supabase client — แยกต่อ session (ห้ามใช้ client เดียวร่วมกันข้ามผู้ใช้)
# ---------------------------------------------------------------------------
def _create_supabase_client(url, anon):
    """factory แยกออกมาเพื่อให้ทดสอบ (mock) ได้ — lazy import กัน ImportError"""
    from supabase import create_client
    return create_client(url, anon)


def _get_client():
    """คืน Supabase client ของ 'session นี้' (สร้างครั้งเดียวต่อ session, เก็บใน session_state).
    ไม่ใช้ @st.cache_resource ระดับ global เพราะ Auth client มี state ที่ต้องแยกต่อผู้ใช้"""
    url = _get_secret("SUPABASE_URL")
    anon = _get_secret("SUPABASE_ANON_KEY")
    if not url or not anon:
        raise RuntimeError("ยังไม่ได้ตั้งค่า SUPABASE_URL / SUPABASE_ANON_KEY ใน Secrets")
    cli = st.session_state.get("_sb_client")
    if cli is None:
        cli = _create_supabase_client(url, anon)
        st.session_state["_sb_client"] = cli
    return cli


# ---------------------------------------------------------------------------
#  โปรไฟล์ (อ่านผ่าน direct PG เพราะ Data API ปิดอยู่)
# ---------------------------------------------------------------------------
_PROFILE_COLS = "id, username, display_name, role, plan, plan_expiry"


def _row_to_profile(row):
    return {
        "id": str(row["id"]),
        "username": row.get("username"),
        "display_name": row.get("display_name"),
        "role": (row.get("role") or "user"),
        "plan": (row.get("plan") or "free"),
        "plan_expiry": row.get("plan_expiry"),
    }


def get_profile_by_uuid(user_uuid):
    if not user_uuid:
        return None
    conn = get_conn()
    try:
        rows = read_sql(f"SELECT {_PROFILE_COLS} FROM profiles WHERE id=?", conn, params=(str(user_uuid),))
    except Exception:
        rows = None
    finally:
        try:
            conn.close()
        except Exception:
            pass
    if rows is None or rows.empty:
        return None
    return _row_to_profile(rows.iloc[0])


def get_profile_by_username(username):
    if not username:
        return None
    conn = get_conn()
    try:
        rows = read_sql(f"SELECT {_PROFILE_COLS} FROM profiles WHERE username=?", conn, params=(str(username).strip(),))
    except Exception:
        rows = None
    finally:
        try:
            conn.close()
        except Exception:
            pass
    if rows is None or rows.empty:
        return None
    return _row_to_profile(rows.iloc[0])


# ---------------------------------------------------------------------------
#  สถานะ session (เก็บ token เพื่อ 'ตรวจ' ตัวตนจริง — ไม่เก็บรหัสผ่าน)
# ---------------------------------------------------------------------------
def _store_session(user_id, email, access_token=None, refresh_token=None):
    st.session_state["auth_uuid"] = str(user_id)
    st.session_state["auth_email"] = email
    if access_token:
        st.session_state["auth_access_token"] = access_token
    if refresh_token:
        st.session_state["auth_refresh_token"] = refresh_token
    st.session_state.pop("auth_profile", None)
    # ทำให้รอบถัดไปถือว่าตรวจแล้ว (กันเรียก network ซ้ำทันทีหลังล็อกอิน)
    st.session_state["_auth_v_uuid"] = str(user_id)
    st.session_state["_auth_v_ts"] = time.time()


def clear_session():
    for k in ("auth_uuid", "auth_email", "auth_profile",
              "auth_access_token", "auth_refresh_token",
              "_auth_v_uuid", "_auth_v_ts"):
        st.session_state.pop(k, None)


def _revalidate():
    """ตรวจ session กับ Supabase จริง: set_session (รีเฟรชถ้าจำเป็น) + get_user.
    คืน uuid จาก token ที่ตรวจแล้ว (server-side) หรือ None (พร้อมล้าง state)"""
    at = st.session_state.get("auth_access_token")
    rt = st.session_state.get("auth_refresh_token")
    if not at or not rt:
        clear_session()
        return None
    try:
        client = _get_client()
        res = client.auth.set_session(at, rt)  # รีเฟรช access token อัตโนมัติถ้าหมดอายุ
        sess = getattr(res, "session", None)
        user = getattr(res, "user", None)
        if sess is not None:
            if getattr(sess, "access_token", None):
                st.session_state["auth_access_token"] = sess.access_token
            if getattr(sess, "refresh_token", None):
                st.session_state["auth_refresh_token"] = sess.refresh_token
        if user is None:
            gu = client.auth.get_user()
            user = getattr(gu, "user", None)
        if user is not None and getattr(user, "id", None):
            st.session_state["auth_uuid"] = str(user.id)
            return str(user.id)
    except Exception:
        pass
    clear_session()
    return None


def _validated_uuid():
    """คืน uuid ที่ 'ตรวจแล้ว' — cache ผลไว้ชั่วคราว (TTL) เพื่อลดการเรียก network"""
    now = time.time()
    cached = st.session_state.get("_auth_v_uuid")
    ts = st.session_state.get("_auth_v_ts", 0)
    if cached and (now - ts) < _VALIDATE_TTL:
        return cached
    uid = _revalidate()
    if uid:
        st.session_state["_auth_v_uuid"] = uid
        st.session_state["_auth_v_ts"] = now
    return uid


def get_current_user_uuid():
    """UUID ของผู้ใช้ที่ 'ตรวจ session แล้ว' หรือ None (ไม่เชื่อ auth_uuid เพียงลำพัง)"""
    return _validated_uuid()


def is_authenticated():
    return get_current_user_uuid() is not None


def get_current_profile(force_refresh=False):
    """โปรไฟล์ผู้ใช้ปัจจุบัน (จาก UUID ที่ผ่านการตรวจ session แล้ว).
    force_refresh=True → อ่านสด ๆ จาก PostgreSQL เสมอ และ 'fail closed':
    ถ้าอ่านไม่สำเร็จ/ไม่พบโปรไฟล์ จะทิ้ง cache เดิมและคืน None (ไม่ใช้ role เก่าที่ค้างอยู่)."""
    uid = get_current_user_uuid()
    if not uid:
        st.session_state.pop("auth_profile", None)
        return None
    if not force_refresh and st.session_state.get("auth_profile"):
        return st.session_state["auth_profile"]
    prof = get_profile_by_uuid(uid)  # อ่านสดจาก DB (คืน None ถ้า error/ไม่พบ)
    if prof:
        st.session_state["auth_profile"] = prof
        return prof
    # refresh ล้มเหลว → fail closed: ห้ามใช้ค่าที่ cache ไว้
    st.session_state.pop("auth_profile", None)
    return None


def is_admin():
    """สิทธิ์แอดมิน = role=='admin' โดยอ่านโปรไฟล์ 'สด' จาก DB เสมอ (ไม่เชื่อ role ที่ค้างใน session).
    ถ้าโปรไฟล์ถูกเปลี่ยนจาก admin→user ใน DB สิทธิ์จะหายทันทีโดยไม่ต้อง logout."""
    prof = get_current_profile(force_refresh=True)
    return bool(prof and prof.get("role") == "admin")


def require_auth():
    return is_authenticated()


def require_admin():
    """อนุญาตเฉพาะเมื่อ session ผ่านการตรวจ 'และ' role='admin' จากการอ่าน DB สด ๆ.
    fail closed: อ่านโปรไฟล์ไม่ได้ = ปฏิเสธ."""
    return is_authenticated() and is_admin()


def current_plan():
    prof = get_current_profile()
    return (prof or {}).get("plan", "free")


# ---------------------------------------------------------------------------
#  การยืนยันตัวตน
# ---------------------------------------------------------------------------
def _extract_tokens(session_obj):
    at = getattr(session_obj, "access_token", None) if session_obj is not None else None
    rt = getattr(session_obj, "refresh_token", None) if session_obj is not None else None
    return at, rt


def sign_in(email, password):
    email = (email or "").strip()
    if not email or not password:
        return False, "กรอกอีเมลและรหัสผ่านก่อน"
    if not supabase_configured():
        return False, "ระบบยืนยันตัวตนยังไม่ถูกตั้งค่า (ต้องมี SUPABASE_URL / SUPABASE_ANON_KEY)"
    try:
        client = _get_client()
        res = client.auth.sign_in_with_password({"email": email, "password": password})
        user = getattr(res, "user", None)
        session = getattr(res, "session", None)
        if not user or not getattr(user, "id", None):
            return False, "อีเมลหรือรหัสผ่านไม่ถูกต้อง"
        at, rt = _extract_tokens(session)
        _store_session(user.id, email, at, rt)
        get_current_profile(force_refresh=True)
        return True, "เข้าสู่ระบบสำเร็จ"
    except Exception as e:
        return False, f"เข้าสู่ระบบไม่สำเร็จ: {str(e)[:120]}"


def sign_up(email, password, username, display_name=None):
    email = (email or "").strip()
    username = (username or "").strip()
    if not email or not password or not username:
        return False, "กรอกอีเมล ชื่อผู้ใช้ และรหัสผ่านให้ครบ"
    if len(password) < 8:
        return False, "รหัสผ่านต้องยาวอย่างน้อย 8 ตัวอักษร"
    if not supabase_configured():
        return False, "ระบบยืนยันตัวตนยังไม่ถูกตั้งค่า (ต้องมี SUPABASE_URL / SUPABASE_ANON_KEY)"
    try:
        client = _get_client()
        res = client.auth.sign_up({
            "email": email,
            "password": password,
            "options": {"data": {"username": username, "display_name": display_name or username}},
        })
        user = getattr(res, "user", None)
        session = getattr(res, "session", None)
        if not user:
            return False, "สมัครไม่สำเร็จ (อีเมลอาจถูกใช้แล้ว)"
        if session and getattr(user, "id", None):
            at, rt = _extract_tokens(session)
            _store_session(user.id, email, at, rt)
            get_current_profile(force_refresh=True)
            return True, "สมัครสมาชิกและเข้าสู่ระบบสำเร็จ"
        return True, "สมัครสำเร็จ! กรุณายืนยันอีเมลก่อนเข้าสู่ระบบ (ตรวจกล่องจดหมาย/สแปม)"
    except Exception as e:
        return False, f"สมัครไม่สำเร็จ: {str(e)[:120]}"


def sign_out():
    try:
        if supabase_configured() and st.session_state.get("_sb_client") is not None:
            _get_client().auth.sign_out()
    except Exception:
        pass
    clear_session()
    return True


# ---------------------------------------------------------------------------
#  กู้รหัสผ่าน — ปิดใช้งานชั่วคราวใน V3
#
#  เหตุผล: การทำ PKCE recovery ให้ถูกต้องข้าม browser session/tab ใน Streamlit
#  ยังไม่เสถียร (verifier lifecycle). เพื่อความปลอดภัย V3 จึง "ปิด" การรีเซ็ตรหัสผ่าน
#  สาธารณะทั้งหมด:
#    - ไม่ส่งอีเมล recovery จากแอป
#    - ไม่รับ recovery code เป็นเส้นทางรีเซ็ต
#    - ไม่เรียก exchange_code_for_session
#  การรีเซ็ตรหัสผ่านแบบ plaintext เดิมยังคงถูกปิดถาวร (core/auth.py)
#  งานที่เหลือ: ทำเป็น Auth callback/API แยกในเฟสถัดไป (ดูรายงาน V3)
# ---------------------------------------------------------------------------
_RESET_DISABLED_MSG = "ระบบรีเซ็ตรหัสผ่านกำลังปรับปรุง กรุณาติดต่อผู้ดูแลระบบ"


def reset_available():
    """V3: ฟีเจอร์รีเซ็ตรหัสผ่านสาธารณะถูกปิดไว้เสมอ"""
    return False


def send_password_reset(email):
    """DISABLED (V3) — ไม่ส่งอีเมล recovery จากแอปสาธารณะ. ไม่มี plaintext."""
    return False, _RESET_DISABLED_MSG


def has_recovery_code():
    """DISABLED (V3) — ไม่รับ recovery code เป็นเส้นทางรีเซ็ตในเฟสนี้ (คืน False เสมอ)"""
    return False


def complete_password_reset(new_password=None):
    """DISABLED (V3) — ไม่ทำ flow ตั้งรหัสผ่านใหม่/แลก code ในเฟสนี้"""
    return False, _RESET_DISABLED_MSG
