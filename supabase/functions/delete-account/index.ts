// HalalFind — account deletion
// ──────────────────────────────────────────────────────────────────────────
// Apple Guideline 5.1.1(v): an app that lets users create an account MUST let
// them delete it from inside the app — server-side, not just a local sign-out.
//
// This function deletes the CALLER'S OWN account and nothing else:
//   • verify_jwt is ON (config.toml) so only a valid project JWT reaches here.
//   • We take the user id from the VERIFIED token (`sub`) — NEVER from the
//     request body — so a caller can only ever delete themselves.
//   • Deletion uses the service-role key against the Admin API. Removing the
//     auth.users row cascades user_favorites (ON DELETE CASCADE).
// ──────────────────────────────────────────────────────────────────────────

const SUPABASE_URL = Deno.env.get("SUPABASE_URL")
const SERVICE_ROLE_KEY = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")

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

interface JwtClaims {
  role?: string
  sub?: string
  is_anonymous?: boolean
  exp?: number
}

// Decode (not verify) the JWT payload — signature verification is verify_jwt's
// job. Returns null on any malformed token.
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

Deno.serve(async (req: Request) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: corsHeaders })
  if (req.method !== "POST") return json({ error: "Method not allowed" }, 405)
  if (!SUPABASE_URL || !SERVICE_ROLE_KEY) return json({ error: "Server not configured" }, 500)

  const claims = getClaims(req)
  if (!authedNonAnonymous(claims)) return json({ error: "Unauthorized" }, 401)
  const userId = claims!.sub!

  // Delete THIS caller's auth user (cascades user_favorites). Never trust a body id.
  const r = await fetch(`${SUPABASE_URL}/auth/v1/admin/users/${encodeURIComponent(userId)}`, {
    method: "DELETE",
    headers: {
      apikey: SERVICE_ROLE_KEY,
      Authorization: `Bearer ${SERVICE_ROLE_KEY}`,
    },
  })

  // 404 = already gone → treat as success (idempotent).
  if (!r.ok && r.status !== 404) {
    return json({ error: "Deletion failed" }, 502)
  }
  return json({ success: true })
})
