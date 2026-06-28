// HalalFind — "Find My Meal" AI proxy
// ──────────────────────────────────────────────────────────────────────────
// WHY THIS EXISTS:
//   The Anthropic API key must NEVER ship inside the iOS app — a key compiled
//   into the binary can be extracted from the IPA in minutes and used to run up
//   unlimited charges on our account. This Edge Function keeps the key
//   server-side. The app calls THIS function; this function calls Claude.
//
// SECURITY PROPERTIES:
//   • The Anthropic key lives only in the function's secret env, never the client.
//   • verify_jwt is ON (locked in supabase/config.toml) → callers must present a
//     valid project JWT. We ALSO decode the token in-function and reject
//     anonymous sessions (authedNonAnonymous) as defense-in-depth.
//   • The prompt is built HERE, server-side, from structured input — the client
//     cannot send an arbitrary prompt to Claude on our dime.
//   • Input is capped (query length, restaurant count) to bound token spend.
//
// RATE LIMITING (TODO before scale): Edge Functions have no built-in per-user
//   rate limit. The JWT gate + input caps bound the blast radius, but a
//   determined signed-in user could still loop requests. When traffic grows,
//   add a per-user counter (e.g. a `find_meal_calls` table keyed on the JWT
//   `sub`, or Upstash Redis) and 429 above N calls/min. Not needed at launch.
//
// DEPLOY: see supabase/functions/find-meal/DEPLOY.md for exact commands.
// ──────────────────────────────────────────────────────────────────────────

const ANTHROPIC_API_KEY = Deno.env.get("ANTHROPIC_API_KEY")
const MODEL = "claude-haiku-4-5-20251001"
const MAX_TOKENS = 512
const MAX_RESTAURANTS = 150
const MAX_QUERY_LEN = 300

// Auto-injected into every deployed Edge Function by Supabase.
const SUPABASE_URL = Deno.env.get("SUPABASE_URL")
const SERVICE_ROLE_KEY = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")
// OPTIONAL: set this secret to turn on the server-side premium gate. Until it's
// set, the premium check is a no-op (current behavior). Use the RevenueCat
// SECRET API key (sk_...), not the public SDK key.
const REVENUECAT_SECRET_KEY = Deno.env.get("REVENUECAT_SECRET_KEY")
const PREMIUM_ENTITLEMENT = "premium"

// Per-user rate limit: max AI calls per user per rolling window.
const RATE_LIMIT = 30
const RATE_WINDOW_SECONDS = 3600 // 1 hour

const corsHeaders = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
}

function json(obj: unknown, status = 200): Response {
  return new Response(JSON.stringify(obj), {
    status,
    headers: { ...corsHeaders, "content-type": "application/json" },
  })
}

// Defense-in-depth caller check. The platform already enforces verify_jwt (see
// config.toml) so a missing/forged token is rejected before this runs — but we
// ALSO decode the token here so the function is safe even if someone later
// flips verify_jwt off by mistake, and so we can reject ANONYMOUS sessions
// (Supabase anonymous sign-ins carry role "anon"/is_anonymous=true). We only
// want real, signed-in users spending our Claude budget.
//
// We decode the JWT payload WITHOUT verifying the signature: signature
// verification is the platform's job (verify_jwt). This check is purely a
// "is this an authenticated, non-anonymous user?" gate, not an auth boundary.
interface JwtClaims {
  role?: string
  sub?: string
  is_anonymous?: boolean
  exp?: number
}

// Decode the JWT payload WITHOUT verifying the signature: signature verification
// is the platform's job (verify_jwt). Returns null on any malformed token.
function getClaims(req: Request): JwtClaims | null {
  const header = req.headers.get("authorization") ?? ""
  const token = header.replace(/^Bearer\s+/i, "").trim()
  if (!token) return null
  const parts = token.split(".")
  if (parts.length !== 3) return null
  try {
    const padded = parts[1].replace(/-/g, "+").replace(/_/g, "/")
    return JSON.parse(atob(padded)) as JwtClaims
  } catch {
    return null
  }
}

function authedNonAnonymous(claims: JwtClaims | null): boolean {
  if (!claims) return false
  if (claims.is_anonymous === true) return false
  if (claims.role && claims.role !== "authenticated") return false
  if (!claims.sub) return false
  if (typeof claims.exp === "number" && claims.exp * 1000 < Date.now()) return false
  return true
}

