# Cuisine-targeted push notifications — v1.2 design (Fable, 2026-09-09)

Goal: "New Pakistani halal spot near you" the moment a listing is published.
This is the retention/dominance loop from the roadmap — it monetizes the
freshness moat directly and later pairs with Premium early-access.

DO NOT BUILD until weekly actives > ~100 (nobody to notify) and 1.0.1 is live.

## Architecture (smallest honest version)

### Data (Supabase)
```sql
-- device push tokens; a user may have several devices
create table device_tokens (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  token text not null unique,          -- APNs device token (hex)
  platform text not null default 'ios',
  updated_at timestamptz default now()
);
-- notification preferences; one row per user
create table notification_prefs (
  user_id uuid primary key references auth.users(id) on delete cascade,
  enabled boolean not null default true,
  cuisines text[] default '{}',        -- empty = all cuisines
  max_miles numeric,                   -- null = citywide
  home_lat double precision, home_lng double precision  -- optional, user-set neighborhood
);
-- RLS: users manage only their own rows (same pattern as user_favorites)
```
Notes: tokens are PII-adjacent — service-role only for reads; users can
insert/update/delete their own. Never expose tokens through any view/API.

### Send pipeline (Edge Function `notify-new-spot`)
1. Trigger: AFTER UPDATE on restaurants when halal_status transitions
   unverified → fully/partial (i.e. PUBLICATION, not insert) via pg_net call
   or a scheduled sweep (simpler v1: cron every 30 min over newly-published).
   The sweep avoids trigger-in-transaction latency and batches naturally.
2. Match: prefs where enabled AND (cuisines = '{}' OR new.cuisine = any(cuisines))
   AND (max_miles is null OR distance(home, restaurant) <= max_miles).
3. Send: APNs HTTP/2 with .p8 token auth (key id + team id NK4BNT76C5 —
   founder creates the APNs key in the developer portal, store p8 contents as
   Supabase secret APNS_KEY, plus APNS_KEY_ID). JWT cached ~50 min.
4. Payload: title "New halal spot: <name>" body "<cuisine> · <neighborhood> —
   verified <fully/partial> halal" + deep link (custom URL scheme
   bismillaheats://restaurant/<id> — scheme must be added to the app).
5. Hygiene: delete tokens on APNs 410 Unregistered; cap 1 notification per
   user per day (store last_notified_at on prefs); never notify about a
   listing older than 7 days.

### Client (iOS)
1. **Permission flow — apply the 5.1.1(iv) lesson exactly:** ask only in
   context (after the user favorites something or opts in via Profile →
   Notifications), pre-prompt screen explains what they'll get, single
   "Continue" button, the iOS dialog is the only decision point. NEVER at
   first launch.
2. Registration: UNUserNotificationCenter auth → registerForRemoteNotifications
   → upsert token to device_tokens (signed-in users only; guests see the
   sign-in prompt first — token without user_id is useless to us).
3. Prefs UI in Profile: master toggle, cuisine multi-select (from
   Restaurant.cuisineTypes(in:) — live values), optional "near my area".
4. Deep link handling: onOpenURL → navigate to the restaurant detail.

### Compliance
- App Privacy labels: add Identifiers → Device ID? No — APNs token used solely
  for delivering push is exempt from the label per Apple's guidance, but
  user_id linkage means declare under "Identifiers/User ID" ALREADY declared.
  Verify against current guidance at build time.
- Privacy policy: add a push section (bismillaheats.com/privacy.html).
- The "notify me" toggle ships ONLY together with the working send pipeline
  (roadmap rule: never promise pushes you can't send).

### Premium hook (later, do not build now)
`published_at` vs `visible_to_free_at` + tier check in the sweep = Pro members
get the push immediately, free tier when the listing unlocks. Zero schema
change needed beyond a timestamp.

## Build plan (for the Opus builder, when gated-in)
1. SQL migration + RLS (review in dry-run against a branch DB first)
2. Edge Function `notify-new-spot` (sweep mode) + APNS secret wiring + tests
   with APNs sandbox
3. iOS: registration + prefs UI + deep link + pre-prompt screen
4. End-to-end on TestFlight with sandbox APNs before any store submission
Estimated: 2–3 builder-days. Founder inputs needed: APNs .p8 key (portal),
privacy policy paragraph approval.
