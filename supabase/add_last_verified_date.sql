-- Migration: add last_verified_date to restaurants
-- Run in Supabase SQL editor

ALTER TABLE restaurants
ADD COLUMN IF NOT EXISTS last_verified_date TIMESTAMPTZ;

-- NOTE: Do NOT backfill. last_verified_date should only be set when a human
-- actually confirms the listing (community check-in, owner claim, or staff call).
-- Imported/scraped data starts as null so users see no false "verified" date.
