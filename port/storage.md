# gest storage: database, `.gest/` sidecars and config

This page tells a porter what gest 0.6.0 writes to disk and how it finds it. A port must write the same files and the same rows.
All facts come from the Rust source at `<gest>`, a checkout of gest at commit c684949, and from runs of the oracle binary `oracle/gest-rust`.
Scripts in `port/scripts/` make every dump on this page, so you can run them again after the source changes.

| Script | Output |
|---|---|
| `port/scripts/schema_dump.sh` | `port/storage/schema.sql`, `port/storage/pragmas.txt`, `port/storage/fresh_layout.txt` |
| `port/scripts/migrations_dump.py` | `port/storage/migrations.md` |
| `port/scripts/sql_features.py` | `port/storage/sql_features.md`, `port/storage/sql_literals.tsv` (every SQL literal in `src/**`) |
| `port/scripts/sync_examples.sh` | `port/storage/examples/.gest/**`, `examples/db_rows.txt`, `examples/tree.txt`, `examples/commands.log` |

Every script runs the oracle with `env -i`, a temporary `HOME`, temporary `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, `XDG_CACHE_HOME`, `XDG_STATE_HOME` and `GEST_CONFIG`. No script reads or writes real user data.

## 1. Fresh database

The oracle existed, so the schema below is a real dump and not a reading of the migrations.
`gest init` makes the database at `$XDG_DATA_HOME/gest/gest.db`. `gest init --local` makes `<cwd>/.gest/gest.db` and `<cwd>/.gest/project.yaml` instead, and it touches no global file.
`port/storage/fresh_layout.txt` lists the files of both runs. After the process exits, no `-wal` or `-shm` file is left.

Facts from `port/storage/schema.sql` and `port/storage/pragmas.txt`:

| Item | Value |
|---|---|
| Tables | 15: `_migrations` plus 14 from migrations (`projects`, `project_workspaces`, `authors`, `tasks`, `artifacts`, `iterations`, `tags`, `entity_tags`, `notes`, `relationships`, `iteration_tasks`, `transactions`, `transaction_events`, `sync_digests`) |
| Explicit indexes | 15 (plus the automatic indexes of `PRIMARY KEY` and `UNIQUE`) |
| Triggers, views, virtual tables | none |
| `PRAGMA user_version` | 0 (not used; `_migrations` tracks the version) |
| `PRAGMA journal_mode` | `wal` (stored in the file) |
| `PRAGMA foreign_keys` | 0 in a new `sqlite3` connection; gest sets it to ON on each connection |
| `PRAGMA page_size` | 4096 |
| `PRAGMA encoding` | UTF-8 |
| `PRAGMA application_id` | 0 |
| `PRAGMA auto_vacuum` | 0 |
| `PRAGMA synchronous` | 1 (NORMAL, the default for WAL; gest does not set it) |
| `PRAGMA schema_version` | 31 after 15 migrations |
| Rows after `init` | `_migrations` 15, `projects` 1, every other table 0 |
| `.gest/gest.db` schema | identical to the global one |

The `_migrations` rows after a fresh `init`:

```
1|create_projects|2026-12-28T04:01:53.740Z
2|create_project_workspaces|2026-12-28T04:01:53.742Z
...
15|add_projects_archived_at|2026-12-28T04:01:53.766Z
```

`sqlite_master` keeps the exact text of each `CREATE` statement, including its indentation. The `projects` table shows `, archived_at TEXT)` at the end, because SQLite splices an `ALTER TABLE ... ADD COLUMN` into the stored text.
If a port must produce a byte-identical `sqlite_master`, copy the SQL strings with their whitespace from the Rust files. `port/storage/schema.sql` is the reference.

### Settings that each connection applies

`Db::connect` in `src/store.rs:74` runs these steps on every new connection:

1. `conn.busy_timeout(5 s)` (`BUSY_TIMEOUT`, `src/store.rs:41`).
2. `PRAGMA journal_mode = WAL`, only for a file database (`src/store.rs:78`). The code reads the result rows and drops them.
3. `PRAGMA foreign_keys = ON` (`src/store.rs:81`).

No other PRAGMA runs in production code. The tests also use `PRAGMA defer_foreign_keys = ON` (`src/store/repo/transaction.rs:1542`).

## 2. Migrations

`src/store/migration.rs` holds the runner and the ordered list `MIGRATIONS`. Each migration lives in `src/store/migration/m000NN_<name>.rs` as `Migration { name, sql, version }`.

The runner works in this order:

1. It runs `CREATE TABLE IF NOT EXISTS _migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')))`.
2. For each migration in list order, it runs `SELECT 1 FROM _migrations WHERE version = ?1`. A found row skips the migration.
3. Otherwise it runs `conn.execute_batch(sql)`, then `INSERT INTO _migrations (version, name) VALUES (?1, ?2)`.

The runner opens no transaction. Each statement of a batch commits on its own, and the `_migrations` insert is a separate statement. A crash between the batch and the insert leaves a table without its `_migrations` row, and the next run then fails on `CREATE TABLE`.
`store::open_with_gest_dir` runs the migrations on every process start, before any command. The runner never removes or rolls back a migration, and gest has no down migrations.

