-- ─────────────────────────────────────────────
-- Security fix migration — run ONCE in Supabase SQL editor
-- Date: 2026-06-06
--
-- Problem this fixes:
--   The old "admin_all_restaurants" policy granted FOR ALL
--   (INSERT/UPDATE/DELETE) to ANY authenticated user — not admins.
--   Anyone who signs up in the app (email or Apple) could delete or
--   rewrite the entire restaurants table. There is no real admin user
--   among app users, so the client should have NO write access at all.
--   All restaurant writes go through the seeding scripts, which use the
--   service_key and bypass RLS entirely.
-- ─────────────────────────────────────────────

-- 1. Remove the over-permissive policies.
DROP POLICY IF EXISTS "admin_all_restaurants"  ON restaurants;
DROP POLICY IF EXISTS "admin_read_submissions" ON submissions;

-- 2. Restaurants: clients may ONLY read. (public_read_restaurants already
--    grants SELECT USING (true) — we intentionally add no client write policy,
--    so INSERT/UPDATE/DELETE are denied by default-deny RLS.)
--    Writes happen only via the service_key in scripts/import_*.py.

-- 3. Submissions & reports: keep anonymous INSERT (community contributions),
--    but no client may READ them. Moderation reads use the service_key.
--    (public_insert_submissions / public_insert_reports already cover INSERT.)

-- 4. Defense-in-depth: lock down function search_path so the SECURITY-context
--    functions can't be hijacked by a malicious schema on the search path.
ALTER FUNCTION set_restaurant_location()        SET search_path = public, extensions;
ALTER FUNCTION increment_report_count()          SET search_path = public, extensions;
ALTER FUNCTION restaurants_near(float, float, float) SET search_path = public, extensions;

-- ─────────────────────────────────────────────
-- Verify after running (should show NO write policy on restaurants for the
-- 'authenticated'/'anon' roles, only SELECT):
--   SELECT tablename, policyname, cmd, roles
--   FROM pg_policies WHERE schemaname = 'public' ORDER BY tablename, cmd;
-- ─────────────────────────────────────────────
