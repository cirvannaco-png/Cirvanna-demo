-- Permit a durable retry state when Asset Service cannot confirm private output deletion.
-- Keep the existing job row and output_asset_id until the provider confirms deletion.
ALTER TABLE virtual_try_on_jobs
    DROP CONSTRAINT IF EXISTS virtual_try_on_jobs_status_check;

ALTER TABLE virtual_try_on_jobs
    ADD CONSTRAINT virtual_try_on_jobs_status_check
    CHECK (status IN ('processing', 'complete', 'failed', 'deleted', 'cleanup_pending'));