All 15 migrations, with the SQL dedented, are in `port/storage/migrations.md`. The table gives the summary.

| v | name | file | effect |
|---|---|---|---|
| 1 | create_projects | m00001_create_projects.rs:8 | `projects(id PK NOT NULL, root UNIQUE, created_at, updated_at)` |
| 2 | create_project_workspaces | m00002_create_project_workspaces.rs:8 | `project_workspaces`, `UNIQUE(path, project_id)`, index on `path` |
| 3 | create_authors | m00003_create_authors.rs:8 | `authors`, `author_type` default `'human'`, unique index `(name, email)` |
| 4 | create_tasks | m00004_create_tasks.rs:8 | `tasks`, status default `'open'`, metadata default `'{}'`, 2 indexes |
| 5 | create_artifacts | m00005_create_artifacts.rs:8 | `artifacts`, index on `project_id` |
| 6 | create_iterations | m00006_create_iterations.rs:8 | `iterations`, status default `'active'`, 2 indexes |
| 7 | create_tags | m00007_create_tags.rs:8 | `tags(label UNIQUE)` |
| 8 | create_entity_tags | m00008_create_entity_tags.rs:8 | `entity_tags`, PK `(entity_type, entity_id, tag_id)`, index on `tag_id` |
| 9 | create_notes | m00009_create_notes.rs:8 | `notes`, index `(entity_type, entity_id)` |
| 10 | create_relationships | m00010_create_relationships.rs:8 | `relationships`, 2 indexes and a unique index on all 5 key columns |
| 11 | create_iteration_tasks | m00011_create_iteration_tasks.rs:8 | `iteration_tasks`, PK `(iteration_id, task_id)`, phase default 1 |
| 12 | create_transactions | m00012_create_transactions.rs:8 | `transactions`, index on `project_id` |
| 13 | create_transaction_events | m00013_create_transaction_events.rs:8 | `transaction_events`, index on `transaction_id` |
| 14 | create_sync_digests | m00014_create_sync_digests.rs:8 | `sync_digests`, PK `(project_id, relative_path)`, `ON DELETE CASCADE` |
| 15 | add_projects_archived_at | m00015_add_projects_archived_at.rs:8 | `ALTER TABLE projects ADD COLUMN archived_at TEXT;` |

Every `created_at` and `updated_at` column has the default `strftime('%Y-%m-%dT%H:%M:%fZ', 'now')`. Polymorphic columns (`entity_id`, `source_id`, `target_id`, `row_id`) have no foreign key.

## 3. SQL features beyond basic CRUD

`port/scripts/sql_features.py` finds every Rust string literal in `src/**` that looks like SQL. It found 462 literals, and 246 of them lie outside `#[cfg(test)]`.
`port/storage/sql_features.md` lists each hit with its `file:line`. `port/storage/sql_literals.tsv` holds every literal on one line. The table counts the hits outside tests.

| Feature | Uses | Where (production) |
|---|---|---|
| FTS, `MATCH`, virtual tables | 0 | none |
| JSON functions (`json_*`, `->>`) | 0 | none; metadata JSON is parsed in Rust |
| Triggers | 0 | one test only, `src/web.rs:967` (`RAISE(ABORT, ...)`) |
| CTE, `WITH`, recursive | 0 | none |
| `RETURNING` | 0 | none |
| `ON CONFLICT ... DO UPDATE` (UPSERT) | 11 | `src/store/sync/digest.rs:100`; sync import for artifacts, notes, authors, iterations, relationships, tags, tasks |
| `ON CONFLICT(id) DO NOTHING` | 1 | `src/store/sync/entities/event.rs:29` |
| `INSERT OR IGNORE` | 7 | `repo/iteration.rs:135`, `repo/tag.rs:121`, `repo/transaction.rs:626` (undo replay, dynamic table), sync tag and phase links |
| `INSERT OR REPLACE`, `REPLACE INTO` | 0 | none |
| Date and time functions | 15 | only the `strftime('%Y-%m-%dT%H:%M:%fZ','now')` defaults in DDL; tests also use `datetime('now')` |
| `COLLATE` | 0 | none |
| `LIKE` | 6 | id prefix match `id LIKE ?1 \|\| '%'` (`repo/resolve.rs:250,252`), `repo/task.rs:284`, `repo/artifact.rs:218`, `repo/iteration.rs:440`; text search `{col} LIKE ?` with `%text%` (`repo/search.rs:284`) |
| `GLOB`, `ESCAPE` | 0 | none, so `%` and `_` in a search text act as wildcards |
| `LOWER()` | 2 | `LOWER(status) IN (...)` in `repo/search.rs:233,266` |
| Window functions | 0 | none |
| `GROUP BY` with `COUNT`, `MAX` | 4 | `repo/iteration.rs:345,385,591`, `repo/task.rs:329` |
| `UNION ALL`, `NOT EXISTS` | 2 | orphan relationship purge, `repo/purge.rs:274,288` |
| `IN (SELECT ...)`, `EXISTS` | 16 | tag filters, search, sync export of notes and relationships |
| `DISTINCT` | 3 | `repo/project.rs:445`, `repo/tag.rs:147`, `sync/entities/relationship.rs:104` |
| `LIMIT` | 3 | `repo/project.rs:445`, `repo/purge.rs:509`, `repo/transaction.rs:126` |
| Dynamic SQL from `format!` | 53 | table names, `IN` placeholder lists, filter clauses |
| PRAGMA | 2 | `journal_mode = WAL`, `foreign_keys = ON` in `src/store.rs` |
| Transactions | see below | `BEGIN IMMEDIATE`, `COMMIT`, `ROLLBACK`, `SAVEPOINT gest_undo` |
| Foreign key actions | 1 | `sync_digests.project_id ... ON DELETE CASCADE`; all other foreign keys have no action |

