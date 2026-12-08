-- Track whether the object-store provider confirmed physical deletion.
-- NULL intentionally means pending/unknown and is eligible for retry.
ALTER TABLE asset_objects
  ADD COLUMN IF NOT EXISTS purge_attempted_at timestamptz,
  ADD COLUMN IF NOT EXISTS purge_completed_at timestamptz;

CREATE INDEX IF NOT EXISTS ix_asset_pending_purge
  ON asset_objects(status, purge_completed_at, purge_attempted_at, retention_until);

-- Lease scheduled purge rows across provider I/O to prevent duplicate concurrent work.
ALTER TABLE asset_objects
  ADD COLUMN IF NOT EXISTS purge_claimed_until timestamptz;
