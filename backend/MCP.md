# Stronger MCP

Use Streamable HTTP at `/mcp` with a dedicated bearer token per client. Browser origins, mobile JWTs and unauthenticated requests are rejected. No client-supplied user ID is accepted. Only trusted database operators should provision keys, after verifying account ownership.

Generate a token with `"str_" + secrets.token_hex(32)`. Store it in the client's private credential store. Insert a document into `mcp_keys` with the hex SHA-256 digest of the entire token as `_id`, the account's string ObjectId as `user_id`, a client label and `revoked: false`. Set revoked to true to block that key immediately. Account removal also disables access. Never commit a key or put one in a URL.

The 21 non-delete coach actions and 19 additional tools cover sessions, plans, exercises, notes, profile, chats and analytics. To cancel, mark a plan or occurrence skipped or set a series end date. Deletion is limited to unused templates and future planned workouts or series without linked sessions or overrides. The date boundary uses UTC+7. Notes and logged sessions cannot be deleted. Read the full session before changing its sets. Include the full ordered list and retained values. Historical edits do not rebuild past personal record rankings.

For tests install requirements.txt and mongomock-motor==0.0.36, then run `python -m pytest tests` from backend. The transport test uses an in-memory database.