SQLite `LIKE` is case-insensitive for ASCII letters only. A port to another engine must keep that rule for search.

### Transactions and savepoints

Most commands run each statement in autocommit mode. These places open a transaction:

- `store::begin_write` (`src/store.rs:222`) runs `BEGIN IMMEDIATE`. Its callers are `task create --batch` (`cli/commands/task/create.rs:222`) and `artifact create --batch` (`cli/commands/artifact/create.rs:171`). They run `COMMIT` on success and `ROLLBACK` on error.
- `repo::transaction::undo` (`src/store/repo/transaction.rs:381`) checks `conn.is_autocommit()`. In autocommit it uses `BEGIN IMMEDIATE`, `COMMIT` and `ROLLBACK`. Inside a caller's transaction it uses `SAVEPOINT gest_undo`, `RELEASE gest_undo` and `ROLLBACK TO gest_undo`.
- Sync import and sync export run in no transaction. Each upsert and each digest write commits on its own.

## 4. libsql

`Cargo.toml` asks for `libsql = { version = "0.9", default-features = false, features = ["core", "remote"] }`, and `Cargo.lock` pins 0.9.30.
The `core` feature gives the bundled local SQLite. The `remote` feature compiles the Hrana HTTP client, but the build has no `tls` feature, so the client cannot reach a server.

Gest calls these libsql APIs and no others:

| API | Use |
|---|---|
| `libsql::Builder::new_local(path).build()` | open `gest.db` (`src/store.rs:267`; tests at `:333`) |
| `Database::connect()` | one new connection per `Db::connect` call |
| `Connection::busy_timeout(Duration)` | 5 seconds |
| `Connection::execute`, `query`, `execute_batch` | all SQL; `execute_batch` only for migrations |
| `Connection::is_autocommit()` | undo chooses between `BEGIN IMMEDIATE` and a savepoint |
| `Rows::next`, `Row::get`, `Row::get_value` | read rows |
| `libsql::params!`, `params_from_iter`, `libsql::Value` | bind parameters |

Gest never calls `Builder::new_remote`, `new_remote_replica`, `new_synced_database` or `Database::sync`.
A configured `database.url`, or a `database.host` from which `url()` builds one, makes `open_with_gest_dir` fail with `config::Error::RemoteDatabaseUnsupported` (`src/store.rs:256`, message in `src/config.rs`). So no command needs a database server.

Three commands use the network, and none of them touches storage:

- `gest version` asks GitHub for the release list (`cli/commands/version.rs:38`).
- `gest self-update` downloads a release from GitHub.
- `gest serve` fetches Gravatar images to `<cache_dir>/avatars/<hash>` (`src/store/avatar_cache.rs`). An entry lives 7 days, and the URL is `https://www.gravatar.com/avatar/<hash>?d=identicon&s=160`.

### Value formats in the database

| Kind | Format | Source |
|---|---|---|
| Id | 32 characters from `k` to `z`. Each byte becomes two characters, high nibble first, through the alphabet `zyxwvutsrqponmlk` (`z`=0, `k`=15). 16 random bytes. The short form is the first 8 characters. | `src/store/model/primitives/id.rs` |
| Timestamp written by Rust | `DateTime<Utc>::to_rfc3339()`, for example `2026-12-28T04:02:37.721240+00:00`. chrono prints 0, 3, 6 or 9 fraction digits (`AutoSi`). | repo code, `examples/db_rows.txt` |
| Timestamp from a SQL default | `strftime('%Y-%m-%dT%H:%M:%fZ','now')`, for example `2026-12-28T04:02:39.342Z` (3 digits, `Z`) | rows that the code inserts without `created_at`: `_migrations`, `entity_tags` and `iteration_tasks` from sync import, `sync_digests.created_at` |
| Timestamp in YAML and JSON | chrono serde, for example `2026-12-28T04:02:37.721240Z` (`Z`, `AutoSi` digits) | sidecar files, `before_data` JSON |
| Tombstone `deleted_at` | `to_rfc3339()` string, so `+00:00` | `src/store/sync/tombstone.rs` |
| Reading timestamps | `DateTime::parse_from_rfc3339`, which takes both `Z` and `+00:00` | everywhere |
| `metadata` | JSON text, `{}` when empty; keys sorted by `serde_json` | `tasks`, `artifacts`, `iterations` |
| `priority` | INTEGER 0 to 4, or NULL. 0 critical, 1 high, 2 medium, 3 low, 4 lowest | `primitives/priority.rs` |
| Task status | `open`, `in-progress`, `done`, `cancelled`; the parser also takes `in_progress` and `inprogress` | `primitives/task_status.rs` |
| Iteration status | `active`, `completed`, `cancelled` | `primitives/iteration_status.rs` |
| `rel_type` | `blocks`, `blocked-by`, `parent-of`, `child-of`, `relates-to` | `primitives/relationship_type.rs` |
| `entity_type`, `source_type`, `target_type` | `task`, `artifact`, `iteration` | `primitives/entity_type.rs` |
| `author_type` | `human`, `agent` | `primitives/author_type.rs` |
| `transaction_events.event_type` | `created`, `modified`, `deleted` | `repo/transaction.rs` |
| `transaction_events.semantic_type` | NULL, or a value such as `created`, `status-change`, `priority-change`, `phase-change`, `archived` (grep, not a closed list) | `repo/*.rs` |
| `transaction_events.before_data` | JSON of the whole row before the change, or of the key columns of a join row | `examples/db_rows.txt` |
| `projects.root`, `project_workspaces.path` | the absolute path as `to_string_lossy` gives it | `repo/project.rs` |

