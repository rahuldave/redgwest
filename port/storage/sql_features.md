# SQL literals in gest src: 462 total, 246 outside tests

## FTS (fts3/4/5, MATCH): 0 prod, 0 test

none

## JSON functions: 0 prod, 0 test

none

## Triggers: 0 prod, 1 test

| where | test | match | sql (first 160 chars) |
|---|---|---|---|
| src/web.rs:967 | y | `CREATE TRIGGER` | `CREATE TRIGGER adv_fail BEFORE INSERT ON relationships BEGIN SELECT RAISE(ABORT, 'boom'); END` |

## CTE (WITH): 0 prod, 0 test

none

## RETURNING: 0 prod, 0 test

none

## UPSERT ON CONFLICT: 11 prod, 0 test

| where | test | match | sql (first 160 chars) |
|---|---|---|---|
| src/store/sync/digest.rs:100 |  | `ON CONFLICT` | `INSERT INTO sync_digests (project_id, relative_path, digest, synced_at) VALUES (?1, ?2, ?3, ?4) ON CONFLICT(project_id, relative_path) DO UPDATE SET digest = ?3` |
| src/store/sync/entities/artifact.rs:437 |  | `ON CONFLICT` | `INSERT INTO artifacts (id, project_id, archived_at, body, created_at, metadata, title, updated_at) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8) ON CONFLICT(id) DO UP` |
| src/store/sync/entities/artifact.rs:468 |  | `ON CONFLICT` | `INSERT INTO notes (id, entity_id, entity_type, author_id, body, created_at, updated_at) VALUES (?1, ?2, 'artifact', ?3, ?4, ?5, ?6) ON CONFLICT(id) DO UPDATE SE` |
| src/store/sync/entities/author.rs:148 |  | `ON CONFLICT` | `INSERT INTO authors (id, author_type, name, email, created_at, updated_at) VALUES (?1, ?2, ?3, ?4, ?5, ?6) ON CONFLICT(id) DO UPDATE SET author_type = ?2, name ` |
| src/store/sync/entities/event.rs:29 |  | `ON CONFLICT` | `INSERT INTO transaction_events (id, transaction_id, before_data, created_at, event_type, row_id, table_name, semantic_type, old_value, new_value) VALUES (?1, ?2` |
| src/store/sync/entities/iteration.rs:24 |  | `ON CONFLICT` | `INSERT INTO iterations (id, project_id, completed_at, created_at, description, metadata, status, title, updated_at) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9) ` |
| src/store/sync/entities/iteration.rs:481 |  | `ON CONFLICT` | `INSERT INTO notes (id, entity_id, entity_type, author_id, body, created_at, updated_at) VALUES (?1, ?2, 'iteration', ?3, ?4, ?5, ?6) ON CONFLICT(id) DO UPDATE S` |
| src/store/sync/entities/relationship.rs:67 |  | `ON CONFLICT` | `INSERT INTO relationships (id, rel_type, source_id, source_type, target_id, target_type) VALUES (?1, ?2, ?3, ?4, ?5, ?6) ON CONFLICT(id) DO UPDATE SET rel_type ` |
| src/store/sync/entities/tag.rs:60 |  | `ON CONFLICT` | `INSERT INTO tags (id, label) VALUES (?1, ?2) ON CONFLICT(id) DO UPDATE SET label = ?2` |
| src/store/sync/entities/task.rs:378 |  | `ON CONFLICT` | `INSERT INTO notes (id, entity_id, entity_type, author_id, body, created_at, updated_at) VALUES (?1, ?2, 'task', ?3, ?4, ?5, ?6) ON CONFLICT(id) DO UPDATE SET bo` |
| src/store/sync/entities/task.rs:411 |  | `ON CONFLICT` | `INSERT INTO tasks (id, project_id, assigned_to, created_at, description, metadata, priority, resolved_at, status, title, updated_at) VALUES (?1, ?2, ?3, ?4, ?5,` |

## INSERT OR IGNORE/REPLACE: 7 prod, 1 test

| where | test | match | sql (first 160 chars) |
|---|---|---|---|
| src/store/repo/iteration.rs:135 |  | `INSERT OR IGNORE` | `INSERT OR IGNORE INTO iteration_tasks (iteration_id, task_id, phase, created_at) VALUES (?1, ?2, ?3, ?4)` |
| src/store/repo/search.rs:506 | y | `INSERT OR IGNORE` | `INSERT OR IGNORE INTO tags (id, label) VALUES (?1, ?2)` |
| src/store/repo/tag.rs:121 |  | `INSERT OR IGNORE` | `INSERT OR IGNORE INTO entity_tags (entity_type, entity_id, tag_id, created_at) VALUES (?1, ?2, ?3, ?4)` |
| src/store/repo/transaction.rs:626 |  | `INSERT OR IGNORE` | `INSERT OR IGNORE INTO {ident} ({}) VALUES ({})` |
| src/store/sync/entities/artifact.rs:405 |  | `INSERT OR IGNORE` | `INSERT OR IGNORE INTO entity_tags (entity_type, entity_id, tag_id) VALUES ('artifact', ?1, ?2)` |
| src/store/sync/entities/iteration.rs:396 |  | `INSERT OR IGNORE` | `INSERT OR IGNORE INTO entity_tags (entity_type, entity_id, tag_id) VALUES ('iteration', ?1, ?2)` |
| src/store/sync/entities/iteration.rs:425 |  | `INSERT OR IGNORE` | `INSERT OR IGNORE INTO iteration_tasks (iteration_id, task_id, phase) VALUES (?1, ?2, ?3)` |
| src/store/sync/entities/task.rs:357 |  | `INSERT OR IGNORE` | `INSERT OR IGNORE INTO entity_tags (entity_type, entity_id, tag_id) VALUES ('task', ?1, ?2)` |

