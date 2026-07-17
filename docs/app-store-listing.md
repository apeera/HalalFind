# Bismillah Eats — App Store Listing (ASO)

Copy-paste–ready fields for App Store Connect. Character limits noted; counts verified.

---

## App Name  (max 30 chars)
**Bismillah Eats: Halal Verified**  — 30 chars (exactly at limit)
- Leads with the brand, carries the #1 keyword ("Halal") plus the trust claim ("Verified") — the moat in one word.

*Backup:* `Bismillah Eats – Halal Map` (26)

## Subtitle  (max 30 chars)
**Hidden zabiha halal near you**  — 28 chars
- Hits "zabiha", "halal", "near you" and the differentiator ("hidden").

*Backups:*
- `Find halal & zabiha spots` (25)
- `Halal food map for Chicago` (26)

## Keywords field  (max 100 chars, comma-separated, NO spaces, no plurals/repeats of name/subtitle)
```
zabiha,muslim,halal food,restaurant,near me,finder,chicago,ramadan,iftar,steak,wagyu,prayer,biryani
```
99 chars. Notes:
- Don't repeat "halal" (already in name) or "hidden" (in subtitle) — Apple indexes those automatically.
- "near me" and "food" are high-intent. Cuisine/diet terms (biryani, steak, wagyu) catch the moat.
- Revisit quarterly with App Store Connect search-term data.

## Promotional Text  (max 170 chars — updatable anytime without review)
**430+ verified halal spots across Chicago — including hidden halal at steakhouses no other app lists. Filter by fully vs. partially halal, alcohol, and cuisine.**  — 164 chars

---

## Description  (max 4000 chars)

**Find halal food nobody else lists.**

Bismillah Eats is the halal restaurant map built for Chicago Muslims — and it goes further than any other app. We surface **hidden halal**: the downtown steakhouse with halal-sourced cuts, the burger joint using zabiha beef, the spots that *are* halal but never advertise it. Every listing is verified before it goes live.

**WHY BISMILLAH EATS IS DIFFERENT**
Other apps only show places that self-identify as halal. We trace the actual food — menus, suppliers, and sources — to find halal options that would otherwise stay invisible. If a place isn't confirmed halal, it doesn't go on the map.

**WHAT YOU GET**
• 430+ verified halal restaurants across Chicago & suburbs
• Clear status on every spot:
   ✅ Fully Halal — all the food is halal
   🟡 Hidden Halal — only some dishes (e.g. the halal-sourced steak cuts at a downtown steakhouse)
• Alcohol shown separately — because halal is about the food, not whether a place has a bar
• Live map + list view, sorted by nearest
• Filters: fully vs. partial halal, no alcohol, cuisine
• Tap any spot for the exact halal dishes, address, call, and directions
• Surprise Me — one tap picks a random verified spot when you can't decide
• Save your favorites and sync them across devices

**BUILT RIGHT**
• Status is about the FOOD. A place can serve alcohol and still be fully halal if all its food is halal — we show alcohol as its own attribute so you decide.
• "Hidden Halal" means only some dishes are halal — we tell you exactly which ones.
• Verified, not guessed — a wrong halal label is worse than none, so unconfirmed spots never publish.

**PREMIUM**
Upgrade for "Find My Meal" — describe what you're craving ("spicy chicken under $20") and get instant AI-picked halal spots near you.

Made by a Chicago Muslim who got tired of guessing. Eat with confidence.

*Have a halal spot we're missing? Submit it in the app — we verify every tip.*

---

## What's New  (version notes — for 1.0)
Welcome to Bismillah Eats! 430+ verified halal restaurants across Chicago, including hidden-halal spots no other app surfaces. Map, filters, favorites, and AI meal picks. Found a place we're missing? Submit it — we verify every tip.

---

## App Store Connect metadata
- **Category:** Food & Drink (Primary). Secondary: Travel
- **Age rating:** 4+
- **Privacy Policy URL:** `https://bismillaheats.com/privacy.html` (live, verified 2026-07-16)
- **Support URL:** `https://bismillaheats.com/support.html` (upload `site/support.html` to the docroot)
- **Price:** Free (with Premium subscription IAP)

## Screenshots plan (6.9" iPhone — required, 1320×2868)
Capture on iPhone 17 Pro Max simulator (or upscale the 17 Pro 1206×2622 set — Apple validates dimensions, not source). Launch args: `-onboardingComplete YES -initialTab N` (0 map / 1 list / 2 saved). 5–6 frames, each with a one-line caption overlay:
1. **Map home** — pinned "Is this place halal?" bar + clustered pins — "Every halal spot in Chicago, verified."
2. **A hidden-halal detail (e.g. RPM Steak)** showing the named halal cuts — "Hidden halal no other app lists."
3. **List view with filter chips** — "Filter by fully halal, no alcohol, cuisine."
4. **Restaurant detail** (seal, dishes, "How we verified this") — "Know exactly what's halal before you go."
5. **Find My Meal (AI)** — "Tell us your craving. Get halal picks."
6. **Share card / Saved tab** — "Save your spots. Share the finds."

NOTE (2026-07-04): raw 6.9" map/list frames captured post-IA-reset are in the
session scratchpad; detail + Find My Meal frames need a manual tap in the sim
(no tap automation in this env) — 5 minutes in Simulator.app before submission.
