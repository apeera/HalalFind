-- add_is_closed.sql — soft "permanently closed" flag (2026-09).
-- Run ONCE in the Supabase SQL editor, before scripts/refresh_places_details.py --apply.
--
-- Why a flag and not a delete: user_favorites rows point at restaurant ids, and a
-- closed place can reopen. The app treats NULL/false as open and hides true.
-- Never touches halal_status — a closed halal place is still a halal place.
ALTER TABLE restaurants ADD COLUMN IF NOT EXISTS is_closed BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE restaurants ADD COLUMN IF NOT EXISTS closed_checked_at TIMESTAMPTZ;
CREATE INDEX IF NOT EXISTS idx_restaurants_is_closed ON restaurants(is_closed) WHERE is_closed;

-- restaurants_near already returns SETOF restaurants, so the new columns flow
-- through the RPC unchanged. RLS policies are row-level and unaffected.