## Date/time functions: 15 prod, 6 test

| where | test | match | sql (first 160 chars) |
|---|---|---|---|
| src/store/migration/m00001_create_projects.rs:8 |  | `strftime(` | `CREATE TABLE projects ( id TEXT PRIMARY KEY NOT NULL, root TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')), updat` |
| src/store/migration/m00002_create_project_workspaces.rs:8 |  | `strftime(` | `CREATE TABLE project_workspaces ( id TEXT PRIMARY KEY NOT NULL, project_id TEXT NOT NULL REFERENCES projects(id), path TEXT NOT NULL, created_at TEXT NOT NULL D` |
| src/store/migration/m00003_create_authors.rs:8 |  | `strftime(` | `CREATE TABLE authors ( id TEXT PRIMARY KEY, author_type TEXT NOT NULL DEFAULT 'human', name TEXT NOT NULL, email TEXT, created_at TEXT NOT NULL DEFAULT (strftim` |
| src/store/migration/m00004_create_tasks.rs:8 |  | `strftime(` | `CREATE TABLE tasks ( id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id), title TEXT NOT NULL, priority INTEGER, status TEXT NOT NULL DEFAULT ` |
| src/store/migration/m00005_create_artifacts.rs:8 |  | `strftime(` | `CREATE TABLE artifacts ( id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id), title TEXT NOT NULL, body TEXT NOT NULL DEFAULT '', metadata TEX` |
| src/store/migration/m00006_create_iterations.rs:8 |  | `strftime(` | `CREATE TABLE iterations ( id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id), title TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active', des` |
| src/store/migration/m00007_create_tags.rs:8 |  | `strftime(` | `CREATE TABLE tags ( id TEXT PRIMARY KEY, label TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')), updated_at TEXT N` |
| src/store/migration/m00008_create_entity_tags.rs:8 |  | `strftime(` | `CREATE TABLE entity_tags ( entity_id TEXT NOT NULL, entity_type TEXT NOT NULL, tag_id TEXT NOT NULL REFERENCES tags(id), created_at TEXT NOT NULL DEFAULT (strft` |
| src/store/migration/m00009_create_notes.rs:8 |  | `strftime(` | `CREATE TABLE notes ( id TEXT PRIMARY KEY, entity_id TEXT NOT NULL, entity_type TEXT NOT NULL, author_id TEXT REFERENCES authors(id), body TEXT NOT NULL, created` |
| src/store/migration/m00010_create_relationships.rs:8 |  | `strftime(` | `CREATE TABLE relationships ( id TEXT PRIMARY KEY, rel_type TEXT NOT NULL, source_id TEXT NOT NULL, source_type TEXT NOT NULL, target_id TEXT NOT NULL, target_ty` |
| src/store/migration/m00011_create_iteration_tasks.rs:8 |  | `strftime(` | `CREATE TABLE iteration_tasks ( iteration_id TEXT NOT NULL REFERENCES iterations(id), task_id TEXT NOT NULL REFERENCES tasks(id), phase INTEGER NOT NULL DEFAULT ` |
| src/store/migration/m00012_create_transactions.rs:8 |  | `strftime(` | `CREATE TABLE transactions ( id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id), author_id TEXT REFERENCES authors(id), command TEXT NOT NULL,` |
| src/store/migration/m00013_create_transaction_events.rs:8 |  | `strftime(` | `CREATE TABLE transaction_events ( id TEXT PRIMARY KEY, transaction_id TEXT NOT NULL REFERENCES transactions(id), before_data TEXT, event_type TEXT NOT NULL, row` |
| src/store/migration/m00014_create_sync_digests.rs:8 |  | `strftime(` | `CREATE TABLE sync_digests ( project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE, relative_path TEXT NOT NULL, digest TEXT NOT NULL, created_at TE` |
| src/store/migration.rs:69 |  | `strftime(` | `CREATE TABLE IF NOT EXISTS _migrations ( version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'` |
| src/store/repo/purge.rs:618 | y | `datetime(` | `UPDATE artifacts SET archived_at = datetime('now') WHERE id = ?1` |
| src/store/repo/purge.rs:658 | y | `datetime(` | `UPDATE artifacts SET archived_at = datetime('now') WHERE id = ?1` |
| src/store/repo/purge.rs:665 | y | `datetime(` | `UPDATE artifacts SET archived_at = datetime('now') WHERE id = ?1` |
| src/store/repo/purge.rs:709 | y | `datetime(` | `UPDATE projects SET archived_at = datetime('now') WHERE id = ?1` |
| src/store/repo/purge.rs:727 | y | `datetime(` | `UPDATE projects SET archived_at = datetime('now') WHERE id = ?1` |
| src/store/repo/purge.rs:1069 | y | `datetime(` | `UPDATE artifacts SET archived_at = datetime('now') WHERE id = ?1` |

