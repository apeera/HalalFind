-- ─────────────────────────────────────────────
-- Security hardening — community-write abuse + text spoofing
-- Run ONCE in the Supabase SQL editor.  Date: 2026-07-02
--
-- Complements harden_community_inputs.sql (length caps). Adds three DB-layer
-- floors that need no client change:
--   1. Reject invisible/bidi/control characters in community-visible text
--      (anti-spoofing).
--   2. Anti-flood: dedup + per-target caps on anonymous reports/submissions.
--   3. Make increment_report_count() actually work under RLS, deliberately
--      (SECURITY DEFINER), with a bounded report_count that MUST NOT gate
--      visibility.
--
-- NOTE: true per-IP / per-user throttling still belongs in an Edge Function
-- (tracked separately). These are the parts enforceable purely in the DB.
-- ─────────────────────────────────────────────


-- 1. ── Unsafe-character rejection ───────────────────────────────────────────
-- Bidi overrides (U+202A–202E), isolates (U+2066–2069), zero-width space
-- (U+200B), BOM (U+FEFF), and C0/C1 control chars let an attacker make a
-- partial/unverified listing visually impersonate a trusted halal brand, or
-- reverse displayed text, across the list, detail, share sheet, and AI prompt.
-- We deliberately DO NOT block ZWNJ/ZWJ (U+200C/200D) or LRM/RLM (U+200E/200F):
-- those appear legitimately in Arabic/Persian/Indic names and blocking them
-- would reject real submissions. The U&'…' literal decodes to a regex character
-- class of the dangerous code points.

ALTER TABLE submissions
    ADD CONSTRAINT submissions_name_safe
        CHECK (restaurant_name !~ U&'[\0001-\001F\007F\0080-\009F\200B\202A-\202E\2066-\2069\FEFF]'),
    ADD CONSTRAINT submissions_dishes_safe
        CHECK (halal_dishes IS NULL OR
               halal_dishes !~ U&'[\0001-\001F\007F\0080-\009F\200B\202A-\202E\2066-\2069\FEFF]'),
    ADD CONSTRAINT submissions_notes_safe
        CHECK (notes IS NULL OR
               notes !~ U&'[\0001-\001F\007F\0080-\009F\200B\202A-\202E\2066-\2069\FEFF]');

ALTER TABLE reports
    ADD CONSTRAINT reports_reason_safe
        CHECK (reason !~ U&'[\0001-\001F\007F\0080-\009F\200B\202A-\202E\2066-\2069\FEFF]');

-- Restaurants are written by the trusted service-role pipeline, but guard future
-- rows too. NOT VALID enforces the check on new writes without failing on any
-- pre-existing row.
ALTER TABLE restaurants
    ADD CONSTRAINT restaurants_name_safe
        CHECK (name !~ U&'[\0001-\001F\007F\0080-\009F\200B\202A-\202E\2066-\2069\FEFF]') NOT VALID;


-- 2. ── Anti-flood guards on anonymous community writes ───────────────────────
-- These SELECT the whole table to count recent rows, so they MUST be
-- SECURITY DEFINER: an anonymous caller has no SELECT policy on reports/
-- submissions, so a SECURITY INVOKER function would see zero rows and never fire.
-- search_path is pinned (defense against search_path hijacking of a definer fn).

-- Reports: reject an identical (restaurant, reason) within 24h, and cap total
-- reports per restaurant per 24h to blunt report-bombing.
CREATE OR REPLACE FUNCTION guard_report_flood()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    dup_count INT;
    target_count INT;
BEGIN
    SELECT count(*) INTO dup_count FROM reports
        WHERE restaurant_id = NEW.restaurant_id
          AND reason = NEW.reason
          AND created_at > NOW() - INTERVAL '24 hours';
    IF dup_count > 0 THEN
        RAISE EXCEPTION 'duplicate report for this restaurant' USING ERRCODE = 'check_violation';
    END IF;

    SELECT count(*) INTO target_count FROM reports
        WHERE restaurant_id = NEW.restaurant_id
          AND created_at > NOW() - INTERVAL '24 hours';
    IF target_count >= 20 THEN
        RAISE EXCEPTION 'report rate exceeded for this restaurant' USING ERRCODE = 'check_violation';
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_guard_report_flood ON reports;
CREATE TRIGGER trg_guard_report_flood
    BEFORE INSERT ON reports
    FOR EACH ROW EXECUTE FUNCTION guard_report_flood();

-- Submissions: allow a few identical (name + address) within 24h, then block —
-- stops trivial junk floods without per-actor state.
CREATE OR REPLACE FUNCTION guard_submission_flood()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    dup_count INT;
BEGIN
    SELECT count(*) INTO dup_count FROM submissions
        WHERE lower(restaurant_name) = lower(NEW.restaurant_name)
          AND coalesce(lower(restaurant_address), '') = coalesce(lower(NEW.restaurant_address), '')
          AND created_at > NOW() - INTERVAL '24 hours';
    IF dup_count >= 3 THEN
        RAISE EXCEPTION 'duplicate submission' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_guard_submission_flood ON submissions;
CREATE TRIGGER trg_guard_submission_flood
    BEFORE INSERT ON submissions
    FOR EACH ROW EXECUTE FUNCTION guard_submission_flood();


-- 3. ── report_count trigger works under RLS (resolves the I8 audit finding) ──
-- The original increment_report_count() ran as the inserting role (anon), which
-- has no UPDATE policy on restaurants, so RLS filtered the UPDATE to 0 rows and
-- report_count never moved. SECURITY DEFINER (search_path pinned) makes the
-- moderation counter actually work.
--
-- ⚠️ report_count is attacker-inflatable up to the per-restaurant cap above. It
-- is a soft moderation SIGNAL only. NEVER wire it to auto-hide/delist a listing
-- without counting DISTINCT AUTHENTICATED reporters — a raw count must never
-- take a restaurant off the map.
CREATE OR REPLACE FUNCTION increment_report_count()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
BEGIN
    UPDATE restaurants SET report_count = report_count + 1 WHERE id = NEW.restaurant_id;
    RETURN NEW;
END;
$$;
-- (existing trigger trg_increment_report_count keeps pointing at this function)