One table can mix both timestamp formats. For example, `sync_digests.created_at` uses the SQL default and `synced_at` uses `to_rfc3339()`.

## 5. Project-local `.gest/` and the global data directory

### How gest chooses the database file

`main.rs:run` opens the store before it knows the project. `store::open_with_gest_dir` (`src/store.rs:252`) picks the first directory that applies:

1. The data-dir override: `GEST_STORAGE__DATA_DIR`, then `storage.data_dir` from config. Each must be an absolute path, or gest ignores it with a warning.
2. The startup `.gest` directory. For `init --local`, gest makes `<cwd>/.gest` first. Otherwise gest walks from cwd up to `/` and takes the first `.gest` that is a directory (`find_ancestor_gest_dir`, `main.rs:202`).
3. The default data directory, `dir_spec::data_home()/gest`.

Gest creates the directory and opens `<dir>/gest.db`. So a project in local mode keeps its database inside `.gest/`, next to the sidecar files. Gest writes no `.gitignore`.

### How gest finds the project

`resolve_project` (`main.rs:141`) runs after the migrations:

1. It looks for a `projects` row whose `root` equals cwd, or a `project_workspaces` row whose `path` equals cwd (`repo::project::find_by_path`, exact string match). It does not walk up the tree for this step.
2. If a row matches, the sync directory is `<root>/.gest` when that directory exists.
3. If no row matches, gest walks up from cwd to the first `.gest` directory. If its `project.yaml` exists and has no `deleted_at`, gest finds the project by that id or creates it with root `<.gest parent>` (`find_or_create_from_synced_project`). Otherwise there is no project.

Gest does not look for a git root. A project made by plain `init` is found only from its exact root directory or a registered workspace path.
`repo::project::create` reuses the id and timestamps from an existing `.gest/project.yaml`, and then rewrites that file directly without the digest cache.

### Base directories from `dir_spec` 0.5.3

Each function takes the XDG variable only when it holds an absolute path. Otherwise it uses `$HOME` plus the default for the platform.

| Function | Variable | macOS default | Linux default |
|---|---|---|---|
| `data_home()` | `XDG_DATA_HOME` | `~/Library/Application Support` | `~/.local/share` |
| `config_home()` | `XDG_CONFIG_HOME` | `~/Library/Application Support` | `~/.config` |
| `cache_home()` | `XDG_CACHE_HOME` | `~/Library/Caches` | `~/.cache` |

Gest adds `gest` to each base. On macOS with no XDG variables, the data, the config and the legacy hash directories all share `~/Library/Application Support/gest/`.

| Purpose | Path |
|---|---|
| Global database | `<data_home>/gest/gest.db` |
| Global config | `$GEST_CONFIG`, else `<config_home>/gest/config.toml` |
| Cache | `GEST_STORAGE__CACHE_DIR`, else `storage.cache_dir`, else `<cache_home>/gest`; avatars go in `avatars/` |
| Local database | `<project>/.gest/gest.db` |
| Sidecars | `<project>/.gest/**` |

### Environment variables

| Variable | Effect | Read in |
|---|---|---|
| `GEST_CONFIG` | path of the global config file | `config/env.rs`, `config/loader.rs:91` |
| `GEST_STORAGE__DATA_DIR` | data-dir override; absolute only | `config/storage.rs` |
| `GEST_STORAGE__CACHE_DIR` | cache dir; absolute only | `config/storage.rs` |
| `GEST_STORAGE__SYNC` | `false` turns sync off; `typed_env` bool words such as `1`, `yes`, `on` | `config/storage.rs` |
| `GEST_LOG__LEVEL` | log level name or `0` to `5` | `config/log.rs` |
| any other `GEST_A__B` | sets config key `a.b` (see section 7) | `config/loader.rs` `merge_env` |
| `GEST_PAGER`, `PAGER` | pager command | `io/pager.rs` |
| `EDITOR`, `VISUAL` | editor | `io/editor.rs` |
| `USER` | author name when git has no `user.name` | `io/git.rs` |
| `XDG_DATA_HOME`, `XDG_CONFIG_HOME`, `XDG_CACHE_HOME`, `HOME` | base directories | `dir_spec` |

