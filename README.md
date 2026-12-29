# Infralyze Backend API (FastAPI + Supabase)

FastAPI backend for **Infralyze**, built on top of the existing Supabase PostgreSQL database, Supabase Auth, and Supabase Storage.

---

## Key Design Guarantees

1. **Works with existing Supabase users** — All existing email/password users in `auth.users` continue logging in with their exact same credentials.
2. **Exact same UID creation logic** — Every registration (Email, Google, or Phone OTP) creates the user in Supabase `auth.users`, which generates the UUID (`auth.users.id`) and fires the existing `on_auth_user_created` trigger (`public.handle_new_user()`) to create the matching `public.profiles` row (`id = auth.users.id`, default `role = 'consumer'`).
3. **One login method per account** — A user registers with one method (`email`, `google`, or `phone`) and must sign in with that same method. Duplicate signups across methods are rejected.
4. **Last login tracking** — Every successful login is recorded in `public.login_events` (`user_id`, `method`, `user_agent`, `created_at`). Login responses and `GET /api/v1/auth/me` return both Supabase's `last_sign_in_at` and the latest `login_events` entry.
5. **No destructive database changes** — Uses your existing `auth.users`, `public.profiles`, `public.login_events`, and RLS policies as-is.
6. **Single-device login** — A user can stay signed in on only one device. A new login stores that session in `profiles.active_session_id`, signs out other refresh tokens, and rejects the previous device with `401` + `code: SESSION_REPLACED`.

---

## 1. Local Setup & Run

### Prerequisites
- Python **3.11+** (tested on Python 3.12)
- An existing Supabase project

### Install & Start
```powershell
# 1. Create and activate virtual environment (already created if using .venv)
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Copy .env.example to .env and fill in your values
copy .env.example .env

# 4. Run the FastAPI server
uvicorn app.main:app --reload --port 8000
```

Open Swagger UI at: **http://127.0.0.1:8000/docs**
Health check: **http://127.0.0.1:8000/health**

---

## 2. Required Environment Variables (`.env`)

| Variable | Required For | Where to Get It |
|---|---|---|
| `SUPABASE_URL` | All | Supabase Dashboard → **Project Settings → API → Project URL** |
| `SUPABASE_ANON_KEY` | All | Supabase Dashboard → **Project Settings → API Keys → publishable / anon key** |
| `SUPABASE_SERVICE_ROLE_KEY` | All (backend only) | Supabase Dashboard → **Project Settings → API Keys → secret / service_role key** |
| `SUPABASE_JWT_SECRET` | JWT verification (legacy HS256) | Supabase Dashboard → **Project Settings → JWT Keys** (optional if using JWKS) |
| `DATABASE_URL` | Schema inspection / SQL | Supabase Dashboard → **Project Settings → Database → Session pooler URI** |
| `SUPABASE_SMS_HOOK_SECRET` | Phone OTP | Supabase Dashboard → **Authentication → Hooks → Send SMS Hook** (`v1,whsec_...`) |
| `META_WHATSAPP_PHONE_NUMBER_ID` | Phone OTP | Meta Developers → **WhatsApp → API Setup → Phone number ID** |
| `META_WHATSAPP_WABA_ID` | Phone OTP | Meta Developers → **WhatsApp → API Setup → WhatsApp Business Account ID** |
| `META_WHATSAPP_ACCESS_TOKEN` | Phone OTP | Meta Business Manager → **System User permanent token** (`whatsapp_business_messaging`) |
| `META_WHATSAPP_OTP_TEMPLATE_NAME` | Phone OTP | Meta WhatsApp Manager → **Approved Authentication template name** |
| `META_WHATSAPP_OTP_TEMPLATE_LANG` | Phone OTP | Template language code (default `en_US`) |
| `FRONTEND_URL` | OAuth & password reset redirects | Your frontend base URL (e.g. `http://localhost:3000`) |
| `CORS_ORIGINS` | Browser requests | Comma-separated allowed frontend origins |

