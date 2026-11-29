-- Auto-organize: what the processing model learned about each file.
ALTER TABLE file_contents ADD COLUMN IF NOT EXISTS category TEXT;
ALTER TABLE file_contents ADD COLUMN IF NOT EXISTS facts JSONB;
CREATE INDEX IF NOT EXISTS idx_file_contents_category ON file_contents(category);

-- Tags added by processing (auto) vs by the user. Reprocessing replaces only
-- the auto ones, so a user's own tags are never touched.
ALTER TABLE file_tags ADD COLUMN IF NOT EXISTS auto BOOLEAN NOT NULL DEFAULT false;
