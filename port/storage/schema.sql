-- .schema of a fresh global store: $XDG_DATA_HOME/gest/gest.db
CREATE TABLE _migrations (
        version INTEGER PRIMARY KEY,
        name    TEXT NOT NULL,
        applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
      );
CREATE TABLE projects (
      id         TEXT PRIMARY KEY NOT NULL,
      root       TEXT NOT NULL UNIQUE,
      created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
      updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    , archived_at TEXT);
CREATE TABLE project_workspaces (
      id         TEXT PRIMARY KEY NOT NULL,
      project_id TEXT NOT NULL REFERENCES projects(id),
      path       TEXT NOT NULL,
      created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
      updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
      UNIQUE(path, project_id)
    );
CREATE INDEX idx_project_workspaces_path ON project_workspaces(path);
CREATE TABLE authors (
      id          TEXT PRIMARY KEY,
      author_type TEXT NOT NULL DEFAULT 'human',
      name        TEXT NOT NULL,
      email       TEXT,
      created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
      updated_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    );
CREATE UNIQUE INDEX idx_authors_name_email ON authors (name, email);
CREATE TABLE tasks (
      id          TEXT PRIMARY KEY,
      project_id  TEXT NOT NULL REFERENCES projects(id),
      title       TEXT NOT NULL,
      priority    INTEGER,
      status      TEXT NOT NULL DEFAULT 'open',
      description TEXT NOT NULL DEFAULT '',
      assigned_to TEXT REFERENCES authors(id),
      metadata    TEXT NOT NULL DEFAULT '{}',
      resolved_at TEXT,
      created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
      updated_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    );
CREATE INDEX idx_tasks_project_id ON tasks (project_id);
CREATE INDEX idx_tasks_status ON tasks (project_id, status);
CREATE TABLE artifacts (
      id          TEXT PRIMARY KEY,
      project_id  TEXT NOT NULL REFERENCES projects(id),
      title       TEXT NOT NULL,
      body        TEXT NOT NULL DEFAULT '',
      metadata    TEXT NOT NULL DEFAULT '{}',
      archived_at TEXT,
      created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
      updated_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    );
CREATE INDEX idx_artifacts_project_id ON artifacts (project_id);
CREATE TABLE iterations (
      id           TEXT PRIMARY KEY,
      project_id   TEXT NOT NULL REFERENCES projects(id),
      title        TEXT NOT NULL,
      status       TEXT NOT NULL DEFAULT 'active',
      description  TEXT NOT NULL DEFAULT '',
      metadata     TEXT NOT NULL DEFAULT '{}',
      completed_at TEXT,
      created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
      updated_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    );
CREATE INDEX idx_iterations_project_id ON iterations (project_id);
CREATE INDEX idx_iterations_status ON iterations (project_id, status);
CREATE TABLE tags (
      id         TEXT PRIMARY KEY,
      label      TEXT NOT NULL UNIQUE,
      created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
      updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    );
CREATE TABLE entity_tags (
      entity_id   TEXT NOT NULL,
      entity_type TEXT NOT NULL,
      tag_id      TEXT NOT NULL REFERENCES tags(id),
      created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
      PRIMARY KEY (entity_type, entity_id, tag_id)
    );
CREATE INDEX idx_entity_tags_tag_id ON entity_tags (tag_id);
CREATE TABLE notes (
      id          TEXT PRIMARY KEY,
      entity_id   TEXT NOT NULL,
      entity_type TEXT NOT NULL,
      author_id   TEXT REFERENCES authors(id),
      body        TEXT NOT NULL,
      created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
      updated_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    );
CREATE INDEX idx_notes_entity ON notes (entity_type, entity_id);
CREATE TABLE relationships (
      id          TEXT PRIMARY KEY,
      rel_type    TEXT NOT NULL,
      source_id   TEXT NOT NULL,
      source_type TEXT NOT NULL,
      target_id   TEXT NOT NULL,
      target_type TEXT NOT NULL,
      created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
      updated_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    );
CREATE INDEX idx_relationships_source ON relationships (source_type, source_id);
CREATE INDEX idx_relationships_target ON relationships (target_type, target_id);
CREATE UNIQUE INDEX idx_relationships_unique
      ON relationships (rel_type, source_type, source_id, target_type, target_id);
CREATE TABLE iteration_tasks (
      iteration_id TEXT NOT NULL REFERENCES iterations(id),
      task_id      TEXT NOT NULL REFERENCES tasks(id),
      phase        INTEGER NOT NULL DEFAULT 1,
      created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
      PRIMARY KEY (iteration_id, task_id)
    );
CREATE INDEX idx_iteration_tasks_task_id ON iteration_tasks (task_id);
CREATE TABLE transactions (
      id         TEXT PRIMARY KEY,
      project_id TEXT NOT NULL REFERENCES projects(id),
      author_id  TEXT REFERENCES authors(id),
      command    TEXT NOT NULL,
      undone_at  TEXT,
      created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    );
CREATE INDEX idx_transactions_project_id ON transactions (project_id);
CREATE TABLE transaction_events (
        id             TEXT PRIMARY KEY,
        transaction_id TEXT NOT NULL REFERENCES transactions(id),
        before_data    TEXT,
        event_type     TEXT NOT NULL,
        row_id         TEXT NOT NULL,
        table_name     TEXT NOT NULL,
        semantic_type  TEXT,
        old_value      TEXT,
        new_value      TEXT,
        created_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
      );
CREATE INDEX idx_transaction_events_transaction_id ON transaction_events (transaction_id);
CREATE TABLE sync_digests (
      project_id    TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
      relative_path TEXT NOT NULL,
      digest        TEXT NOT NULL,
      created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
      synced_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
      PRIMARY KEY (project_id, relative_path)
    );

-- _migrations contents (version|name|applied_at)
-- 1|create_projects|2026-12-28T04:01:53.740Z
-- 2|create_project_workspaces|2026-12-28T04:01:53.742Z
-- 3|create_authors|2026-12-28T04:01:53.743Z
-- 4|create_tasks|2026-12-28T04:01:53.745Z
-- 5|create_artifacts|2026-12-28T04:01:53.746Z
-- 6|create_iterations|2026-12-28T04:01:53.748Z
-- 7|create_tags|2026-12-28T04:01:53.749Z
-- 8|create_entity_tags|2026-12-28T04:01:53.751Z
-- 9|create_notes|2026-12-28T04:01:53.753Z
-- 10|create_relationships|2026-12-28T04:01:53.756Z
-- 11|create_iteration_tasks|2026-12-28T04:01:53.758Z
-- 12|create_transactions|2026-12-28T04:01:53.760Z
-- 13|create_transaction_events|2026-12-28T04:01:53.763Z
-- 14|create_sync_digests|2026-12-28T04:01:53.765Z
-- 15|add_projects_archived_at|2026-12-28T04:01:53.766Z

-- user tables: 15
-- indexes (explicit): 15
-- row counts after init:
--   _migrations 15
--   artifacts 0
--   authors 0
--   entity_tags 0
--   iteration_tasks 0
--   iterations 0
--   notes 0
--   project_workspaces 0
--   projects 1
--   relationships 0
--   sync_digests 0
--   tags 0
--   tasks 0
--   transaction_events 0
--   transactions 0

-- the .gest/gest.db made by 'init --local' has the identical .schema
