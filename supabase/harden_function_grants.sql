-- harden_function_grants.sql — close direct-execution on trigger functions (2026-07-07)
-- Fixes 8 Security Advisor warnings ("Public / Signed-In Users Can Execute
-- SECURITY DEFINER Function"). All four functions are TRIGGER functions —
-- triggers keep firing after this (EXECUTE is checked at CREATE TRIGGER time,
-- not at fire time), but clients can no longer probe them directly.
-- The remaining PostGIS warnings (st_estimatedextent, extension-in-public,
-- spatial_ref_sys) are supabase_admin-owned and unfixable — documented benign.

REVOKE EXECUTE ON FUNCTION public.guard_report_flood()      FROM PUBLIC, anon, authenticated;
REVOKE EXECUTE ON FUNCTION public.guard_submission_flood()  FROM PUBLIC, anon, authenticated;
REVOKE EXECUTE ON FUNCTION public.increment_report_count()  FROM PUBLIC, anon, authenticated;
REVOKE EXECUTE ON FUNCTION public.rls_auto_enable()         FROM PUBLIC, anon, authenticated;

-- Belt-and-suspenders: pin search_path on our SECURITY DEFINER functions so a
-- schema-shadowing attack can't redirect their table references.
ALTER FUNCTION public.guard_report_flood()     SET search_path = public, pg_temp;
ALTER FUNCTION public.guard_submission_flood() SET search_path = public, pg_temp;
ALTER FUNCTION public.increment_report_count() SET search_path = public, pg_temp;
ALTER FUNCTION public.rls_auto_enable()        SET search_path = public, pg_temp;
