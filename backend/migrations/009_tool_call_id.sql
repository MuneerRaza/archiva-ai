-- Store the provider's tool-call id so a tool call can be paired with its
-- result when chat history is rebuilt (needed for parallel tool calls).
ALTER TABLE agent_messages ADD COLUMN IF NOT EXISTS tool_call_id TEXT;
