-- ─────────────────────────────────────────────
-- Defense-in-depth — scope RLS policies to explicit roles
-- Run ONCE in Supabase SQL editor.  Date: 2026-06-06
--
-- Your policies currently apply to the catch-all `public` role and rely on their
-- USING/WITH CHECK conditions to gate access (which works correctly today).
-- Scoping each policy to the specific role it's meant for is belt-and-suspenders:
-- it ensures a future policy edit can't silently widen access, and stops logged-
-- out (anon) requests from even being evaluated against user-owned tables.
--
-- Safe to run after fix_rls_security.sql. No behavior change for legit users.
-- ─────────────────────────────────────────────

-- Anyone (logged in or not) may read restaurants and submit community data.
ALTER POLICY "public_read_restaurants"    ON restaurants  TO anon, authenticated;
ALTER POLICY "public_insert_submissions"  ON submissions  TO anon, authenticated;
ALTER POLICY "public_insert_reports"      ON reports      TO anon, authenticated;

-- Favorites are per-user: only signed-in users should ever touch this table.
ALTER POLICY "users_own_favorites"        ON user_favorites TO authenticated;
