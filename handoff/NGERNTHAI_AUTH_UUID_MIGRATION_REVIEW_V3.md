# NGERNTHAI — AUTH + UUID MIGRATION — CORRECTIVE REVIEW V3

> **Small corrective patch on top of the V2 working tree. Code-only.**
> No deployment · no push · no production SQL · no production secret changes · no production RLS changes ·
> Data API stays disabled · legacy columns retained · no `service_role` in code.

| | |
|---|---|
| Repository | `/home/user/taxsmart` |
| Branch | `claude/ngern-thai-phase-2-3-yuefev` |
| Base/starting commit | `d029437` |
| **V2 state present?** | **YES** — verified before editing: per-session Supabase client (`_sb_client`), token validation (`_revalidate`/`set_session`), `delete_user_data`, `insert_biz_expense`, `_verify_pg_schema` (no runtime DDL), `admin.render(ADMIN_UUID, ADMIN_NAME)`, `canonical_income_code`, disabled legacy reset, V2 report — all present; 8 V2 test files present. |
| Verification | streamlit 1.61.1 / pandas 3.0.5 (local, ephemeral); `supabase` lazy-imported |
| Tests | **59 passed / 0 failed** · syntax OK · imports OK · headless boot OK |

---

## Files changed in V3

| File | Change |
|---|---|
| `core/auth_service.py` | **B1:** disabled password reset — `send_password_reset`/`complete_password_reset` are inert (no email, no `exchange_code_for_session`), `has_recovery_code()`→False, added `reset_available()`→False. **B2:** `get_current_profile(force_refresh=…)` fails closed (drops stale cache on refresh failure); `is_admin()` now forces a **fresh DB** role read; `require_admin()` uses it. |
| `app.py` | **B1:** removed the recovery-code reset page; Forgot-Password tab is a **disabled** control with the required Thai message. **B2:** `IS_ADMIN_USER = auth_service.is_admin()` (fresh, not cached). |
| `core/data_access.py` | **B3:** `delete_user_data` is now **atomic** — one transaction, no `try/except pass` on delete steps; on any failure it `rollback()`s and re-raises. |
| `core/db.py` | **B3:** added `rollback()` to `_PGConnWrapper` so the atomic delete works on Postgres too. |
| `tabs/settings.py` | **B3:** PDPA delete wrapped so success is shown **only after commit**; on failure shows an error and states data was preserved. |
| `tabs/admin.py` | **B4:** admin "clear user data" now calls the shared `delete_user_data(...)` (removed the manual per-table loop); re-checks `require_admin()` before acting; self-delete guard; accurate wording ("ล้างข้อมูลการใช้งาน", not "delete account"); the admin password-reset tool is disabled (B1). |
| `tests/` | updated `test_auth_service.py` (renamed param), `test_auth_session.py` (reset-disabled V3); **new** `test_v3_admin_role.py`, `test_v3_atomic_delete.py`, `test_v3_admin_delete_shared.py`. |

---

## Blocker 1 — Password reset / PKCE → **disabled** ✅
- No PKCE attempt. `send_password_reset` returns a disabled message and **calls no Supabase client** (test
  asserts zero client calls). `has_recovery_code()` returns **False** even when `?code=` is present, so the
  recovery route is not accepted. `complete_password_reset` is inert. The recovery page was **removed** from
  `app.py`. The Forgot-Password UI is a disabled control showing *"ระบบรีเซ็ตรหัสผ่านกำลังปรับปรุง กรุณาติดต่อ
  ผู้ดูแลระบบ"*. `SUPABASE_RESET_REDIRECT_URL` is **not required** at runtime. Legacy plaintext reset remains
  permanently disabled (`core/auth.py`).
- **Future:** implement reset as a proper Auth callback/API (server-side PKCE verifier or an authenticated
  update-password page) in a later phase.
- **Tests:** `test_auth_session.TestResetDisabledV3` (5) + `test_legacy_reset.py` (still passing).

## Blocker 2 — Admin role cache / revocation → **fresh, fail-closed** ✅
- `is_admin()` reads the profile **fresh from PostgreSQL every call** (`get_current_profile(force_refresh=True)`)
  using the **validated** session UUID; `require_admin()` = validated-session **and** fresh `role=='admin'`.
  On any refresh failure/missing profile it **fails closed** (drops the cached profile, denies). Admin nav
  visibility (`IS_ADMIN_USER`) also uses the fresh `is_admin()`. So an `admin → user` change in the DB removes
  access on the next interaction **without logout**.
- Never trusts username, query params, form fields, or a stale `session_state` role.
- **Tests:** `test_v3_admin_role.py` — admin allowed; revocation without logout → denied; profile-refresh
  error → denied + cache cleared; normal user denied; role≠plan; unauthenticated denied.

## Blocker 3 — PDPA deletion atomic ✅
- `delete_user_data` builds all statements and runs them in **one transaction**: all succeed → `commit`; any
  fails → `rollback()` **everything** and **re-raise** (no swallowed exceptions in the delete steps). Approved
  V2 semantics preserved (owned tables: transactions/wallets/inventory/mascot/payments/consult_requests/
  feedback; partners relationships removed; owned shared_goals deleted; partner-only goals detached with
  `partner_uuid=NULL`). Does not touch `biz_expenses`, `auth.users`, or `public.profiles`; no `service_role`.