## COLLATE: 0 prod, 0 test

none

## LIKE / GLOB / ESCAPE: 6 prod, 0 test

| where | test | match | sql (first 160 chars) |
|---|---|---|---|
| src/store/repo/artifact.rs:218 |  | `LIKE` | `SELECT id, archived_at IS NULL FROM artifacts WHERE project_id = ?1 AND id LIKE ?2` |
| src/store/repo/iteration.rs:440 |  | `LIKE` | `SELECT id, status NOT IN ('completed', 'cancelled') FROM iterations WHERE project_id = ?1 AND id LIKE ?2` |
| src/store/repo/resolve.rs:250 |  | `LIKE` | `SELECT id FROM {ident} WHERE id LIKE ?1 \|\| '%' AND {filter}` |
| src/store/repo/resolve.rs:252 |  | `LIKE` | `SELECT id FROM {ident} WHERE id LIKE ?1 \|\| '%'` |
| src/store/repo/search.rs:284 |  | `LIKE` | `{col} LIKE ?{i}` |
| src/store/repo/task.rs:284 |  | `LIKE` | `SELECT id, status NOT IN ('done', 'cancelled') FROM tasks WHERE project_id = ?1 AND id LIKE ?2` |

## Window functions: 0 prod, 0 test

none

## PRAGMA: 2 prod, 2 test

| where | test | match | sql (first 160 chars) |
|---|---|---|---|
| src/store/repo/transaction.rs:1542 | y | `PRAGMA` | `PRAGMA defer_foreign_keys = ON` |
| src/store.rs:78 |  | `PRAGMA` | `PRAGMA journal_mode = WAL` |
| src/store.rs:81 |  | `PRAGMA` | `PRAGMA foreign_keys = ON` |
| src/store.rs:450 | y | `PRAGMA` | `PRAGMA journal_mode` |

## Transactions / savepoints: 12 prod, 11 test

| where | test | match | sql (first 160 chars) |
|---|---|---|---|
| src/cli/commands/artifact/create.rs:174 |  | `COMMIT` | `COMMIT` |
| src/cli/commands/artifact/create.rs:178 |  | `ROLLBACK` | `ROLLBACK` |
| src/cli/commands/task/create.rs:225 |  | `COMMIT` | `COMMIT` |
| src/cli/commands/task/create.rs:229 |  | `ROLLBACK` | `ROLLBACK` |
| src/store/repo/transaction.rs:387 |  | `BEGIN` | `BEGIN IMMEDIATE` |
| src/store/repo/transaction.rs:387 |  | `COMMIT` | `COMMIT` |
| src/store/repo/transaction.rs:387 |  | `ROLLBACK` | `ROLLBACK` |
| src/store/repo/transaction.rs:389 |  | `SAVEPOINT` | `SAVEPOINT gest_undo` |
| src/store/repo/transaction.rs:389 |  | `RELEASE` | `RELEASE gest_undo` |
| src/store/repo/transaction.rs:389 |  | `ROLLBACK` | `ROLLBACK TO gest_undo` |
| src/store/repo/transaction.rs:402 |  | `RELEASE` | `RELEASE gest_undo` |
| src/store/repo/transaction.rs:1487 | y | `BEGIN` | `BEGIN` |
| src/store/repo/transaction.rs:1490 | y | `COMMIT` | `COMMIT` |
| src/store/repo/transaction.rs:1508 | y | `BEGIN` | `BEGIN` |
| src/store/repo/transaction.rs:1515 | y | `COMMIT` | `COMMIT` |
| src/store.rs:223 |  | `BEGIN` | `BEGIN IMMEDIATE` |
| src/store.rs:364 | y | `BEGIN` | `BEGIN IMMEDIATE` |
| src/store.rs:365 | y | `ROLLBACK` | `ROLLBACK` |
| src/store.rs:381 | y | `BEGIN` | `BEGIN IMMEDIATE` |
| src/store.rs:385 | y | `COMMIT` | `COMMIT` |
| src/store.rs:389 | y | `BEGIN` | `BEGIN IMMEDIATE` |
| src/store.rs:398 | y | `COMMIT` | `COMMIT` |
| src/web.rs:967 | y | `BEGIN` | `CREATE TRIGGER adv_fail BEFORE INSERT ON relationships BEGIN SELECT RAISE(ABORT, 'boom'); END` |

## FK cascade actions: 1 prod, 0 test

| where | test | match | sql (first 160 chars) |
|---|---|---|---|
| src/store/migration/m00014_create_sync_digests.rs:8 |  | `ON DELETE CASCADE` | `CREATE TABLE sync_digests ( project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE, relative_path TEXT NOT NULL, digest TEXT NOT NULL, created_at TE` |

## Aggregates / GROUP BY / HAVING: 4 prod, 0 test