---

## 3. Supabase & Meta Setup Checklist

### A. Email + Password (Already Active)
- Works out of the box with your existing 16 users in `auth.users`.
- Check **Authentication → Providers → Email** to confirm whether "Confirm email" is enabled or disabled depending on your preference.

### B. Google OAuth Setup
1. In **Google Cloud Console → APIs & Services → Credentials**, create an **OAuth 2.0 Client ID** (Web application).
2. Add this Authorized Redirect URI in Google Cloud Console:
   ```text
   https://<your-project-ref>.supabase.co/auth/v1/callback
   ```
3. In **Supabase Dashboard → Authentication → Providers → Google**:
   - Enable Google.
   - Paste your Google **Client ID** and **Client Secret**.
4. In **Supabase Dashboard → Authentication → URL Configuration**:
   - Set **Site URL** to your frontend URL (e.g. `http://localhost:3000`).
   - Add your callback URL to **Redirect URLs** (e.g. `http://localhost:3000/auth/callback`).

### C. Phone OTP via Meta WhatsApp Cloud API Setup
1. **Meta Developers / Business Manager**:
   - Create a **WhatsApp Business** app and link your business phone number.
   - Create a **System User** in Meta Business Settings and generate a **permanent access token** with `whatsapp_business_messaging` permission.
   - In **WhatsApp Manager → Message Templates**, create an **Authentication** category template (one-time passcode with copy-code button) and wait for Meta approval.
   - Add `META_WHATSAPP_PHONE_NUMBER_ID`, `META_WHATSAPP_WABA_ID`, `META_WHATSAPP_ACCESS_TOKEN`, `META_WHATSAPP_OTP_TEMPLATE_NAME`, and `META_WHATSAPP_OTP_TEMPLATE_LANG` to `.env`.
2. **Supabase Dashboard**:
   - Go to **Authentication → Providers → Phone** and enable **Phone**.
   - Go to **Authentication → Hooks → Send SMS Hook**:
     - Enable the hook.
     - Set the **HTTPS URL** to your publicly reachable FastAPI endpoint:
       ```text
       https://<your-api-domain>/api/v1/auth/hooks/send-sms
       ```
       *(For local development, expose port 8000 with `ngrok http 8000` and use the ngrok HTTPS URL.)*
     - Click **Generate Secret**, copy the `v1,whsec_...` secret, and paste it into `SUPABASE_SMS_HOOK_SECRET` in `.env`.

---

## 4. API Endpoints Reference

Base prefix: `/api/v1`

### Email & Password
| Method | Endpoint | Auth | Description |
|---|---|---|---|
| `POST` | `/api/v1/auth/register/email` | Public | Register new email/password user (`first_name`, `last_name`, `mobile`, `email`, `password`). Rejects duplicates. |
| `POST` | `/api/v1/auth/login/email` | Public | Login existing or new email/password user. Records `login_events` (`method='password'`). |
| `POST` | `/api/v1/auth/password/forgot` | Public | Send Supabase password reset email. Body: `{"email":"user@example.com"}`. |
| `POST` | `/api/v1/auth/password/reset` | Recovery token | Set a new password. Body: `{"access_token":"...","new_password":"..."}`. Alias: `/api/v1/public/auth/password/reset`. |

### Password reset
1. Set `FRONTEND_URL` to the website URL (`https://infralyze.in` in production).
2. Apply the URL and recovery email settings in `supabase/config.toml` and `supabase/templates/recovery.html`.
3. The email opens `/reset-password#access_token=...&refresh_token=...&type=recovery`. The web page sends the fragment's `access_token` and the new password to `/api/v1/auth/password/reset`.
4. A successful reset signs out all existing sessions. The user then logs in with the new password.
5. An invalid, expired, or already used link returns HTTP `400` with `detail.code = INVALID_RESET_TOKEN`.