- The PDPA UI shows success **only after commit**; on failure it shows an error and states the data is intact.
- **Tests:** `test_v3_atomic_delete.py` — success commits; a forced mid-operation failure rolls back with **no
  partial deletion surviving** and the exception propagates; source has no `pass`, has `rollback`+`raise`.

## Blocker 4 — Admin deletion uses the same authoritative helper ✅
- The admin "clear user data" path now calls **`delete_user_data(conn, target_uuid)`** (the same helper as
  self-service PDPA) — the manual per-table loop is removed, so the two paths cannot drift. Target UUID comes
  only from trusted `profiles` (role='user') listing, never a client-supplied value. It re-checks
  **`require_admin()`** (fresh) immediately before deleting, and guards against an admin clearing their **own**
  data through the customer-management action. Wording is accurate ("ล้างข้อมูลการใช้งาน") and states the Auth
  account/profile are **not** deleted.
- **Tests:** `test_v3_admin_delete_shared.py` — admin calls the shared helper; no manual loop; `require_admin`
  re-check present; self-guard present; wording correct; and the helper leaves `profiles` intact while clearing
  usage data (wallets/partners/shared_goals covered via the shared helper + `test_pdpa_delete.py`).

---

## V2 preserved (no regression)
Per-session Supabase client · validated access/refresh tokens · invalid session clears identity · UUID
authoritative ownership · `user_uuid` CRUD · `owner_uuid`/`partner_uuid` · role-based admin · role≠plan · admin
excluded from customer counts · `biz_expenses` insert includes admin UUID · no runtime Postgres CREATE/ALTER ·
SQLite dev schema · canonical `income_type` fix · parameterized SQL · legacy columns retained · no
`service_role` · Data API disabled · production RLS untouched · no production DB writes in tests. (All V1/V2
suites still pass within the 59.)

---

## Risky-pattern audit (as required)

**`exchange_code_for_session`** — only 1 match: inside a **comment** in `auth_service.py` documenting that it
is *not* called. No active call. ✅
**`reset_password_for_email` / active reset email** — no matches (removed). ✅
**Manual admin deletion loop (`for _tbl in`)** — no matches (removed; admin uses the shared helper). ✅
**Username-based admin authorization / `ADMIN_USERS` / role-from-`session_state`** — no matches. Admin authz is
`role=='admin'` from a fresh DB read only. ✅
**`except Exception: pass`** — 7 matches remain, **none in deletion steps**, all error-path/fail-closed:
- `auth_service.py` ×2 (`get_profile_by_*` `finally: conn.close()`) — best-effort connection close.
- `auth_service.py` `_revalidate` — swallow-then-**fail-closed** (`clear_session()` + return None = deny).
- `auth_service.py` `sign_out` — best-effort GoTrue sign-out.
- `core/plans.py` — plan-expiry date parse (benign default).
- `core/db.py` — **SQLite dev-only** `ADD COLUMN` (column-exists) — never runs on Postgres.
- `tabs/admin.py` — MRR date parse (benign default).
`delete_user_data` itself contains **no** `except: pass` (test-enforced).

---

## Known remaining risks
- Password reset is **unavailable** until the future Auth-callback/API phase (by design).
- Fresh admin-role checks add a small DB read per admin-area render (bounded; acceptable for security).
- Session validation still does a Supabase round-trip up to every ~120s per session (TTL-bounded).
- Interim tenant isolation remains app-layer (`user_uuid` filters) until RLS is enabled.
- `handle_new_user()` trigger contract + email-confirmation policy must be verified in staging.

## Remaining staging configuration (owner)
- Secrets (names only): `SUPABASE_URL`, `SUPABASE_ANON_KEY`, existing `DB_CONNECTION`,
  `GMAIL_USER`/`GMAIL_APP_PASSWORD`. `SUPABASE_RESET_REDIRECT_URL` is **not** needed in V3.
- Verify email/password auth + `handle_new_user()` mapping in staging.

## Remaining RLS / least-privilege work (future phase)
Enable RLS after this code is validated in staging; move the app to a **non-superuser, non-BYPASSRLS** role with
a per-request identity (Supabase Auth `auth.uid()` via PostgREST, or a `SET LOCAL` GUC), and apply schema
changes via a **separate migration step** (runtime DDL already removed).

## Rollback
Code-only, reversible: `git checkout d029437 -- app.py core/ tabs/ requirements.txt`, remove
`core/auth_service.py`, `core/data_access.py`, `tests/`. No production DB object changed. Delete local
`taxsmart.db` to reset dev.

## Production safety statement
**No deployment. No push. No production SQL. No production secret changes. No production RLS changes. No
production Supabase schema/data modified. Legacy columns retained. Verification used local SQLite/mocks only.**

---

**SAFE TO REVIEW — NOT DEPLOYED**