| where | test | match | sql (first 160 chars) |
|---|---|---|---|
| src/store/repo/iteration.rs:345 |  | `GROUP BY` | `SELECT iteration_id, MAX(phase) FROM iteration_tasks WHERE iteration_id IN ({placeholders}) GROUP BY iteration_id` |
| src/store/repo/iteration.rs:385 |  | `GROUP BY` | `SELECT it.iteration_id, t.status, COUNT(*) FROM iteration_tasks it JOIN tasks t ON t.id = it.task_id WHERE it.iteration_id IN ({placeholders}) GROUP BY it.itera` |
| src/store/repo/iteration.rs:591 |  | `GROUP BY` | `SELECT t.status, COUNT(*) FROM iteration_tasks it JOIN tasks t ON t.id = it.task_id WHERE it.iteration_id = ?1 GROUP BY t.status` |
| src/store/repo/task.rs:329 |  | `GROUP BY` | `SELECT status, COUNT(*) FROM tasks WHERE project_id = ?1 GROUP BY status` |

## String functions (lower/upper/substr/instr/replace/trim): 2 prod, 0 test

| where | test | match | sql (first 160 chars) |
|---|---|---|---|
| src/store/repo/search.rs:233 |  | `LOWER(` | `LOWER(status) IN ({})` |
| src/store/repo/search.rs:266 |  | `LOWER(` | `LOWER(status) NOT IN ({})` |

## COALESCE / IFNULL / NULLIF / CASE: 0 prod, 1 test

| where | test | match | sql (first 160 chars) |
|---|---|---|---|
| src/cli/commands/migrate/v0_4.rs:1070 | y | `CASE WHEN` | `SELECT count(*), count(CASE WHEN target_id IN (SELECT id FROM tasks UNION SELECT id FROM artifacts UNION SELECT id FROM iterations) THEN 1 END) FROM relationshi` |

## UNION / INTERSECT / EXCEPT: 2 prod, 1 test

| where | test | match | sql (first 160 chars) |
|---|---|---|---|
| src/cli/commands/migrate/v0_4.rs:1070 | y | `UNION` | `SELECT count(*), count(CASE WHEN target_id IN (SELECT id FROM tasks UNION SELECT id FROM artifacts UNION SELECT id FROM iterations) THEN 1 END) FROM relationshi` |
| src/store/repo/purge.rs:274 |  | `UNION` | `SELECT r.id FROM relationships r WHERE NOT EXISTS ( SELECT 1 FROM tasks t WHERE t.id = r.source_id AND r.source_type = 'task' UNION ALL SELECT 1 FROM iterations` |
| src/store/repo/purge.rs:288 |  | `UNION` | `SELECT r.id FROM relationships r WHERE ( NOT EXISTS ( SELECT 1 FROM tasks t WHERE t.id = r.source_id AND r.source_type = 'task' UNION ALL SELECT 1 FROM iteratio` |

## Subquery IN (SELECT ...) / EXISTS: 16 prod, 1 test