### Google OAuth
| Method | Endpoint | Auth | Description |
|---|---|---|---|
| `GET` | `/api/v1/auth/google/url` | Public | Returns Google OAuth URL (`?redirect_to=...`). |
| `POST` | `/api/v1/auth/google/callback` | Public | Exchanges PKCE `code` (or validates `access_token`), syncs profile, enforces one-method rule, records `login_events` (`method='google'`). |
| `POST` | `/api/v1/auth/google/id-token` | Public | Sign in with a Google ID token (mobile / Google One Tap). |

### Phone OTP (Meta WhatsApp Cloud API)
| Method | Endpoint | Auth | Description |
|---|---|---|---|
| `POST` | `/api/v1/auth/phone/send-otp` | Public | Sends OTP via WhatsApp (`phone` in E.164 like `+919876543210`, `mode`: `"register"` or `"login"`). |
| `POST` | `/api/v1/auth/phone/verify-otp` | Public | Verifies OTP, creates/loads session, syncs profile, records `login_events` (`method='phone_otp'`). |
| `POST` | `/api/v1/auth/hooks/send-sms` | Supabase Webhook | Called only by Supabase Auth. Verifies Standard Webhooks signature and sends OTP via Meta WhatsApp Cloud API. |

### Session, Profile & Last Login
| Method | Endpoint | Auth | Description |
|---|---|---|---|
| `POST` | `/api/v1/auth/refresh` | Public | Refresh an expired access token using `refresh_token`. Fails with `SESSION_REPLACED` if this session is no longer the active device. |
| `POST` | `/api/v1/auth/logout` | Bearer JWT | Sign out current session and clear `profiles.active_session_id`. |
| `GET` | `/api/v1/auth/me` | Bearer JWT | Returns current user's profile, `login_method`, and `last_login` (`last_sign_in_at`, `last_event_at`, `method`, `user_agent`). |
| `PATCH` | `/api/v1/auth/me` | Bearer JWT | Update `first_name`, `last_name`, `mobile`, or `avatar_path` (respects RLS & role escalation trigger). |
| `DELETE` | `/api/v1/auth/me` | Bearer JWT | Delete the logged-in account. Admin accounts cannot be deleted. Alias: `DELETE /api/v1/user/me`. |
| `GET` | `/api/v1/auth/me/login-history` | Bearer JWT | Returns `last_sign_in_at` and recent rows from `public.login_events`. |

### Delete account
1. Run **`migrations/023_delete_account_keep_payments.sql`** once in the Supabase SQL Editor.
2. Call `DELETE /api/v1/user/me` or `DELETE /api/v1/auth/me` with the user Bearer token.
3. **Admin** accounts are rejected with `403`.
4. **Maintainer / consumer / viewer** accounts are deleted:
   - Circulars, labs, tests, acceptance criteria, chapters, chapter items, plans, and change requests are reassigned to an admin.
   - Payment rows are kept, with buyer name/email/mobile snapshot. `user_id` becomes null.
   - Profile, credentials, login history, page views, quiz attempts, entitlements, feedback, and contact messages are deleted.
5. After success, the app must clear stored tokens and send the user to the login screen.

### Single-device login
1. Run **`migrations/022_single_device_session.sql`** once in the Supabase SQL Editor.
2. Any successful login (email, Google, phone OTP, or register-with-session) becomes the only active session.
3. The previous device's next API call returns HTTP `401` with:
   ```json
   {
     "detail": {
       "code": "SESSION_REPLACED",
       "message": "You were logged out because this account was signed in on another device."
     }
   }
   ```
   Response header: `X-Auth-Error: SESSION_REPLACED`.
4. Clients must clear stored tokens on that error and send the user to the login screen. Do **not** call `/auth/refresh` after `SESSION_REPLACED`.

---

## 5. Plans, Versioned Data & Razorpay Payments