`git config user.name` and `git config user.email` give the human author, so `HOME`, `GIT_CONFIG_*` and the cwd repository also change what gest writes.

## 6. Sidecar sync under `.gest/`

Sync copies the rows of one project between SQLite and files in `<root>/.gest/`. ADR-0016 in the gest repository names this layout.

### When import and export happen

Sync is on when `storage.sync_enabled()` is true (the default), a project was found, and its `.gest` directory exists (`main.rs:104`).

1. **Import** runs once per process, after the project is found and before the command (`Db::import_if_needed`). An import error is logged as a warning and does not stop the command.
2. The command runs.
3. **Export** runs after the command returns `Ok` (`Db::export_if_needed`). A failed command skips the export. An export error is also only a warning.
4. `gest serve` holds `web_write_lock` around each web write. It calls `import_now` before the write and `export_now` after it, and both return their errors.

### Order of the adapters

`src/store/sync/orchestrator.rs` calls one adapter for each entity kind. Each import step and each export step stops the run at its first error.

| Step | Import order (`import_all`) | Export order (`export_all`) |
|---|---|---|
| 1 | author | project |
| 2 | project | author |
| 3 | tag | tag |
| 4 | task (then task notes) | task (then task notes) |
| 5 | artifact (then artifact notes) | artifact (then artifact notes) |
| 6 | iteration (then iteration notes) | iteration (then iteration notes) |
| 7 | relationship | relationship |
| 8 | event | event |

### File layout (`src/store/sync/paths.rs`)

| Kind | Path under `.gest/` | Format |
|---|---|---|
| project | `project.yaml` | YAML |
| author | `author/<id>.yaml` | YAML |
| tag | `tag/<id>.yaml` | YAML |
| task | `task/<id>.yaml` | YAML |
| task note | `task/notes/<note_id>.yaml` | YAML |
| artifact | `artifact/<id>.md` | `---\n` YAML front matter `---\n`, then the markdown body |
| artifact note | `artifact/notes/<note_id>.yaml` | YAML |
| iteration | `iteration/<id>.yaml` | YAML |
| iteration note | `iteration/notes/<note_id>.yaml` | YAML |
| relationship | `relationship/<id>.yaml` | YAML |
| event | `event/<yyyy-mm>/<event_id>.yaml`, where the shard comes from the UTC `created_at` as `{:04}-{:02}` | YAML |
| database | `gest.db` (local mode only) | SQLite |

All ids are full 32-character ids. The `sync_digests.relative_path` key uses `/` on every platform, as in `task/notes/<id>.yaml`.

### YAML encoding

The `yaml_serde` crate (0.10) writes every file. Keys come out in the order of the struct fields. Block style, `- ` list items without indentation and `{}` for an empty map follow from that crate. Gest adds a final `\n` when the output lacks one.
A field marked `skip_serializing_if` is left out when it is empty. Timestamps use chrono serde (`...Z`).

| Kind | Fields in order; `?` marks a field left out when empty |
|---|---|
| project | `archived_at?`, `deleted_at?`, `id`, `created_at`, `updated_at` |
| author | `deleted_at?`, `id`, `name`, `email?`, `author_type`, `created_at`, `updated_at` |
| tag | `deleted_at?`, `id`, `label` |
| task | `deleted_at?`, `id`, `title`, `status`, `priority?` (u8), `assigned_to?`, `description?` (empty string), `tags?` (labels sorted), `metadata?` (JSON null only), `created_at`, `updated_at`, `resolved_at?` |
| note (all three) | `deleted_at?`, `id`, `entity_id`, `author_id?`, `body`, `created_at`, `updated_at` |
| artifact front matter | `deleted_at?`, `id`, `title`, `tags?`, `metadata?`, `archived_at?`, `created_at`, `updated_at` |
| iteration | `deleted_at?`, `id`, `title`, `status`, `description?`, `tags?`, `phases?` (list of `{phase: u32, tasks: [id]}`, by phase then task id), `metadata?`, `created_at`, `updated_at`, `completed_at?` |
| relationship | `deleted_at?`, `id`, `rel_type`, `source_type`, `source_id`, `target_type`, `target_id` |
| event | `deleted_at?`, `id`, `table_name`, `row_id`, `event_type`, `semantic_type`, `old_value?`, `new_value?`, `created_at` |

An empty `metadata` object is not null, so it appears as `metadata: {}`. Notes, relationships and events carry no tags.
Gest parses an `Id` field through `From<String>`, which panics on a bad id. So a malformed id in a sidecar file crashes gest and does not give a parse error.

### Export rules

