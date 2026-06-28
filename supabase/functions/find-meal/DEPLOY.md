# Deploying the `find-meal` Edge Function

This function is the server-side proxy for the "Find My Meal" feature. It holds
the Anthropic (Claude) API key so the key **never ships inside the iOS app**.
The app calls this function; this function calls Claude.

You must run these commands yourself — they require your Supabase login. Claude
did not (and cannot) deploy or set secrets for you.

## Prerequisites

- Supabase CLI installed: `brew install supabase/tap/supabase`
- Logged in: `supabase login`
- Project linked (one-time): `supabase link --project-ref <your-project-ref>`
  - `<your-project-ref>` is the subdomain in your Supabase URL,
    e.g. `abcdefghijklmno` from `https://abcdefghijklmno.supabase.co`
    (the same value that's in `HalalFind/Config.swift`).
  - NOTE: `supabase/config.toml` in this repo has a placeholder
    `project_id = "halalfind"`. If `supabase link` complains about a mismatch,
    change that value to your real project ref (or let `link` overwrite it).

## 1. Set the Anthropic key as a secret (server-side only)

```bash
supabase secrets set ANTHROPIC_API_KEY=sk-ant-...   # your real key
```

Verify it's set (values are masked):

```bash
supabase secrets list
```

The key in `HalalFind/Services/AnthropicKeys.swift` is the SAME key the Python
discovery scripts use. Use that value here. After deploying, that Swift file is
no longer needed by the app (it is excluded from the build — see below) and you
may delete it; the scripts read the key from `scripts/.env`, not from Swift.

## 2. Deploy the function

```bash
supabase functions deploy find-meal
```

`verify_jwt` is enforced (it's the default, and is also pinned in
`supabase/config.toml`). Do not pass `--no-verify-jwt`.

## 3. Verify it works

Unauthenticated calls must be REJECTED (this proves the key isn't an open proxy):

```bash
curl -i -X POST \
  "https://<your-project-ref>.supabase.co/functions/v1/find-meal" \
  -H "content-type: application/json" \
  -d '{"query":"halal burgers","restaurants":[{"id":"x","name":"Test"}]}'
# Expect: HTTP 401 (no JWT) — good.
```

An authenticated call should return picks. Easiest check is to run the app:
sign in (not guest), open Find My Meal (Premium), and run a search. You can also
grab a user access token from a signed-in session and:

```bash
curl -i -X POST \
  "https://<your-project-ref>.supabase.co/functions/v1/find-meal" \
  -H "authorization: Bearer <USER_ACCESS_TOKEN>" \
  -H "content-type: application/json" \
  -d '{"query":"spicy chicken under $$","restaurants":[
        {"id":"<a-real-restaurant-uuid>","name":"Sample","cuisine":"Pakistani","status":"Fully Halal"}
      ]}'
# Expect: HTTP 200 with {"text":"{ \"picks\": [...] }"}
```

## 4. Watch logs / debug

```bash
supabase functions logs find-meal
```

## Security notes (why it's built this way)

- The Claude key lives only in the function's secret env (`ANTHROPIC_API_KEY`),
  never in the app binary or git.
- `verify_jwt = true` rejects any caller without a valid project JWT before our
  code runs. The function also decodes the token and rejects **anonymous**
  sessions (guests) — only real signed-in users can spend the Claude budget.
- The prompt is built server-side from a slim, structured restaurant list; the
  client cannot send an arbitrary prompt to Claude.
- Input is capped (query length, restaurant count, max tokens) to bound spend.
- Rate limiting is not yet implemented — see the TODO in `index.ts`. The JWT gate
  + input caps are sufficient for launch; add a per-user limit before scaling.
