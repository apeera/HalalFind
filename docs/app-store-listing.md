# Bismillah Eats — App Store Listing (ASO)

> ⚠️ 2026-09-08: counts corrected to **390+** after the phantom/duplicate purge (live: 395 published). Update the ASC description with 1.0.1.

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
muslim,food,restaurant,chicago,me,steak,burger,biryani,shawarma,kebab,finder,pakistani,indian,map
```
97 chars, 14 terms — keyword-council verdict 2026-07-17 (4 seats: ASO mechanics / user search behavior / competitive gaps / rules & risk). Notes:
- Name indexes bismillah/eats/halal/verified; subtitle indexes hidden/zabiha/near/you — NEVER repeat any of these in the field (pure waste; old draft wasted ~20 chars on zabiha/near/halal dupes).
- `me` completes "near me" with the subtitle's "near" — the dominant real query shape ("halal food near me").
- `steak`+`burger` = the hidden-halal moat in keyword form ("halal steak chicago") — no competitor indexes them; winnable at #1 from day one.
- **`zabihah` (-h spelling) REJECTED 3-1 on chairman's ruling:** it's the incumbent's brand (Zabihah.com); trademark-complaint downside + we plan to pitch Zabihah for a data partnership — don't brand-conquest a hoped-for partner.
- **Seasonal rotation play:** ~3 weeks before each Ramadan (~Jan 2027), ship a metadata update swapping `map,finder` → `ramadan,iftar`; revert after Eid. Keywords are editable per release; incumbents never bother.
- Dropped: wagyu (zero volume), prayer/islamic/mosque (wrong intent + App Review relevance risk), ramadan/iftar (dead volume until ~Feb 2027 — see rotation).
- Revisit quarterly with App Store Connect search-term data.

## Promotional Text  (max 170 chars — updatable anytime without review)
390+ verified halal spots across Chicago - including hidden halal at steakhouses no other app lists. Filter by fully vs. partially halal, alcohol, and cuisine.  (162 chars)

---

## Description  (max 4000 chars — PLAIN TEXT below, paste verbatim; no markdown, plain dashes per brand voice)

Find halal food nobody else lists.

Bismillah Eats is a halal restaurant map built for Chicago Muslims. We go looking for hidden halal: the downtown steakhouse with halal-sourced cuts, the burger spot using zabiha beef, the places that are halal but never advertise it. No other app lists these.

Other apps only show restaurants that call themselves halal. We trace the actual food - menus, suppliers, sources - and confirm each status before a spot gets marked halal. If we can't confirm a place, we don't mark it halal. It stays labeled unverified until we can, because a wrong halal label is worse than none.

WHAT YOU GET
- 390+ verified halal restaurants across Chicago and the suburbs
- Every spot marked either Fully Halal (all the food is halal) or Hidden Halal (only certain dishes are - we name exactly which ones)
- Alcohol shown separately, because halal is about the food, not whether the place has a bar
- Map and list views, sorted by nearest
- Filters for fully vs. partially halal, no alcohol, and cuisine
- Tap any spot for the halal dishes, address, phone, and directions
- Surprise Me picks a random verified spot when you can't decide
- Favorites that sync across your devices

FIND MY MEAL - FREE DURING LAUNCH
Describe what you're craving ("spicy chicken under $20") and get halal picks near you in seconds. Free while we're new.

Made by a Chicago Muslim who got tired of guessing. Eat with confidence.

Know a halal spot we're missing? Submit it in the app - we check every tip.

---

## What's New  (version notes — for 1.0.3, build 16, prepared 2026-10-13)
1.0.2 (15) was approved and released 2026-10-12 evening, so the two map fixes merged afterward ship as 1.0.3. Plain dashes only.

```
- The map's color key now sits clear of the Apple Maps logo
- Removed the duplicate info button; tap the color key to see what the colors mean
```

## What's New  (version notes — for 1.0.2, build 15, prepared 2026-10-12)
Paste into App Store Connect > version 1.0.2 > What's New in This Version. Plain dashes only (founder style rule). Covers everything since the live 1.0, because 1.0.1 never released.

```
Now 400 verified halal spots across Chicagoland, with new finds every week.

- Permanently closed places no longer show up on the map or in search
- The cuisine filter now lists the cuisines we actually have
- Swipe right on any list row to save it
- A new Find My Meal button on the map - tell us your craving, get halal picks
- Surprise Me is now the dice button above it
- Map controls no longer overlap the search bar, and the locate-me button steps aside when location is off
- A clear banner with a Settings shortcut when location access is off
```

## What's New  (version notes — for 1.0)
Welcome to Bismillah Eats! 390+ verified halal restaurants across Chicago, including hidden-halal spots no other app surfaces. Map, filters, favorites, and AI meal picks. Found a place we're missing? Submit it - we verify every tip.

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
