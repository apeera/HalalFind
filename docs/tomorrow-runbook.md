# Tomorrow's runbook — TestFlight archive + AI test

Written 2026-07-19 after an autonomous pre-submission audit. Everything here is
verified against the live app/DB, not assumed.

---

## Step 0 — Wake the backend FIRST (2 min, do not skip)

Supabase free tier auto-paused the project once already (2026-07-19). A paused
backend during App Review = Guideline 2.1 rejection.

**Status 2026-07-19 late: AWAKE and verified** (DNS resolved). Re-check anyway —
the pause can recur any day the project sits idle:

```bash
dig +short hatvtyawbbdwsswnduyd.supabase.co     # empty output = PAUSED
```

If paused: supabase.com/dashboard → project → **Restore project** (few minutes).
Then re-check. **Decide before submitting:** upgrade to Pro (~$25/mo, never
pauses) or commit to pinging the DB every few days. Pro is the safer call — one
rejection cycle costs more days than a month of Pro costs dollars.

---

## Step 1 — Add the business Apple ID to Xcode (5 min)

**This is the blocker for archiving.** Verified state on this Mac:
- Only signing identity present: `Apple Development: aspeera786@gmail.com` — the
  **personal** Apple ID, not APPRODUCTIONS LLC
- Zero provisioning profiles
- No distribution certificate

Do this:
1. Xcode → **Settings → Accounts → +** → Apple ID → sign in with the **business**
   Apple ID (the one enrolled as APPRODUCTIONS LLC)
2. Select it → confirm the team **APPRODUCTIONS LLC (NK4BNT76C5)** appears
3. Xcode creates the distribution certificate and profile automatically on the
   first archive

`DEVELOPMENT_TEAM: NK4BNT76C5` is already pinned in `project.yml` (commit
5a024b2), so `xcodegen generate` will not wipe it.

Dry-run confirmation of what's missing (expected failure):
```
error: No profiles for 'com.halalapp.halalfind' were found
```

---

## Step 2 — Archive and upload (~20 min)

1. Xcode → scheme device selector → **Any iOS Device (arm64)** (NOT a simulator —
   the Archive menu item stays greyed out on a simulator target)
2. **Product → Archive**
3. Organizer opens → **Distribute App → App Store Connect → Upload**
4. Keep automatic signing; let Xcode manage the certificate/profile
5. Wait for "Upload Successful", then ~5–15 min for processing before the build
   appears in App Store Connect → TestFlight

If it fails on the entitlement: the App ID `com.halalapp.halalfind` has **Sign in
with Apple** enabled (verified 2026-07-17), so this should be clean.

---

## Step 3 — The AI end-to-end test (STILL UNVERIFIED — do before submitting)

Nothing has ever exercised this path successfully. Unknowns: whether
`ANTHROPIC_API_KEY` is set as a Supabase secret, whether the
`check_ai_rate_limit` RPC works, and whether Claude's JSON parses into picks.

In the **Debug** simulator build (email sign-in is available there only):
1. Profile → **Continue with Email (debug)** → sign up
2. Find My Meal → tap a suggestion → expect real restaurant picks

If it errors, the answer is in the server logs:
```bash
supabase functions logs find-meal --project-ref hatvtyawbbdwsswnduyd
# or: dashboard → Edge Functions → find-meal → Logs
```
Leading suspect if it fails: the `ANTHROPIC_API_KEY` secret is unset. Check with
`supabase secrets list --project-ref hatvtyawbbdwsswnduyd`.

---

## Step 4 — Paste into App Store Connect

- **Screenshots**: `~/Desktop/BismillahEats-Screenshots/` — two folders, use the
  set matching the slot ASC shows. Suggested order: map, hidden-halal detail,
  hidden-halal filter, list.
- **Review Notes**: the current block in `docs/app-privacy-labels.md` (rewritten
  2026-07-19 — the older text wrongly said "test account not required" for a
  feature that now needs sign-in).
- Leave **Sign-in required UNCHECKED** — browsing needs no account.

---

## Verified clean (audit 2026-07-19) — no action needed

- Tests 21/21 pass
- App icon 1024×1024 PNG, **no alpha** (the "real icon" blocker is DONE)
- Both Edge Functions deployed (`find-meal`, `delete-account` — the latter
  satisfies Apple's account-deletion requirement 5.1.1(v))
- Zero TODO/FIXME/print() in shipping code
- Zero rows missing address or coordinates
- Accessibility: **zero unlabeled buttons/images on every screen** (VoiceOver-safe)
- Release build shows Sign in with Apple + Guest only (email is DEBUG-only)

## Known, accepted, not blockers

| Item | Detail |
|---|---|
| Touch targets | A few controls under Apple's 44pt guidance; smallest is "Continue as Guest" (18pt tall). v1.1 polish. |
| Hidden-halal dish gaps | 11 of 60 `partial_halal` rows have no dishes named; UI degrades honestly to "confirm with staff". Prime call-sheet candidates. |
| Cuisine coverage | Only 244/618 (39%) have `cuisine_type` — and cuisine is a **filter**, so filtering hides most of the DB. Highest-value enrichment target. |
| Photos / hours / phone | 393 / 374 / 301 of 618 populated. Degrades gracefully. |
| Chain branches look duplicated | List rows show no street/neighborhood, so two branches of one chain read as duplicates (verified real, e.g. Hot Chi Chicken on Randolph vs Clark). v1.1: add neighborhood to the row. |

## Still open, unrelated to submission

- **bismillaheats.app** — never purchased; still unregistered
- ~~No git remote~~ — DONE 2026-07-19: private repo `apeera/HalalFind`, both
  `dev` and `main` pushed, history verified secret-free. Push after each session.
- Security backlog: rotate the Anthropic key, restrict the Google Places key,
  the 4 Supabase Auth dashboard toggles + admin MFA