- Every adapter writes through `yaml::write_cached` (`src/store/sync/yaml.rs`), or `write_artifact_file` for artifacts. The adapter serializes the value, computes the digest and compares it with `sync_digests` for `(project_id, relative_path)`. An equal digest skips the write.
- Otherwise the adapter creates the parent directories, writes the file with `fs::write` (not atomic), and upserts the digest with `synced_at = now`.
- The digest is the lowercase hex SHA-256 of the exact bytes of the file (`src/store/sync/digest.rs`).
- A file that changed on disk while its row did not is not rewritten, because only the cached digest is compared.
- Export queries sort by `id`. Project-scoped kinds export only rows of the project. **Authors and tags export every row in the database**, so in a shared global database the `.gest/` of one project receives the authors and tags of all projects.
- Relationships export when the source or the target is a task, an artifact or an iteration of the project.
- Events export only rows with a non-NULL `semantic_type` whose transaction belongs to the project. `before_data` is never exported.
- After writing, each adapter removes orphan files. An orphan is a file whose stem is no live id and that carries no non-null top-level `deleted_at`. Gest deletes the file and its digest row. Notes, authors, tags, relationships and events walk their directory recursively. Tasks, artifacts and iterations check only the top level of their directory, so the `notes/` subdirectory is left alone.

### Import rules

- Each adapter walks its directory for `*.yaml` (or `*.md` for artifacts), recursively, in sorted path order. The task and iteration walks skip their `notes/` subdirectory.
- A file with a `deleted_at` value deletes the row by id. For an iteration, gest first deletes its `iteration_tasks` rows.
- Otherwise gest upserts with `INSERT ... ON CONFLICT(id) DO UPDATE`. The update leaves `created_at` and `project_id` as they are. A note update changes only `body` and `updated_at`.
- Tags in a file replace the links of the entity. Gest deletes all `entity_tags` of the entity, finds each label or creates a tag with a new random id, and inserts the link with `INSERT OR IGNORE`. The new link rows get the SQL default `created_at`.
- Phases replace all `iteration_tasks` of the iteration in the same way.
- A project file updates `archived_at`, `created_at` and `updated_at` and keeps the `root` in the database. A new project row takes `root = <.gest parent>`.
- Events create one synthetic `transactions` row with `command = 'sync import'` and `undone_at = created_at = now`. Then gest inserts each event with `ON CONFLICT(id) DO NOTHING`. The synthetic row is deleted only when no event file was read. So **each command in a project that has an `event/` directory adds one `sync import` row**, as `examples/db_rows.txt` shows.

### Tombstones (`src/store/sync/tombstone.rs`)

Deleting a task, an artifact, an iteration or a project does not remove its file. Gest parses the file as a generic YAML value, adds or overwrites `deleted_at` as an RFC 3339 string, and writes it back. Other keys keep their order, and the new key goes last.
An artifact keeps its body after the front matter. Other clones read the tombstone on their next import and delete the row. Notes, tags, authors, relationships and events have no tombstone writer, so their files go away as orphans on export.

### Examples from the oracle

`port/scripts/sync_examples.sh` ran `init --local` and made three tasks with priority, tags, metadata, notes from a human and an agent, and a `blocks` link.
It then made an artifact with a tag, metadata and a note, an iteration with two phases, and a task link to the artifact. Last, it claimed one task and deleted another.
`port/storage/examples/tree.txt` lists the tree, and `examples/db_rows.txt` shows the matching rows. Gest has no CLI command for iteration notes, so no iteration note file exists. Its format is the note format above.

`project.yaml`:

```yaml
id: nmtkpyqsnvvzwrkywlvyxuupvlqosmry
created_at: 2026-12-28T04:02:37.721240Z
updated_at: 2026-12-28T04:02:37.721240Z
```

`author/oquvlrlqkmvzspyowzmqkupnyvrnvput.yaml` (an agent author has no `email` line):

```yaml
id: oquvlrlqkmvzspyowzmqkupnyvrnvput
name: Example Human
email: human@example.com
author_type: human
created_at: 2026-12-28T04:02:38.238563Z
updated_at: 2026-12-28T04:02:38.238563Z
```

`tag/mksulxnkssqysvwvuumntslswrrrxwow.yaml`:

```yaml
id: mksulxnkssqysvwvuumntslswrrrxwow
label: backend
```

`task/wqlqrxusykvltoqlmspwkyprxknuprws.yaml`:

```yaml
id: wqlqrxusykvltoqlmspwkyprxknuprws
title: First task
status: in-progress
priority: 1
assigned_to: oquvlrlqkmvzspyowzmqkupnyvrnvput
description: Do the first thing
tags:
- api
- backend
metadata:
  owner: alice
  review:
    done: true
  size: 3
created_at: 2026-12-28T04:02:37.860955Z
updated_at: 2026-12-28T04:02:39.237850Z
```

`task/notes/xtltlovxoymwqwsussvouzvoumtnotuk.yaml`:

```yaml
id: xtltlovxoymwqwsussvouzvoumtnotuk
entity_id: wqlqrxusykvltoqlmspwkyprxknuprws
author_id: lvtkwozovzwyoyxkzoupkrorktrwsptw
body: A note by an agent.
created_at: 2026-12-28T04:02:38.269409Z
updated_at: 2026-12-28T04:02:38.269409Z
```

`task/luoslxlzlzvvqwsxtovwzqwozkqosvsl.yaml`, a tombstone. Note the `+00:00` and the key at the end:

