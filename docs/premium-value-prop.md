# Bismillah Eats Pro — subscription value proposition (2026-09-13)

## The one-liner
**"Be first to every new halal spot — and know exactly what to order when you
get there."**
Pro sells FRESHNESS (a head start on discoveries) and DEPTH (what to order).
It never sells safety.

## The non-negotiable floor (why people trust us enough to pay)
The halal verdict is the mission, not the product. **Free forever:** every
green/orange/gray verdict, the map, filters, halal-dish lists, favorites,
submissions. The moment a verdict sits behind a paywall, the community's trust
— our only real asset — is gone, and App Review's too. Pro is built ON TOP of
trust, never in front of it.

## Who pays
The 2–3×/week eater-outer: young Muslim professionals and families who treat
finding new halal food as a hobby (the Beli/Infatuation crowd, halal edition).
They don't pay to know IF a place is halal — they pay to be the friend who
KNEW ABOUT IT FIRST and ordered the right thing.

## The pillars (in launch order)
1. **Early access** — new verified spots AND status upgrades reach Pro the
   moment they publish (with the cuisine-targeted push); free tier sees them
   1–2 weeks later. The discovery pipeline finds hidden halal nobody else
   lists — Pro members get it while it's still a secret. (Infra: published_at
   + tier filter + push; design in docs/push-notifications-design.md.)
   **⚠️ THE ASYMMETRY RULE (non-negotiable, founder-ratified 2026-09-13):**
   only GOOD news is tier-delayed. Downgrades, closures, and corrections
   (fully→partial/not halal, "we were wrong", supplier changes) go to
   EVERYONE INSTANTLY with no tier gate — delaying a downgrade would mean
   knowingly letting free users eat somewhere we know isn't halal to protect
   an upsell. Implementation: the visible-to-free-at delay applies only to
   row INSERTS and status UPGRADES; any transition that reduces halal
   confidence bypasses tier filtering entirely.
2. **Popular Items** — per-listing "what to order," ranked from thousands of
   review mentions. Free users see the locked section (the upsell surface).
   ⚠️ Halal guardrail per memory: never reads as a halal endorsement;
   fully-halal listings only, or visually separated from the halal-dish list.
3. **Later adders:** Trip Planner ("halal day downtown"), Visit History.
   Find My Meal stays free-during-launch as promised; unlimited-FMM can join
   Pro later only as an ADDITION (free tier keeps a real daily quota — never
   yank a launch promise to zero).

## Price & framing
$2.99/mo or $24.99/yr (yearly = the push: "less than one shawarma per year").
Justification math for the paywall: one avoided bad-guess dinner or one
discovered hidden-halal steakhouse pays for the year. No competitor sells
this: Zabihah/Muslim Pro monetize ads/utility, not freshness.

## Paywall copy (draft)
> **Bismillah Eats Pro**
> Be first. Order right.
> ✓ New halal spots the moment we verify them — weeks before everyone else
> ✓ Push alerts for your cuisines ("New Pakistani spot near you")
> ✓ What to order: the most-loved dishes at every restaurant
> ✓ Support the mission: every subscription funds more verification calls
> $24.99/year (best value) · $2.99/month
> *Every halal verdict stays free, for everyone, always.*

The last two lines matter most: mission-funding reframes paying as community
contribution, and the free-forever line disarms the "paywalled deen" backlash
risk that halal apps face.

## Launch gate (unchanged, from CLAUDE.md §6)
Ship Pro only when pillars 1 AND 2 are live; flip launchFreeMode + RC
dashboard wiring + IAPs + REVENUECAT_SECRET_KEY in the same change.
Realistic earliest: v1.2 (needs push infra + analyze_reviews dish-ranking).
Pre-work that's free to do now: start collecting published_at properly
(column exists) and keep the weekly refresh feeding fresh discoveries — the
early-access pillar is only worth paying for if the pipeline keeps finding
things, which it now does automatically.
