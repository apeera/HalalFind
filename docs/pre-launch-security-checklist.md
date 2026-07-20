# Pre-Launch Security Checklist

All the heavy security work is **done and verified live** (RLS locked down, Anthropic key
moved server-side into the `find-meal` Edge Function, community-input caps, per-user AI rate
limit, full pen-test passed — see the `security_rls_fix` memory). What's left are **dashboard
toggles and key hygiene only you can do** (none of these expose data; they harden what's already safe).

Knock these out before submitting. Each is 2–5 minutes.

---

## 1. Activate AI rate limiting (SQL — 2 min)
The rate-limit function is deployed but **fail-open** until the SQL exists (so right now there's no actual cap).
- Supabase dashboard → **SQL Editor** → open a new query.
- Paste the contents of `supabase/ai_rate_limit.sql` → **Run**.
- ✅ Verify: re-run and you should see the `check_ai_rate_limit` function exists.

## 2. Rotate the Anthropic API key (5 min)
The old key sat in past local builds — rotate it so an old copy is worthless.
1. [console.anthropic.com](https://console.anthropic.com) → **API Keys** → **Create Key** (name it `halalfind-find-meal`). Copy it.
2. In Terminal (Supabase CLI is already logged in, project `hatvtyawbbdwsswnduyd`):
   ```bash
   supabase secrets set ANTHROPIC_API_KEY=sk-ant-NEWKEY --project-ref hatvtyawbbdwsswnduyd
   ```
3. Update `scripts/.env` → set `ANTHROPIC_API_KEY=sk-ant-NEWKEY` (used by the discovery/verifier scripts).
4. Back in the Anthropic console → **delete / revoke the old key**.
- ✅ Verify: the app's "Find My Meal" still returns picks (signed-in, not guest).

## 3. Supabase Auth dashboard hardening (5 min)
Dashboard → **Authentication** → **Policies / Providers / Settings**:
- [ ] **Leaked-password protection** → ON (rejects passwords found in breach corpora).
- [ ] **Confirm email** → ON (email signups must verify before access).
- [ ] **OTP / email-link expiry** → set to **3600** seconds (1 hr) or less.
- [ ] **MFA on YOUR admin account** → Supabase **account settings** (top-right avatar → Account → Security) → enable two-factor. This protects the whole project — the single most important one here.

## 4. Restrict the Google Places API key (3 min)
Right now the key works from anywhere — lock it to your usage.
- [console.cloud.google.com](https://console.cloud.google.com) → **APIs & Services → Credentials** → click your Places key.
- **API restrictions** → "Restrict key" → select **Places API** (+ Geocoding if you use it) only.
- **Application restrictions** → for server-side scripts, restrict by **IP address** (your machine/server); for any in-app use, by **iOS bundle ID** (`com.halalapp.halalfind`).
- ✅ Verify: re-run `backfill_websites.py --apply` on a couple rows — should still resolve websites.

## 5. RevenueCat secret — ONLY after RC is wired (2 min)
Activates the server-side premium gate in `find-meal` (dormant until this is set).

> ### 🚨 DO NOT SET THIS WHILE `launchFreeMode = true`
> `hasPremium()` in `find-meal/index.ts:144` returns `true` **only while
> `REVENUECAT_SECRET_KEY` is unset**. The moment you set it, the gate goes live and
> fails closed for anyone without a RevenueCat entitlement — and in launch-free mode
> **nobody has one**, because the app never configures RevenueCat at all.
>
> Result: **every** Find My Meal call returns `402 Premium subscription required`,
> including App Review's. The app would advertise the feature as "Free during launch"
> and then refuse every request.
>
> Verified unset 2026-07-19, so the gate is correctly open today. Set this only in the
> same change that flips `SubscriptionService.launchFreeMode = false` and ships real
> products — never before.

- RevenueCat dashboard → **API Keys** → copy the **Secret key** (v2, server-side — NOT the `appl_` public key).
- ```bash
  supabase secrets set REVENUECAT_SECRET_KEY=sk_xxx --project-ref hatvtyawbbdwsswnduyd
  ```
- Skip this until Step 2B of the launch runbook (RevenueCat) is done.

---

### Final smoke test before submit
Sign in (Apple or email — **not** guest) → run **Find My Meal** → expect restaurant picks. Confirms the
Edge Function + new key + rate limit + (if set) premium gate all work end-to-end.