```yaml
id: luoslxlzlzvvqwsxtovwzqwozkqosvsl
title: Doomed task
status: open
metadata: {}
created_at: 2026-12-28T04:02:38.014025Z
updated_at: 2026-12-28T04:02:38.014025Z
deleted_at: 2026-12-28T04:02:39.359382+00:00
```

`artifact/mzpnovwupnsqxoyvrqkkvonkzlnslnvt.md`:

```markdown
---
id: mzpnovwupnsqxoyvrqkkvonkzlnslnvt
title: Design spec
tags:
- spec
metadata:
  kind: adr
created_at: 2026-12-28T04:02:38.365997Z
updated_at: 2026-12-28T04:02:38.365997Z
---
# Design spec

Body of the spec.
```

`artifact/notes/xyzwxpxpyxtmznotuvlpxlmzuptnztrx.yaml`:

```yaml
id: xyzwxpxpyxtmznotuvlpxlmzuptnztrx
entity_id: mzpnovwupnsqxoyvrqkkvonkzlnslnvt
author_id: oquvlrlqkmvzspyowzmqkupnyvrnvput
body: Artifact note.
created_at: 2026-12-28T04:02:38.458469Z
updated_at: 2026-12-28T04:02:38.458469Z
```

`iteration/plsmmvxnulyomqmsuswtmvsqmmtnruym.yaml`:

```yaml
id: plsmmvxnulyomqmsuswtmvsqmmtnruym
title: Sprint 1
status: active
description: First sprint
tags:
- sprint
phases:
- phase: 1
  tasks:
  - wqlqrxusykvltoqlmspwkyprxknuprws
- phase: 2
  tasks:
  - wmtlqypqmtrkuwqttxplokoutkrrporx
metadata:
  goal: ship
created_at: 2026-12-28T04:02:38.843024Z
updated_at: 2026-12-28T04:02:38.843024Z
```

`relationship/yosouqmtsnxxrqzxykoknstryrqzqyxo.yaml`:

```yaml
id: yosouqmtsnxxrqzxykoknstryrqzqyxo
rel_type: blocks
source_type: task
source_id: wqlqrxusykvltoqlmspwkyprxknuprws
target_type: task
target_id: wmtlqypqmtrkuwqttxplokoutkrrporx
```

`event/2026-12/sovlounyzmqktyvnqtrymsyuploqkmsv.yaml`:

```yaml
id: sovlounyzmqktyvnqtrymsyuploqkmsv
table_name: tasks
row_id: wqlqrxusykvltoqlmspwkyprxknuprws
event_type: modified
semantic_type: status-change
old_value: open
new_value: in-progress
created_at: 2026-12-28T04:02:39.238314Z
```

## 7. Config files (TOML)

### Search order and merge

`config::load` (`src/config/loader.rs`) builds one TOML table. Each later layer wins:

1. The global file, `$GEST_CONFIG` or `<config_home>/gest/config.toml`.
2. For each directory from `/` down to cwd, first `<dir>/.config/gest.toml`, then `<dir>/.gest.toml`. A file nearer to cwd wins.
3. `GEST_*` environment variables.

A missing file is skipped. A file with bad TOML stops gest with an error. `merge_tables` merges nested tables key by key, and any other value replaces the old value. Arrays are replaced, not joined.

Gest maps a variable to a key in this way. It strips `GEST_`, splits the rest on `__` and lowercases each part, so `GEST_SERVE__PORT=8080` sets `serve.port`.
The value becomes a string when `Settings` accepts a string at that key. Otherwise it becomes the first of bool (`typed_env` words), integer or float that fits.

Gest skips `GEST_CONFIG`, any variable that names a table (for example `GEST_PAGER`), and any variable that nests under a key that is not a table.
After the merge, `Settings` is built with `#[serde(default)]` at each level. An unknown key is ignored, but a key with the wrong type is an error.

### Keys

| Key | Type | Default | Notes |
|---|---|---|---|
| `storage.data_dir` | path | unset | absolute only, else ignored with a warning |
| `storage.cache_dir` | path | unset | absolute only |
| `storage.sync` | bool | `true` | `GEST_STORAGE__SYNC` also read directly |
| `database.url` | string | unset | any value makes every command fail with `RemoteDatabaseUnsupported` |
| `database.host` | string | unset | builds `scheme://[user[:pass]@]host[:port]`, so it also fails |
| `database.scheme` | string | `sqlite` (only inside `url()`) | |
| `database.port` | u16 | unset | |
| `database.username`, `database.password`, `database.auth_token` | string | unset | never used for a connection |
| `log.level` | `off`, `error`, `warn`, `info`, `debug`, `trace`, or 0 to 5 | `warn` | `GEST_LOG__LEVEL` wins; `-v`, `-vv` and `-vvv` win over both |
| `pager.command` | string | unset | `""` clears an inherited value |
| `pager.enabled` | bool | `true` | |
| `serve.bind_address` | IP address | `127.0.0.1` | |
| `serve.port` | u16 | `2300` | |
| `serve.open` | bool | `true` | |
| `serve.debounce_ms` | u64 | `2000` | |
| `serve.log_level` | level | unset | |
| `serve.csrf_signing_key` | hex string (32 bytes) | unset | `gest serve` makes one and writes it to the global config file |
| `colors.palette.<slot>` | color | unset | slots `accent`, `border`, `error`, `primary`, `primary.dark`, `primary.light`, `success`, `text`, `text.dim`, `text.muted`, `warning`; an unknown slot prints a warning |
| `colors.overrides.<token>` | color, or a table `{fg, bg, bold, dim, italic, underline}` | unset | token names are in `src/ui/style.rs` |

