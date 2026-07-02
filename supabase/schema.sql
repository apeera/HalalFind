-- HalalFind Supabase Schema
-- Run this in your Supabase SQL editor after creating your project.

-- Enable geospatial extension
CREATE EXTENSION IF NOT EXISTS postgis;

-- ─────────────────────────────────────────────
-- Restaurants
-- ─────────────────────────────────────────────
CREATE TABLE restaurants (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name                TEXT NOT NULL,
    address             TEXT NOT NULL,
    phone               TEXT,
    latitude            DOUBLE PRECISION NOT NULL,
    longitude           DOUBLE PRECISION NOT NULL,
    location            GEOGRAPHY(POINT, 4326),  -- auto-populated by trigger
    halal_status        TEXT NOT NULL DEFAULT 'unverified'
                            CHECK (halal_status IN ('fully_halal', 'partial_halal', 'unverified')),
    certification_type  TEXT
                            CHECK (certification_type IN ('zabiha','certified','owner_claimed','ai_verified','community_verified')),
    alcohol_served      BOOLEAN NOT NULL DEFAULT FALSE,
    shared_kitchen      BOOLEAN NOT NULL DEFAULT FALSE,
    halal_dishes        TEXT[] NOT NULL DEFAULT '{}',
    cuisine_type        TEXT,
    price_range         TEXT CHECK (price_range IN ('$','$$','$$$','$$$$')),
    verified_by         TEXT CHECK (verified_by IN ('ai_call','community','owner','manual')),
    verified_at         TIMESTAMPTZ,
    confidence_score    DOUBLE PRECISION NOT NULL DEFAULT 1.0 CHECK (confidence_score BETWEEN 0 AND 1),
    google_place_id     TEXT UNIQUE,
    yelp_id             TEXT,
    website             TEXT,
    notes               TEXT,
    report_count        INTEGER NOT NULL DEFAULT 0,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Auto-populate geography column from lat/lng
CREATE OR REPLACE FUNCTION set_restaurant_location()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    NEW.location = ST_SetSRID(ST_MakePoint(NEW.longitude, NEW.latitude), 4326)::geography;
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_restaurant_location
    BEFORE INSERT OR UPDATE ON restaurants
    FOR EACH ROW EXECUTE FUNCTION set_restaurant_location();

-- Geospatial + status index
CREATE INDEX idx_restaurants_location ON restaurants USING GIST(location);
CREATE INDEX idx_restaurants_halal_status ON restaurants(halal_status);
CREATE INDEX idx_restaurants_cuisine ON restaurants(cuisine_type);

-- ─────────────────────────────────────────────
-- Nearby restaurants function (used by iOS app)
-- ─────────────────────────────────────────────
CREATE OR REPLACE FUNCTION restaurants_near(lat FLOAT, lng FLOAT, radius_meters FLOAT DEFAULT 10000)
RETURNS SETOF restaurants LANGUAGE sql STABLE AS $$
    SELECT *
    FROM restaurants
    WHERE ST_DWithin(
        location,
        ST_SetSRID(ST_MakePoint(lng, lat), 4326)::geography,
        radius_meters
    )
    ORDER BY location <-> ST_SetSRID(ST_MakePoint(lng, lat), 4326)::geography;
$$;

-- ─────────────────────────────────────────────
-- Community Submissions
-- ─────────────────────────────────────────────
CREATE TABLE submissions (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    restaurant_name     TEXT NOT NULL,
    restaurant_address  TEXT,
    restaurant_phone    TEXT,
    halal_status        TEXT NOT NULL CHECK (halal_status IN ('fully_halal', 'partial_halal', 'unverified')),
    halal_dishes        TEXT,
    notes               TEXT,
    status              TEXT NOT NULL DEFAULT 'pending'
                            CHECK (status IN ('pending','approved','rejected')),
    reviewed_at         TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ─────────────────────────────────────────────
-- Reports (users flagging bad data)
-- ─────────────────────────────────────────────
CREATE TABLE reports (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    restaurant_id   UUID REFERENCES restaurants(id) ON DELETE CASCADE,
    reason          TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Auto-increment report_count on restaurants when a report is filed.
-- SECURITY DEFINER: reports are inserted by the anon role, which has no UPDATE
-- policy on restaurants — without this, RLS filters the UPDATE to 0 rows and the
-- counter never moves. search_path pinned. See harden_community_security.sql.
-- ⚠️ report_count is a soft, attacker-inflatable moderation signal — NEVER use it
-- to auto-hide a listing without counting distinct authenticated reporters.
CREATE OR REPLACE FUNCTION increment_report_count()
RETURNS TRIGGER LANGUAGE plpgsql
SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    UPDATE restaurants SET report_count = report_count + 1 WHERE id = NEW.restaurant_id;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_increment_report_count
    AFTER INSERT ON reports
    FOR EACH ROW EXECUTE FUNCTION increment_report_count();

-- ─────────────────────────────────────────────
-- Row Level Security
-- ─────────────────────────────────────────────
ALTER TABLE restaurants ENABLE ROW LEVEL SECURITY;
ALTER TABLE submissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE reports ENABLE ROW LEVEL SECURITY;

-- Public can read restaurants (SELECT only — clients NEVER write here)
CREATE POLICY "public_read_restaurants" ON restaurants
    FOR SELECT USING (true);

-- Public can insert submissions and reports (anonymous community contributions)
CREATE POLICY "public_insert_submissions" ON submissions
    FOR INSERT WITH CHECK (true);

CREATE POLICY "public_insert_reports" ON reports
    FOR INSERT WITH CHECK (true);

-- NOTE: There are intentionally NO client-facing write policies on
-- restaurants and NO read policy on submissions/reports.
-- RLS is default-deny, so:
--   • restaurants  → clients can only SELECT; all writes go through the
--                    seeding scripts (service_key bypasses RLS).
--   • submissions  → anyone can INSERT, no client can read them back;
--     reports         moderation reads use the service_key.
--
-- WARNING: Do NOT add a "FOR ALL USING (auth.role() = 'authenticated')"
-- policy here. 'authenticated' = every signed-up user, not an admin, and
-- would let any app user delete or rewrite the entire restaurant table.
-- If you build in-app moderation later, gate it on an explicit admin
-- allowlist (e.g. auth.uid() IN (...)), never on auth.role().