| where | test | match | sql (first 160 chars) |
|---|---|---|---|
| src/cli/commands/migrate/v0_4.rs:1070 | y | `IN (SELECT` | `SELECT count(*), count(CASE WHEN target_id IN (SELECT id FROM tasks UNION SELECT id FROM artifacts UNION SELECT id FROM iterations) THEN 1 END) FROM relationshi` |
| src/store/repo/artifact.rs:51 |  | `IN (SELECT` | `id IN (SELECT et.entity_id FROM entity_tags et INNER JOIN tags t ON t.id = et.tag_id WHERE et.entity_type = 'artifact' AND t.label = ?{idx})` |
| src/store/repo/iteration.rs:177 |  | `IN (SELECT` | `id IN (SELECT it.iteration_id FROM iteration_tasks it INNER JOIN tasks t ON t.id = it.task_id WHERE t.status = 'open')` |
| src/store/repo/iteration.rs:186 |  | `IN (SELECT` | `id IN (SELECT et.entity_id FROM entity_tags et INNER JOIN tags t ON t.id = et.tag_id WHERE et.entity_type = 'iteration' AND t.label = ?{idx})` |
| src/store/repo/iteration.rs:729 |  | `IN (SELECT` | `SELECT r.source_id, r.target_id, r.rel_type FROM relationships r WHERE r.source_type = 'task' AND r.target_type = 'task' AND r.rel_type IN ('blocks', 'blocked-b` |
| src/store/repo/project.rs:361 |  | `IN (SELECT` | `DELETE FROM transaction_events WHERE transaction_id IN (SELECT id FROM transactions WHERE project_id = ?1)` |
| src/store/repo/purge.rs:274 |  | `EXISTS (` | `SELECT r.id FROM relationships r WHERE NOT EXISTS ( SELECT 1 FROM tasks t WHERE t.id = r.source_id AND r.source_type = 'task' UNION ALL SELECT 1 FROM iterations` |
| src/store/repo/purge.rs:288 |  | `EXISTS (` | `SELECT r.id FROM relationships r WHERE ( NOT EXISTS ( SELECT 1 FROM tasks t WHERE t.id = r.source_id AND r.source_type = 'task' UNION ALL SELECT 1 FROM iteratio` |
| src/store/repo/search.rs:161 |  | `EXISTS (` | `EXISTS (SELECT 1 FROM entity_tags JOIN tags ON tags.id = entity_tags.tag_id WHERE tags.label = ?{i} AND entity_tags.entity_id = {table}.id AND entity_tags.entit` |
| src/store/repo/search.rs:193 |  | `EXISTS (` | `NOT EXISTS (SELECT 1 FROM entity_tags JOIN tags ON tags.id = entity_tags.tag_id WHERE tags.label = ?{i} AND entity_tags.entity_id = {table}.id AND entity_tags.e` |
| src/store/repo/task.rs:55 |  | `IN (SELECT` | `assigned_to IN (SELECT id FROM authors WHERE name = ?{idx})` |
| src/store/repo/task.rs:62 |  | `IN (SELECT` | `id IN (SELECT et.entity_id FROM entity_tags et INNER JOIN tags t ON t.id = et.tag_id WHERE et.entity_type = 'task' AND t.label = ?{idx})` |
| src/store/repo/transaction.rs:126 |  | `EXISTS (` | `SELECT {SELECT_COLUMNS} FROM transactions WHERE project_id = ?1 AND undone_at IS NULL AND EXISTS (SELECT 1 FROM transaction_events WHERE transaction_id = transa` |
| src/store/sync/entities/artifact.rs:178 |  | `IN (SELECT` | `SELECT n.id, n.entity_id, n.author_id, n.body, n.created_at, n.updated_at FROM notes n WHERE n.entity_type = 'artifact' AND n.entity_id IN (SELECT id FROM artif` |
| src/store/sync/entities/iteration.rs:215 |  | `IN (SELECT` | `SELECT n.id, n.entity_id, n.author_id, n.body, n.created_at, n.updated_at FROM notes n WHERE n.entity_type = 'iteration' AND n.entity_id IN (SELECT id FROM iter` |
| src/store/sync/entities/relationship.rs:104 |  | `IN (SELECT` | `SELECT DISTINCT r.id, r.rel_type, r.source_id, r.source_type, r.target_id, r.target_type FROM relationships r WHERE r.source_id IN (SELECT id FROM tasks WHERE p` |
| src/store/sync/entities/task.rs:206 |  | `IN (SELECT` | `SELECT n.id, n.entity_id, n.author_id, n.body, n.created_at, n.updated_at FROM notes n WHERE n.entity_type = 'task' AND n.entity_id IN (SELECT id FROM tasks WHE` |

## DISTINCT: 3 prod, 0 test

| where | test | match | sql (first 160 chars) |
|---|---|---|---|
| src/store/repo/project.rs:445 |  | `DISTINCT` | `SELECT DISTINCT p.id, p.root, p.archived_at, p.created_at, p.updated_at FROM projects p LEFT JOIN project_workspaces pw ON pw.project_id = p.id WHERE p.root = ?` |
| src/store/repo/tag.rs:147 |  | `DISTINCT` | `SELECT DISTINCT t.id, t.label, t.created_at, t.updated_at FROM tags t INNER JOIN entity_tags et ON et.tag_id = t.id WHERE et.entity_type = ?1 ORDER BY t.label` |
| src/store/sync/entities/relationship.rs:104 |  | `DISTINCT` | `SELECT DISTINCT r.id, r.rel_type, r.source_id, r.source_type, r.target_id, r.target_type FROM relationships r WHERE r.source_id IN (SELECT id FROM tasks WHERE p` |

## LIMIT / OFFSET: 3 prod, 0 test

| where | test | match | sql (first 160 chars) |
|---|---|---|---|
| src/store/repo/project.rs:445 |  | `LIMIT` | `SELECT DISTINCT p.id, p.root, p.archived_at, p.created_at, p.updated_at FROM projects p LEFT JOIN project_workspaces pw ON pw.project_id = p.id WHERE p.root = ?` |
| src/store/repo/purge.rs:509 |  | `LIMIT` | `SELECT 1 FROM {table} WHERE id = ?1 LIMIT 1` |
| src/store/repo/transaction.rs:126 |  | `LIMIT` | `SELECT {SELECT_COLUMNS} FROM transactions WHERE project_id = ?1 AND undone_at IS NULL AND EXISTS (SELECT 1 FROM transaction_events WHERE transaction_id = transa` |

## ALTER TABLE: 1 prod, 0 test

| where | test | match | sql (first 160 chars) |
|---|---|---|---|
| src/store/migration/m00015_add_projects_archived_at.rs:8 |  | `ALTER TABLE` | `ALTER TABLE projects ADD COLUMN archived_at TEXT;` |

## DDL (CREATE TABLE/INDEX): 15 prod, 1 test

