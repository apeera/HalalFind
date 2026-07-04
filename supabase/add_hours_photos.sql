-- add_hours_photos.sql — hours + photo columns for the Places backfill (2026-07-04)
-- Run ONCE in the Supabase SQL editor. Safe to re-run (IF NOT EXISTS).

-- Google regularOpeningHours object: { "periods": [...], "weekdayDescriptions": [...] }
-- "Open now" is computed CLIENT-side from periods (a stored boolean would rot).
ALTER TABLE restaurants ADD COLUMN IF NOT EXISTS hours JSONB;

-- One hero photo per restaurant, re-hosted in OUR storage bucket
-- (never a Google photo-media URL — that would embed the API key in the app).
ALTER TABLE restaurants ADD COLUMN IF NOT EXISTS photo_url TEXT;
-- Required by Google's display terms when showing a Places photo.
ALTER TABLE restaurants ADD COLUMN IF NOT EXISTS photo_attribution TEXT;
