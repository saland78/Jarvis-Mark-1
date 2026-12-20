CREATE TABLE IF NOT EXISTS email_drafts(
 draft_id TEXT PRIMARY KEY, thread_id TEXT NOT NULL, owner TEXT NOT NULL,
 account_id TEXT NOT NULL CHECK(account_id='info@andreadesign.it'),
 recipient TEXT, cc TEXT NOT NULL DEFAULT '[]' CHECK(cc='[]'), subject TEXT, body TEXT,
 status TEXT NOT NULL CHECK(status IN ('draft','pending_confirmation','sent','discarded','failed','archived')),
 source_channel TEXT NOT NULL CHECK(source_channel IN ('whatsapp','voice','mac')),
 created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL, expires_at INTEGER,
 ordinal INTEGER NOT NULL, revision INTEGER NOT NULL, memo TEXT NOT NULL,
 idempotency_key TEXT, delivery TEXT, UNIQUE(owner,ordinal));
CREATE INDEX IF NOT EXISTS by_owner ON email_drafts(owner,status,ordinal);
CREATE TABLE IF NOT EXISTS working_memory(owner TEXT PRIMARY KEY, state TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS intent_lexicon(intent_id TEXT PRIMARY KEY, version INTEGER, definition TEXT NOT NULL);
PRAGMA user_version=1;