| where | test | match | sql (first 160 chars) |
|---|---|---|---|
| src/store/migration/m00001_create_projects.rs:8 |  | `CREATE TABLE` | `CREATE TABLE projects ( id TEXT PRIMARY KEY NOT NULL, root TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')), updat` |
| src/store/migration/m00002_create_project_workspaces.rs:8 |  | `CREATE TABLE` | `CREATE TABLE project_workspaces ( id TEXT PRIMARY KEY NOT NULL, project_id TEXT NOT NULL REFERENCES projects(id), path TEXT NOT NULL, created_at TEXT NOT NULL D` |
| src/store/migration/m00003_create_authors.rs:8 |  | `CREATE TABLE` | `CREATE TABLE authors ( id TEXT PRIMARY KEY, author_type TEXT NOT NULL DEFAULT 'human', name TEXT NOT NULL, email TEXT, created_at TEXT NOT NULL DEFAULT (strftim` |
| src/store/migration/m00004_create_tasks.rs:8 |  | `CREATE TABLE` | `CREATE TABLE tasks ( id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id), title TEXT NOT NULL, priority INTEGER, status TEXT NOT NULL DEFAULT ` |
| src/store/migration/m00005_create_artifacts.rs:8 |  | `CREATE TABLE` | `CREATE TABLE artifacts ( id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id), title TEXT NOT NULL, body TEXT NOT NULL DEFAULT '', metadata TEX` |
| src/store/migration/m00006_create_iterations.rs:8 |  | `CREATE TABLE` | `CREATE TABLE iterations ( id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id), title TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active', des` |
| src/store/migration/m00007_create_tags.rs:8 |  | `CREATE TABLE` | `CREATE TABLE tags ( id TEXT PRIMARY KEY, label TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')), updated_at TEXT N` |
| src/store/migration/m00008_create_entity_tags.rs:8 |  | `CREATE TABLE` | `CREATE TABLE entity_tags ( entity_id TEXT NOT NULL, entity_type TEXT NOT NULL, tag_id TEXT NOT NULL REFERENCES tags(id), created_at TEXT NOT NULL DEFAULT (strft` |
| src/store/migration/m00009_create_notes.rs:8 |  | `CREATE TABLE` | `CREATE TABLE notes ( id TEXT PRIMARY KEY, entity_id TEXT NOT NULL, entity_type TEXT NOT NULL, author_id TEXT REFERENCES authors(id), body TEXT NOT NULL, created` |
| src/store/migration/m00010_create_relationships.rs:8 |  | `CREATE TABLE` | `CREATE TABLE relationships ( id TEXT PRIMARY KEY, rel_type TEXT NOT NULL, source_id TEXT NOT NULL, source_type TEXT NOT NULL, target_id TEXT NOT NULL, target_ty` |
| src/store/migration/m00011_create_iteration_tasks.rs:8 |  | `CREATE TABLE` | `CREATE TABLE iteration_tasks ( iteration_id TEXT NOT NULL REFERENCES iterations(id), task_id TEXT NOT NULL REFERENCES tasks(id), phase INTEGER NOT NULL DEFAULT ` |
| src/store/migration/m00012_create_transactions.rs:8 |  | `CREATE TABLE` | `CREATE TABLE transactions ( id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id), author_id TEXT REFERENCES authors(id), command TEXT NOT NULL,` |
| src/store/migration/m00013_create_transaction_events.rs:8 |  | `CREATE TABLE` | `CREATE TABLE transaction_events ( id TEXT PRIMARY KEY, transaction_id TEXT NOT NULL REFERENCES transactions(id), before_data TEXT, event_type TEXT NOT NULL, row` |
| src/store/migration/m00014_create_sync_digests.rs:8 |  | `CREATE TABLE` | `CREATE TABLE sync_digests ( project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE, relative_path TEXT NOT NULL, digest TEXT NOT NULL, created_at TE` |
| src/store/migration.rs:69 |  | `CREATE TABLE` | `CREATE TABLE IF NOT EXISTS _migrations ( version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'` |
| src/store.rs:433 | y | `CREATE TABLE` | `CREATE TABLE test (id INTEGER PRIMARY KEY)` |

## sqlite_master / schema introspection: 0 prod, 0 test

none

## ESCAPE-less LIKE with || concatenation: 2 prod, 0 test

| where | test | match | sql (first 160 chars) |
|---|---|---|---|
| src/store/repo/resolve.rs:250 |  | `\|\|` | `SELECT id FROM {ident} WHERE id LIKE ?1 \|\| '%' AND {filter}` |
| src/store/repo/resolve.rs:252 |  | `\|\|` | `SELECT id FROM {ident} WHERE id LIKE ?1 \|\| '%'` |

## Dynamic SQL (format! placeholders): 53 prod, 3 test