A color is a name such as `red` or `bright_black`, or `#RRGGBB`.

### Writers

- `gest config set <key> <value>` (`cli/commands/config/set.rs`) writes the first `.gest.toml` or `.config/gest.toml` it finds from cwd upward. With no such file it writes `<cwd>/.gest.toml`. With `--global` it writes the global file. It parses the value as `true`, `false`, an integer, a finite float or a string. It writes with `toml::to_string_pretty`, which drops comments.
- `gest serve` adds `[serve] csrf_signing_key` to the global file.

## 8. Legacy data and `gest migrate --from v0.4`

Gest 0.6 has no older SQLite schema to upgrade. The only legacy reader is `gest migrate --from v0.4 [--path DIR]` in `src/cli/commands/migrate/`. It imports the v0.4 flat files into the current project and creates the project for cwd when there is none.

### Where it looks (`discover.rs`)

A directory counts as legacy when it has a `tasks/`, `artifacts/` or `iterations/` subdirectory. `--path` skips the search. Otherwise gest checks these places in order:

1. `<cwd>/.gest/`
2. `.gest/` in each ancestor of cwd
3. `<data_home>/gest/<hash>/`, where `<hash>` is the first 8 bytes of SHA-256 of `canonicalize(cwd)` as 16 lowercase hex characters

### The v0.4 format (`v0_4.rs`)

| Path | Format | Fields read |
|---|---|---|
| `tasks/*.toml`, `tasks/resolved/*.toml` | TOML, one task per file | `id` (required), `title`, `status` (required), `description`, `priority` (u8), `assigned_to` (author name), `tags` (array), `[metadata]` table, `[[notes]]` with `author`, `author_email`, `author_type` (`agent` or other) and `body`, `[[links]]` with `ref` and `rel`; `resolved_at` is read but not imported |
| `artifacts/*.md`, `artifacts/archive/*.md` | `---\n` front matter `\n---\n`, then the body | `title`, `created_at`, `updated_at` (all required), `id` (else the file stem), `type` (becomes a tag), `tags` (YAML list or comma string), `archived_at` (archive folder only, else `updated_at`) |
| `iterations/*.toml`, `iterations/resolved/*.toml` | TOML | `title` (required), `id` (else the file stem), `description`, `tags`, `[metadata]`, `tasks` (refs), `[[notes]]`, `[[links]]` |

A link ref is `tasks/<id>`, `artifacts/<id>` or `iterations/<id>`. An iteration's task ref may also be a bare id. Its file name stem is the legacy id.
The artifact front matter goes through a small line parser, not a YAML library. It reads `key: value` pairs, removes quotes, and joins `- item` lines with commas.

A v0.4 task file from the tests:

```toml
id = "zyxwvutsrqponmlkzyxwvutsrqponmlk"
title = "Test task"
description = "A description"
status = "open"
priority = 1
assigned_to = "agent-1"
tags = ["bug", "urgent"]
created_at = "2026-01-01T00:00:00Z"
updated_at = "2026-01-02T00:00:00Z"

[metadata]
custom_key = "value"

[[notes]]
author = "alice"
author_email = "alice@example.com"
body = "A note on this task"
```

### Import rules

- The order is tasks, then artifacts, then iterations, then all links. Files are read in sorted order, one directory level only.
- Every entity gets a new id and new timestamps. The legacy `created_at` and `updated_at` are not kept.
- An unknown status leaves the default `open`. An `assigned_to` name becomes a human author found or created by name.
- Every task of an iteration joins phase 1. An `artifacts/...` entry in an iteration's `tasks` becomes a `relates-to` link.
- v0.4 wrote each link on both ends. The import keeps one row for each pair. Between two iterations it keeps both rows.
- A file that does not parse is skipped and counted. A link that does not resolve, or that has an unknown `rel`, is logged and skipped.

## Surprises for the porter

- In local mode the database lives in `.gest/gest.db`, inside the directory that users commit. Gest writes no `.gitignore` entry for it.
- `gest init --help` says that `--local` writes `project.json`, but the file is `project.yaml`.
- Each command in a synced project with events adds one `sync import` row to `transactions`.
- Sync import deletes and inserts the tag links and phase rows of every synced entity on each command. Their `created_at` then changes to the SQL default format.
- The database mixes `+00:00` and `Z` timestamps, and the fraction has 3, 6 or 9 digits.
- In a shared global database, the export writes the authors and tags of all projects into the `.gest/` of each project.
- Migrations are not atomic, and `user_version` stays 0.
- A project tombstone import runs `DELETE FROM projects` with foreign keys on, before the task and artifact tombstones. From a reading of the code, the delete can fail while rows still point at the project, and the failure is only a warning. No run checked this case.