### A. Database Changes (Run Once in Supabase SQL Editor)
1. Open **Supabase Dashboard → SQL Editor → New Query**.
2. Copy and run **`migrations/001_plans_payments_entitlements.sql`**.
3. Copy and run **`migrations/020_default_v1_plan.sql`**.
4. Copy and run **`migrations/023_delete_account_keep_payments.sql`** before using delete-account.
5. Copy and run **`migrations/024_plan_access_rules.sql`** so admins can put a whole section or selected rows under a plan.
6. Copy and run **`migrations/025_plans_global_access_rules.sql`**. Plans are global. Any old category-scoped plan is converted into a partial SOR access rule, then `project_category_id` is cleared.
7. What these safe, additive migrations do:
   - Adds `data_version integer NOT NULL DEFAULT 1` to `chapters`, `chapter_items`, `chapter_item_tests`, `tests`, `circulars`, `codes`, and `acceptance_criteria` (all existing rows automatically become **v1**).
   - Creates `public.plans`, `public.payments`, and `public.user_entitlements` with Row Level Security enabled.
   - Inserts the free **Default Plan** (`code = default_v1`, `unlocks_versions = [1]`) and grants it to every user so v1 APIs are available immediately. New signups receive the same plan automatically.

### B. Razorpay Setup
1. Log in to **Razorpay Dashboard** (start in **Test Mode**).
2. Go to **Account & Settings → API Keys → Generate Key** and add to `.env`:
   - `RAZORPAY_KEY_ID`
   - `RAZORPAY_KEY_SECRET`
3. Go to **Account & Settings → Webhooks → Add New Webhook**:
   - **Webhook URL:** `https://<your-api-domain>/api/v1/billing/payments/webhook`
   - **Secret:** Set a strong secret and paste it into `RAZORPAY_WEBHOOK_SECRET` in `.env`.
   - **Active Events:** Select `payment.captured`, `payment.failed`, and `refund.processed`.

