-- add_submission_evidence.sql — evidence link + screenshot on submissions (2026-07-04)
-- Run ONCE in the Supabase SQL editor (after add_hours_photos.sql). Idempotent.

-- Evidence link: must be NULL or a plain http(s) URL, capped — mirrors the
-- client-side validation. A link is a LEAD for review, never auto-trusted.
ALTER TABLE submissions ADD COLUMN IF NOT EXISTS evidence_url TEXT
    CHECK (evidence_url IS NULL
           OR (char_length(evidence_url) <= 500 AND evidence_url ~* '^https?://'));

-- Path of an uploaded screenshot inside the PRIVATE 'submission-evidence'
-- storage bucket (bucket already created via API: private, 2MB, jpeg/png only).
ALTER TABLE submissions ADD COLUMN IF NOT EXISTS screenshot_path TEXT
    CHECK (screenshot_path IS NULL OR char_length(screenshot_path) <= 300);

-- Storage policy: signed-in users may UPLOAD only under their own uid/ folder.
-- No SELECT policy on purpose — only the service role (review pipeline) reads.
DROP POLICY IF EXISTS "evidence_upload_own_folder" ON storage.objects;
CREATE POLICY "evidence_upload_own_folder" ON storage.objects
    FOR INSERT TO authenticated
    WITH CHECK (
        bucket_id = 'submission-evidence'
        AND (storage.foldername(name))[1] = auth.uid()::text
    );
