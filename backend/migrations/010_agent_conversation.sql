-- Exact agent conversation (pydantic-ai Conversation JSON, incl. compaction
-- summaries and usage) snapshotted on each assistant message. The latest
-- remaining snapshot is the history for the next turn, so editing/truncating
-- a chat automatically rolls the model's memory back too.
ALTER TABLE agent_messages ADD COLUMN IF NOT EXISTS conversation JSONB;

-- Old compression columns were never used.
ALTER TABLE agent_sessions DROP COLUMN IF EXISTS is_compressed;
ALTER TABLE agent_sessions DROP COLUMN IF EXISTS compressed_summary;

-- Trigram index so the agent's `grep` regex/substring search over extracted
-- text doesn't scan every document.
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE INDEX IF NOT EXISTS idx_file_contents_raw_text_trgm
    ON file_contents USING gin (raw_text gin_trgm_ops);
