-- ─────────────────────────────────────────────
-- Security hardening — community input validation
-- Run ONCE in Supabase SQL editor.  Date: 2026-06-06
--
-- Why: submissions and reports accept anonymous INSERTs (by design — community
-- contributions). Without bounds, an attacker can flood the DB with megabyte
-- junk payloads or spam null-target reports. These CHECK constraints reject
-- oversized / malformed rows at the database, the cheapest place to stop abuse.
-- (True per-IP rate limiting needs an Edge Function — this is the DB-layer floor.)
-- ─────────────────────────────────────────────

-- Submissions: cap every free-text field to a sane length.
ALTER TABLE submissions
    ADD CONSTRAINT submissions_name_len
        CHECK (char_length(restaurant_name) BETWEEN 1 AND 120),
    ADD CONSTRAINT submissions_addr_len
        CHECK (restaurant_address IS NULL OR char_length(restaurant_address) <= 200),
    ADD CONSTRAINT submissions_phone_len
        CHECK (restaurant_phone IS NULL OR char_length(restaurant_phone) <= 30),
    ADD CONSTRAINT submissions_dishes_len
        CHECK (halal_dishes IS NULL OR char_length(halal_dishes) <= 500),
    ADD CONSTRAINT submissions_notes_len
        CHECK (notes IS NULL OR char_length(notes) <= 1000);

-- Reports: require a real target restaurant and bound the reason text.
-- (Prevents spamming reports with no/garbage target to inflate report_count.)
ALTER TABLE reports
    ADD CONSTRAINT reports_reason_len
        CHECK (char_length(reason) BETWEEN 1 AND 500),
    ADD CONSTRAINT reports_restaurant_required
        CHECK (restaurant_id IS NOT NULL);