// Per-user rate limit via the check_ai_rate_limit RPC (service role bypasses
// RLS). FAIL-OPEN: if the RPC/table is missing or errors, allow the request —
// the JWT gate is the primary control; we don't break the feature on an infra
// hiccup. Run supabase/ai_rate_limit.sql to activate real limiting.
async function withinRateLimit(userId: string): Promise<boolean> {
  if (!SUPABASE_URL || !SERVICE_ROLE_KEY) return true
  try {
    const r = await fetch(`${SUPABASE_URL}/rest/v1/rpc/check_ai_rate_limit`, {
      method: "POST",
      headers: {
        apikey: SERVICE_ROLE_KEY,
        Authorization: `Bearer ${SERVICE_ROLE_KEY}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        p_user: userId,
        p_limit: RATE_LIMIT,
        p_window_seconds: RATE_WINDOW_SECONDS,
      }),
    })
    if (!r.ok) return true // fail-open on infra error
    return (await r.json()) !== false
  } catch {
    return true // fail-open
  }
}

// Optional server-side premium gate. Dormant until REVENUECAT_SECRET_KEY is set.
// The app calls Purchases.logIn(supabaseUid), so RevenueCat's app_user_id is the
// user's Supabase UID (the JWT `sub`) — we look them up by it. FAIL-OPEN on RC
// API errors so a RevenueCat outage can't lock out paying users; only a definite
// "no active premium entitlement" denies access.
async function hasPremium(userId: string): Promise<boolean> {
  if (!REVENUECAT_SECRET_KEY) return true // gate disabled until configured
  try {
    const r = await fetch(
      `https://api.revenuecat.com/v1/subscribers/${encodeURIComponent(userId)}`,
      { headers: { Authorization: `Bearer ${REVENUECAT_SECRET_KEY}` } },
    )
    if (!r.ok) return true // fail-open on RC error
    const data = await r.json()
    const ent = data?.subscriber?.entitlements?.[PREMIUM_ENTITLEMENT]
    if (!ent) return false
    const expires = ent.expires_date ? Date.parse(ent.expires_date) : null
    return expires === null || expires > Date.now() // null = lifetime
  } catch {
    return true // fail-open
  }
}

interface SlimRestaurant {
  id: string
  name: string
  cuisine?: string | null
  status?: string | null
  price?: string | null
  alcohol?: boolean
  dishes?: string[] | null
}

function buildPrompt(query: string, restaurants: SlimRestaurant[]): string {
  const list = restaurants
    .map((r) => {
      const parts = [`${r.id} | ${r.name}`]
      if (r.cuisine) parts.push(r.cuisine)
      if (r.status) parts.push(r.status)
      if (r.price) parts.push(r.price)
      if (r.alcohol) parts.push("serves alcohol")
      if (Array.isArray(r.dishes) && r.dishes.length) {
        parts.push(`halal dishes: ${r.dishes.slice(0, 3).join(", ")}`)
      }
      return parts.join(" | ")
    })
    .join("\n")

  return `You are a halal food assistant helping a Muslim user find the perfect restaurant in Chicago.

The user is looking for: "${query}"

Available restaurants (ID | Name | Cuisine | Halal Status | Price | Notes):
${list}

Pick the 3 best matches. Consider: cuisine type, price, halal status (Fully Halal is best), whether alcohol is served (prefer alcohol-free if user doesn't mention it), and any specific dishes mentioned. If the user mentions a budget or price range, filter accordingly.

Respond ONLY with valid JSON, no explanation before or after:
{
  "picks": [
    {
      "id": "exact-uuid-from-list",
      "name": "Restaurant Name",
      "reason": "One sentence why this matches what they want."
    }
  ]
}`
}

Deno.serve(async (req: Request) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: corsHeaders })
  if (req.method !== "POST") return json({ error: "Method not allowed" }, 405)
  if (!ANTHROPIC_API_KEY) return json({ error: "Server not configured" }, 500)

  // Gate to authenticated, non-anonymous Supabase users so our key can't be
  // turned into an open Claude proxy. (verify_jwt in config.toml is the primary
  // control; this is belt-and-suspenders + the anonymous-user filter.)
  const claims = getClaims(req)
  if (!authedNonAnonymous(claims)) return json({ error: "Unauthorized" }, 401)
  const userId = claims!.sub!

  // Per-user rate limit — bounds abuse and caps the cost of any premium bypass.
  if (!(await withinRateLimit(userId))) {
    return json({ error: "Rate limit exceeded. Please try again later." }, 429)
  }

  // Server-side premium gate (no-op until REVENUECAT_SECRET_KEY is configured).
  if (!(await hasPremium(userId))) {
    return json({ error: "Premium subscription required." }, 402)
  }

  let payload: { query?: unknown; restaurants?: unknown }
  try {
    payload = await req.json()
  } catch {
    return json({ error: "Invalid JSON" }, 400)
  }

  const query = typeof payload.query === "string" ? payload.query.trim() : ""
  const restaurants = Array.isArray(payload.restaurants)
    ? (payload.restaurants as SlimRestaurant[])
    : []

  if (!query) return json({ error: "Missing query" }, 400)
  if (query.length > MAX_QUERY_LEN) return json({ error: "Query too long" }, 400)
  if (restaurants.length === 0) return json({ error: "No restaurants provided" }, 400)

  const prompt = buildPrompt(query, restaurants.slice(0, MAX_RESTAURANTS))

  let upstream: Response
  try {
    upstream = await fetch("https://api.anthropic.com/v1/messages", {
      method: "POST",
      headers: {
        "x-api-key": ANTHROPIC_API_KEY,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
      },
      body: JSON.stringify({
        model: MODEL,
        max_tokens: MAX_TOKENS,
        messages: [{ role: "user", content: prompt }],
      }),
    })
  } catch {
    return json({ error: "Upstream request failed" }, 502)
  }

  if (!upstream.ok) return json({ error: "Upstream error" }, 502)

  const data = await upstream.json()
  const text = data?.content?.[0]?.text ?? ""
  return json({ text })
})
