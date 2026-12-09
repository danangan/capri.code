-- The first Alembic revision, 0001_baseline, with the made-up data from before
-- Alembic. Don't update it to the current schema: add a fixture for the revision
-- being replaced instead.
CREATE TABLE alembic_version (
	version_num VARCHAR(32) NOT NULL, 
	CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);
INSERT INTO "alembic_version" VALUES('0001_baseline');
CREATE TABLE chat_messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        chat_id TEXT NOT NULL,
        role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
        content TEXT NOT NULL,
        status TEXT NOT NULL,
        steps TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(steps)),
        in_history INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL
    );
INSERT INTO "chat_messages" VALUES(1,'old-chat','user','Old question','success','[]',0,'2026-11-01T06:00:00.000000+00:00');
INSERT INTO "chat_messages" VALUES(2,'old-chat','assistant','Old answer','success','[]',0,'2026-11-01T06:01:00.000000+00:00');
CREATE TABLE chats (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        repo TEXT,
        base_branch TEXT,
        model TEXT NOT NULL,
        history TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(history)),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    , repos TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(repos)));
INSERT INTO "chats" VALUES('old-chat','Old chat',NULL,NULL,'verify-model','[]','2026-11-01T06:00:00.000000+00:00','2026-11-01T06:01:00.000000+00:00','[]');
CREATE TABLE integration_instances (id TEXT PRIMARY KEY, integration_id TEXT NOT NULL, name TEXT NOT NULL, slug TEXT NOT NULL, status TEXT NOT NULL CHECK (status IN ('enabled', 'disabled')), secrets TEXT NOT NULL CHECK (json_valid(secrets)), static TEXT NOT NULL CHECK (json_valid(static)), created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE (integration_id, slug));
CREATE TABLE logs (
        run_id TEXT NOT NULL,
        log TEXT NOT NULL CHECK (json_valid(log))
    );
INSERT INTO "logs" VALUES('old-run-1','{"type":"error","content":"First attempt broke","created_at":"2026-11-01T01:05:00.000000+00:00"}');
INSERT INTO "logs" VALUES('old-run-2','{"type":"ai","content":"Saved log from the old version","created_at":"2026-11-01T01:20:00.000000+00:00"}');
CREATE TABLE runs (
        id TEXT PRIMARY KEY,
        task_id TEXT NOT NULL,
        status TEXT NOT NULL,
        result TEXT,
        started_at TEXT NOT NULL,
        finished_at TEXT
    );
INSERT INTO "runs" VALUES('old-run-1','old-success','failed','First attempt broke','2026-11-01T01:01:00.000000+00:00','2026-11-01T01:05:00.000000+00:00');
INSERT INTO "runs" VALUES('old-run-2','old-success','success','Second attempt worked','2026-11-01T01:10:00.000000+00:00','2026-11-01T01:20:00.000000+00:00');
INSERT INTO "runs" VALUES('old-run-3','old-running','running',NULL,'2026-11-01T04:01:00.000000+00:00',NULL);
CREATE TABLE skills (
        name TEXT PRIMARY KEY,
        description TEXT NOT NULL,
        content TEXT NOT NULL,
        source TEXT NOT NULL, -- The file or URL it's from
        enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
        updated_at TEXT NOT NULL
    );
CREATE TABLE system_data (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        created_at TEXT NOT NULL
    );
CREATE TABLE tasks (
        id TEXT PRIMARY KEY,
        title TEXT,
        instruction TEXT NOT NULL,
        system_prompt TEXT, -- NULL for the default
        repo TEXT,
        base_branch TEXT, -- NULL without a repo
        model TEXT,
        queued INTEGER NOT NULL CHECK (queued IN (0, 1)),
        schedule TEXT, -- Cron, or NULL for a one-time task
        timezone TEXT,
        next_run_at TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    , repos TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(repos)), timeout_minutes INTEGER NOT NULL DEFAULT 15 CHECK (timeout_minutes > 0));
INSERT INTO "tasks" VALUES('old-success',NULL,'Old finished job',NULL,'verify/example','main','verify-model',0,NULL,NULL,NULL,'2026-11-01T01:00:00.000000+00:00','2026-11-01T01:20:00.000000+00:00','["verify/example"]',15);
INSERT INTO "tasks" VALUES('old-cancelled',NULL,'Old unstarted job','Old system prompt','verify/example','main','verify-model',0,NULL,NULL,NULL,'2026-11-01T02:00:00.000000+00:00','2026-11-01T02:01:00.000000+00:00','["verify/example"]',15);
INSERT INTO "tasks" VALUES('old-scheduled',NULL,'Old monthly job',NULL,'verify/example','main','verify-model',0,'0 9 15 * *','UTC','2099-01-15T09:00:00.000000+00:00','2026-11-01T03:00:00.000000+00:00','2026-11-01T03:00:00.000000+00:00','["verify/example"]',15);
INSERT INTO "tasks" VALUES('old-running',NULL,'Old interrupted job',NULL,'verify/example','main','verify-model',0,NULL,NULL,NULL,'2026-11-01T04:00:00.000000+00:00','2026-11-01T04:01:00.000000+00:00','["verify/example"]',15);
INSERT INTO "tasks" VALUES('old-pending',NULL,'Old queued job [calc]',NULL,'verify/example','main','verify-model',1,NULL,NULL,NULL,'2026-11-01T05:00:00.000000+00:00','2026-11-01T05:00:00.000000+00:00','["verify/example"]',15);
CREATE TABLE user_config (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        config TEXT NOT NULL CHECK (json_valid(config)),
        updated_at TEXT NOT NULL
    );
CREATE TABLE variables (
        name TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        secret INTEGER NOT NULL CHECK (secret IN (0, 1)),
        updated_at TEXT NOT NULL
    );
CREATE INDEX runs_task_id ON runs (task_id, started_at);
CREATE UNIQUE INDEX runs_unfinished
        ON runs (task_id) WHERE status IN ('running', 'cancelling');
CREATE INDEX logs_run_id ON logs (run_id);
CREATE INDEX chat_messages_chat_id ON chat_messages (chat_id);
CREATE UNIQUE INDEX chat_messages_unfinished ON chat_messages (chat_id) WHERE status IN ('pending', 'running', 'cancelling');
DELETE FROM "sqlite_sequence";
INSERT INTO "sqlite_sequence" VALUES('chat_messages',2);
