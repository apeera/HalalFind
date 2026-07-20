# App Privacy "Nutrition Labels" — App Store Connect answers

Fill these in App Store Connect → App Privacy. Answers reflect what the app
ACTUALLY does (Supabase auth/favorites/submissions, find-meal Edge Function,
CoreLocation). Update if features change — a mismatch between labels and
behavior is an App Review rejection risk.

> **⚠️ v1 LAUNCH MODE (2026-07-17): subscriptions are DEFERRED** —
> `SubscriptionService.launchFreeMode = true` means RevenueCat is never
> configured and no purchases are possible. Therefore **Purchase History is
> NOT collected in v1 — remove it from the published labels** (4 types remain:
> Precise Location, Email, User ID, Other User Content). Re-add Purchase
> History when Premium ships and launchFreeMode is flipped off.

## Top-level question: "Do you or your third-party partners collect data from this app?"
**YES** (auth, favorites, submissions, purchases).

## Tracking (ATT)
**We do NOT track.** No data is linked with third-party data for advertising,
no data brokers, no cross-app tracking. → Answer **No** to tracking; the app
must never show an ATT prompt (there's nothing to track).

---

## Data types collected

### 1. Precise Location
- **Collected:** Yes (map + nearby sorting; coordinates sent to the
  `restaurants_near` RPC transiently — never stored against the user).
- **Linked to identity:** **No**
- **Used for tracking:** No
- **Purpose:** App Functionality

### 2. Email Address
- **Collected:** Yes (email sign-up; Apple Sign In may relay-hide it).
- **Linked to identity:** **Yes** (it IS the account)
- **Used for tracking:** No
- **Purpose:** App Functionality (account management)

### 3. User ID
- **Collected:** Yes (Supabase auth UID; RevenueCat app-user id).
- **Linked to identity:** **Yes**
- **Used for tracking:** No
- **Purpose:** App Functionality

### 4. Other User Content
- **Collected:** Yes — community submissions (restaurant tips), reports of
  incorrect info, and Find-My-Meal query text (processed server-side, capped,
  not used to train anything).
- **Linked to identity:** **Yes** (submissions/reports carry the user id for
  rate-limiting/abuse control; favorites are per-user rows)
- **Used for tracking:** No
- **Purpose:** App Functionality

### 5. Purchase History
- **Collected:** Yes (subscription status via RevenueCat + App Store).
- **Linked to identity:** **Yes** (entitlement is per-account)
- **Used for tracking:** No
- **Purpose:** App Functionality

### NOT collected (answer No to everything else)
Contacts, photos/videos, audio, health, financial info beyond purchases,
browsing history, search history outside the app, diagnostics/crash data
(no crash SDK integrated), advertising data, sensitive info.

---

## Third parties on the wire (for your own reference, not a form field)
- **Supabase** (processor): auth, DB rows above, Edge Functions.
- **RevenueCat** (processor): purchases + app-user id.
- **Apple**: Sign in with Apple, StoreKit.
- **Anthropic** (processor, server-side only): receives the Find-My-Meal query
  text + candidate restaurant rows from OUR Edge Function; never sees user
  identity (no email/uid forwarded). Covered under "Other User Content".

## Account deletion (Guideline 5.1.1(v)) — already satisfied
In-app Profile → Delete Account calls the `delete-account` Edge Function
(server-side, JWT-verified). Mention in Review Notes if asked.

## Review Notes — CURRENT (paste into App Review Information → Notes)

> Updated 2026-07-19 after two changes: Find My Meal now requires sign-in
> (its Edge Function rejects anonymous callers by design), and email/password
> sign-in is compiled out of Release builds — **Sign in with Apple is the only
> sign-in method a reviewer will see.** No demo credentials can be supplied;
> the reviewer signs in with their own Apple ID, which is supported and
> expected. Leave "Sign-in required" UNCHECKED: all content is browsable
> without an account.

```
No demo account is needed. All restaurant content - the map, list, filters,
halal statuses, and every restaurant detail page - is fully browsable without
signing in. Choose "Continue as Guest" on first launch.

A free account is required for three optional features: saving favorites,
submitting a restaurant tip, and the AI "Find My Meal" search. Sign in with
Apple is the only sign-in method; a reviewer can use their own Apple ID.
Find My Meal requires an account because each search calls our server-side
AI endpoint, which is rate-limited per user to prevent abuse.

Find My Meal is free during launch. This version contains no in-app purchases
and no subscriptions.

Location is used only to sort and center nearby restaurants; it is never
stored against a user account.

Account deletion is available in-app at Profile > Delete Account.
```
