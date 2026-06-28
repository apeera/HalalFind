-- ─────────────────────────────────────────────
-- Per-user rate limiting for the find-meal AI Edge Function
-- Run ONCE in Supabase SQL editor.  Date: 2026-06-07
--
-- Why: the AI function is gated to signed-in users, but a single signed-in user
-- could still loop requests and burn Claude tokens (and, if the premium gate is
-- bypassed, do it for free). This caps each user to RATE_LIMIT calls per window.
-- The Edge Function calls check_ai_rate_limit() with the service role; clients
-- can never touch the counter table directly.
-- ─────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS ai_rate_limits (
    user_id       UUID PRIMARY KEY,
    window_start  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    count         INTEGER     NOT NULL DEFAULT 0
);

-- RLS on, no policies: only the service role (which bypasses RLS) can read/write
-- this table, and only via the function below. Clients have zero access.
ALTER TABLE ai_rate_limits ENABLE ROW LEVEL SECURITY;

-- Atomic increment-and-check. Resets the window when it has elapsed.
-- Returns TRUE if the call is within the limit, FALSE if it should be rejected.
CREATE OR REPLACE FUNCTION check_ai_rate_limit(
    p_user            UUID,
    p_limit           INTEGER DEFAULT 30,
    p_window_seconds  INTEGER DEFAULT 3600
) RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_now   TIMESTAMPTZ := NOW();
    v_count INTEGER;
BEGIN
    INSERT INTO ai_rate_limits (user_id, window_start, count)
         VALUES (p_user, v_now, 1)
    ON CONFLICT (user_id) DO UPDATE
       SET count = CASE
                     WHEN ai_rate_limits.window_start < v_now - make_interval(secs => p_window_seconds)
                     THEN 1
                     ELSE ai_rate_limits.count + 1
                   END,
           window_start = CASE
                     WHEN ai_rate_limits.window_start < v_now - make_interval(secs => p_window_seconds)
                     THEN v_now
                     ELSE ai_rate_limits.window_start
                   END
    RETURNING count INTO v_count;

    RETURN v_count <= p_limit;
END;
$$;

-- Only the service role (used by the Edge Function) may call this. Clients can't
-- poke the limiter directly.
REVOKE ALL ON FUNCTION check_ai_rate_limit(UUID, INTEGER, INTEGER) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION check_ai_rate_limit(UUID, INTEGER, INTEGER) TO service_role;