| where | test | match | sql (first 160 chars) |
|---|---|---|---|
| src/store/migration/m00004_create_tasks.rs:8 |  | `{}` | `CREATE TABLE tasks ( id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id), title TEXT NOT NULL, priority INTEGER, status TEXT NOT NULL DEFAULT ` |
| src/store/migration/m00005_create_artifacts.rs:8 |  | `{}` | `CREATE TABLE artifacts ( id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id), title TEXT NOT NULL, body TEXT NOT NULL DEFAULT '', metadata TEX` |
| src/store/migration/m00006_create_iterations.rs:8 |  | `{}` | `CREATE TABLE iterations ( id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id), title TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active', des` |
| src/store/repo/artifact.rs:51 |  | `{idx}` | `id IN (SELECT et.entity_id FROM entity_tags et INNER JOIN tags t ON t.id = et.tag_id WHERE et.entity_type = 'artifact' AND t.label = ?{idx})` |
| src/store/repo/artifact.rs:59 |  | `{where_clause}` | `SELECT {SELECT_COLUMNS} FROM artifacts WHERE {where_clause} ORDER BY created_at DESC` |
| src/store/repo/artifact.rs:365 |  | `{set_clause}` | `UPDATE artifacts SET {set_clause} WHERE id = ?{idx}` |
| src/store/repo/entity/delete.rs:572 |  | `{select_columns}` | `SELECT {select_columns} FROM {table} WHERE id = ?1` |
| src/store/repo/entity/delete.rs:782 |  | `{holders}` | `SELECT entity_id, entity_type, tag_id, created_at FROM entity_tags WHERE entity_type = ?1 AND entity_id IN ({holders})` |
| src/store/repo/entity/delete.rs:824 |  | `{holders}` | `SELECT iteration_id, task_id, phase, created_at FROM iteration_tasks WHERE iteration_id IN ({holders})` |
| src/store/repo/entity/delete.rs:853 |  | `{holders}` | `SELECT iteration_id, task_id, phase, created_at FROM iteration_tasks WHERE task_id IN ({holders})` |
| src/store/repo/entity/delete.rs:884 |  | `{holders}` | `SELECT id, entity_id, entity_type, author_id, body, created_at, updated_at FROM notes WHERE entity_type = ?1 AND entity_id IN ({holders})` |
| src/store/repo/entity/delete.rs:941 |  | `{select_columns}` | `SELECT {select_columns} FROM {table} WHERE id IN ({holders})` |
| src/store/repo/entity/delete.rs:997 |  | `{source_holders}` | `SELECT id, rel_type, source_id, source_type, target_id, target_type, created_at, updated_at FROM relationships WHERE (source_type = ?1 AND source_id IN ({source` |
| src/store/repo/entity/delete.rs:1050 |  | `{holders}` | `DELETE FROM entity_tags WHERE entity_type = ?1 AND entity_id IN ({holders})` |
| src/store/repo/entity/delete.rs:1072 |  | `{holders}` | `DELETE FROM iteration_tasks WHERE iteration_id IN ({holders})` |
| src/store/repo/entity/delete.rs:1090 |  | `{holders}` | `DELETE FROM iteration_tasks WHERE task_id IN ({holders})` |
| src/store/repo/entity/delete.rs:1118 |  | `{holders}` | `DELETE FROM notes WHERE entity_type = ?1 AND entity_id IN ({holders})` |
| src/store/repo/entity/delete.rs:1146 |  | `{table}` | `DELETE FROM {table} WHERE id IN ({holders})` |
| src/store/repo/entity/delete.rs:1176 |  | `{source_holders}` | `DELETE FROM relationships WHERE (source_type = ?1 AND source_id IN ({source_holders})) OR (target_type = ?1 AND target_id IN ({target_holders}))` |
| src/store/repo/iteration.rs:186 |  | `{idx}` | `id IN (SELECT et.entity_id FROM entity_tags et INNER JOIN tags t ON t.id = et.tag_id WHERE et.entity_type = 'iteration' AND t.label = ?{idx})` |
| src/store/repo/iteration.rs:195 |  | `{where_clause}` | `SELECT {SELECT_COLUMNS} FROM iterations WHERE {where_clause} ORDER BY created_at DESC` |
| src/store/repo/iteration.rs:345 |  | `{placeholders}` | `SELECT iteration_id, MAX(phase) FROM iteration_tasks WHERE iteration_id IN ({placeholders}) GROUP BY iteration_id` |
| src/store/repo/iteration.rs:385 |  | `{placeholders}` | `SELECT it.iteration_id, t.status, COUNT(*) FROM iteration_tasks it JOIN tasks t ON t.id = it.task_id WHERE it.iteration_id IN ({placeholders}) GROUP BY it.itera` |
| src/store/repo/iteration.rs:833 |  | `{set_clause}` | `UPDATE iterations SET {set_clause} WHERE id = ?{idx}` |
| src/store/repo/iteration.rs:1526 | y | `{priority_sql}` | `INSERT INTO tasks (id, project_id, title, priority) VALUES (?1, ?2, ?3, {priority_sql})` |
| src/store/repo/note.rs:153 |  | `{placeholders}` | `SELECT {SELECT_COLUMNS} FROM notes WHERE entity_type = ?1 AND entity_id IN ({placeholders}) ORDER BY entity_id, created_at DESC` |
| src/store/repo/note.rs:252 |  | `{set_clause}` | `UPDATE notes SET {set_clause} WHERE id = ?{idx}` |
| src/store/repo/note.rs:482 | y | `{}` | `INSERT INTO artifacts (id, project_id, title, body, created_at, updated_at, metadata) VALUES (?1, ?2, 'A', '', '2024-01-01T00:00:00Z', '2024-01-01T00:00:00Z', '` |
| src/store/repo/project.rs:140 |  | `{ident}` | `SELECT COUNT(*) FROM {ident} WHERE project_id = ?1` |
| src/store/repo/project.rs:537 |  | `{ident}` | `SELECT id FROM {ident} WHERE project_id = ?1` |
| src/store/repo/purge.rs:288 |  | `{pid}` | `SELECT r.id FROM relationships r WHERE ( NOT EXISTS ( SELECT 1 FROM tasks t WHERE t.id = r.source_id AND r.source_type = 'task' UNION ALL SELECT 1 FROM iteratio` |
| src/store/repo/purge.rs:509 |  | `{table}` | `SELECT 1 FROM {table} WHERE id = ?1 LIMIT 1` |
| src/store/repo/purge.rs:1349 | y | `{table}` | `SELECT COUNT(*) FROM {table}` |
| src/store/repo/relationship.rs:220 |  | `{placeholders}` | `SELECT {SELECT_COLUMNS} FROM relationships WHERE (source_type = ?1 AND source_id IN ({placeholders})) OR (target_type = ?1 AND target_id IN ({placeholders}))` |
| src/store/repo/resolve.rs:250 |  | `{ident}` | `SELECT id FROM {ident} WHERE id LIKE ?1 \|\| '%' AND {filter}` |
| src/store/repo/resolve.rs:252 |  | `{ident}` | `SELECT id FROM {ident} WHERE id LIKE ?1 \|\| '%'` |
| src/store/repo/search.rs:161 |  | `{i}` | `EXISTS (SELECT 1 FROM entity_tags JOIN tags ON tags.id = entity_tags.tag_id WHERE tags.label = ?{i} AND entity_tags.entity_id = {table}.id AND entity_tags.entit` |
| src/store/repo/search.rs:193 |  | `{i}` | `NOT EXISTS (SELECT 1 FROM entity_tags JOIN tags ON tags.id = entity_tags.tag_id WHERE tags.label = ?{i} AND entity_tags.entity_id = {table}.id AND entity_tags.e` |
| src/store/repo/search.rs:233 |  | `{}` | `LOWER(status) IN ({})` |
| src/store/repo/search.rs:266 |  | `{}` | `LOWER(status) NOT IN ({})` |
| src/store/repo/search.rs:284 |  | `{col}` | `{col} LIKE ?{i}` |
| src/store/repo/search.rs:329 |  | `{where_clause}` | `SELECT id, project_id, title, body, metadata, archived_at, created_at, updated_at FROM artifacts WHERE {where_clause} ORDER BY created_at DESC` |
| src/store/repo/search.rs:375 |  | `{where_clause}` | `SELECT id, project_id, title, status, description, metadata, completed_at, created_at, updated_at FROM iterations WHERE {where_clause} ORDER BY created_at DESC` |
| src/store/repo/search.rs:420 |  | `{where_clause}` | `SELECT id, project_id, title, priority, status, description, assigned_to, metadata, resolved_at, created_at, updated_at FROM tasks WHERE {where_clause} ORDER BY` |
| src/store/repo/tag.rs:444 |  | `{placeholders}` | `SELECT t.id, t.label, t.created_at, t.updated_at, et.entity_id FROM entity_tags et INNER JOIN tags t ON t.id = et.tag_id WHERE et.entity_type = ?1 AND et.entity` |
| src/store/repo/task.rs:55 |  | `{idx}` | `assigned_to IN (SELECT id FROM authors WHERE name = ?{idx})` |
| src/store/repo/task.rs:62 |  | `{idx}` | `id IN (SELECT et.entity_id FROM entity_tags et INNER JOIN tags t ON t.id = et.tag_id WHERE et.entity_type = 'task' AND t.label = ?{idx})` |
| src/store/repo/task.rs:71 |  | `{where_clause}` | `SELECT {SELECT_COLUMNS} FROM tasks WHERE {where_clause} ORDER BY created_at DESC` |
| src/store/repo/task.rs:449 |  | `{set_clause}` | `UPDATE tasks SET {set_clause} WHERE id = ?{idx}` |
| src/store/repo/transaction.rs:540 |  | `{ident}` | `DELETE FROM {ident} WHERE id = ?1` |
| src/store/repo/transaction.rs:558 |  | `{ident}` | `DELETE FROM {ident} WHERE {}` |
| src/store/repo/transaction.rs:601 |  | `{ident}` | `UPDATE {ident} SET {} WHERE {}` |
| src/store/repo/transaction.rs:626 |  | `{ident}` | `INSERT OR IGNORE INTO {ident} ({}) VALUES ({})` |
| src/web/handlers/graph.rs:364 |  | `{placeholders}` | `SELECT iteration_id, task_id, phase FROM iteration_tasks WHERE iteration_id IN ({placeholders}) ORDER BY iteration_id, phase, created_at` |
| src/web/handlers/graph.rs:408 |  | `{placeholders}` | `SELECT id, rel_type, source_id, source_type, target_id, target_type, created_at, updated_at FROM relationships WHERE (source_type = 'task' AND source_id IN ({pl` |
| src/web/handlers/graph.rs:465 |  | `{}` | `SELECT {} FROM tasks WHERE project_id = ?1 AND id IN ({placeholders}){task_filter} ORDER BY created_at, title` |