### C. Billing & Plans Endpoints
| Method | Endpoint | Auth | Description |
|---|---|---|---|
| `POST` | `/api/v1/billing/admin/plans` | Admin JWT | Create a global plan (`duration_days`, `unlocks_versions`, optional `requires_version`, optional `access_rules`). Do not send `project_category_id`. SOR categories belong in `access_rules`. |
| `PATCH` | `/api/v1/billing/admin/plans/{plan_id}` | Admin JWT | Update price, duration, versions, or active status. |
| `GET` | `/api/v1/billing/admin/plans` | Admin JWT | List all plans (including inactive), with `access_rules`. |
| `GET` | `/api/v1/billing/admin/plans/{plan_id}` | Admin JWT | One plan with `access_rules`. |
| `DELETE` | `/api/v1/billing/admin/plans/{plan_id}` | Admin JWT | Delete a plan with no payment or entitlement history. Plans that were purchased must be deactivated with `PATCH` (`is_active=false`) instead. |
| `GET` | `/api/v1/billing/plans` | Optional JWT | List active plans with `access_rules`. With a token, `user_eligible` and `already_owned` are filled. A section plan stays buyable even if the user already has those versions. |
| `GET` | `/api/v1/billing/checkout-config` | Public | Returns the public Razorpay key id only. Never returns the key secret. |
| `POST` | `/api/v1/billing/payments/create-order` | Bearer JWT | Create a Razorpay order for an eligible plan/upgrade. |
| `POST` | `/api/v1/billing/payments/verify` | Bearer JWT | Verify Razorpay Checkout signature and unlock time-based access. |
| `POST` | `/api/v1/billing/payments/failed` | Bearer JWT | Record a cancelled or failed checkout. |
| `POST` | `/api/v1/billing/payments/webhook` | Razorpay Webhook | Server-to-server backup for `payment.captured`, `payment.failed`, and `refund.processed`. |
| `GET` | `/api/v1/billing/me/entitlements` | Bearer JWT | View active unlocked versions per category and expiry dates. |
| `GET` | `/api/v1/billing/me/access` | Bearer JWT | Owned plans, unlocked versions, and locked sections for the current user. |
| `GET` | `/api/v1/billing/guest/access` | Optional JWT | Guest or logged-in access snapshot. Guests keep free v1 content. |
| `GET` | `/api/v1/billing/access` | Public | Active plans and the sections or selected rows each plan unlocks. |
| `GET` | `/api/v1/billing/plans/{plan_id}/access` | Public | Access rules for one plan. |
| `GET` | `/api/v1/billing/admin/access` | Admin JWT | All plans and their section/row access rules. |
| `GET` | `/api/v1/billing/admin/access/options` | Admin JWT | Picker rows for the plan access editor. |
| `GET` | `/api/v1/billing/admin/plans/{plan_id}/access` | Admin JWT | Access rules for one plan. |
| `PUT` | `/api/v1/billing/admin/plans/{plan_id}/access` | Admin JWT | Replace a plan's section or partial-row unlocks. Send `rules: []` to clear. |
| `GET` | `/api/v1/billing/me/payments` | Bearer JWT | Current user's payment history and whether each purchased plan is active. |
| `GET` | `/api/v1/billing/admin/summary` | Admin JWT | Payment totals, revenue, and active/expired plan counts. |
| `GET` | `/api/v1/billing/admin/payments` | Admin JWT | All payments with buyer, plan, status, and whether access is active. Filter with `?status=paid`. |
| `GET` | `/api/v1/billing/admin/payments/{payment_id}` | Admin JWT | One payment with buyer, plan, and entitlement details. |
| `GET` | `/api/v1/billing/admin/entitlements` | Admin JWT | All user plan entitlements. Use `?active_only=true` for currently active plans. |
| `GET` | `/api/v1/billing/admin/users/{user_id}` | Admin JWT | One user's purchases, entitlements, and active/inactive plan status. |

App aliases: `/api/v1/user/billing/plans`, `/api/v1/user/billing/payments/create-order`, `/api/v1/user/billing/payments/verify`, `/api/v1/user/billing/me/payments`, `/api/v1/user/billing/me/entitlements`, `/api/v1/user/billing/me/access`, `/api/v1/user/billing/guest/access`, `/api/v1/user/billing/access`.

### E. Content access after a plan is bought
1. Existing checkout stays the same: create order → Razorpay → verify/webhook → entitlement.
2. Admin attaches access on create with `access_rules`, or later with `PUT /api/v1/billing/admin/plans/{plan_id}/access`.
   - Whole section: `{"section":"labs","scope":"section"}`
   - Part of a section: `{"section":"circulars","scope":"partial","resource_ids":["..."]}`
   - SOR rows can be a category, chapter, or chapter item id.
   - Plan create has no Project category field. That old field does not control access.
3. Content with `data_version` 2+ stays locked until the user owns that version. Version unlocks are global; SOR category is chosen in the plan access rules.
4. Locked rows stay in list APIs with `locked: true`, the unlocking `plans`, and protected fields removed. Opening a locked row still returns HTTP `403` with `detail.code = PLAN_REQUIRED` and the plans to buy.
5. Admin and maintainer still see every row. Guests keep free v1 content that is not attached to a plan.
6. After payment verify, the app must reload `/billing/me/access` and retry the content API.

### D. Test checkout pages
1. Start the API: `uvicorn app.main:app --reload --port 8000`
2. Log in and copy the `access_token`.
3. Open **http://127.0.0.1:8000/checkout**, paste the user token, load plans, and click **Pay with Razorpay**.
4. Use Razorpay test card `4111 1111 1111 1111`, any future expiry, and any CVV.
5. Open **http://127.0.0.1:8000/admin/billing**, paste an admin token, and review payments, revenue, and whether each plan is active.
