# Porting gest to Blood

This handbook is for the agents who port gest from Rust to Blood. It says how to build, where code goes,
how to write each kind of code that gest needs, and which traps to avoid. A scout wrote it after running
every snippet and command on Blood 0.0.19 on macOS arm64. A claim that was not run carries the mark
**unverified**.

Terms used on this page:

- **`<gest>`** is a checkout of the gest source, and **`<repo>`** is this repository. The scripts in
  `port/scripts/` read `<gest>` from `$GEST_SRC`, and default to `../gest` next to the repository.
- **The oracle** is the Rust binary `oracle/gest-rust`, gest 0.6.0, built from `<gest>`
  at commit c684949 with `CARGO_TARGET_DIR=<repo>/oracle/target cargo build --release --locked`.
- **The store** is Blood's compiled database, `.blood/` in each package.
- **A spike** is a small package under `spike/` that proves one hard part. Each spike has passing tests.
- **A service** is a Blood interface that a function lists in `needs { ... }`. A root (`main` or a `test`)
  wires it with `provide { ... } { ... }`.
- **A linear value** is a value that the code must consume once, for example with `close(move x)`.

`port/README.md` and `port/modules.md` hold the inventory, the 12 work packages and their layers. The
present page covers the language and the toolchain.

## Toolchain

Put Blood on the path first.

```sh
export PATH=$HOME/.blood/bin:$PATH
```

| Command | What it does |
|---|---|
| `blood check` | Type-checks the package. |
| `blood lint` | Lints. It exits 1 on a warning and 0 on advice only. |
| `BLOOD_NO_VERDICT_CACHE=1 blood test` | Runs every test and ignores cached verdicts. |
| `blood test 'exact test name'` or `blood test -k TEXT` | Runs some tests. A partial name is refused as an unknown target. |
| `blood test --update` | Rewrites the expected text of each failing `std.r#test.expect` call in place. |
| `blood build -o grest` | Builds the binary `./grest`. `.gitignore` already ignores `/grest`. |
| `blood pkg add NAME --caps A,B [--allow-ffi]` then `blood pkg lock` | Adds and locks one of Blood's own packages. |
| `blood map --sig 'ns.*'`, `blood show --docs SYM`, `blood show SYM` | Lists signatures, reads docs, reads source. |
| `blood guide TOPIC` | Reads a guide, for example `testing`, `traps`, `ffi` or `std`. |

Measured times on macOS arm64 follow.

| Package | check | test, no cache | build |
|---|---|---|---|
| New 1-file package | 0.67 s | 2.9 s | 1.3 s |
| Skeleton, 3.5k lines plus http, md, toml, yaml, watch | 1.4 s | 5.0 to 9.7 s, 22 tests | 2.4 to 4.7 s |
| Synthetic, 49k lines in 200 modules, 600 tests | 2.0 s cold, 0.04 s warm | 9.1 s | 1.2 s |
| `spike/sqlite` with bsqlite | | 17 s | 24 s |

In the 49k-line package, `check` took 0.16 s after a one-file edit. `blood test` took 3.2 s after the
same edit, because it ran the 100 tests that reach the changed file. A warm `blood test` with all
verdicts cached took 0.01 s.

## Package layout and the namespace rule

The root package is `gest`, with entry `gest.main`, and `blood build -o grest` names the binary. A namespace
does not depend on the directory, so the port uses one fixed rule:

- **One namespace per Rust module file.** `src/store/repo/task.rs` becomes `store/repo/task.blood` with
  `namespace gest.store.repo.task`. `src/store.rs` becomes `store.blood` with `namespace gest.store`.
- **Tests sit beside the code.** `store/repo/task_tests.blood` opens the same namespace and holds only
  `test` blocks and `priv` helpers.
- **Names are full paths.** Blood has no imports. Inside `gest.store.repo.task`, a bare name finds only that
  namespace. Write `gest.store.model.task.Task` for anything else. Rust `pub use` re-exports do not
  exist in the port, so callers name the defining module.
- **A child namespace hides a package.** Inside namespace `N`, Blood reads a qualified name `X.f` as
  `N.X.f` when that definition exists. Only when it does not exist does `X.f` mean the package `X`. When
  `N.X` defines a type `T`, `X.T` is `N.X.T`, even for a member that only the package's `T` has. Blood
  does not search the parent or sibling namespaces of `N`, and a function named `X` hides nothing.
- **So no namespace segment after `gest` may be a package name.** The reserved names are `std`, `cli`
  (the std argument parser, which code names without `std.`), and every package in `package.lock`,
  which are `ansi`, `http`, `md`, `schedule`, `semver`, `tls`, `toml`, `walk`, `watch` and `yaml`. Also reserved
  are `json`, `time`, `log`, `regex`, `diff`, `fuzzy`, `csv` and `terminal`, which name Blood packages
  that gest may add. `config` and `ui` stay allowed while no package of that name is a dependency.
  `python3 port/scripts/namespace_collisions.py` lists every namespace that breaks the rule and exits 1.
  Run it before you add a package, too.

A Rust module with a reserved name keeps its file path, and its namespace takes the name in the
table below. Every agent uses these names.

| Rust file | Blood file | Namespace |
|---|---|---|
| `src/cli.rs`, `src/cli/**` | `cli.blood`, `cli/**` | `gest.cmdline`, `gest.cmdline.commands.task.create` and so on: `cli` becomes `cmdline` |
| `src/store/sync/yaml.rs` | `store/sync/yaml.blood` | `gest.store.sync.yaml_file` |
| `src/config/log.rs` | `config/log.blood` | `gest.config.log_settings` |
| `src/ui/json.rs` | `ui/json.blood` | `gest.ui.json_output` |

`src/ui/markdown.rs`, `src/ui/markdown/*` and `src/web/markdown.rs` keep the namespaces `gest.ui.markdown`
and `gest.web.markdown`, because the markdown package is `md`. No gest namespace may be `md`.

The skeleton has these files now. Most files with logic have a sibling `_tests.blood`.

```text
package.blood  package.lock  blood-lint.json  main.blood  c/gest_sqlite.c
config.blood  store.blood  web.blood  cli.blood
store/sqlite.blood  store/model/{primitives,task}.blood  store/repo/task.blood  store/sync/yaml.blood (gest.store.sync.yaml_file)
ui/style.blood  actions/transition.blood  io/git.blood
cli/help.blood  cli/commands/task.blood  cli/commands/task/create.blood
web/assets.blood  web/handlers/task.blood  web/templates/{html,tasks_model,list_content}.blood
tests/integration/  (a nested package: black-box tests of ./grest)
fixtures/  spike/  tools/  port/  oracle/
```

A directory with its own `package.blood` is a nested package. The root package skips it, and it has its
own store. `spike/*` and `tests/integration` are nested packages.

## The manifest

`package.blood` below is locked, and `blood check`, `blood lint`, `blood test` and `blood build` pass with it.

```blood
Package {
    name: "gest"
    version: "0.6.0"
    entry: "gest.main"
    deps: [
        Dep { name: "http", source: .Blood, caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler] }
        Dep { name: "md", source: .Blood }
        Dep { name: "toml", source: .Blood }
        Dep { name: "yaml", source: .Blood }
        Dep { name: "semver", source: .Blood }
        Dep { name: "watch", source: .Blood, caps: [.Clock, .Env, .Fs], allow_ffi: true }
    ]
    grants: [
        Grant { via: ["http", "schedule"], caps: [.Clock] }
        Grant { via: ["http", "tls"], caps: [.Fs] }
        Grant { via: ["http", "tls.io"], caps: [.Fs, .Net] }
        Grant { via: ["watch", "walk"], caps: [.Env, .Fs], allow_ffi: true }
    ]
    ffi: Ffi {
        symbols: ["gs_*"]
        common: Link { c_sources: ["c/gest_sqlite.c"], libs: ["sqlite3"] }
    }
}
```

`blood-lint.json` holds `{"allow": ["unwired_export"]}`. Without it, `blood lint` fails on every public
function that no root calls yet.

## Rust to Blood

Each row was run in a spike or in the skeleton.

| Rust | Blood |
|---|---|
| `Result<T, E>`, `?` | `fn f() -> T fails { E1, E2 }`, and `?` propagates. A tail call that fails also needs `?`. |
| `match r { Ok, Err }` | `match (try f()) { .Ok(x) => .., .Err(e) => .. }`. `try` takes one failure type. For two or more, write `let r: Option<T> = try f()`. |
| `unwrap_or` | `x ?? default`. Both sides of `??` must have the same type, so `Option ?? Option` fails. |
| `if let Some(x) = o` | `if o is .Some(x) { .. }`, or `let .Some(x) = o else { .. }`. |
| `enum E { A(T) }` | Named-field variants `A { x: T }`. The `cli.Command` derive refuses tuple variants. |
| `trait`, `impl T for S` | The same words. A trait method is called as `T.name(x)` in generic code. |
| `fn f<T: Tr>(xs: &[T])` | `fn f<T: Tr>(xs: Vec<T>)`. An array literal is `[T; N]`, so annotate `let v: Vec<T> = [..]`. |
| closures, `iter().map()` | `xs.sort_by(\|a, b\| b.cmp(a))`, and `[f(x) for x in xs]` for a map. |
| `String`, `&str` | `str` for both. A slice `s[0..8]` is a `str`. There is no `+`; write `"${a}${b}"` or `s.push(b)`. |
| `x as u64` | `x.to_u64()`. Blood has no `as`. |
| `let mut` | `let`. Locals are mutable until borrowed. |
| `HashMap` | `Map<K, V>`. It keeps insertion order. `m.keys()` returns a `Vec`. |
| `BTreeMap` order | Sort the keys with `keys.sort()`, or insert in sorted order. |
| `#[derive(Serialize)]` | `@derive(std.Json)`. Field order is key order. |
| `skip_serializing_if = "Option::is_none"` | `@std.Json(omit_empty)` on the field. |
| `serde_json::Value` field | `@std.Json(raw)` on a `str` field that holds JSON text with sorted keys. |
| `async`, tokio | Services plus `std.tasks`: `scope { let t = fork { .. }; Task.join(move t) }` under `provide { std.tasks.Tasks = std.tasks.PoolTasks }`. The http server runs its own event loop. |
| `thiserror` error enum | A `@derive(Show) pub struct` or enum per error, listed in `fails { .. }`. |
| `Drop` | A linear struct plus `defer X.close(move x)`. Use `errdefer` only when no later code moves `x`. |
| `include_str!`, rust-embed | Not in Blood. Run `tools/embed_assets.py`, which writes `pub const` raw strings and `asset(path)`. |

## SQLite

**Use the system libsqlite3 through the C shim in `c/gest_sqlite.c`.** The wrapper is
`store/sqlite.blood` (`gest.store.sqlite`). `Conn.open` turns on WAL, foreign keys and a 5 s busy timeout,
as `Db::connect` does, and `Conn.close` closes. The values are `Val.Null`, `Int`, `Real`, `Text` and `Blob`.

| Blood | Rust | What it does |
|---|---|---|
| `c.execute(sql, params)` | `conn.execute` | Runs one statement and returns the number of changed rows |
| `c.query(sql, params)` | `conn.query` | Runs one statement and returns every row |
| `c.exec(sql)` | `conn.execute(sql, ())` | `execute` without parameters |
| `c.exec_batch(sql)` | `conn.execute_batch` | Runs every statement in order. Use it only to apply a migration, as `src/store/migration.rs:91` does |
| `c.begin_write()`, `c.commit()`, `c.rollback()` | `store::begin_write`, `COMMIT`, `ROLLBACK` | `BEGIN IMMEDIATE` waits up to the busy timeout for another writer |
| `c.is_autocommit()` | `conn.is_autocommit()` | True when no transaction is open |
| `c.savepoint(n)`, `c.release(n)`, `c.rollback_to(n)` | `SAVEPOINT`, `RELEASE`, `ROLLBACK TO` | `n` must be an SQL identifier |
| `c.atomically(n, { => .. })` | the frame of `repo::transaction::undo` | See below |

`c.atomically(n, body)` runs `body` as one unit. In autocommit it opens `BEGIN IMMEDIATE` and ends with
`COMMIT`. Inside a caller's transaction it uses `SAVEPOINT n` and `RELEASE n`. When `body` or the commit
fails, it rolls back every change of the unit, and the caller's transaction stays open. It never runs
`RELEASE` after a failed `ROLLBACK TO`.

Use it for `task create --batch`, `artifact create --batch` and
`undo`. A deferred `BEGIN` that reads first fails at once with code 517 under WAL when another connection
has written, so write only after `begin_write`.

The wrapper is stricter than libsql in five ways:

- `execute`, `query` and `exec` fail with code 21 (MISUSE) when SQL other than whitespace, comments
  and `;` follows the first statement. libsql runs the first statement and drops the rest without a word.
- They fail with code 25 (RANGE) when the statement's parameter count differs from `params.len()`.
  libsql binds what it gets and leaves the rest NULL.
- They fail with code 21 on SQL with no statement. Every call fails with code 21 when the SQL or the
  path holds a NUL byte, before SQLite sees it.
- A read of text that is not UTF-8 fails with code 20 (MISMATCH). libsql's `get::<String>` panics on it.
- Bound text keeps a NUL byte, and a read returns the whole text. libsql's read stops at the first NUL.
  gest never writes such text.

Each rule is a test in `store/sqlite_tests.blood`. A further test there holds the write lock from a second
process, the `sqlite3` command line tool, and shows that `begin_write` waits for it and does not fail.

The shim passes the following checks. Each check is a test in `spike/sqlite_ffi/lite_tests.blood`.

- WAL, foreign keys (an FK violation gives extended code 787), `DEFAULT (strftime(.., 'now'))` with the real clock.
- `ON CONFLICT DO UPDATE`, `INSERT OR IGNORE`, `RETURNING`, `LIKE ?2 || '%'`.
- Correlated `NOT EXISTS (.. UNION ALL ..)`, `WITH RECURSIVE`, `json_extract`.
- `BEGIN IMMEDIATE`, `SAVEPOINT`, `ROLLBACK TO`, `RELEASE`, `COMMIT`, `ALTER TABLE ADD COLUMN`.

The database file works in both directions with the oracle. The Blood binary read a database that the
oracle wrote. It then wrote a task with gest's 11-column INSERT. `sqlite3` read the task, and
`PRAGMA integrity_check` returned `ok`. `gest-rust task list --all` and `task show` printed the task.

```blood
pub fn main() -> u8 needs { std.sys.Host } {
    provide { gest.store.sqlite.Lite } { run(gest.cmdline.parse_process()) }
}
```

```blood
test "create then list through libsqlite3" {
    provide { std.sys.Host, gest.store.sqlite.Lite } {
        let t = std.r#test.TempDir.with_prefix("repo")?
        defer std.r#test.TempDir.close_quiet(move t)
        let c = gest.store.open("${t.path()}/gest.db")?
        defer gest.store.sqlite.Conn.close(move c)
        let made: Option<gest.store.model.task.Task> = try create(c, "First", .Some(1), 1798430554107973000)
        assert made is .Some(_)
    }
}
```

Do not use `bsqlite`, the pure-Blood engine. `spike/sqlite` shows the gaps:

- It refuses any `DEFAULT (expr)` with `Error.Unsupported`, and every gest table has one. So it cannot open a gest database for writing.
- It fails the correlated `NOT EXISTS (.. UNION ALL ..)` of `purge.rs` with `Error.NotFound`.
- Its clock for `'now'` is frozen at `2026-12-15 16:00:00` until `db.set_clock_wall_ns(..)`.
- Its README lists no `WITH RECURSIVE`, no RIGHT or FULL join, no GLOB or REGEXP, and few correlated subqueries.

gest itself uses no FTS, no JSON functions, no triggers and no recursive CTE in production SQL. Timestamps
in the database use chrono's `to_rfc3339()`, which `gest.store.model.primitives.rfc3339_db` reproduces.
JSON output uses the `Z` form with microseconds. On Linux the build needs the libsqlite3 headers
(**unverified**).

## HTTP server

`spike/http` and `web.blood` serve with the `http` package. The spike checked every row below with curl
and with two tests.

| Need | Blood |
|---|---|
| Routes and path parameters | `b.add(http.Method.Get, "/tasks/{id}", ROUTE_TASK)?`, then `req.route_id()` and `req.param(0)` |
| Catch-all | `"/static/*path"` |
| Query string | `http.Form.get_cloned(http.Form.parse(query), key)` over `req.query()` |
| Form POST | `http.Form.parse(body)` over `req.body_bytes()` |
| Cookies, headers | `http.Cookie.get(req.header("cookie") ?? "", "gest_csrf")`, `http.Cookie.format(..)`, `.with_header(..)` |
| 404, 405 | `http.unmatched_response(req)` |
| SSE | `b.add_stream(..)`, `http.SseHub.subscribe(meta.conn_id, "reload")`, `http.SseHub.publish("reload", http.SseFrame { event: "ping", data: "reload" })` |
| Graceful stop | `server.run_on_signals(signals)?` drains on SIGINT and SIGTERM; `handle.shutdown()` drains from a handler |
| Embedded files | `python3 tools/embed_assets.py gest.web.assets <gest>/templates live.js forms.js > web/assets.blood` |

```blood
provide { http.Ticker.None, http.SseHub.Memory(http.SseHubConfig { max_pending_per_conn: 16 }), http.WorkerLane.None, http.PipeLane.None } {
    let (server, handle) = http.BoundServer.bind(http.ServerConfig { port, drain_ms: 500 })?
    defer handle.release()
    // Not `?`: a failure here would leave the linear `server` unconsumed.
    std.sys.Stdio.write_out("listening on 127.0.0.1:${server.port()}\n") ?? ()
    provide { Gest(handle.share()) } {
        server.run_on_signals(signals)?
    }
}
```

The handler is a layer, `pub layer Gest(move handle: http.ServerHandle): http.Exchange`, with
`fn routes(mut b: http.RouterBuilder)` and `fn handle(meta, mut req, _body) -> http.Outcome`. Default
cookie options are `Path=/; SameSite=Lax; Secure; HttpOnly`. gest sets `SameSite=Strict` on `gest_csrf`,
so set it in `http.CookieOptions` (**unverified**). Server tests connect with
`std.sys.Net.connect(std.sys.SocketAddr.v4(std.sys.Ipv4Addr.from_bits(http.LOOPBACK), port), .None)`
from a `fork`. See `web_tests.blood`.

## HTML templates

Blood has no template engine. **Port each askama template to a render function**, generated by
`tools/askama_to_blood.py` and then fixed by hand. The output of the `tasks/list_content.html` port
equals the oracle's `/tasks/_list?status=all` byte for byte, 4486 bytes. See
`web/templates/list_content_tests.blood`.

```sh
python3 tools/askama_to_blood.py <gest>/templates/tasks/list_content.html \
  gest.web.templates.tasks render_list_content gest.web.templates.tasks.ListContent gest.web.templates.Html \
  > web/templates/list_content.blood
```

The tool copies literal text byte for byte, CRLF included.

It handles `{{ e }}` with escaping, `|safe`,
`|pluralize`, `if`, `elif`, `else`, `if let Some(x) = e`, `for`, `let`, and askama's whitespace markers
`-`, `+` and `~`. A name bound by `for` or `if let` is a local only inside its block. The tool inlines
`include`. A template with blocks becomes a function that takes each block as an `Option<str>` argument,
and `.None` renders the default. A child template (`extends`) renders each block into a buffer and calls
the parent function, `render_base` by default. A hand pass then does these steps:

1. Turn Rust getters into fields or methods, e.g. `row.task.status()` into `row.task.status`.
2. Define the context structs, e.g. `ListContent` and `TaskRow` in `tasks_model.blood`.
3. Give the parent function a context type that the child can pass, if the parent uses context fields.

`gest.web.templates.Html.text` escapes as askama 0.16 does, with `&#38; &#60; &#62; &#34; &#39;`.
Askama keeps all whitespace and drops the final newline of the template file, and the tool does the same.

## Command line

gest parses its command line with its own parser, a port of clap 4.6.7's algorithm (clap_builder
`parser.rs`, `validator.rs`, `usage.rs`, `error/format.rs`, strsim's Jaro). The std `cli` derive is not
used. The parts:

| File | Namespace | What it holds |
|---|---|---|
| `cli/app.blood` | `gest.cmdline.spec` | The spec: all 93 commands of `src/cli.rs` and `src/cli/**`. The single source of truth |
| `cli/spec.blood` | `gest.cmdline.spec` | The types `Cmd`, `Arg`, `Group`, `Kind` and their builders |
| `cli/build.blood` | `gest.cmdline.build` | clap's `Command::build`: help flag, help subcommand, globals, defaults |
| `cli/parser.blood` | `gest.cmdline.parser` | The parse loop, the validator and every error message |
| `cli/usage.blood`, `cli/style.blood` | | Usage lines, styles, suggestions |
| `cli/values.blood` | `gest.cmdline.values` | The value parsers (`Kind`) with Rust's error texts |
| `cli/matches.blood` | `gest.cmdline.matches` | The result, `Matches`, and its accessors |
| `cli/strip.blood` | `gest.cmdline.strip` | anstream's colour choice and escape stripping |
| `cli/help.blood`, `cli/help_styled.blood` | | The help captures, plain and styled |
| `cli.blood` | `gest.cmdline` | `tree()`, `parse_process()`, `parse(argv)`, `finish(outcome)`, help printing |
| `cli/dump.blood` | `gest.cmdline.dump` | The fuzzers' dump: the raw parse and the typed values. Not called by the release binary |

### Declare a command

The spec already holds every command. To port a command body, do not touch the spec unless the Rust
changes. If it does, mirror the clap derive in `cli/app.blood`:

```blood
priv fn cmd_task_create() -> Cmd {
    cmd("create")
        .visible_alias("new")
        .arg(pos("title").value_name("TITLE"))
        .arg(opt("phase").long("phase").value_name("PHASE").kind(.Ranged { min: 0, max: 4294967295 }).needs_arg("iteration"))
        .arg(opt("priority").short("p").long("priority").value_name("PRIORITY").kind(.Priority))
        .arg(opt("tag").append().long("tag").value_name("TAG").kind(.TrimTag).delimiter(","))
        .arg(flag("json").short("j").long("json").value_name("JSON"))
        .group(group("Flags", ["json", "quiet", "raw"]))
        ...
}
```

- `opt` is `ArgAction::Set`, `flag` is `SetTrue`, `.count()` is `Count`, `.append()` is `Append`.
- The id is the Rust field name. A clap derive sets `value_name` on flags too; copy it, because usage
  lines name it.
- Globals (`--no-color`, `--no-pager`, `-v`) live on the root only; `build` propagates them.
- `.alias` is hidden, `.visible_alias` shows in help. `t`, `a`, `i`, `s`, `u`, `grep` and `--host` are hidden.
- The parser leaves out clap features that gest does not use. Its header lists them, for example
  external subcommands, `last`, `allow_hyphen_values`, `env` and `required_if`. Port the clap code
  before you declare one.
- Then run `cli/app_tests.blood`. It checks the spec against every capture in `port/cli-help`, both ways.

### Read the arguments

`main.blood` calls `gest.cmdline.parse_process()`, prints help, version and errors through
`gest.cmdline.finish`, and dispatches the `Run` outcome on `m.command()` (`"task create"`).
`parse_process` reads argv as bytes (`std.os.args_bytes`), as clap reads `env::args_os`. Do not read
`std.os.args()`, which turns bytes that are not UTF-8 into U+FFFD, and clap refuses them. It also takes
the program name from argv[0], as clap does, so usage lines say `gest-rust` when the binary has that
name. A command body takes the `Matches`:

```blood
pub fn run(m: gest.cmdline.matches.Matches) -> u8 needs { std.sys.Stdio } {
    let l = m.leaf()                         // the leaf command's level; m.root() is the top one
    let title = l.one("title")               // Option<str>, the parsed value
    let tags = l.many("tag")                 // Vec<str>, all values, split and trimmed
    let json = l.flag("json")                // SetTrue
    let verbosity = l.count("verbosity_level")
    let steps = l.number("steps")            // Option<u64>, for numeric kinds
    ...
}
```

- A command body gets typed values, not the user's text. Each value is what the Rust value parser
  returns, written as Rust's `Display` writes it. Do not parse a value again in a body. The fuzzers
  compare these values with the Debug of the derive struct that clap fills.

  | Kind | What `one`/`many` give | Example |
  |---|---|---|
  | Numbers (`u8`, `u32`, `u64`, `usize`, ranges) | Decimal, no sign, no leading zeros. Use `l.number(id)` | `--limit=+05` gives `"5"` |
  | Priority | The number | `-p High` gives `"1"` |
  | Task and iteration status, relationship, entity type | The `Display` name | `-s IN_PROGRESS` gives `"in-progress"` |
  | IP address | Rust's `IpAddr` `Display` | `--bind 0:0:0:0:0:0:0:1` gives `"::1"` |
  | Tag | Split at commas, each trimmed; empty parts stay | `--tag " a ,b,,c"` gives `["a", "b", "", "c"]` |
  | ValueEnum (shell, migrate version) | The value name | `--from v0.4` |
  | Path (`PathBuf`: `generate man-pages` OUTPUT_DIR, `migrate --path`) | Lossy text. Use `l.path(id)`, an `OsPath` with the exact bytes | |
  | Metadata `key=value`, ids, titles, other text | The text as typed | `--metadata a=1` gives `"a=1"` |

  Metadata values stay text because Rust infers their type in the command body
  (`meta_args::build_metadata`), not in clap. Port that inference with the body.
- Defaults are filled in.
- `l.is_present(id)` is true only for values from the command line, not for defaults.
- Global flags have the same value on every level.
- A command that is not ported yet fails with `gest.cmdline.not_ported(path)?`. That prints a
  "not ported yet" error on stderr and exits 70. Never print a fake success. `stub_gate.py` runs every
  command path in a fresh project and fails on this error.

### Help, version and colour

Help text is the verbatim capture from `port/cli-help` (plain) or `cli/help_styled.blood` (styled,
captured with `CLICOLOR_FORCE=1`). The parser picks which one. `-h` prints the short help, and `--help` and
`help …` print the long help, on stdout with exit 0; a group without its subcommand prints its short help on stderr, exit 2.
`gest` with no arguments prints the long help with the banner, before config or store load. Colour
follows anstream for help and errors (`NO_COLOR`, `CLICOLOR_FORCE`, `CLICOLOR`, TTY, `TERM`), and yansi
for the banner. `-V` prints `gest 0.6.0 (rahuldave)` after the parse.

### Checks

- `cli_tests.blood`: the parse outcomes the earlier parser got wrong, with the oracle's text.
- `port/scripts/cli_fuzz.py run --oracle oracle/gest-rust --dump D --port ./grest --port-dump P --n 20000`:
  the differential fuzzer. It needs an instrumented oracle, `cli_fuzz.py build-dump D`, which prints
  clap's `ArgMatches` and the Debug of the derive struct. It also needs the port's dump binary,
  `cli_fuzz.py build-port-dump P`, built from a copy of the tree whose `main` calls
  `gest.cmdline.dump.run`. The release binary has no dump hook.
- `tests/integration/cli_corpus.txt` is the replay corpus. It holds the oracle's stdout, stderr and exit
  status for a few thousand command lines, and the raw and typed parse of each command line that parses.
  `cli_fuzz.py corpus --oracle oracle/gest-rust --dump D --vectors KEEP` writes it. The replay needs no
  oracle (`tests/integration/cli_parity_tests.blood` and `cli/dump_tests.blood`). When the oracle is
  present, the integration test also checks that the corpus is still the oracle's.
- `stub_gate.py` fails while a command path answers "not ported yet". Build `./grest` before you run it.
- `cli_fuzz.py capture oracle/gest-rust` regenerates `cli/help_styled.blood`.
- `cli.complete` is not used. Completions and man pages are captures in `port/cli-help/generate/`.

## Formats, crypto, time and the system

Each row was run in `spike/misc` against output of the Rust crate that gest uses. The Rust side is a
reference program in the scout's scratch directory.

| Need | Blood | Result |
|---|---|---|
| JSON, compact and pretty | `std.json.encode(x)`, `std.json.encode_pretty(x)` | Same bytes as `serde_json` for a task with nested metadata |
| Markdown | `md.to_html_with(src, o)` with `o = md.Options.gfm()` and `o.unsafe_html = true` | Same as pulldown-cmark for headings, inline, lists, code and quotes. Task-list items and tables differ. |
| TOML | `toml.parse(text)?`, `doc.get_table("storage")`, `t.get_str("data_dir")` | Works |
| YAML read | `yaml.parse(text)?`, `doc.root_id()`, `doc.get(id, key)`, `doc.as_str(id)` | Reads a sync file the oracle wrote |
| YAML write | Hand-written, `gest.store.sync.yaml_file.scalar` | `yaml.emit` re-emits a parsed tree; it does not write serde's form from structs |
| SHA-256, HMAC, MD5 | `std.crypto.sha256`, `std.crypto.hmac_sha256(key, data)`, `std.crypto.md5` | Same digests as the `sha2`, `hmac` and `md5` crates |
| Display width | `std.text.str_width(s)` | Same as `unicode-width` for CJK, emoji and combining marks |
| UTC time format | `std.time.format_civil(std.time.utc(ts), "%Y-%m-%d %H:%M UTC")` | Works. No `%z` and no `%f`. |
| RFC 3339 | `std.time.parse_rfc3339(s)?`, `gest.store.model.primitives.rfc3339_db(ns)` | Works |
| Local time | `std.time.local(ts)?` | Runs. Output not compared with chrono (**unverified**). |
| Random ids | `std.sys.Random.bytes(16)?` in `gest.store.model.primitives.Id.new` | Works |
| Env vars | `std.sys.Env.var("NAME")` | Works |
| TTY | `std.sys.Stdio.is_tty(1)` | False under `blood test` |
| ANSI, OSC 8 links | Plain escapes in `gest.ui.style.paint` and `link` | Works |
| Terminal size | `std.sys.Tty.winsize(fd)` | **Unverified**: no stdout `Fd` was found |
| Processes | `std.sys.command(..)`, `std.sys.Process.run_status(cmd)?` | Works with args, cwd, env, captured stdout and stderr, and exit code |
| Child stdin | `std.sys.spawn_stdin(cmd)?`, `write_all`, `close_stdin`, `PipeChild.close` | Works |
| Editor, pager | `cmd.stdout = .Inherit`; pager through `spawn_stdin` | **Unverified** with a real terminal |
| Open a browser | `open URL` on macOS, `xdg-open URL` on Linux, through `std.sys.Process` | **Unverified** |
| Unix socket for reload | `std.sys.Unix.listen`, `connect`, `accept`, `std.sys.Net.close_quiet` | Works, with two traps below |
| File watching | `watch` package, locked and building | API not run (**unverified**) |
| HTTP client | `http` client, TLS listed as pre-alpha | **Unverified**. Fallback: run `curl` through `std.sys.Process`. |
| semver | `semver.Version.parse(s)?`, `a.cmp_precedence(b)` | Works |

gest's `serde_json` lacks the `preserve_order` feature, so every `serde_json::Value` writes its keys in
sorted order. Keep a metadata field as sorted JSON text in a `@std.Json(raw)` field. `encode_pretty`
then indents the raw text the same way serde does.

```blood
@derive(std.Json)
pub struct TaskJson {
    pub id: str
    pub title: str
    pub status: str
    pub priority: Option<u8>
    @std.Json(omit_empty)
    pub description: Option<str>
    pub tags: Vec<str>
    @std.Json(raw)
    pub metadata: str
    pub created_at: str
}
```

```blood
let cmd = std.sys.command("sh")
cmd.args = ["-c", "echo out-$$GEST_X; pwd; echo err >&2; exit 3"]
cmd.cwd = t.path()
cmd.env = .Some(["GEST_X=1", "PATH=/usr/bin:/bin"])
cmd.stdout = .Capture
cmd.stderr = .Capture
let o = std.sys.Process.run_status(cmd)?
assert o.status == .Code { code: 3 }
```

## Tests

**Unit tests** go in the sibling `_tests.blood` file. `blood test` runs them with the package root as
the current directory, and this repository holds a live `.gest/` project. They also see the real HOME.
So **a test that reads the environment or resolves a directory must run in a sandbox**, made with
`gest.testing` in `testing.blood`:

- Wire `std.sys.Env.Fixed(gest.testing.env(t.path())?)`. It holds HOME, XDG_CONFIG_HOME, XDG_DATA_HOME,
  XDG_STATE_HOME, XDG_CACHE_HOME, TMPDIR and PATH, all inside the temp dir, and no `GEST_*` variable.
  `gest.testing.env_with_gest` adds the five `GEST_*` paths, also inside the temp dir.
- Call `gest.testing.make_dirs(t.path())?`, and pass the directory that it returns wherever the code
  takes a current directory. Code under test takes its current directory as a parameter. It never asks
  the process, because the process's current directory is the repository.
- Do not let such a test read `std.sys.Host`'s own environment, and do not give it a relative path.

`io/git_tests.blood` has this test:

```blood
test "gest::io::git::tests::git_config_fn::it_returns_none_for_nonexistent_key" {
    provide { std.sys.Host } {
        let t = std.r#test.TempDir.with_prefix("gest-git")?
        defer std.r#test.TempDir.close_quiet(move t)
        let dir = gest.testing.make_dirs(t.path())?
        provide { std.sys.Env.Fixed(gest.testing.env(t.path())?), gest.logging.Logger.Off } {
            assert git_config_in("gest.nonexistent.test.key", dir) == .None
        }
    }
}
```

**Integration tests** live in the nested package `tests/integration`. `support.blood` holds `GestCmd`, the
port of the Rust helper. It makes a temp project, sets `GEST_CONFIG`, `GEST_STORAGE__DATA_DIR`,
`GEST_PROJECT_DIR`, `GEST_STATE_DIR`, `NO_COLOR=1`, `HOME` and `PATH`, and runs the binary with stdin from
a string or empty.

It passes `TZ`, `LANG`, `LC_ALL` and `TERM` through when they are set. The Rust helper
passes the whole environment through, the real HOME too, and the port does not. `GestCmd.init` and
`GestCmd.uninit` fail with `NotIsolated` when a directory above the temp dir holds a `.gest` entry, because
gest looks for `.gest/` from its current directory upward. `spike/itest/task_create_tests.blood` ports two tests of
`tests/integration/commands/task/when_creating.rs` and passes against the oracle.

```sh
blood build -o grest
cd tests/integration && BLOOD_NO_VERDICT_CACHE=1 blood test
GEST_BIN=/path/to/other/gest BLOOD_NO_VERDICT_CACHE=1 blood test
```

```blood
test "it creates a task" {
    provide { std.sys.Host } {
        let t = std.r#test.TempDir.with_prefix("gest")?
        defer std.r#test.TempDir.close_quiet(move t)
        let g = GestCmd.init(t.path())?
        let r = g.run(["task", "create", "Hello task"])?
        assert r.code == 0
        assert r.stdout.contains("created task")
    }
}
```

**Differential tests** compare the Blood binary with the oracle on the same argument list. Use
`same(args)` in `tests/integration/cli_parity_tests.blood` as the model. It runs the oracle through a link
named `gest`, so that clap prints `gest`.

**Snapshots**, the insta replacement, use `std.r#test.expect(got, "")`. Run `blood test --update` once,
and Blood writes the text into the source. Read the diff before you keep it.

## Many agents in one tree

The scout ran two `BLOOD_NO_VERDICT_CACHE=1 blood test` runs at the same time on the 49k-line package.

| Setup | Result |
|---|---|
| Same directory, same store | Both passed in about 13 s each. The store locks. |
| Same directory, private stores, `BLOOD_DB=dirA` and `--db dirB` | Both passed in about 33 s each, cold. Each store grew to about 100 MB. |

A private store does not isolate the source. **A syntax error in any file of the package refuses every
agent's `blood test`.** A type error in an unrelated file does not block other tests. Follow these rules:

1. Give each agent its own copy or worktree of the repository. If agents must share one tree, make each
   saved file parse before saving.
2. Use the shared store in a private copy. Use `BLOOD_DB` only when two copies must not share a cache.
3. Run `BLOOD_NO_VERDICT_CACHE=1 blood test` before handing work back.
4. Build `./grest` before integration tests. Tests that start processes ran every time in the scout's
   runs, but run them without the cache anyway.

## Traps

Each trap below happened in a spike. The fix follows the cause.

| Symptom | Cause | Fix |
|---|---|---|
| `old_syntax: let mut was removed` | Blood has no `let mut` | Write `let` |
| `no as cast operator` | Blood has no `as` | `.to_u64()`, `.to_i64()`, `.to_u8()` |
| `str has no +` | No string `+` | `"${a}${b}"` or `s.push(b)` |
| `$name` turns into a value | `$` interpolates in normal strings | Write `$$` for a literal `$`, or use `r#"..."#` |
| `unbound_name` for a type from a test file | Code outside tests cannot see `_tests.blood` definitions | Put shared types in a normal file |
| `use_after_move` after `dbg(x)` | `dbg` moves its argument | `dbg(x.clone())` |
| `try wraps exactly one failure` | `try` makes `Result<T, E>` for one `E` | `let r: Option<T> = try f()` |
| `unsupported word` in `match try f()` | Parsing | `match (try f()) { .. }` |
| Parse error in `if x == .Code { code: 0 } {` | A struct literal in an `if` head | `let ok = x == std.sys.Exit.Code { code: 0 }` first |
| `unhandled_failure` on a tail call | A tail call that fails needs `?` | `f(x)?` |
| `moved_read_param` | Parameters borrow by default | Take `move p: T` or pass `p.clone()` |
| `sealed_field_read: path` on `TempDir` | `path` is private | `t.path()` |
| `no method get on std.sys.Env` | The name is `var` | `std.sys.Env.var("NAME")` |
| `std.sys.cwd()` needs `.Ffi` | It needs `std.sys.FsSys` | `std.sys.Fs.resolve(path)?` |
| A child fails with `IoError` for a relative program | The child resolves it against its own cwd | Pass an absolute program path |
| `linear_not_consumed` | A linear value can leak on a `?` path | `errdefer X.close(move x)`, or move the fallible call before the value exists |
| `use_after_move` with `errdefer` | `errdefer` and a later `close(move x)` both move | `defer close_quiet`, or handle the error by hand |
| `extern_signature` for `str` | `str` cannot cross the C ABI | Pass `[u8]` with `std.bytes.of_str(s)`, and copy to a NUL-terminated buffer in C |
| `service_wiring` requiring `.Unsafe` | An extern service in `main`'s `needs` | `provide { Lite } { .. }` inside `main` |
| A test needs `std.sys.Env` or `Fs` | Tests get no services | `provide { std.sys.Host } { .. }` |
| `.to_owned()` refused | A `str` slice is already owned | Drop the call |
| `cli` derive rejects `Command_for_X` with `encode: malformed` | Tuple variants | Named-field variants |
| Unix `listen` fails with `IoError` in a test | macOS limits a socket path to 104 bytes, and `$TMPDIR` temp dirs give 108 | `std.r#test.TempDir.new_in("/tmp", "gx")` |
| `accept` fails with `Invalid argument` | Darwin fails `accept` when the client closed first, as gest's CLI does | Treat an `accept` error as a reload ping and keep listening |
| `std.json` raw field keeps `é` | `raw` copies the text unchanged | Store the text as serde would write it |
| `gest task create` hangs in a shell | gest reads stdin when no description is given | Run it with `< /dev/null` |

## What Blood cannot do, and the fallback

| gest feature | Gap | Fallback |
|---|---|---|
| libsql, SQLite | `bsqlite` cannot write gest's schema | libsqlite3 through `c/gest_sqlite.c`, done |
| rust-embed, `include_str!` | No embedding | `tools/embed_assets.py`, generated consts |
| askama | No template engine | Generated render functions, `tools/askama_to_blood.py` |
| clap help, completions, man pages | Different wrapping and formats | Captured text from the oracle in `port/cli-help/` |
| pulldown-cmark | `md` writes task lists and tables differently | Post-process the `md` output, or render those blocks from `md.EventStream` events (**unverified**) |
| yaml_serde writing | No serializer from structs | A hand-written writer per sync file; extend `scalar` against `port/storage.md` |
| reqwest with rustls | TLS in `http` is pre-alpha (**unverified**) | `curl` through `std.sys.Process` for Gravatar and self-update |
| Remote libsql databases | gest already refuses them | Non-goal |

## Addenda

### WP01 (config, logging, theme)

Name mapping. The Rust module `config::log` is the namespace `gest.config.log_settings`, because a
namespace named `log` inside `gest.config` would shadow a package `log`. Three crate ports sit
beside the module ports. They are `gest.ui.yansi` (yansi `Color`, `Style`, painting), `gest.config.serde`
(the `toml` crate's sorted tables, serde error messages and `to_string` writer) and
`gest.config.dirs` (dir_spec). `gest.io` holds Rust's `io::Error` text and `{:?}` string quoting.

Global state becomes services:

| Rust | Blood |
|---|---|
| `log::debug!` and siblings, `log::set_max_level` | `gest.logging.debug(msg)` with `needs { gest.logging.Logger }`; a root wires `Logger.Stderr(max)`, tests wire `Logger.Off` |
| `ui::style::global()`, `set_global` | `gest.ui.style.global()` with `needs { gest.ui.style.Themes }`; wire `Themes.Default`, because in gest 0.6.0 `set_global` never wins |
| yansi's on/off switch | `gest.ui.yansi.paint(text, style)` with `needs { gest.ui.yansi.Switch }`; `Switch.On`, `Off`, `Fixed(on)` |
| `env::current_dir()` | `gest.config.loader.load_in(cwd)`; `load()` passes the real directory |

Tests. `gest.testing.env(root)` gives a fixed environment with HOME, the XDG directories, TMPDIR
and PATH inside a temp dir and no `GEST_*` variable. Wire it with
`provide { std.sys.Env.Fixed(gest.testing.env(t.path())?) } { .. }` inside `provide { std.sys.Host }`,
and set what Rust's `temp_env` sets with a nested `std.sys.Env.Overlay(std.sys.EnvPatch.new().set(..)?)`.
`gest.testing.make_dirs(root)` makes the directories and returns a project directory to pass as cwd.

A child process does not see the Env service unless you copy it. Set
`cmd.env = .Some(["${k}=${v}" for each (k, v) in std.sys.Env.vars()])`, as `gest.io.git` does.
`port/scripts/reconcile_tests.py WPxx` checks that each Rust test id has a Blood test named after it.

Traps found:

| Symptom | Cause | Fix |
|---|---|---|
| `syntax_error: expected =>` in `catch { e: T => .. }` | A catch arm cannot bind the whole error | `match (try f()) { .Ok(x) => x, .Err(e) => .. }` |
| `trait_impl` on `==` with `toml.Value` | `toml.Value` has no `Eq` | Match the variant, or compare with `is` |
| `invalid_copy` on a struct with a `str` | Text never copies | Drop `Copy` |
| A test cannot call a `priv fn T.m` with dot syntax | Private methods are not visible to the sibling test file | Make the method `pub` |
| `view_escapes` on a `for` element passed on | Loop elements are borrowed | `.clone()` it |

Store core (WP02) notes:

| Rust | Blood |
|---|---|
| `chrono::DateTime<Utc>` | `gest.chrono.DateTime`; `to_rfc3339()` ends `+00:00` (database columns), `to_serde()` ends `Z` (JSON) |
| `serde_json::Value`, `to_string(_pretty)`, `from_str` | `gest.serde_json`; objects keep sorted keys, as serde_json without `preserve_order` |
| `#[derive(Serialize)]` on a model | `Model.to_json()`; `TaskStatus` serializes as `inprogress`, displays as `in-progress` |
| private model fields with `getset` getters | `pub` fields: `task.title`, not `task.title()` |
| `crate::store::model::primitives::{Id, TaskStatus, ..}` | one namespace per file: `gest.store.model.primitives.task_status.TaskStatus` |
| `TryFrom<Row>` | `Model.try_from(row: Vec<gest.store.sqlite.Val>)`, with the Rust column order |

| Symptom | Cause | Fix |
|---|---|---|
| A comment in a generated file loses its backquoted words | A shell heredoc with unquoted `EOF` runs `` `..` `` as commands | Quote the marker: `<<'EOF'` |
| `unhandled_failure` on `Vec.insert` or `Vec.remove` | Both fail `std.NotFound` out of range | `?? ()`, or `let x: Option<T> = try v.remove(i)` |
| `assert false, "msg"` does not parse | `assert` takes no message | `assert false`; it traps outside tests too, like Rust's `unreachable!` |
| `untyped_literal` on `'k'.to_u32()` | A char literal needs a type from its slot | Use the number, or annotate the binding |
| `worker_violation` when a `fork` calls SQLite | `gest.store.sqlite.Lite` is not `shareable` | Hold the lock from another process (`/usr/bin/sqlite3`) instead of another task |
| A `catch` arm for one of two errors | Arms match the error's struct pattern | `std.sys.IoError { kind, .. } => ..`, `std.sys.Nonzero { output } => ..` |

### WP01 review fixes

These notes record the fixes of the WP01 review. Each fix has a test, and each new test has a name
that starts with `extra::`.

The home directory follows `std::env::home_dir`. When `HOME` is unset or empty, Rust reads the
password database with `getpwuid_r(getuid())`. The C shim `c/gest_sys.c` does that call. A
library function cannot wire an extern service, and a new service in `needs` would reach
`gest.store.open`. So the shim reaches `gest.config.dirs.home()` through the Env service:

- The layer `gest.config.dirs.PasswdEnv` answers the name `gest.config.dirs.PASSWD_HOME` with the
  password database's home directory. The name starts with `=`. No real variable has such a name, and
  `vars()` never lists it.
- A root wires the layer with
  `provide { gest.config.dirs.Sys } { provide { std.sys.Env = gest.config.dirs.PasswdEnv } { .. } }`.
  `main` does not wire it yet. Without the layer, `home()` gives `None` when `HOME` is unset.

A child process starts through `gest.io.find_program(name)`. The function searches the `PATH`
that the Env service shows, as `execvp` searches the process's `PATH`. Outside tests the two are
the same. In a test, a fake program in a sandbox directory on `PATH` then takes the place of `git`
or the editor.

The editor runs with `std.sys.run_raw_inherit` and `gest.io.editor.spawn_options()`, so it gets
the terminal's stdin, stdout and stderr, as `Command::status` gives them. `std.sys.Process.run_status`
gives a child `/dev/null` as stdin, and so vim and nano fail.

`gest.config.serde.parse` skips a leading byte order mark, as the `toml` crate does. It also
writes each date-time as `toml_datetime` displays it. The `toml` package adds `:00` to a time
without seconds, so `parse` reads the date-time text back from the package's lossless CST.

`gest.testing.oracle()` gives the oracle's path, or `None` when the binary is absent.
`gest.testing.run_oracle(oracle, root, args, extra_env)` runs it in a sandbox. A differential
test returns early when `oracle()` gives `None`, so the test passes without the oracle.

`port/scripts/reconcile_tests.py WPxx` now needs exactly one Blood test for each Rust test id.
It also reports a test name that holds two ids, and a test body with no `assert`, `expect(` or
`fail`.

More traps:

| Symptom | Cause | Fix |
|---|---|---|
| `service_wiring` on `provide { Ext } { .. }` in a library function | Only a root can wire an extern service | Wire it at the root, or answer through a layer of a service the callers already hold |
| `service_wiring` on a call to an `@export` function | An export is a native root | Call a plain function |
| A fake program on the Env service's `PATH` does not run | `std.sys.command` searches the process's `PATH` | `gest.io.find_program(name)` |
| A test cannot see the stdin a child gets | `blood test` gives each test `/dev/null` as stdin | `gest.config.dirs.Sys.stdin_from(path)` and `stdin_restore(saved)` |
| `std.sys.Fs.stat` reports a link, not its target | `stat` is `lstat` | `std.sys.Fs.stat_follow_os(std.path.OsPath.from_str(p))` |
| A float prints as `1e-7` | `"${x}"` and `push_f64_shortest` use an exponent; Rust's `{}` never does | `gest.config.serde.rust_display(x)` |

### WP05 (repo part A)

The repositories live in `store/repo/*.blood`, in namespaces `gest.store.repo.<file>`.
`gest.store.repo.query(conn, sql, params)` and `gest.store.repo.execute(conn, sql, params)` run
one statement and turn a SQLite failure into `gest.store.Error`. `text(s)` and `opt_text(o)` make
the bound values that libsql makes from `&str` and `Option<&str>`.

Five WP05 tests wait for later packages. Each sits in a `// BLOCKED(WPxx): <id>` comment block,
and `reconcile_tests.py WP05` lists the five ids as missing until a later agent unblocks them:

- `note::tests::shortest_prefix_fn::*` (two tests) need `min_unique_prefix` of WP04.
  `store/repo/note.blood` holds a `// STUB(WP04)` for it that traps.
- `transaction::tests::undo_fn::*` (three tests) need `repo::iteration::add_task_recorded` of
  WP06. Three `extra::` tests in `transaction_tests.blood` run the same SQL by hand meanwhile.

`relationship::for_entities` binds `N+1` values, not Rust's `2N+1`. Rust's statement reads only
`?1..?N+1`, and libsql ignores the surplus values. The port's wrapper refuses a count mismatch.

`store/repo/oracle_tests.blood` runs the oracle's `tag add`, `task link`, `tag remove`,
`task note add` and `undo`, and the same repository calls on a copy of its database. It then
compares the tables row by row.

More traps:

| Symptom | Cause | Fix |
|---|---|---|
| `view_escapes` on `resolve_id(conn, t, id.short())` | The result of a call that takes a view-derived `str` counts as a borrow of it | Pass `id.short().clone()` |
| `/* ... */` is a syntax error | Blood has only `//` comments | Comment each line |
| `std.Map.get` is refused as `unhandled_failure` | `get` raises `std.NotFound` on a missing key | `map.get(k) ?? []` |
| An iteration row with status `planned` fails to load | Iteration statuses are only `active`, `cancelled` and `completed` | Use a valid status in test rows |

### WP03 (sync and purge)

The sync code lives in `store/sync.blood` and `store/sync/**`. The purge selectors live in
`store/repo/purge.blood`. `yaml_serde.blood` (`gest.yaml_serde`) ports the parts of the
yaml_serde 0.10.7 crate that gest uses. The port covers the emitter, the YAML `Value`, and typed
decoding with serde's error texts. Each sidecar struct builds a `Node` tree by hand, in the Rust field order.

How the port is checked against the real crates:

- `port/scripts/yaml_serde_ref` is a small Rust program. It uses the real yaml_serde,
  serde_json and chrono crates.
- `port/scripts/yaml_serde_cases.py` runs that program and writes `yaml_serde_cases_tests.blood`.
  This file holds 586 golden cases. They cover emitter output, `Value` and JSON decoding, and
  chrono's relaxed date parsing.
- `store/sync/oracle_tests.blood` makes a varied project with the oracle (`init --local`).
  - Export: the port exports a copy of the oracle's database, and every file must be
    byte-identical to the oracle's.
  - Tombstones: the port's tombstone functions must give the oracle's tombstone files.
  - Import: the port imports the oracle's `.gest/`, and the rows must equal the oracle's. The
    import must not change the files.

Fourteen purge tests need the task, artifact and iteration repositories of WP06. Each of these
tests runs now with raw-SQL fixtures, under its tests.tsv id. Its faithful version waits in a
`// BLOCKED(WP06)` block at the end of `store/repo/purge_tests.blood`.

Deviations:

- yaml_serde appends ` at line L column C` to a decode error. The port leaves this suffix out,
  because the Blood YAML parser gives different positions.
- chrono's relaxed date parser skips any Unicode white space. The port skips ASCII white space
  only.
- Rust visits directory entries in `read_dir` order, which depends on the filesystem. The port
  visits them in name order. This applies to the orphan scan and to the prune loops.

More traps:

| Symptom | Cause | Fix |
|---|---|---|
| The oracle's `task delete` or `artifact delete` does nothing | It asks to confirm, and `std.sys.Command` has no stdin | Run the oracle through `/bin/sh -c 'echo y \| "$0" "$@"'` with the sandbox env |
| clap reads `-d "- x"` or the title `-x` as a flag | The value starts with `-` | Write `--description=- x`, or put `--` before the title |
| Imported tags, entity tags, relationships and iteration-task rows have new `created_at` values | Their sidecars have no timestamps, so the database defaults apply, as in Rust | Leave out those columns when you compare rows |
| Events with a NULL `semantic_type` are missing after a round trip | Rust exports only the events that have a `semantic_type` | Compare only those events |
| `if o.status != std.sys.Exit.Code { code: 0 } {` is a syntax error | A struct literal cannot stand in an `if` condition | Bind it first: `let success = ...` |
| `let w = some.module.fn` is refused | A closure is second-class and cannot be stored | Call the function by its full name |
| lint `conditional_assert` on a test that returns early when the oracle is absent | Every check sits after the skip | Put one check before the skip |

### WP02 review fixes (store core)

**Lowercase text with `gest.rust_str.to_lowercase(s)`.** It is Rust's `str::to_lowercase`, with the
Unicode tables of rustc 1.95.0, the toolchain that built the oracle. `std.text.lower` differs from Rust
in three ways:

- It maps one char to one char, so `İ` (U+0130) becomes `i`. Rust writes `i` and U+0307.
- It has no Final_Sigma rule. Rust writes `σας` for `ΣΑΣ`, and `std.text.lower` writes `σασ`.
- Its Unicode version is newer. For example, it lowercases U+A7DD, and rustc 1.95.0 does not.

Port each Rust case call with the function in this table.

| Rust | Blood |
|---|---|
| `str::to_lowercase` | `gest.rust_str.to_lowercase` |
| `char::to_lowercase` | `gest.rust_str.lower_char`, except for U+0130 |
| `str::to_ascii_lowercase` | `std.text.ascii_lower_str` |
| `str::eq_ignore_ascii_case` | `std.text.eq_ignore_ascii_case` |

The tables are in `rust_str_tables.blood`. To make them again, build
`port/scripts/rust_lowercase_dump.rs` with rustc 1.95.0, and run
`python3 port/scripts/gen_rust_str_tables.py DUMP > rust_str_tables.blood`. A test compares every
code point with the checked-in digest of the dump. A second test runs rustc 1.95.0 when it is present.

**libsql errors.** `gest.store.sqlite.SqlError` has a `kind`, and `Error.from_sql` writes the text of
that libsql error:

| `kind` | When | Text |
|---|---|---|
| `Sqlite` | Any failed SQLite call | ``SQLite failure: `<message>` `` |
| `ConnectionFailed` | `sqlite3_open_v2` fails | ``Failed to connect to database: `Unable to open connection to local database <path>: <code>` `` |
| `ExecuteReturnedRows` | `execute` meets a statement that returns a row | `Execute returned rows` |

`Conn.execute` steps a statement once, as libsql does. So read rows with `Conn.query`, even for a
statement with `RETURNING`. gest 0.6.0 uses no `RETURNING`.

**Avatar fetch.** `AvatarCache.get_or_fetch` now needs `std.sys.Env`. It finds `curl` on the `PATH`
of the Env service, and it gives curl that environment. A test can put a fake `curl` first on that
`PATH`.

The curl options act as reqwest's default client, and `gest.store.avatar_cache.curl_args`
lists each option with its reason. curl writes the body on stdout, so no scratch file exists. Each
failure has the text that reqwest gives, for example
`HTTP status client error (404 Not Found) for url (<final url>)`.

**Stubs.** Mark a stub with `STUB(WPxx)` or `BLOCKED(WPxx)` on its line.
`python3 port/scripts/stub_gate.py` lists each stub as `file:line: text`, and it exits 1 while any
stub remains. It is a release gate, so it fails until WP03 and WP11 finish their stubs.

**chrono.** `DateTime.timestamp_nanos_opt` is chrono's function, and it gives `.None` outside the
years 1677 to 2262. `DateTime.timestamp_nanos` traps there, as chrono panics. gest 0.6.0 calls
neither function.

### WP04 (terminal UI components)

The UI components live in `ui/components/**`, the markdown renderer in `ui/markdown.blood` and
`ui/markdown/*.blood`. Two crates have their own ports:

- `gest.unicode_width` (`unicode_width.blood`) is unicode-width 0.2.3. Its tables come from
  `port/scripts/unicode_width_tables.py`. Use `gest.unicode_width.str_width(s)` for any display
  width.
- `gest.pulldown_cmark` (`pulldown_cmark/*.blood`) is pulldown-cmark 0.13.6 with
  `Options::all()`. Call `gest.pulldown_cmark.parse_events(text)`. It has no offsets, no HTML
  writer and no broken-link callback. The Blood `md` package is not a substitute. It lacks smart
  punctuation, footnotes, math, wiki links and the other extensions.

Two scripts check the markdown output against Rust:

- `port/scripts/pulldown_cmark_vectors.py` builds `port/scripts/pulldown_cmark_dump.rs` against
  the real crate. It writes `pulldown_cmark/vectors_tests.blood`, which holds 1463 inputs with
  the crate's event stream. Pass a larger count than the default 600, such as 6000, to fuzz
  more.
- `port/scripts/markdown_corpus.py` runs the oracle's `task show` on 288 descriptions, piped and
  with `CLICOLOR_FORCE=1`. It writes `ui/markdown/corpus_tests.blood`.

Notes:

- `gest.ui.markdown.render.rust_lines(s)` is Rust's `str::lines`. A last line without `\n`
  keeps its `\r`.
- `gest.ui.components.atoms.id.min_unique_prefix` now backs `store/repo/note.blood`. The two
  `note::tests::shortest_prefix_fn::*` tests now run.
- Link labels fold case with Unicode full case folding from Python's `str.casefold`. unicase
  uses older Unicode tables, so a few rare characters may fold differently.

More traps:

| Symptom | Cause | Fix |
|---|---|---|
| `fails { .. } needs { .. }` is a syntax error | The order is fixed | Write `-> R needs { .. } fails { .. }` |
| `e: std.sys.IoError =>` in `catch` is a syntax error | A catch arm takes a pattern only | `std.sys.IoError { kind, path } => ..` |
| Painting `""` with a style gives escapes | yansi writes the prefix and the reset for empty text too | Do the same; Rust does this |
| Pushing to a `Vec` inside an enum payload has no effect | A `match` binding is a copy | Use a struct with a kind field, or pop, push and put back |
| A helper refuses `provide { std.sys.Host }` | Only a root may provide Host | Take `needs { std.sys.Env }` and wire it in the test |
| Text work over a large input takes seconds | `v.clone()`, push and store back per item is quadratic | Mutate the field in place: `stack[k].inlines.push(x)` |

### Round 2 review fixes (config, io, tools)

**Write `{:?}` text with `gest.rust_debug`.** `debug_str(s)` writes a `str` as Rust's `{:?}` does,
and `debug_os_bytes(b)` writes an `OsStr` (bytes that are not UTF-8 become `\xFF`). The table of
escaped chars comes from rustc 1.95.0. To make it again, run `python3 port/scripts/unicode_tables.py`
(add `--check` to compare only).

`fixtures/unicode/vectors.tsv` holds 3,000 strings that rustc
wrote. The test checks `gest.rust_str.to_lowercase` and `gest.rust_debug` against them.

**A GEST_ variable that is not UTF-8 panics, as in Rust.** Rust's `merge_env` calls `env::vars()`,
and that panics on the first variable that is not UTF-8, GEST_ or not. Exit code 101, and stderr
gets the Rust panic text. `gest.io.vars_panic()` finds that variable. `gest.io.panic_text` writes
the thread id, the `/rustc/<commit>/library/std/src/env.rs:162` place, and the `RUST_BACKTRACE`
note. `config.load` fails with `gest.io.Panic`, and main must print `panic.text`
and exit 101.

**Children get the raw environment.** The editor and `git` get `gest.io.child_env()`. That map holds
the bytes of every variable, so bytes that are not UTF-8 reach the child unchanged.

**PATH search follows posix_spawnp.** `gest.io.find_program` works as Rust's `Command` does on macOS:

- A directory or a file without the execute bit is remembered, and the search goes on.
- A later executable wins.
- With no executable, the spawn fails with "Permission denied (os error 13)".
- An executable text file without `#!` runs through `/bin/sh` on macOS. Call
  `gest.io.shell_fallback(e)` and `gest.io.shell_argv(argv)`.

**Temp files go to `gest.io.temp_dir()`.** It is Rust's `std::env::temp_dir()`. It gives `TMPDIR`
when it is set, even when it is empty. Without `TMPDIR`, macOS asks `confstr(_CS_DARWIN_USER_TEMP_DIR)`
through the `PasswdEnv` layer (the name `gest.config.dirs.DARWIN_USER_TEMP_DIR`), and Linux gives
`/tmp`. The `tempfile` crate joins a relative or empty dir to the current directory. Rust also uses
`temp_dir()` for the avatar cache of `gest serve` (src/web/state.rs:49).

**TOML has one parser.** `gest.config.toml_syntax.parse` checks a document and builds its value in
one pass. The `toml` package of Blood is no longer used to read config files. It refused three kinds
of document that the toml crate 1.2.1 reads. They are a newline around `=` in an inline table, a
leap second in the middle of a month, and nesting deeper than 64. The toml crate stops at depth 80.

**`blood test --asan` does not see a C shim overrun a Blood buffer.** AddressSanitizer checks only
the memory that C allocates. A shim such as `gs_errmsg` writes into a buffer that Blood allocated,
so a write past its end corrupts the Blood heap with no report. "ASan clean" covers only the C heap.

`c/shim_guard_test.c` covers the rest. It calls each shim that fills an out-buffer with every size
from 0 to past the full text, with guard bytes before and after the buffer. A changed guard byte
fails the test. It also calls the shim on an exact-size `malloc` block, which ASan checks. The test
`extra::io::c_shims_stay_inside_their_out_buffers` builds and runs it. Add each new out-buffer shim
to it.

| Problem | Cause | Fix |
|---|---|---|
| A SQLite message longer than 512 bytes ends in U+FFFD | The message was cut at 512 bytes, inside a char | `error_of` asks again with the full length |
| A test that waits for a `sqlite3` child fails under load | It stopped at the first read timeout | Read until a 10 s deadline, and time from a file the test writes |

### WP07 (command-line parser)

- The Command line section now describes gest's own clap port. The old `cli` derive, the pre-parser
  and `cli/commands/task.blood` are gone.
- `main.blood` provides `gest.config.dirs.Sys` and `std.sys.Env = gest.config.dirs.PasswdEnv` around
  the whole run, as the WP01 review fixes ask.

### WP06 (repo part B)

WP06 adds `store/repo/{task,iteration,artifact,project,entity}.blood` and
`store/repo/entity/delete.blood`. Each has a sibling `_tests.blood` file. The SQL text, the
parameter order and the `ORDER BY` clauses are copied from Rust.

The 17 `BLOCKED(WP06)` tests in `purge_tests.blood` and `transaction_tests.blood` now call the WP06
functions. The `make_*` helpers in `purge_tests.blood` and `add_task_sql` in
`transaction_tests.blood` stay, because `extra::` tests still use them.

What differs from Rust:

- These functions are `pub` in the port and private or `#[cfg(test)]` in Rust:
  - `task::delete` and the `shortest_*_prefix` functions;
  - `iteration::delete_task_row`;
  - `entity::delete::{CapturedChild, libsql_value_to_json, parent_table_and_sql, placeholders}`;
  - `project::{ProjectFile, find_gest_dir}`.

  Sibling tests and other namespaces call them. No command calls them.
- A Rust `usize` count is a `u64`. A phase is a `u32`, made from the low 32 bits of the stored
  `i64`, as `as u32` does.
- A `HashMap` result is a `Map`. Callers only look values up by key.
- `capture_parents_many` traps where Rust calls `.expect` on a missing `id` column. That cannot
  happen with the fixed column lists.
- `repo::project::ProjectFile` is not the same type as the sync `ProjectFile`. The repo one skips
  unknown fields, and it writes `deleted_at` only when it is set.

`store/repo/entity_tests.blood` holds the differential tests:

- The oracle and the port run the same task, iteration and artifact commands. Then every table is
  compared row by row with `typeof()`. Fresh ids become tokens, and a timestamp keeps only its
  shape. `undo` then runs on the oracle's database, on the port's database, and on a copy of the
  oracle's database.
- The project test runs `attach`, `detach`, `archive`, `unarchive` and `delete`, with a second
  project that must not change.
- Each side reads the other side's `.gest/project.yaml`. Each stores the same `projects` row, and
  the file bytes do not change.

More traps:

| Symptom | Cause | Fix |
|---|---|---|
| `view_escapes` on `parse_id(..)?.short()` kept in a struct | `short()` returns a view of the parsed id | `.short().clone()` |
| `duplicate_definition` for a helper in a `_tests.blood` file | The test file shares the namespace of its source file | Give test helpers names the source does not use |
| An oracle `task link <task> <artifact>` fails with "not found: id prefix" | `task link` looks the target up in `tasks` only | Link at creation with `task create --link relates-to:<artifact>` |
| `zsh` runs `$O $cmd --help` as one word | zsh does not split unquoted variables | Run the loop under `bash -c` |

### WP05 and WP02 review fixes (store layer)

**SQLite acts as libsql's bundled SQLite.** The oracle links libsql 0.9.30, which bundles SQLite
3.45.1. The port links the system library, which is SQLite 3.43.2 on macOS 15. A Rust program built
against the crate read every value below with `sqlite3_limit`, `PRAGMA compile_options` and the
`PRAGMA` reads. A C program read the system library the same way.

`Conn.open` now sets the twelve run-time limits to libsql's values, in `LIBSQL_LIMITS`. Two of them
differ on macOS:

| Limit | libsql | macOS | Effect |
|---|---|---|---|
| `VARIABLE_NUMBER` | 32,766 | 500,000 | With 32,766 or more tasks, `task list` fails with ``SQLite failure: `variable number must be between ?1 and ?32766` `` (exit 74). The oracle lists 32,765 tasks. |
| `LENGTH` | 1,000,000,000 | 2,147,483,645 | A longer text or blob fails with `string or blob too big`. |

`Conn.open` also sets the connection settings in `LIBSQL_PRAGMAS` to libsql's values:

| Setting | libsql | macOS | Effect |
|---|---|---|---|
| `synchronous` in WAL | FULL | NORMAL | When the power fails, the oracle keeps the last commit. |
| `journal_size_limit` | -1 | 32768 | macOS cuts the `-wal` file to 32 KiB after a checkpoint. |
| `secure_delete` | OFF | FAST | macOS writes zeros over freed pages, so the file bytes differ. |
| `legacy_alter_table` | OFF | ON | `ALTER TABLE RENAME` follows other rules. |
| `cache_size` | -2000 (2000 KiB) | 2000 pages | Memory only. |
| `checkpoint_fullfsync` | OFF | ON | macOS also calls `F_FULLFSYNC` at a checkpoint. |

These differences remain, because no run-time call changes them:

- **Version.** 3.45.1 has the JSONB functions (`jsonb()`, `jsonb_*`), and 3.43.2 does not. gest
  uses no JSON function in SQL.
- **SQL functions.** macOS has the math functions (`sin()`, `log()` and the others). libsql has
  `soundex()`. A query that calls one of them fails on the other side. gest calls none of them.
- **Syntax.** macOS accepts `DELETE ... LIMIT` and `UPDATE ... LIMIT`, and libsql refuses them.
  gest uses neither.
- **Virtual tables and statistics.** macOS has FTS4, `bytecode()` and `tables_used()`. libsql has
  STAT4, so `ANALYZE` stores other statistics there, and query plans can differ. gest uses no
  virtual table and never runs `ANALYZE`.
- **Extensions.** libsql can load extensions, and macOS omits `load_extension`. libsql's own SQL
  functions, such as its vector functions, do not exist in the port. gest uses none of them.
- **Page count.** libsql allows 4,294,967,294 pages, and macOS allows 1,073,741,823. At 4096 bytes a
  page, the port cannot grow a database past 4 TiB.
- **Equal values.** The page size (4096), `auto_vacuum` (0), the journal mode before WAL (`delete`),
  the encoding (UTF-8) and double-quoted strings (`DQS=3`) are the same on both sides.

On Linux, the port links the distribution's `libsqlite3` (**unverified**). Debian and Ubuntu build it
with `SQLITE_MAX_VARIABLE_NUMBER=250000`, and `sqlite3_limit` lowers this to 32,766 as on macOS.
`sqlite3_limit` cannot raise a limit above the value the library was built with. A library built with
a lower value, such as SQLite before 3.32 without Debian's patch (999 variables), fails sooner than the
oracle.

Ubuntu 22.04 has SQLite 3.37.2, Ubuntu 24.04 has 3.45.1, and Debian 12 has 3.40.1. Their
compile options, and so the list above, differ from macOS. Run `sh port/scripts/sqlite_probe.sh` on
the machine to list the differences there.

**Lookups in a set.** `relationship.for_entities` looks each row's ends up in a `Set<Id>`, as Rust's
`HashSet` does. A scan of the id list for each row took 9 s for 10,000 ids. The iteration graph
groups its tasks by phase in a `Map` and sorts the phases, as Rust's `BTreeMap` does.

**Other fixes:**

- `transaction::missing_join_key` decodes the events one at a time, newest first, and returns at the
  first event that lacks its key, as Rust does. So an older event that does not decode no longer
  stops `undo`.
- `AvatarCache.read_fresh` follows a symbolic link, as `fs::metadata` does. A dangling link is a
  miss, and a link has the age of its target.
- The two digest tests in `rust_str_tests.blood` call `to_lowercase` once for each code point. They
  read the three Final_Sigma probes from `is_case_ignorable` and `is_cased`. A further test compares
  those probes with `to_lowercase` on 11,000 code points.

A test can set its own time limit with `@timeout(secs: N)` before `test`.

More traps:

| Symptom | Cause | Fix |
|---|---|---|
| `blood test FILE -k TEXT` runs no test | A file target and `-k` both filter, so only tests in both are picked | Run them as two commands |
| A query with a long `IN (?2, ..)` list takes seconds | SQLite looks up each `?NNN` in a list while it compiles, in Rust too | Time only what the port adds, as `extra::for_entities with 10k ids ...` does |

### WP07 (CLI framework): how a command runs, and how to add one

What runs, in Rust's order (main.blood `run`, `started`, `finish_command`; cli.blood `call`):

1. Parse. Help, `-V` and usage errors stop here and touch no file. `GEST_CLI_DUMP=matches` prints the parse dump and stops; it is inert unless set.
2. Load the config, set up logging (`-v` info, `-vv` debug, `-vvv` trace) and the theme. Log `config loaded`.
3. Open the store and run the migrations. This creates the global database for every command that gets this far, also `version` and bare `gest`. Then resolve the project and run the sync import.
4. Log `command dispatched`. Under `--no-color`, colour is switched off from here on.
5. `call`: `--version` prints the version line, and no subcommand prints the long help. A command that needs a project fails with exit 78 outside one. `dispatch` then logs the group lines (`task: entry`, `task note: entry`) and runs the command. Last, it logs `command succeeded` or `command failed: <msg>`, and pings the web server when a transaction was recorded.
6. Export the sync files. An error prints `ERROR <msg>` and exits with `Error.exit_code_u8()`.

A Rust panic is the failure `gest.io.Panic`, which exits 101. `print!` on a closed stdout is such a panic. So print with `gest.cmdline.println` or `print`, never with `std.sys.Stdio.write_out`. main ignores SIGPIPE, as Rust does.

**Recipe: add a command**, with `task tag` as the worked example (cli/commands/task/tag.blood):

1. The arguments are already declared in cli/app.blood (`cmd_task_tag`). Read them from `m.leaf()` with `.one("id")`, `.many("tag")`, `.flag("all")`, `.number("limit")`, `gest.ui.json_output.Flags.from_level(args)` and `gest.cmdline.limit.LimitArgs.from_level(args)`. A tag list goes through `gest.cmdline.tag_arg.normalize_tags`.
2. Write `pub fn call(m: gest.cmdline.matches.Matches, context: gest.AppContext) needs { gest.cmdline.Services } fails { gest.cmdline.Error, gest.io.Panic }` in the namespace `gest.cmdline.commands.<path>`. If the Rust leaf logs `"task claim: entry"`, log it first. The group lines come from `dispatch`.
3. Use the helpers:
   - `gest.cmdline.require_project(context)?` and `gest.cmdline.connect(context)?`, then `defer gest.store.sqlite.Conn.close(move conn)`.
   - Store work goes in a `priv fn` that `fails { gest.store.Error }`. Call it with `match (try f(..)) { .Ok(x) => x, .Err(e) => fail gest.cmdline.Error.from_store(e) }`.
   - Output goes through `output.print_envelope / print_entity / print_entities / print_delete / print_raw_or`, with closures `{ => ... }`.
   - Paged lists use `gest.io.pager.page(text, context)?`, and confirmations use `gest.cmdline.prompt.confirm_destructive`.
   - `--metadata` uses `gest.cmdline.meta_args.build_metadata`, and markdown titles use `gest.cmdline.commands.helpers.extract_heading`.
   - The shared actions are `gest.actions.{transition,tag,meta,note}` with the kind as `gest.actions.Entity.Task|Artifact|Iteration`.
4. In cli.blood `dispatch`, replace the arm `"task tag" => not_ported(path)?, // STUB(WP08): ...` with `"task tag" => gest.cmdline.commands.task.tag.call(m, context)?,`. Each package edits only its own arms.
5. Check against the oracle. Make a project with the oracle, copy it twice, and rebase `projects.root` in each copy with sqlite3. Then run the same lines with both binaries and diff them. The test `extra::cli_framework::worked_commands_match_the_oracle` in tests/integration/cli_framework_tests.blood does this; copy it. `task cancel`, `task tag` and `task untag` match the oracle and golden records 083 and 091 to 094, `--json`, `-q`, `-r`, `-vv` logs and the error exits included, and the databases are interchangeable both ways.

New traps:

- `Id.short()` returns a view of the id (`id.text[0..8]`). Write `.short().clone()` before keeping it, or a closure capture fails `view_escapes`.
- `try` takes one failure type. With `fails { Error, gest.io.Panic }`, catch the Error variants by name and pass the rest on with `_ => ?` (see `dispatch_result`).
- On macOS, `std.sys.Unix.accept` fails with `Invalid` (EINVAL) when the peer has already closed. The CLI's reload ping closes at once, so the WP11 reload listener must count that as a ping.
- macOS's system SQLite keeps `gest.db-wal` and `gest.db-shm` after the last close. Rust's bundled SQLite removes them. The last writes then sit in the WAL until a checkpoint, so a copy of `gest.db` alone loses them (store/sqlite owner).
- The integration support's `child_env` now sets proxies to 127.0.0.1:9. `gest version` asks GitHub for releases, and these keep tests offline.

Deviations:

- `version`'s update check runs curl with self_update's request (User-Agent, pagination, 4 MiB cap, 100 pages). It logs reqwest's three connection lines only when a proxy is set. Without one, hyper's `connecting to <ip>` line needs a DNS answer the port does not see. It does not log the debug line for a skipped non-semver tag. semver 1.0.28's parse and `Ord` are ported in version.blood.
- The web ping has no 50 ms connect timeout (`std.sys.Unix.connect` has none). A Unix connect answers at once.
- The removed skeleton `actions/transition.blood allowed()` and its test were not in Rust.

### WP04 review fixes (terminal UI, pulldown_cmark)

**Markdown options and HTML.** The `gest.pulldown_cmark` port takes the crate's `Options` as a
`u32` bit set:

- `Parser.new_ext(text, options)` and `parse_events_ext(text, options) -> Vec<Event>` parse with
  `options`. `Parser.new(text)` and `parse_events(text)` use `OPTIONS_ALL`, as the terminal
  renderer does with `Options::all()`.
- The flags are `ENABLE_TABLES` (2), `ENABLE_FOOTNOTES` (4), `ENABLE_STRIKETHROUGH` (8),
  `ENABLE_TASKLISTS` (16), `ENABLE_SMART_PUNCTUATION` (32), `ENABLE_HEADING_ATTRIBUTES` (64),
  `ENABLE_YAML_STYLE_METADATA_BLOCKS` (128), `ENABLE_PLUSES_DELIMITED_METADATA_BLOCKS` (256),
  `ENABLE_OLD_FOOTNOTES` (516), `ENABLE_MATH` (1024), `ENABLE_GFM` (2048),
  `ENABLE_DEFINITION_LIST` (4096), `ENABLE_SUPERSCRIPT` (8192), `ENABLE_SUBSCRIPT` (16384) and
  `ENABLE_WIKILINKS` (32768). `OPTIONS_ALL` is 65534 and `OPTIONS_EMPTY` is 0.
- gest's web markdown (`src/web/markdown.rs`) uses
  `ENABLE_TABLES | ENABLE_STRIKETHROUGH | ENABLE_TASKLISTS`, which is 26.
- `push_html(mut s: str, events: Vec<Event>)` is `pulldown_cmark::html::push_html`. It appends
  to `s`, byte for byte as the crate writes it. `render_html(text, options) -> str` parses and
  renders in one call.
- `escape_html`, `escape_html_body_text` and `escape_href` port `pulldown-cmark-escape`.
- Checks: the HTML of 100,000 fuzz inputs under the web set, and the events of 228,000 inputs
  under six option sets, match the crate. `pulldown_cmark/opts_vectors_tests.blood` keeps 2,097
  of them; `port/scripts/pulldown_cmark_opts_vectors.py` makes it again.

**Speed.** The scanners take the text and its bytes as views with offsets, never a copy, so a
parse runs in time linear in the input. 1 MB of paragraphs parses in 0.7 s; the crate takes
1.0 s. `pulldown_cmark/timing_tests.blood` checks the growth for 13 patterns.

**Build date and revision.** `port/scripts/build.sh` builds `./grest` as gest's `build.rs` does.
It runs `port/scripts/build_info.py`, which writes `ui/components/molecules/build_info.blood`
with `BUILD_DATE` and `GIT_SHA`, then runs `blood build -o grest`, then puts back the checked-in
copy, whose values are both `"unknown"`. In a tree with no git commit, `GIT_SHA` stays
`"unknown"`, as it does in Rust.

**Colour.** `ui::init` reads `NO_COLOR`, `CLICOLOR` and `CLICOLOR_FORCE` as bytes, as yansi's
`var_os` does. A value that is not UTF-8 counts as set, so `NO_COLOR=$'\xff'` turns colour off.

**Known deviation: the text of a crash.** Some inputs make the crate panic, such as a setext
heading with `{.class}` attributes inside nested block quotes. The port stops at the same
inputs. Both exit with status 101 and write nothing to stdout. Stderr differs:

- Rust writes `thread 'main' (<thread id>) panicked at <cargo registry path>/pulldown-cmark-0.13.6/src/parse.rs:2327:57:`
  and the slice error with the whole input.
- The port writes `blood trap: bounds_check in gest:gest.pulldown_cmark.item_to_event at pulldown_cmark/parse.blood:<line>`
  and a backtrace.

The Rust text is not the same from run to run. Its thread id changes each time, and three runs
gave three ids. It also holds the path of the builder's cargo registry. So the port does not copy it.

### CLI review findings for WP07

The second review of the command-line layer found two faults in the startup flow. They belong to
the WP07 owner of `main.blood`. The review did not fix them.

**A closed stdout kills the port.** Rust ignores SIGPIPE, so a write to a closed pipe fails with
EPIPE. When the reader of stdout has gone:

| Command | Rust | Port |
|---|---|---|
| `gest --help`, `gest -h`, `gest help` | Exit 0, nothing on stderr | Killed by SIGPIPE, exit 141 |
| `gest --version` | Exit 101, a panic message on stderr | Killed by SIGPIPE, exit 141 |
| `gest` | Exit 74, `ERROR Broken pipe (os error 32)` on stderr | Killed by SIGPIPE, exit 141 |

To fix it, ignore SIGPIPE at start, then map EPIPE on each path as the table shows.

**Bare `gest` skips Rust's startup.** Rust loads the config, starts logging, opens the store and
finds the project before it prints the long help. So:

- `gest -v` prints `INFO config loaded` and the migration lines, 828 bytes on stderr.
- `gest` creates `~/.local/share/gest/gest.db`.
- `gest` with a broken `config.toml` exits 78 with the TOML error.
- `generate` creates the database too.

`--help`, `help`, `--version`, a usage error and a group without its subcommand create no files and
log nothing, in Rust and in the port.

**The parse dump is gone from gest.** `GEST_CLI_DUMP=matches` no longer does anything in the gest
binary. Step 1 of the startup list in "WP07 (CLI framework)" still names it. The fuzzers build a
separate dump binary (`cli_fuzz.py build-port-dump`). `main` now passes `gest.cmdline.parse_process()`
to `run`, which reads argv as bytes.

### WP03 review fixes (YAML reader, file writes)

**The YAML reader is a port of libyaml.** yaml_serde 0.10.7 reads YAML with libyaml-rs 0.3.0.
`yaml_serde_libyaml.blood` (`gest.yaml_serde.libyaml`) ports its reader, scanner and parser. The
`De` reader in `yaml_serde.blood` ports yaml_serde's loader and deserializer on top of it. Blood's
`pkg/yaml` is no longer used. So the port now matches Rust in these cases:

- NEL, LS and PS (U+0085, U+2028, U+2029) are line breaks.
- A quoted scalar can go on at column 0.
- A BOM is skipped only at the start of a line, as libyaml does.
- Tags, anchors and aliases work, and so do the recursion limit (128) and the repetition limit.
- Each error has libyaml's text and ends with ` at line L column C`.
- A struct reports the first error that the Rust deserializer meets, in stream order.

The deviations that the WP03 addendum lists for the error suffix and for chrono's white space are
gone.

How to read a sidecar struct (see `TaskFile.from_de`):

1. Call `de.map_begin("struct X")`. Call `de.next_key(mut c)` in a loop.
2. Call `de.enter_key(key.key)` before each value, and `de.leave(saved)` after it.
3. Read the value with `de_string`, `de_unsigned(ty, max)`, `de_opt_*`, `de_json` and so on.
4. Pass any error of the visitor through `c.fail(e)`, which adds the struct's mark.
5. End with `de.map_end(c)` and `de.finish()`.

An `Id` field goes through `gest.store.sync.entities.de_id`. Like Rust's `Id::from`, it stops the
process on a malformed id.

Checks against the real crate:

- `port/scripts/yaml_serde_fuzz_ref` prints, for each YAML document, what yaml_serde gives for
  `Value`, `serde_json::Value`, `TaskFile`, `AuthorFile` and `IterationFile`.
- `port/scripts/yaml_serde_fuzz.py` writes `yaml_serde_fuzz_cases_tests.blood` from
  `port/scripts/yaml_serde_fuzz_corpus.json`. The corpus has 2,734 documents. They are every case where
  the old reader differed from Rust, plus hand-made hostile documents. The decoded values and
  the full error texts must match.
- In the fix round, 36,330 random and mutated documents, the reviewer's 4,247 strings and 3,000
  JSON values gave 0 differences.

**Files are written as `fs::write` writes them.** `gest.rust_fs` (`rust_fs.blood`) holds
`write`, `write_str`, `create_dir_all`, `remove_file` and `read_to_string`, with the semantics
of Rust's `std::fs`. `std.sys.Fs.write` is not the same thing:

- It replaces the file atomically through a temporary file and a sync.
- A new file gets mode 0600, where Rust gives 0644 under umask 022.
- It replaces a read-only file, where Rust fails with `Permission denied (os error 13)`.
- It replaces a symlink with a regular file, where Rust writes through the link.
- It needs write access to the directory, where Rust needs none to rewrite a file.
- It took about 20 ms for each file.

gest 0.6.0 writes no file atomically, so each write should use `gest.rust_fs.write`. WP03 now
does. These call sites in other packages still use `std.sys.Fs`. Their owners should switch them:

| Blood call site | Rust original |
|---|---|
| `store/repo/project.blood` `write_text` (`Fs.write` of `project.yaml`) | `store/repo/project.rs:208` `fs::write` |
| `store/avatar_cache.blood` `Fs.write`, `make_dir_all`, `remove` | `store/avatar_cache.rs:199` `fs::write`, `:197` `create_dir_all`, `:177` `remove_file` |
| `io/editor.blood` `Fs.write`, `Fs.remove` of the temp file | `io/editor.rs:36` `fs::write` into a `tempfile` that is removed on drop |
| `store.blood` `make_dir_all(db_dir)` | `store.rs:264` `fs::create_dir_all` |

When this note was written, these Rust writes had no Blood port yet. Port them with
`gest.rust_fs` too.

- `cli/commands/config/set.rs:54-58`
- `cli/commands/serve.rs:106-125`
- `cli/commands/init.rs:40`
- `cli/commands/generate/man_pages.rs:33-41`
- `main.rs:186`
- `cli/commands/purge.rs:211`

**Performance.** The first export of the reviewer's 10,000-task project took 240 s with the old
code and 15 s now. The oracle's whole command, import and export, takes 22.5 s. Each check of an
orphan's id now looks the id up in a `std.Set`, not a `Vec`. The emitter writes into a
`std.bytes.Bytes` buffer and copies each run of plain text in one call.

**Fail-safe tombstones.** A sidecar that cannot be read is no tombstone, in Rust as in the port.
With the faithful reader, the port keeps and prunes exactly the files that Rust keeps and prunes.
`extra::sync::oracle tombstones with NEL, LS and PS survive export as in Rust` checks this
against the oracle.

**Open issue: a malformed id.** In Rust, a sidecar whose `id` is not a valid id makes `Id::from`
panic. The process exits with status 101 and prints the panic text, at
`src/store/model/primitives/id.rs:214:34`. The port's `Id.from` traps instead, with a different
exit status and stderr.

To match Rust, `gest.store.Error` needs a panic variant that every caller passes up. `main` must
then print `gest.io.panic_text` and exit 101, and the `sync import failed` warning must not catch
the panic. The change touches the whole store, outside WP03.

More traps:

| Symptom | Cause | Fix |
|---|---|---|
| A background `gest task create` never ends | Without `-d`, it reads the description from stdin | Run it with `< /dev/null` |
| `blood test` timings are 10 to 50 times slower than the binary | `blood test` builds `--dev` by default, and `blood build` builds release | Time with `blood test --release`, and write the result to a file, because `dbg` prints nothing in release |
| A `blood trap: utf8_boundary` on `s[i..i + 3]` | The slice ends inside a character | Compare bytes with `s.byte(i)` |

### WP11 (web core)

**Server.** The port does not use the `http` package. Its response head differs from hyper's.
It writes `Date` first and capitalises names. `web/hyper.blood` ports the parts of hyper 1.12.0
and httparse that gest's server shows on the wire:

- Request parse: the limits give 400, 414 and 431. It handles `Connection`, `Expect`,
  `Transfer-Encoding` and `Content-Length`, as `role.rs` does.
- Response head: the header map in order, then hyper's own `connection`, `content-length`,
  `transfer-encoding` and `date`.
- Chunked bodies, both ways.

`web/axum.blood` ports what axum adds. It has the router with its 405 and fallback answers, the
extractor rejections (query, form, path, 413, 415, 422), and the outer `RouteFuture`. The
`RouteFuture` sets `allow` and `content-length` and empties HEAD bodies.

**Scheduling.** `gest.web.server.run` is one event loop on `std.sys.Poll`. It serves the TCP
listener, the connections, the `/events` streams, the reload socket and the `.gest/` watcher, and
polls the watcher every 50 ms. It handles each request to the end before it reads the next. So
all SQLite work runs in the task that holds `gest.store.sqlite.Lite`, and two requests never touch
the database at once.

**Write lock.** `Db.web_write_lock` is real. It needs the service `gest.store.WebWriteLock`; a
root provides `WebWriteLock.Mutex`, a shared mutex. Release the guard with `.release()`.
`web/sync_export.blood` takes the lock around import, handler and export, as Rust does.

**Markers.** The nonce and CSRF placeholders are random in each process, as in Rust. Templates
read them from the service `gest.web.nonce.Markers`. `serve` and the tests provide
`Markers.Fixed(random_marker("__CSP_NONCE_"), random_marker("__CSRF_TOKEN_"))`.

**Templates.** `templates/` holds a byte-for-byte copy of Rust gest's `templates/`. Get its path
from `gest.testing.rust_templates_dir()`. `web/assets/embedded.blood` is generated from
`forms.js` and `live.js`. The WP11 templates come from `tools/askama_to_blood.py`, and each
render function `needs { gest.web.nonce.Markers }`.

**WP12.** `web/handlers.blood` maps each route id to its handler. The 29 WP12 routes call
`wp12_stub`, which answers 501 `not ported yet: <handler>`. To port one, replace its arm in
`call`.

- A handler gets the `AppState` and the `gest.web.axum.Request`. Read path parameters with
  `gest.web.axum.path_param`, a query with `query_fields`, and a form with
  `form_required_fields`, or read raw `request.body`.
- Return a `gest.web.axum.Response`. A `gest.web.Error` turns into one with `.into_response()`.
- `gest serve` (cli.blood `"serve"`) calls `gest.web.server.serve(store, project_id, ip, port,
  gest_dir, socket_path, debounce_ms, csrf_key, cache_dir, .None)` under `provide {
  gest.store.WebWriteLock.Mutex, std.os.Libc, gest.web.nonce.Markers.Fixed(..) }`.
- `serve` writes Rust's info lines. The command prints the banner itself.

**Checks.** `port/scripts/web_diff.py` starts the oracle's `serve` and the test's own server on
one database. It sends 63 raw requests to both. They cover every WP11 route, 404, 405, HEAD, the CSRF
rejections, 413, 415 and 422, bad request lines, pipelining, `Expect`, HTTP/1.0, and three
reload pings on `/events`. It then compares the bytes, with the date, nonce, token and port
normalised.
`extra::web::server::it_answers_like_the_oracle_byte_for_byte` runs it.

`port/scripts/js_tests.sh` and the tests `js::*` run Rust's two node tests.

**Traps.**

- Darwin `accept()` fails `EINVAL` when the client has already closed. A CLI reload signal
  always has. `reload_ipc.accept_signals` counts it as a signal.
- A `Unix.pair()` end closed by another task makes a good stop signal for a loop under test.
- `blood check FILE` reports `ok` for code that no test reaches. Name the function to check
  instead, as in `blood check gest.web.server.serve`.
- hyper 1.12 compares `Expect: 100-continue` without case. It sends `100 Continue` even when the
  body has already arrived, but not for an empty body, and only when a mutating request's body
  is read.

**Deviations.**

- A burst of file changes can give a different number of pings. notify (FSEvents) and the
  `watch` package report a burst in different numbers of events. The debounce rule is the same.
- `/events` keep-alive comments come from a timer on the loop. Like axum's, they come 15 s after
  the last event.
- Ctrl-C leaves `web.sock` behind, as in Rust, where no drop runs either.

### Cross-package review fixes

These notes record the fixes of the WP06 review and of the follow-ups that cut across packages. Each fix
has a test whose name starts with `extra::`. The differential tests are in
`tests/integration/cross_review_tests.blood`.

**A malformed sidecar id panics, as in Rust.** In Rust, `Id::from` on a sidecar's malformed `id` panics
at `src/store/model/primitives/id.rs:214:34`, and the process exits with status 101. The port now does
the same:

- `gest.store.sync.entities.de_id` fails with `gest.yaml_serde.panic(location, payload)`. A
  `gest.yaml_serde.Error` with a non-empty `panic_at` is a panic, and `fix_mark` leaves it unchanged.
- `gest.store.sync.yaml_file.yaml_error` turns it into the new variant
  `gest.store.Error.Panic { location, payload }`. Its exit code is 101.
- `Db.import_if_needed` passes a panic up and does not log `sync import failed` for it.
- `gest.report_or_panic` in `main.blood` prints `gest.io.panic_text(location, payload)` and exits 101.
  `main` uses it in place of `gest.cmdline.report` for the startup, command and export errors.

Raise a new store panic with `gest.store.Error.Panic`. A web request that meets one answers 500,
because `gest.web.Error.from_store` maps every other store error to `Internal`. Rust's request task
panics instead.

**gest.db stands alone after each command.** The system SQLite of macOS keeps `gest.db-wal` and
`gest.db-shm` after the last connection closes, because `SQLITE_FCNTL_PERSIST_WAL` is on by default.
`gs_open` now turns it off, so the last close removes both files, as libsql does. The trap in "WP07 (CLI
framework)" about these files no longer holds.

**libsql's trace lines.** At the trace level (`-vvv`, or `[log] level = "trace"`), the oracle prints the
`tracing::trace!` lines of libsql 0.9.30 through its logger. The port writes the same lines:

| Call | Lines |
|---|---|
| `Conn.execute`, `Conn.exec` | ``TRACE executing `<sql>` `` |
| `Conn.query` | ``TRACE preparing `<sql>` ``, then `TRACE query for prepared statement` once the statement compiles |
| `Conn.exec_batch` | ``TRACE executing batch `<sql>` `` |
| `Db.connect` | The lines of Rust's `Db::connect`: the `PRAGMA journal_mode = WAL` query (file-backed only), then the `PRAGMA foreign_keys = ON` execute |

The C shim writes each line to stderr when a root turned the lines on with
`gest.store.sqlite.set_trace(prefix)`. `main` calls it each time it sets the log level, with the
logger's painted `TRACE` tag. `Conn.open` runs its own settings without a trace line. The lines of
`gest version`'s HTTP client (hyper, reqwest) are not ported. They hold thread ids and timings, which
differ from run to run.

**Files are written as Rust writes them.** The four call sites that the "WP03 review fixes" list names
now use `gest.rust_fs`:

- `store/repo/project.blood` writes `project.yaml` with `gest.rust_fs.write_str`.
- `AvatarCache.write` uses `create_dir_all` and `write`, and `read_fresh` uses `remove_file`.
- `Db` creates the data directory with `create_dir_all`, so a file in the way gives Rust's
  `File exists (os error 17)` or `Not a directory (os error 20)`.
- The editor's temp file is made as the `tempfile` crate makes it, with `O_EXCL` and mode 0600. The
  initial text is written in place only when it is not empty. A failure reads
  `<io error> at path "<file>"`.

**The editor gets the default SIGPIPE action.** gest ignores SIGPIPE, and Rust's `Command` sets the
default action back in the child. `gest.io.editor.spawn_options` now sets `reset_sigpipe: true`, as
the pager already did.

**Other fixes.**

- `unique_prefix_lengths` sorts the 8-char prefixes and compares neighbours. The result is the same as
  the all-pairs loop, and 100,000 ids take about 2 s under `blood test`.
- `iteration.resolve_blocking_batch` groups the blockers in place, with `Map.ensure` and
  `Map.with_value_mut`. A task with 60,000 blockers takes about 2 s.
- `gest.store.sync.paths.parent` slices the text as `Path::parent` does, so `//x//y` gives `//x`.
- `gest.rust_str.is_uppercase` is `char::is_uppercase` with rustc 1.95.0's tables, in
  `rust_str_upper_tables.blood`. To make them again, build `port/scripts/rust_uppercase_dump.rs` and run
  `python3 port/scripts/gen_rust_upper_tables.py DUMP > rust_str_upper_tables.blood`. The confirm
  prompt uses it to give Shift to an uppercase key.
- `golden_normalize.py` shows a 3-digit timestamp fraction as `.6` in a run that has 6-digit fractions.
  chrono prints 3 digits when the microseconds are a whole millisecond. Run
  `port/scripts/golden_normalize_selftest.py RAW port/golden/rust` on the raw output of an oracle run
  (`golden.sh oracle/gest-rust OUT --keep-raw`). It checks that the normalizer masks this case and still
  catches changed ids and timestamps.

More traps:

| Symptom | Cause | Fix |
|---|---|---|
| A test that asserts a file is absent fails after `sqlite3` touched the database | The `sqlite3` tool of macOS keeps `-wal` and `-shm` | Let one gest command open and close the database first |
| A time limit test passes on the slow code too | `blood test` is faster than expected for random ids | Measure the old code first, and size the input so it takes several times the limit |

### WP08 (task, tag, search and undo commands)

All 25 WP08 arms of cli.blood `dispatch` run their command now. Each command follows the WP07 recipe. The files are cli/commands/task/*.blood, cli/commands/task/{meta,note}/*.blood, cli/commands/tag.blood with cli/commands/tag/*.blood, cli/commands/search.blood and cli/commands/undo.blood.

How it was checked:

- All 144 WP08 tests are ported. The 135 integration tests are in tests/integration/commands/{task,task_more,search_tag_undo}_tests.blood, and the 9 unit tests sit next to create.blood and priority.blood.
- Four `extra::wp08::*` tests in tests/integration/commands/wp08_oracle_tests.blood run 151 command lines with the port and the oracle on copies of one oracle-made project. They compare the exit code, stdout, stderr, every database row and every `.gest/` file after each step. Every flag of every WP08 command is used at least once, with the `--json`, `-q`, `-r` and `-vv` forms.
- port/scripts/wp08_diff.py does the same from a script file.
- With iteration and artifact commands taken from the oracle, the port gives all 138 golden steps of task, tag, search and undo byte for byte.

Notes for later packages:

- `task create --batch` reads each line with a port of serde_json's streaming deserializer (`BatchRecord` in create.blood). The error text and the line and column are the same as Rust's, for example ``duplicate field `title` at line 1 column 20``. To build it, serde_json.blood now makes `Parser` and its scanning functions `pub`.
- The integration helpers in tests/integration/commands/wp08_support.blood start with `w8`. `GestCmd.w8(args)` runs the port. When the port answers "is not ported yet", it runs the oracle on the same project instead. Tests that need artifacts or iterations (WP09) use it, so they pass before WP09 lands and run only the port after it lands.
- `task list` checks `--quiet` before `--json`. Every other command checks `--json` first. `search` gives a task that is missing from the prefix map a length of 2, not 1. Rust does both of these, and the port does the same.
- cli/commands/task/priority.blood ports `parse_priority`. The parser still reads `-p` with `gest.cmdline.values.priority`. A test checks that the two agree on 22 inputs.

Open issues for other packages:

- At `-vvv`, the oracle also logs libsql's own TRACE lines, such as `preparing ...` and `executing ...`. The port logs none of them. The gap is in the store and logging packages, not in WP08.
- `extra::cli::every_command_path_has_a_dispatch_arm` (cli_app_tests.blood) still expects `init` to be unported. It fails now that WP10's `init` is live. WP08 removed only `undo` from its list.

### WP12 (web entity handlers)

- The handlers live in `gest.web.handlers.{task, artifact, iteration, graph}`. Each takes
  `(state, request)` and returns a `Response`. `gest.web.handlers.call` sends the 29 entity route
  ids to them through `entity_handler`.
- Each template file has its own namespace, `gest.web.templates.<dir>.<stem>`, with `render_<stem>`. Each
  page wraps its content fragment with `gest.web.templates.pages`. The handler data structs are
  also the template contexts.
- The live reload. Rust handlers call `state.reload_tx().send(())`. The port sets
  `Response.reload` (a new field in `gest.web.axum.Response`, not sent on the wire). The server
  loop then pings every `/events` stream. A failed export keeps the flag on its 500 answer, as
  Rust has already sent the ping by then.
- The graph handler binds each task id once. Rust binds the list twice for placeholders that run
  only to `?N`. The port's SQLite wrapper refuses surplus parameters.
- `port/scripts/web_entities.py` (called through `web_diff.py setup-entities` and
  `web_diff.py entities`) compares every entity route with the oracle. It covers an empty and a
  seeded local project, every POST form (valid, invalid, missing field, repeated field, bad
  CSRF), fragments, redirects, 404s and HEAD. After each write it compares every table row and
  every `.gest/` file.
- Trap: the oracle's `gest serve` imports `.gest/` at startup and adds a `sync import`
  transaction row. The script therefore snapshots the project after the oracle is up, not before.
- Trap: the export writes files, and the import reads them, in id order, and new ids are random.
  So the script compares the `sync_digests` and `entity_tags` rows as sets. It names each new id
  after its table and its place among that table's new rows, never after the id's own order.
- Not done here: the `gest serve` command (`cli.blood` `STUB(WP12)`). The task gave it to WP10.

### WP09 (artifact and iteration commands)

The 39 commands live in `cli/commands/artifact/**` and `cli/commands/iteration/**`. Each follows
the WP07 recipe. The 130 Rust tests are in `tests/integration/commands/artifact_tests.blood` and
`iteration_tests.blood`. The insta snapshots of `when_graphing` are inlined there and compared the
way insta compares them.

**NDJSON batches.** `artifact create --batch` and `iteration add --batch` decode each line as
serde_json 1.0.154 decodes a `#[derive(Deserialize)] struct BatchRecord`. The decoder is
`serde_json_de.blood` (namespace `gest.serde_json_de`). It reads a record from an object, by key,
or from an array, by position. Its error texts and positions match serde_json's, such as
`duplicate field`, `missing field`, `invalid length`, `invalid type` and `trailing characters`.
The `*_fuzz_tests.blood` files hold about 5,000 lines, each with the answer of a Rust reference
program.

**Stdin.** The artifact batch reads all of stdin, and text that is not UTF-8 reads as empty, as
`unwrap_or_default` does. The iteration batch checks UTF-8 line by line, as `BufRead::lines`
does. A bad line fails with exit 74 after the lines before it are added. The iteration batch
runs without an SQL transaction, so those lines stay, as in Rust.

**Store fix: text with a NUL byte.** libsql reads TEXT through `CStr`, so a value ends at its
first NUL byte. gest does write such text, for example a batch title `"a\u0000b"`, and the
oracle then reads `a` and writes `title: a` to the `.gest` file. `store/sqlite.blood` now cuts
TEXT at the first NUL. This replaces the WP02 note that a read returns the whole text.
Two tests in `store/sqlite_tests.blood` cover it.

**Tests that need other packages.** Some tests run `task create`, `task link`, `task block`,
`task update`, `task complete`, `tag list` or `undo`, which WP08 ports. They use
`GestCmd.run_ported` from `tests/integration/wp09_support.blood`. When the port says a command
is not ported yet (exit 70), the helper runs the oracle on the same isolated project. Now that
WP08 has landed, the fallback no longer fires for those commands.

**Differential tests.** `tests/integration/wp09_oracle_tests.blood` runs 93 command lines
on two copies of one oracle-made local project. It uses every flag of every WP09 command, the
`--json`, `--quiet` and `--raw` forms, and `-v` and `-vv`. It compares the exit code, stdout and
stderr, then the database rows and the `.gest` files. Then each binary reads the database the
other wrote.

| Trap | Cause | Fix |
|---|---|---|
| A `-vv` log is in the wrong place | `create` loads the envelope after `log::info!("created ...")`, and that load logs repo calls | Load the envelope after the log line |
| Two runs order `deleted` tag events differently | `delete_with_cascade` sorts by tag id, and ids are random | Give an entity at most one tag before a differential delete |
| `-vvv` output still differs | The port's libsql TRACE lines differ from the oracle's in order | Compare at `-vv` at most; this is a store gap |
| A golden step for `iteration add` differs | The step needs `task create`, which WP08 ports | Run golden.sh with a binary that falls back to the oracle |
| An addendum appended from the scratchpad is another package's | Agents share one scratchpad folder | Give scratch files a package prefix |

### WP10 (admin commands and script tests)

The commands are `init`, `project` and its six subcommands, `config get|set|show`, `migrate`,
`purge`, `generate completions|man-pages` and `self-update`. They live in `cli/commands/`. Each
follows the WP07 recipe. The 166 Rust tests are in sibling `*_tests.blood` files, in
`tests/integration/commands/` and `behavior/`, and in `tests/integration/scripts_tests.blood`.
Shared helpers carry a `wp10_` prefix and live in `tests/integration/wp10_support.blood`.

**Differential test.** `extra::wp10::admin_commands_match_the_oracle` is in
`tests/integration/wp10_oracle_tests.blood`. It runs about 90 command lines through the port and
the oracle, from copies of one seed. It compares the exit code, stdout, stderr, every table row
and the file tree. Every flag of every WP10 command appears at least once. Then each binary reads
the other's store.

**`config set` checks nothing.** Rust writes any value, such as `log.level 6`. The next command
then fails with exit 78 when it loads the config. The port does the same, and the differential
test pins it.

**`migrate` errors.** `migrate --from v0.4` reports a bad legacy TOML file as serde reports it.
For this, `config/toml_syntax.blood` gained `parse_spanned` and `render_error`. The file's first
bad value in source order wins. If no value is bad, the first missing field in declaration order
wins. A date-time is reported as `map`.

**Script tests.** The 18 tests in `install.rs` and `release.rs` run shell scripts from the gest
repository. Unchanged copies, checked with `cmp`, are in `release/`. The tests find `git`, `uv`,
`python3` and `sh` on the PATH.

**Deviations from Rust:**
- `self-update` shows curl's `--progress-bar` on a TTY stderr, where Rust shows an indicatif
  bar. When stderr is not a TTY, curl runs with `-s`, so the output matches Rust.
- `-vvv` TRACE lines from the store differ in order, as noted under WP09.

**Follow-ups for other packages:**
- `serve` is still `STUB(WP12)`.
- Undo's WARN line for a legacy transaction belongs to WP08.
- `version` already shows the build date and sha through `port/scripts/build.sh`.

| Problem | Cause | Fix |
|---|---|---|
| A WP07 test fails once WP10 lands | `cli_app_tests.blood` expected exit 70 for WP10 paths | It now checks that those paths do not answer "not ported" |
| A config line in a differential run breaks every later line | Rust accepts a bad value in `config set` and fails at the next load | Put such lines last, then mend the file |
| The golden steps for `project` or `purge` differ | The ids and counts depend on the `task`, `artifact` and `iteration` steps before them | Run golden.sh with a binary that has WP08 and WP09 |

### WP04 and store review fixes, round 5

**Code spans and math are linear again.** `CodeDelims` and `MathDelims` in
`pulldown_cmark/parse.blood` keep a head index for each queue in `heads`, one per map slot. A pop
reads the head in place through `Map.with_value_mut` and moves the index, as `VecDeque::pop_front`
does. A tombstone goes back into the slot it came from.

Before the fix, each lookup copied the whole queue, and 200 KB of ``` ``a` ``` took 14 s on the web and 56 s for `$$a $a ...` in `task show`.
The test `extra::pulldown_cmark::code_span_and_math_closers_are_linear` has the four patterns. The
crate's HTML and the port's still match on the review's 130,000 inputs. They also match on 30,000 new
inputs of backticks, dollars and braces, under the option sets 26, 1024 and 65534.

**The terminal renderer uses no stack for nesting.** `gest.ui.markdown.render.render` and
`render_inlines` keep their pending calls in a `Vec` (`Call`, `InlineCall`), not on the stack. Rust's
renderer recurses for each block quote, list, emphasis and link level. Through `task show`, the
oracle stops at these depths:

| Input | Oracle, last depth that renders | Port before | Port now |
|---|---|---|---|
| `> ` times N, then `a` | 16,749 | 13,384 | over 200,000 |
| `> - ` times N, then `a` | 8,374 | 6,692 | over 200,000 |
| `*` times N, `a`, `*` times N | 49,450 | 52,194 | over 200,000 |

So the port renders every input that the oracle renders, byte for byte, with colour and without it.

**Known deviation: input beyond the oracle's depth.** At a greater depth, the oracle overflows its
stack. It exits with status 134 (SIGABRT) and prints `thread 'main' (<id>) has overflowed its stack`.
The port renders the text and exits 0. The oracle's limit depends on the size of its stack frames,
so the port does not copy it. The output grows with the square of the depth in both programs.

These paths over user text have no such gap:

- The web renderer (`push_html` with the options 26) and the parser are iterative in both programs.
  Quotes, lists, emphasis and links nested 400,000 deep render in both.
- The YAML reader and the JSON decoders stop at a depth of 128 with the same error.

**`missing_join_key` reads one row at a time.** The new `Conn.query_each(sql, params, each)` in
`store/sqlite.blood` steps the statement and passes each row to `each`. It stops when `each` returns
false, so a later row is never read, as with libsql's `Rows::next`. A text that is not UTF-8
fails with code 20 only when its row is reached. Tests:
`extra::sqlite::query_each_reads_rows_one_at_a_time` and
`extra::transaction::missing_join_key_never_reads_an_older_event_with_bad_utf8`.

**WAL files.** `SQLITE_FCNTL_PERSIST_WAL` is off (see "Cross-package review fixes"). A 5 MB write
through `task create` now leaves only `gest.db`, as the oracle does. `journal_size_limit` is -1 on
both sides, so a `-wal` file that another open connection keeps grows in the same way.

**Speed of the list commands.** A project made by the oracle has N tasks (a fifth of them linked
to older tasks, and each of those to one hub task), N/10 artifacts and one iteration. Each time is
the best of three runs of the release binary, in seconds. Every output had the same size on both
sides.

| Command | Oracle 10k | Port 10k | Oracle 20k | Port 20k |
|---|---|---|---|---|
| `task list` | 1.76 | 0.61 | 6.93 | 1.97 |
| `task list --all --json` | 1.97 | 1.81 | 5.47 | 7.07 |
| `task show` of the hub | 1.30 | 0.09 | 5.48 | 0.26 |
| `task show --json` of the hub | 1.50 | 0.09 | 5.03 | 0.16 |
| `iteration list`, `iteration status` | 0.04 | 0.04 | 0.06 | 0.05 |
| `iteration graph` | 0.24 | 0.13 | 0.78 | 0.33 |
| `artifact list` | 0.07 | 0.06 | 0.14 | 0.09 |
| `project list`, `tag list` | 0.04 | 0.03 | 0.04 | 0.05 |
| `search word` | 1.32 | 0.16 | 5.08 | 0.34 |
| `search word --json` | 0.13 | 0.16 | 0.46 | 0.35 |
| `purge --dry-run` | 0.05 | 0.05 | 0.07 | 0.07 |
| `undo` of a 200-task batch | 0.05 | 0.05 | 0.07 | 0.06 |

No command is more than 1.3 times slower than the oracle. `task list --json` grows faster than
the input on both sides. A sample of the port shows that SQLite itself spends the time. It compiles
the long `IN (?2, ..)` list of the tag and relationship queries (`sqlite3ExprAssignVarNumber`).

### WP07 review fixes, round 1 (streams, update check)

**A closed stdout.** Rust's runtime opens `/dev/null` on a closed fd 0, 1 or 2 before `main`.
Its stdout treats `EBADF` as a write that worked. The port's `main` now opens `/dev/null` the
same way. `gest.cmdline.print`, the clap help writer and the confirm prompt skip `EBADF`. So a
command with stdout closed runs to the end, and the sync export runs too.

**A stderr whose reader is gone.** Rust's `eprintln!` panics when the write fails (exit 101).
`gest.cmdline.eprintln` now does the same, with the same panic text. The error report, the
deprecation line of `iteration link` and the `[colors]` warnings of the config loader use it.
The logger still drops write errors, as Rust's `let _ = writeln!` does.

**The update check (`gest version`).** One curl run per request. The port does reqwest's work
itself:
- The proxy comes from hyper-util 0.1.21's matcher. Upper case comes first, an empty value
  counts, `REQUEST_METHOD` turns proxies off, and `NO_PROXY` follows curl's rules. The proxy URI is
  parsed as `http::Uri` parses it. The debug lines are reqwest's and hyper's.
- The proxy reaches curl through the environment. Its password is never on the command line or
  in a log line.
- A `socks*` proxy fails the request before any connection, as reqwest without its `socks`
  feature does.
- Redirects: only 301, 302, 303, 307 and 308 are followed, at most 10, and only to `http` or
  `https`. curl runs with `--proto =http,https` and the URL after `--`.
- Timeout: 30 s from the start to the final headers, then 30 s for each read of the body.
- A SIGINT, SIGTERM, SIGHUP, SIGQUIT, SIGUSR1 or SIGUSR2 stops curl, and then gest dies of the
  same signal. A signal that gest started with ignored is left alone, as in Rust (issue 17).
- The page is parsed as serde parses self_update's DTOs, with `gest.serde_json_de`. A repeated
  field fails, a struct may come as an array, and unknown fields are skipped. Bytes that are not
  UTF-8 fail only in a field that is read.

`self-update` uses the same request code for the listing. Its download passes `--proto` and `--`
too. Its curl, tar and mv children are stopped by the same signals.

**Children and SIGPIPE.** Rust's `Command` starts each child with SIGPIPE at its default action.
The port ignores SIGPIPE in gest, and a child inherits that. `git config` (io/git.blood) and the
update check's curl now reset it.

**Deviations from Rust:**
- The `/dev/null` that `main` opens on a closed fd is close-on-exec. A child of gest sees that
  fd closed. A child of the Rust binary sees `/dev/null`.
- With `RUST_BACKTRACE=1` or `full`, Rust prints the stack frames after a panic. The port prints
  the panic line and the `note:` line only.
- The self-update download's timeout is the nearest curl has. It gives 30 s to connect, and it
  stops when fewer than 1 byte a second move for 30 s.
- A non-semver tag is skipped without the debug line `self_update: skipping listed release`.

**Found, not fixed (store and sync, not WP07):**
- Under concurrent writers in a local project, the oracle prints `sync import failed` and
  `sync export failed: database is locked`, and the port prints nothing. The cause is in Rust's
  sync adapters. They write while a read statement is still open (the task `SELECT` in
  `write_all`, the tag `SELECT` in `sync_task_tags`). In WAL mode that write cannot wait for the
  lock and fails at once. The port reads all rows first, so it waits for the lock. Both binaries
  can lose tags in this race. 8 concurrent `task tag` runs lost 0 to 7 tags in both.
- `store/avatar_cache.blood` (web) runs curl with the old arguments. It has no `--proto`, no
  `--` and no signal handling.

| Problem | Cause | Fix |
|---|---|---|
| A test leaves a python server running | A failed `assert` skips `defer` | The servers exit when their stdin closes, or after 10 minutes |
| `spawn_stdout_raw` fails with `Invalid argument` | It owns the stdout pipe | Pass `stdout: .Inherit` |

### Foundation and WP03 review fixes, round 3

**Config sections written as arrays.** serde's derived struct visitor also takes a sequence. The
items fill the fields in declaration order. A missing item takes the field's default, or fails
with `invalid length i, expected struct X with N elements`. An item's error carries no field name
in its path.

- `config/serde.blood` has `de_struct(v, expected, fields)`, which gives a `StructFields`, and
  `StructFields.end()`. Each `from_value` in `config/` lists its fields in declaration order.
- toml's `Value::try_into` refuses extra items with `invalid length N, expected fewer elements
  in array`, so `end()` does too.
- Legacy notes and links in `migrate --from v0.4` take the same form (`members` in
  `cli/commands/migrate/v0_4.blood`). toml's `from_str` ignores extra items there.
- serde_json already took arrays. yaml_serde reads a struct from a mapping only.

**Number and word parses follow Rust's `str::parse`.**
- `loader.parse_i64` takes one sign at most.
- `loader.parse_f64` checks Rust's float grammar before it calls the std parser.
- `env.rust_trim` trims Unicode White_Space, as `str::trim` does. typed-env's bool parse and the
  log level parse use it.
- `port/scripts/config_parse_vectors.py` and its Rust reference `config_parse_vectors.rs` make
  `fixtures/config/parse_vectors.tsv`. The test `text_parses_match_rust_on_the_vectors` checks
  5,000 of those vectors. Runs of 200,000 vectors gave no difference.

**Config tables build in linear time.**
- `serde.from_entries` sorts the keys once, and the last duplicate wins.
- `toml_syntax`'s Builder finds keys through a map from key to index.
- `check_values` sorts with `sort_by`.
- `merge_tables` replaces keys in place.
- At 16,000 keys a load took 3.2 s before and takes 0.14 s now; the oracle takes 0.13 s. The test
  `config_tables_load_in_linear_time` compares 4,000 keys with 16,000 keys.

**Colour choice reads bytes.** anstyle-query and yansi read `NO_COLOR`, `CLICOLOR`,
`CLICOLOR_FORCE`, `TERM` and `CI` with `var_os`. A value that is not UTF-8 still counts as set.
`cli/strip.blood` and the banner read these variables with `Env.var_bytes`.

**Tagged YAML documents.** yaml_serde's `as_mapping`, `as_mapping_mut`, `is_null`, `as_str` and
`get` look through tags. `Value.untag()` does the same, and those helpers use it. `set_deleted_at`
writes into the mapping under a tag and keeps the tag. A tagged tombstone is now kept, a
tombstone written over a tagged file keeps its fields, and `deleted_at: !x ~` counts as no
tombstone.

**Checks of the test suite.**
- `reconcile_tests.py` also flags these test bodies:
  - a `return` before the first check that always runs;
  - checks that all sit inside a condition, a loop over a value that may be empty, or a closure;
  - `|| true`;
  - `x == x.clone()`;
  - asserts on literals only, or on locals bound to literals.
- `stub_gate.py` seeds two tasks, an artifact, an iteration and two notes, and passes their real
  ids.
- `golden_normalize.py` masks an elapsed time only at the end of a request log line.
- `c/shim_guard_test.c` also checks `gs_column_copy` and `gs_column_blob_copy`, and checks the
  copied bytes.
- `package.blood` no longer depends on pkg/yaml (`blood pkg remove yaml`).

**Deviations from Rust:** none known from this round.

### WP11 and WP12 review fixes: the h1 read path, workers and `gest serve`

**The server reads as hyper 1.12 reads.** `web/server.blood` follows hyper's h1 dispatcher step by
step:

- `ReadVersion` reads at most 24 bytes. Only the full HTTP/2 preface counts as HTTP/2.
- The read buffer models `BytesMut`. A read takes the spare capacity, and the adaptive read
  strategy picks the next size.
- `parse_head` gives `Partial` on partial input. A partial head is parsed again only after a new
  blank line (`is_complete_fast`). At 417,792 buffered bytes the answer is 431.
- `Decoder` in `web/hyper.blood` is hyper's `ChunkedState`, byte for byte, with the limits of 16 KiB
  for chunk extensions and for trailers.
- The body channel has one slot. A want, an item or the end of the body wakes the other side, as
  tokio's wakers do. `poll_loop` goes round at most 16 times, then yields.
- A finished or failed connection is closed. A finished one is shut down first. A connection that
  waits on nothing leaves the poller, so the loop sleeps (finding 1).
- A response that is not yet written stops the reads, so pipelined requests wait (finding 8).

**Targets are parsed as http 1.5 parses them.** `parse_uri` ports `Uri::from_shared`:

- authority-form, such as `GET iterations`, has the path `""` and matches no route;
- a scheme other than `http` keeps its case, and an empty scheme (`://h/x`) is allowed;
- `validate_authority_bytes` rejects bad characters, a `%` outside the user info, two colons and
  bad brackets.

httparse also needs the target to be UTF-8 once its space is read, even when the head is not
complete. An error after an HTTP/1.0 message is written in HTTP/1.0 with no `connection` header
(`enforce_version`).

**Handlers run on workers.** Rust runs each connection on tokio's worker threads. The port's
single loop answered 50 clients at 20,000 tasks 4 to 9 times slower than Rust (finding 7).

Now the loop hands each request to a pool of `std.tasks.PoolTasks` workers, and a worker writes
one byte to a socket pair after each answer. While its handler runs, a connection is frozen.
The loop does not poll it, and on the answer it goes on in `poll_write`, as the handler would have
returned there. Run `port/scripts/web_perf.py` to measure this. With 50 clients the port now takes
1.1 times as long as Rust; with one client, 1.2 to 1.5 times.

Workers can use only `shareable` services. So `gest.store.sqlite.Lite`, `gest.store.WebWriteLock`,
`gest.logging.Logger`, `gest.web.nonce.Markers`, `gest.ui.style.Themes` and `gest.ui.yansi.Switch`
are now `shareable`. `std.sys.Env` cannot be shared, so each worker reads a copy of the
environment that the loop took at start. `std.tasks.Tasks` and `std.os.Libc` are now in
`gest.cmdline.Services`, and `main` provides `PoolTasks`.

**A store panic in a request.** Rust's request task panics. The client sees the connection close
with no answer, stderr gets the panic text of a `tokio-rt-worker` thread, with the backtrace note
only the first time, and the server goes on. The port does the same (`worker_panic_text`).

**`gest serve`.** `cli/commands/serve.blood` ports `serve.rs`: the banner, `--no-open`, the bind
address and the port, and the CSRF key saved in the global config.

Rust installs no signal handler.
SIGINT and SIGTERM kill it, and the reload socket file stays.
A taken port exits 74. The port does the same. `port/scripts/web_serve_diff.py` compares 12 cases through both binaries.

**New checks.**

- `port/scripts/web_conn.py` counts the sockets left open and the idle CPU, and measures the
  memory under pipelined writes.
- `web_diff.py` has wire cases, which send raw bytes, maybe in pieces or with a half-close, and
  compare how the connection ended. It has 152 cases.
- `port/scripts/web_perf.py` compares the load times.

**Deviations from Rust:**

- HTTP/2 is not served. Rust answers the preface with a SETTINGS frame, and the port closes the
  connection.
- A complete request followed at once by a half-close races in Rust. The answer comes or not, and
  the connection ends with FIN or RST. The port gives one of the outcomes that Rust gives.
- The `BytesMut` model treats the read buffer as unique when hyper could still share it. No
  request found a difference from this.
- Opening the browser (`open_url`) has no test, because a test cannot open a browser.

### WP10 review fixes, round 2 (self-update install, sandboxed tests)

**Fixes:**

- The 8 `migrate_integration` tests rooted their project at the process's working directory. In
  the live tree that rewrote the repo's own `.gest/project.yaml`. They now root it in a
  `gest.testing.make_dirs` sandbox. No other test uses the working directory as a project root.
  The full unit and integration suites pass with a read-only `.gest/` in the package root.
- `self-update` installs as `self_replace` 1.5.1 does. It follows a link to the real file, makes
  `.{stem}.__temp__XXXXXX` next to it with `O_EXCL`, copies, sets the old mode and renames. On
  any failure it removes the temp file. The installed file is never missing or partial, also
  on a full disk or after a SIGINT during the copy.
- The download goes to a `.tmpXXXXXX` directory (mode 0700) in `TMPDIR`. The directory is
  removed afterwards. Only the first tar entry named `gest` (after a `./`) is extracted.
- The exe path is `_NSGetExecutablePath` unresolved on macOS, as Rust's `current_exe`. The C
  shim is `gs_exec_path` in `c/gest_sys.c`.
- The tag is URL-encoded. Asset names pass `is_safe_asset_name`. The status lines, the
  compatibility check and the error texts follow `self_update` 1.3.3.
- The single-release JSON is read with the typed `serde_json` model, as the release list is.
- The avatar `curl` gets `--proto =http,https` and `--` before the URL. It uses the proxy that
  reqwest picks. A SOCKS proxy fails before `curl` runs.

**Tests:** `extra::self_update…` in `cli/commands/self_update_tests.blood`,
`extra::avatar_cache::…`, and the integration tests
`extra::wp10::self_update_installs_as_self_update_and_self_replace_do` (it runs
`port/scripts/self_update_check.py`, 12 cases with a fake release server, a small disk image
and a SIGINT) and `extra::wp10::review_survivors_match_the_oracle`.

**Deviations from Rust:**

- Semver error texts for bad pre-release and build parts are close to Rust's, not exact.
- A plain `.gz` asset that fails to unpack gives an approximate error text.
- `curl` exit 23 (write error) is reported as "No space left on device (os error 28)".
- `tar` accepts more archive formats than the `tar` crate. A multi-member gzip is read whole.
- The 403 rate-limit headers are read on the download, not on the release listing.
- The avatar `curl` is not stopped when gest gets a signal. It writes only to gest's pipe, so a
  lingering `curl` writes no file.
- A redirect to a scheme other than HTTP or HTTPS fails with `curl`'s wording, not reqwest's.
- Temp names are random on both sides, so they differ from run to run.

### Store review fixes: open statements, locks and bad text

These fixes answer WP09 review findings 4 to 6, item (b) of the WP07 report and WP12 review findings
1, 3 and 4.

**Open statements, as libsql's `Rows`.** `Conn.rows(sql, params)` in `store/sqlite.blood` returns
a linear `Rows`. It steps the statement once before it returns, as libsql's `Statement::query`
does, and keeps that step's error for the first `Rows.next()`. `Rows.close` finalizes the
statement. A row is read in full when `next` returns it.

While a statement has returned a row and is not done, its connection holds a read transaction.
SQLite then calls no busy handler for a write on that connection. So the write fails at once with
`database is locked` (code 5, or 517 when another connection committed after the read began). A
write after the statement is done waits the busy timeout. A C probe built against macOS's SQLite
3.43.2 and against libsql's bundled 3.45.1 shows the same behaviour in both.

gest's sync adapters write while such a statement is open. The port now does the same, with
`gest.store.sync.entities.open_rows` and `next_row`:

- `project.read_all` runs its UPDATE inside the `SELECT root` statement.
- `project.write_all` and the `write_all` loops of tags, authors, tasks, artifacts, iterations,
  relationships, events and notes record digests inside the row statement.
- `sync_tags` runs its `INSERT OR IGNORE` inside the tag lookup when the lookup found a row.

Two repository functions do it too, and the port follows them with
`gest.store.repo.open_rows` and `next_row`. `tag.detach_recorded` and
`iteration.remove_task_recorded` run their DELETE and the event insert inside the `SELECT` of the
link row.

The tag label and phase queries still read every row first, because Rust reads them to the end
before it writes.

What this changes, measured against the oracle in local and in global projects:

- With another process holding `BEGIN IMMEDIATE` for 8 s or 14 s, the sync import fails at once
  with a WARN line. The command's own write then waits 5 s and fails with exit 74. Before the fix
  the port waited 5 s in the import too, and then it often got the lock.
- 9 commands (`artifact create`, `task create`, `task list`, `task tag`, `iteration create`,
  `search`, `tag list`, `undo`, `task update`) with the lock held for 3 s, 8 s and 14 s give the
  same exit code and stderr. The times differ by less than 0.5 s.
- 16 `task tag` runs at once print the same two WARN lines in both binaries, and every run exits 0.
  Both binaries lose links between the task and its tags in this race. In 20 rounds the oracle
  lost 2 to 15 of the 16 tags and the port 0 to 15. With 8 runs at once, both lost 0 to 7. Neither
  lost a task row or a tag row.
- The `-vvv` trace lines of `task tag` are now the same as the oracle's, in the same order.

Tests: `extra::sqlite::an_open_rows_statement_makes_a_blocked_write_fail_at_once`,
`extra::sqlite::rows_report_the_first_step_and_its_error_at_the_first_next`, and in
`tests/integration/store_lock_tests.blood`,
`extra::store::a_held_write_lock_fails_each_command_as_the_oracle_does` and
`extra::store::sixteen_concurrent_tag_runs_warn_and_lose_only_what_the_oracle_loses`. The repository tests are
`extra::detach_recorded fails at once under another writer's lock, as in Rust` and
`extra::remove_task_recorded fails at once under another writer's lock, as in Rust`.

**TEXT that is not UTF-8 panics.** libsql's `Row::get` reads each value through
`CStr::to_str().unwrap()` in `value.rs`. So TEXT that is not UTF-8, which only an outside tool
writes, makes the oracle panic with exit 101. The port's column read now fails with the new
`SqlErrorKind.Panic`, and `gest.store.Error.from_sql` turns it into `gest.store.Error.Panic`.

The panic location is `<libsql source>/value.rs:237:40`. The message is the text of `unwrap` on an
`Err`, with Rust's `Debug` of the `Utf8Error`, such as `Utf8Error { valid_up_to: 0, error_len: Some(1) }`.
`gest.store.sqlite.utf8_error_debug` computes the `Utf8Error` as core's `run_utf8_validation` does.
Test: `extra::sqlite::text_that_is_not_utf8_panics_with_libsql_s_text`.

**A read-only `-shm` file.** A command on a read-only `gest.db` leaves `gest.db-shm` read-only.
When `gest.db` is writable again, libsql's SQLite refuses each write with
`attempt to write a readonly database` (code 8). macOS's SQLite answers `database is locked`. The
wrapper now reports a code 5 failure as libsql does when the `-shm` file exists and cannot be
opened for writing (`gs_shm_readonly`). Test:
`extra::sqlite::a_read_only_wal_index_refuses_writes_as_libsql_does`.

**WP12 tests.**

- `extra::web::entities::a_web_write_pings_every_events_stream` counts the reload pings, with the
  reload socket. `a_web_write_pings_once_without_the_reload_socket` counts them without it. In both,
  a GET sends 0 pings and a POST sends exactly 1. Both tests fail when the server's
  `if response.reload` is cut. They wait up to 30 s for each answer and count over a fixed window,
  so a slow dev build no longer cuts the stream short.
- `port/scripts/web_entities.py` adds a repeated `title` in `POST /tasks`, a note posted by an id
  prefix, a cancelled task in two iterations, and an iteration titled `<b>&"'quoted it`.
- The two oracle-diff tests now fail when python3 or `oracle/gest-rust` is missing.

**Golden steps.** `port/scripts/golden.sh` with the live port binary matches `port/golden/rust` in
299 of the 300 steps, the 16 web steps included. Step 006 (`version`) differs only when the binary
was built without `port/scripts/build.sh`, which embeds the build date and the git revision.

**Known deviations:**

- A BLOB in a TEXT column, or TEXT or REAL in an integer column, makes both binaries exit 101.
  The panic texts differ. libsql writes `internal error: entered unreachable code: invalid value
  type`, and the port traps in `gest.store.text_at` and the helpers beside it. Matching the text
  would make each `opt_*_at` helper fail, at about 40 call sites.
- The port reads every column of a row when it steps to the row. Rust reads only the columns that
  the code asks for. So TEXT that is not UTF-8 in a column that gest selects but never reads panics
  in the port only.

| Problem | Cause | Fix |
|---|---|---|
| A write fails at once with `database is locked` | A `Rows` statement of the same connection is open on a row | Close it first, unless Rust writes there too |
| `linear_not_consumed` for a `Rows` in a test | A `?` path leaves it open | Put it in a block with `defer gest.store.sqlite.Rows.close(move rows)` |

### WP08 and WP09 review fixes, round 1

**Floats in a batch error.** serde_json writes an `Unexpected::Float` with its own float writer
(zmij), not with Rust's `{}`. So `{"title":"x","priority":1e16}` fails with ``floating point
`1e+16` ``, not ``floating point `10000000000000000.0` ``. `task create --batch` now uses
`gest.serde_json.format_f64`, as `gest.serde_json_de` already did.

gest builds serde_json with
`float_roundtrip`, so a reference program needs that feature too. The test
`extra::task::create::batch float errors use serde_json's float text` holds 160 answers. Two runs
of 20,000 generated lines each gave no difference from serde_json 1.0.154.

**`iteration add --batch` reads stdin line by line.** Rust's `BufRead::lines` reads one line, and
the command adds its task before it reads the next line. The port read all of stdin first. Now
`next_line` in add.blood reads stdin only until the next line is complete:

- A task stays added when a signal kills gest while stdin is still open.
- gest adds the lines of a stream that never ends, such as `tail -f`, as they come.
- A failed read fails the command with Rust's text and exit 74, for example
  `ERROR Is a directory (os error 21)` for `< dir`. After `EINTR` gest reads again. `EBADF` counts as the
  end of the input, as `handle_ebadf` does.

`task create --batch` and `artifact create --batch` read all of stdin first in Rust too
(`read_to_string(..).unwrap_or_default()`), and the port already did the same.
tests/integration/wp09_stdin_tests.blood feeds each of the three through a FIFO. A slow writer
sends one line, waits, and sends the next. The test kills gest or the writer midway, and compares
the rows after each stage with the oracle's.

**No test runs the oracle in place of the port.** `GestCmd.w8`, `GestCmd.run_ported` and the
`W8Step` steps run the port only. The fallbacks on "is not ported yet" are gone. A test may run
the oracle only to compare its answer with the port's.

To check this, a copy of the binary made each WP08 and WP09 command fail in turn. For each of the
67 command paths, some ported Rust tests of WP08 and WP09 then failed. The one exception is the
bare `gest tag`. No Rust test runs `gest tag` alone. Only the
differential test `extra::wp08::meta_note_tag_search_and_undo_match_the_oracle` covers it.

**A missing tool fails a differential test.** A test that needs the oracle, python3 or node now
fails when the tool is missing. With `GEST_SKIP_ORACLE=1` set, it skips with a note on stderr
instead. Use `gest.testing.require_tool` and `gest.testing.oracle()` in the root package, and
`require_tool` and `require_oracle` in tests/integration. The tests that build their own oracle
link, such as wp08_oracle_tests.blood, call `require_oracle` first since the final review, so they
skip under `GEST_SKIP_ORACLE=1` too.

**Mutants.** The 11 mutants of the two reviews each fail a test now:

- `extra::wp08::review_mutants_match_the_oracle` covers the phase-change event, the delete
  fields, `tag list -j -q`, stdin that is not UTF-8, and the `unknown` author.
- `extra::wp09::review_mutants_match_the_oracle` covers status, `advance --force` on the last
  phase, the tag normalisation, and the coloured ID prefix.
- `extra::wp09::iteration_add_batch_fails_on_a_slow_line_that_is_not_utf8` covers a batch line
  that is not UTF-8.

Two helpers make these steps possible. In a `W8Step` input, U+F8FF stands for the byte 0xFF. A
`st_color` step in wp09_oracle_tests.blood forces colour and masks the IDs.

**Closed and dead streams.** A sweep ran 87 WP08 and WP09 command lines in five ways. They were stdout
closed, stderr closed, both closed, and a stdout or stderr pipe with no reader. The sweep
compared the exit code, the other stream, every table's row count and the `.gest/` files with
the oracle. All 435 cases matched.

| Problem | Cause | Fix |
|---|---|---|
| A slow-stdin test hangs | The writer keeps the FIFO open while gest waits for the end of the input | Close the writer, or kill it, before waiting for gest |
| `task delete --yes` prints no fields for a task in an iteration | It fails unless `--force` is given too | Add `--force` |

### Web review fixes, round 2: the write lane, accept errors and trace lines

**Writes go to one lane.** In Rust, a write waits on the web write lock, a fair tokio mutex.
Two things went wrong in the port:

- A waiting write held a whole pool worker. With more writers than workers, a read waited for
  seconds behind them (finding 2).
- The connection was frozen. So the port never saw a client close, and it saved writes that
  Rust drops (finding 1).

Now `gest.web.handle` has two halves:

- `handle_front` runs the outer layers. It stops where `export_after_write` takes the lock.
- `handle_back` runs the rest. It takes the lock, imports, runs the route and exports, then
  runs the layers' answer halves.

A pool worker runs `handle_front`. A request that writes then goes back to the loop, which puts
it on the write lane. The lane is a queue on the loop, first come first served, with one task
that runs one write at a time.

While a write waits in the queue, its connection reads on, as hyper's does. If the client
closes, the write leaves the queue and never runs, as tokio drops the future at the lock's
await. A write that has the lock runs to the end, as in Rust, where nothing after the lock
waits. The connection job states are in `Conn.job` in web/server.blood.

**Accept errors.** axum's `handle_accept_error` is ported. A connection error (refused, aborted
or reset) is skipped. Any other error logs `accept error: <io error>` and stops accepting for
1 s, with the listener out of the poller.

Darwin's `accept` drops the waiting connection on `EMFILE`. So the old loop, which retried 1024
times at once, reset every client in the backlog.

**Trace lines.** The port prints the trace lines that mio and axum print:

- `registering event source with poller: token=Token(N), interests=READABLE | WRITABLE`, for the
  reload socket, for the listener, for each connection and for each reload signal;
- `connection <peer> accepted`;
- `failed to serve connection: <error>`, with hyper's error text (`Parsed.Error.what` and
  `Conn.error`);
- `deregistering event source from poller`.

N is an address in Rust and a made-up number in the port.

**Checks.**

- `port/scripts/web_serve_load.py` runs four checks through both binaries. They are `abort`,
  `hol`, `emfile` and `trace`. The tests `extra::serve::*` in tests/integration/serve_tests.blood run
  it.
- In-process, with a gate lock, two tests cover the lane:
  - `extra::web::server::a_write_whose_client_left_while_it_waited_for_the_lock_never_runs`;
  - `extra::web::server::reads_are_answered_while_writes_wait_for_the_lock_and_writes_run_in_order`.
- `extra::web::sync_export::the_write_lock_is_held_until_the_export_has_written` kills the
  mutant that released the guard before the export.
- web_serve_diff.py has three new scenarios. They cover a valid configured key, `--debounce-ms`
  and the default debounce.
- web_diff.py takes FIN and RST as the same end for two wire cases. In both, the answer comes
  before the server has read all the client sent. hyper and the port both shut the write side,
  then close with unread bytes, which sends RST. Whether the client reads the FIN first is the
  client's own timing. `head_over_buffer_limit` now sends 1,000,000 bytes. With 440,000, both
  sides answered 404 or 431, depending on how much one read took.

**`open_url`.** The launcher now gets null stdin, stdout and stderr, as in open 5.4.5. A
launcher killed by a signal shows the raw wait status (the signal number), as Rust does.

**Deviations.**

- When the TCP bind fails, Rust prints one more `deregistering` line, after the error. Rust's
  runtime drops the reload listener on its way out, and the port prints nothing there.
- Under concurrent clients, the order of the trace lines and the request log lines depends on
  thread timing, in Rust as in the port.
- A test runner's stdin is already `/dev/null`, so no test can tell a null stdin for `open_url`
  from an inherited one.
- In local mode the watcher reports a change from startup, most likely the reload socket in
  `.gest/`, about 0.05 to 0.2 s after the start. notify reports it at once. A client that opens
  `/events` within that time gets one extra ping. (Fixed in round 9. The section "Web issues, round 9"
  tells how.)

### WP07 review fixes, round 2 (proxy and redirect redesign)

Round 2 found 9 problems, and 4 of them were in the hand-written imitation of reqwest,
hyper-util and the url crate in version.blood. That code is now replaced by ports of the parts
that decide the outcome:

- `gest.uri` (uri.blood) is the port of http 1.5's `Uri`. The web layer used it before, and
  `web/hyper.blood` `parse_uri` now calls it. A proxy value is parsed with it, and the host and
  port come from `Uri::host()` and `port_u16()`, as hyper-util takes them.
- `gest.rust_url` (rust_url.blood) is the port of the url crate 2.5.8's parser. It covers the
  special schemes, the schemes that are not special, and `join`. A redirect `Location` and a
  next-page link go through it, then through `gest.uri`, as tower-http and reqwest handle them.
- The https proxy check is the port of rustls-pki-types 1.16's `ServerName::try_from`.

**Tests against the real crates.** port/scripts/wp07_ref has a small offline Rust program,
`rref`, built on the same crate versions. Its README explains how to make the data again.

- 10,000 proxy environments gave 0 differences in the `starting new connection` and `proxy(...)`
  lines, the decision, and the host, port and `Proxy-Authorization` that curl is given. The test
  `extra::version::proxy_environments_match_hyper_util` runs 3,000 of them.
- 8,500 redirect and next-link cases gave 0 differences, apart from the hosts in the first row
  of the table below.
  The test `extra::version::redirects_and_next_links_resolve_like_the_url_crate` runs 2,500 of
  them.

**Known deviations.** Each one is rare and changes no stored data.

| What the user does | Rust | The port | Why |
|---|---|---|---|
| A redirect goes to a host that is not ASCII, or that has an `xn--` label (about 2% of the generated cases) | Follows it, after idna's UTS #46 mapping | Keeps the 3xx answer, so the check fails with an HTTP status error | idna needs Unicode tables that the port does not have |
| A next-page link holds `user:pass@` | Sends it as `Authorization: Basic` | Sends no credentials | GitHub never sends such a link |
| An https request goes through an http proxy, and the host is not a valid server name | Connects to the proxy first, then fails | Fails before it connects, so one `connecting to` debug line is missing | The check runs before curl starts |
| gest dies of SIGKILL, SIGALRM, SIGXCPU, SIGXFSZ, SIGVTALRM or SIGPROF during the check | The connection dies with the process | curl lives on until 60 s pass with no progress, then it exits | `std.sys.Signal` has only 6 signals, so the port cannot watch these. `--speed-limit 1 --speed-time 60` and `--connect-timeout 60` are the backstop |
| The terminal closes during an interactive delete prompt (pty hangup) | Spins at about 60% CPU and never exits | Exits 74 with `Input/output error (os error 5)` | Rust's crossterm loop polls a dead terminal forever. Copying that bug would leave a process that never ends |

**Other fixes.**

- curl gets `--globoff` and `--path-as-is`. Without them, curl would expand `[]` and `{}` and
  drop the `..` parts of a URL that the url crate left as they are.
- A stdin open for writing only now reads as the end of the input in both confirm prompt loops.
  Before, the prompt failed with `Bad file descriptor`.
- `gest.io.decode_error_kind` is Rust's full errno table, and `gest.io.io_error_debug` uses it.
  Before, `generate completions` showed `Uncategorized` on a full disk, where Rust shows
  `StorageFull`.
- New tests kill 5 of the 6 surviving mutants:
  - `extra::cli_framework::odd_standard_streams_match_the_oracle` kills the `is_ebadf` code and
    the prompt's write EBADF branch.
  - `extra::version::no_proxy_star_turns_every_proxy_off` kills the NO_PROXY `*` mutant.
  - SIGHUP is now in `a_signal_during_the_update_check_leaves_no_curl`.
  - `extra::version::the_followed_redirect_statuses_are_reqwests` kills the 308 mutant.
- The `open_closed_std_fds` mutant (fd 2 left closed) still survives. No test found a difference
  in gest's own output. A write to the closed fd 2 fails with `EBADF`, which counts as written,
  and SQLite never opens a file below fd 3. A child sees a closed fd 2 in both versions, because
  the `/dev/null` the port opens is close-on-exec (see `main.blood`). So `artifact update --edit`
  with stderr closed exits 70 when the editor writes to stderr, where Rust exits 0. A fix needs a
  C shim that clears `FD_CLOEXEC` (c/gest_sys.c), which is outside this round's scope.

### Gates and loose ends, round 7

This round answers findings 3 to 6 of the round 7 review of the foundation and the store.

**The two earlier fixes hold.** The oracle's `init --local` made a sentinel `.gest/` in the
package root of a copy. Its bytes and mtimes did not change in the unit suite or the integration
suite. A `gest.db-shm` left read-only gives
`attempt to write a readonly database` and exit 74 in both binaries.

**`reconcile_tests.py` finds more tests that cannot fail.** It now also flags these shapes:

- a self-comparison spelled with other spaces, such as `f("d") == f( "d" )`
- typed literals such as `1u64`, which now count as constants
- `expect(x, x)` and `expect(x.clone(), x)`
- `x.len() >= 0` and `0 <= x.len()`
- `assert a == b` after `let b = a` or `let b = a.clone()`, when no line between them names either
- a constant comparison as a condition, such as `if 1u64 == 2u64 {`
- an always-true part of an `||`, such as `x == 3 || 1u64 == 1u64`

The self-comparison now reads the source text, not the text with its strings blanked. So
`g("ab") == g("cd")` no longer counts as a self-comparison. The one `return` that it lets pass before
the first check is the skip of `let .Some(x) = require_tool(..)? else { return }`, and of
`require_oracle` and `gest.testing.oracle` written the same way. That skip runs only under
`GEST_SKIP_ORACLE=1`.

`port/scripts/reconcile_selftest.py` holds 30 test bodies, the 18 that cannot fail and 12 that can.
Before this round the script read 10 of them wrongly.

Over all 12 work packages, the script reports 1339 of 1339 tests ported, 0 missing and 0 flagged.
The fixes were these:

- The three tests in `wp09_oracle_tests.blood` check that `w9_compare` ran every step.
- `the_embedded_copies_match_the_rust_templates` checks that its loop read every embedded file.

**Tests that run the oracle.** `run_ported` and `w8` run the port only. Each test that runs the
oracle compares its answer with the port's, or uses the oracle only to make the seed project.

**Review mutants.** A new test fails on each mutant:

- M21 gives a quote's text `w - 1` columns. The test is
  `extra::markdown::a_quote_line_one_column_wider_than_its_quote_wraps`. Two new steps of
  `extra::wp09::artifact_commands_match_the_oracle` run `artifact show` and `task show` with a
  quote line of 77 columns. At 80 columns the body gets 78 columns and the quote's text 76.
- M26 drops `O_EXCL`. The test is
  `extra::editor::create_temp_file::an_existing_path_or_symlink_is_refused`.
- M33 reads a failed step as the end of the rows. The test is
  `extra::sqlite::query_each_fails_on_a_step_error_after_some_rows`.

**A flaky step in the WP09 differential tests.** An unknown short prefix such as `zzzz` matches a
random ID once in 65,536 IDs, because the ID's first two bytes are then zero. In one run, an
artifact that the port made had such an ID, and the artifact that the oracle made did not. So
`artifact delete zzzz --yes` exited 0 on one side and 66 on the other. The WP09 differential tests
now use `w9_noid()`, the ID of 16 zero bytes, for an entity that does not exist.

**Golden step 006.** `golden_normalize.py` masks the build date and the revision of the `gest
version` build line, whatever they hold. They show `unknown` for a binary built outside git or
without `port/scripts/build.sh`. The version and the platform are still compared.
`golden_normalize_selftest.py` checks all three. Its short-ID case no longer depends on which
random ID sorts first.

**`port/scripts/gate.sh`** runs the whole finish gate in order and prints one line for each step.
It exits 1 when a step fails. The steps are these:

1. a record of the live locations
2. the build
3. both suites
4. `check` and `lint` in both packages
5. the reconcile self-test, then the script over all 12 work packages
6. the namespace and stub gates
7. golden.sh with the port, compared with `port/golden/rust`
8. the normalizer self-test on a new oracle run
9. a second record of the live locations, which must equal the first.

`snapshot_live.sh` now records directories too, and mtimes with their fraction of a second.

**Lint.** The `sleep_in_test` test waits for the proxy's own `open` and `closed` lines on its stdout
(`cf_await`). It no longer sleeps for a fixed time.

**Tests that fail under CPU load.** Both suites ran 5 times at once, beside 4 busy processes. The
unit suite passed 4 times out of 5, the integration suite 0 times. These tests failed:

- `extra::serve::the_command_behaves_like_the_oracle_through_the_binaries` failed in all 5 runs.
  `web_serve_diff.py` waits 10 s for the oracle's `serve` to take connections. When it is late,
  the script sends no signal, and `communicate(timeout=20)` gives up on a server that still runs.
- `extra::wp10::self_update_installs_as_self_update_and_self_replace_do` failed in all 5 runs. Its case
  `sigint_mid_copy_keeps_a_whole_binary` sends SIGINT at a fixed time, and the copy ended first.
- `extra::store::sixteen_concurrent_tag_runs_warn_and_lose_only_what_the_oracle_loses` failed in
  1 run. The tags in the task file did not equal the tags in the database.
- `extra::web::server::it_answers_like_the_oracle_byte_for_byte` failed in 1 run, at
  `wire_head_over_buffer_limit`. The oracle answered 404, and the port answered 431. The cause is
  probably that hyper checks its buffer limit after each read, so its answer depends on how the
  head arrives. Nobody checked that cause.

Without load, each of these passed.

**Deviations from Rust:** none new.

| Problem | Cause | Fix |
|---|---|---|
| A differential test fails once in many runs on a "not found" step | An unknown short prefix matches a random ID that one binary made | Use the 32-letter ID of 16 zero bytes |

### Test reliability, round 8

This round answers findings 1, 2 and 4 of the round 8 review of the commands, the flaky tests of
the round 7 gate report, and the closed-descriptor item of the version-client report. A test that
fails only under load is called a flaky test here.

**Each `Rows` site has a test.** Finding 1 named 9 sites where gest writes while a `Rows`
statement is open, and no test failed when a site read all its rows first. Two new tests in
`tests/integration/store_lock_tests.blood` close the gap:

- `extra::store::each_export_loop_records_digests_inside_its_open_statement_like_the_oracle`
  edits one table from the database side, for each of the 8 `write_all` loops (project, authors,
  tasks, task notes, artifacts, iterations, relationships, events). Then another process holds
  the write lock for 8 s, and `task list` runs. The import's first write waits the 5 s busy
  timeout and fails. The export then writes the digest inside the open statement, which fails at
  once, so both binaries print two WARN lines. A loop that read all its rows first waits instead,
  gets the lock at 8 s and prints one WARN line. The 16 runs go at once, so the test takes about
  16 s.
- `extra::store::sync_tags_attaches_inside_the_open_tag_lookup_like_the_oracle` covers
  `sync_tags`. A held lock cannot reach that write, because the DELETE before it waits for the
  lock first. So a Python helper watches a task's 1,500 tag links being written again, and takes
  the lock between two of gest's writes. The next attach fails at once in both binaries.

A copy of the binary was built for each site that read all its rows first. Each copy failed its
own case and passed the others.

**The phase wrap.** `extra::wp09::review_mutants_match_the_oracle` now adds three tasks with no
phase to an iteration whose highest phase is 4294967294. The oracle gives the phases 0, 1,
4294967294 and 4294967295. A copy that kept 4294967295 failed the test.

**No short unknown IDs in the differential tests.** The WP08 tests now use `w8_noid()`, the ID
of 16 zero bytes, as the WP09 tests do. `project archive zz` in `wp10_oracle_tests.blood`, and
`task cancel zzzz` in `cli_framework_tests.blood` and `cross_review_tests.blood`, use the same ID.

**The 16 `task tag` runs.** The check that the task file lists the same tags as the database
compared two empty strings. It used the short ID that `-q` prints, and that ID names no task file
and no `entity_tags` row. The script also counted failed runs with `jobs -p`, which leaves out a
job that has already ended. The test now uses the full ID and waits for each run by its PID.

The flaky failure of round 7 did not come back:

- A Python copy of the test, with the full ID, ran 50 rounds of each binary on an idle machine,
  and 50 more beside 8 busy processes. In all 200 rounds the task file matched the
  database, and no tag row was lost.
- The Blood test passed 6 runs in a row beside 8 busy processes.

The old check could not fail on the file, so the round 7 failure was in another assertion of the
same block. The report does not say which one.

Beside 8 busy processes, the fixed test failed once in 5 runs. A run printed `WARN  sync import
failed: missing field `id``, which the test did not allow. gest writes a task file with
`fs::write`, which empties the file first and then writes it. An import that reads the file in
between sees an empty file. Both binaries print this WARN for an empty task file.

The port
showed it in 2 of 140 rounds, and the oracle in 0 of 140. A reader thread that read the file
during 1,500 updates never saw it empty in either binary. The port uses the same calls as Rust,
so this is the same race, and the test now allows the line.

**`web_serve_diff.py` waits for the server.** Rust prints the banner before it binds, so the
script waits until the port takes connections, for at most 180 s, and stops early when the
server exits. A server that never takes connections, or that still runs 60 s after its signal,
fails the scenario. It is killed and reaped in every case. The comparison now covers the keys of
both sides.

**`wire_head_over_buffer_limit`.** hyper 1.12 answers 404 only when a parse sees the whole head
in its read buffer, and 431 when the buffer holds 417,792 bytes or more after a partial parse.
Each read fills the spare capacity of the buffer. The capacity grows only when the spare room is
smaller than the next read size, and that size never passes 417,792 minus what the buffer holds.
So the capacity stays at most 835,584 bytes while the head is incomplete.

The case sends a head of 1,000,026 bytes, which can never fit, so Rust answers 431 however the
bytes arrive. The port models the same reads (`io_read` and `reserve` in `web/server.blood`).
80 tries on each side, idle and beside 8 busy processes, all gave 431.

The 404 of round 7 most likely came from another server on the oracle's port. `free_port` in
`web_diff.py` took a port with `bind(0)` and closed it, and another process could then get the
same port before the oracle bound it. It now picks a free port at random from 20000 to 32767,
below the ephemeral ranges of macOS and Linux. `web_diff.py` and `web_entities.py` also fail
with a clear message when the oracle's server exits before the cases end.

**The closer timing test.** `extra::pulldown_cmark::code_span_and_math_closers_are_linear` grew
5,000 units 4 times, with a limit of 11. The small input took 4 to 7 ms, under the 20 ms floor of
`growth_once`. So the limit was in fact a limit on the time of the large input, and a busy
machine broke it.

The test now grows 20,000 units 8 times, with a limit of 20. Linear time grows 8 times, and
quadratic time 64 times. It takes about 3 s. A copy that copies the closer queue on each lookup
fails it in about 160 s.

**Closed standard descriptors reach a child as `/dev/null`.** Rust's start
(`sanitize_standard_fds`, rustc 1.95) opens `/dev/null` on each of fd 0, 1 and 2 that is
closed, without close-on-exec, and dups the first one for the rest. The new C function
`gs_open_std_fds` in `c/gest_sys.c` does the same, and `main.blood` calls it through
`gest.config.dirs.Sys`. So the editor of `artifact update --edit` writes into `/dev/null`, and
the command exits 0 as in Rust. Before, it exited 70. When `/dev/null` cannot be opened, gest
aborts, as Rust does.

The test is `extra::cli_framework::a_closed_standard_stream_reaches_the_editor_as_dev_null_like_the_oracle`.
It closes fd 2, fd 1, all three, and fds 0 and 2, and runs an editor that writes to both
streams. It fails on the old binary, and on the surviving mutant that left fd 2 closed.

**Every test process is stopped.** `port/scripts/proc_guard.py` remembers each process a script
starts. It kills and reaps them on a normal end, on an exception, on SIGTERM, SIGINT or SIGHUP,
and when the script's parent dies, for example a test runner killed at its timeout. The web
scripts and `self_update_check.py` use it. The web server of `golden_scenario.sh` is killed by a
trap on every way out, and the scenario waits up to 180 s for it to start, not 5 s.

The helper processes that Blood tests start end on their own. A `sqlite3` lock holder ends after
its hold time, and the Python proxies end when their stdin closes or after 10 minutes. A failed assert
skips `defer`, but `blood test` closes the stdin pipe when the run ends.

**Deviations from Rust:** none new.

| Problem | Cause | Fix |
|---|---|---|
| A timing test fails only on a busy machine | The small input runs under the floor of `growth_once`, so the ratio is a wall-clock limit | Make the small input take more than the floor |
| A test check passes whatever gest does | The check looks up a short ID where the data holds full IDs | Read the full ID from the database first |
| The oracle's web server answers as another server | The port came from `bind(0)` and was free again before the oracle bound it | Use `web_diff.free_port`, which picks below the ephemeral range |

### WP10 review fixes, round 3 (self-update extraction redesign)

The round 2 review found 10 problems. Most were in the shell-outs that imitate Rust crates, so
extraction is now done in Blood, with no `bsdtar` and no `gzip` command.

**Extraction.** `self_update.blood` holds a port of the inflate code in miniz_oxide 0.9.1, which
flate2 1.1.11 uses, and a tar reader that does what tar 0.4.46 and self_update's `extract_file`
do. These details follow the crates:

- gzip input is read in 32 KiB chunks, as a `BufReader` gives it. An error is raised by the read
  that needs the first bad byte. The error texts are flate2's.
- A match may reach back before the first output byte. It copies zeros, as the zeroed ring of
  miniz_oxide does. Only the first gzip member is read. tar never reads to the end, so a
  `.tar.gz` has no CRC check. A plain `.gz` is checked.
- The tar reader handles header checksums, GNU long names (`L`, `K`), pax headers (`x`), GNU
  sparse entries and base-256 numbers. A long name counts only in a GNU or ustar header. A hard
  link fails. A device or FIFO entry becomes an empty regular file. `g`, `x`, `L` and `K`
  entries write nothing.
- A sparse hole is written with a seek and `ftruncate`.

**Fixes.**

1. A closed stdout on `self-update --target V` exits 74. stderr shows the panic on thread
   `tokio-rt-worker`, then `task 9 panicked with message ...`, as the oracle does.
2. The reviewer's 105 hostile archives give 0 differences from the Rust harness. 26 plain `.gz`
   cases also give 0, and so do 240 fuzzed archives.
3. migrate v0.4 visits the keys of a table in sorted order, as the toml crate does. In the
   reviewer's 200 seeds, 12 cases differed before this fix and 0 differ now.
4. The download picks its proxy as reqwest does. It uses version.blood's matcher, curl
   environment and connection log.
5. After a redirect loop, or a redirect to a bad scheme, the error names the first URL.
6. serde_json puts the JSON error column of a duplicate field after the white space that
   follows the key, and so does the port now. A byte that is not UTF-8 gets a column counted in raw bytes.
7. The temp dir holds only the archive. There is no header dump and no entry list.
8. curl runs as a child that gest watches. On TERM, HUP, QUIT, USR1 or INT, gest stops curl and
   then dies of the same signal. curl keeps its stall timeout.
9. A 4 GiB sparse entry now takes 8.4 to 9.7 s, against Rust's 5.9 to 6.9 s. The review measured
   38.7 s.
10. There are new `extra::self_update::…` tests for the 12 mutants. The integration test is now
    `extra::self_update::wp10_self_update_check_installs_as_self_update_and_self_replace_do`.
    It was `extra::wp10::self_update_installs_as_self_update_and_self_replace_do`.

**`self_update_check.py`.** The curl shim no longer passes `--noproxy "*"`. It refuses every URL
and proxy that is not on 127.0.0.1. On macOS, gest runs under `sandbox-exec`, which blocks
outbound network to any host but localhost. The script checks that block before any scenario
runs.

The `sigint_mid_copy` case sends SIGINT when a partial temp file is seen, not at a fixed
time. It passed 10 runs out of 10 beside 6 busy processes.

Six scenarios are new. They cover a closed stdout, redirects, the download proxy, a full TMPDIR,
signals during the download, and hostile archives.

**Edits outside the scope.** In `version.blood`, `Seen` and its fields are now `pub`, and so is
`scan`, so that the download can read curl's trace.

**Deviations from Rust:**

- The progress bar on a terminal is an approximation of indicatif's.
- `--target -1` is refused by the port's argument parser, with exit 2.
- The semver error texts for odd tags are unchanged from round 2.
- Extracting 600 MB of zeros is about 1.3 times slower than Rust. Text and random data take
  about as long as in Rust.

### Final review fixes

**Build paths in panic messages.** A Rust panic message names the source file of the panic. For
code in a crate, that file is in the cargo registry of the machine that built the binary, for
example `<cargo home>/registry/src/index.crates.io-1949cf8c6b5b557f/...`. The port must print the
path of the oracle that it is compared with.

So the constant `CARGO_REGISTRY_SRC` in `ui/components/molecules/build_info.blood` holds that
directory. `port/scripts/build_info.py`, which `build.sh` runs,
writes it from `GEST_CARGO_REGISTRY_SRC` when that variable is set. Otherwise it reads the path
from the oracle binary, `$GEST_ORACLE` or `oracle/gest-rust`. Without an oracle it writes a
placeholder. The checked-in copy holds the placeholder, so the source names no home directory.
These constants build on it:

- `CHRONO_SRC` in `chrono.blood`, for the clock panics.
- `HTTPDATE_SRC` in `web/server.blood`, for the panics of the `date` header under `gest serve`.
- `LIBSQL_SRC` in `store/sqlite.blood`, for the panic on TEXT that is not UTF-8.
- `PANIC_LOCATION` in `cli/commands/generate/completions.blood`, for a failed write of a
  completion script.
- `AVATAR_CLIENT_PANIC_LOCATION` in `cli/commands/serve.blood`, for the panic of reqwest's client.

A port built by `build.sh` on the machine that built the oracle prints the oracle's bytes. Each run
of the gate does that, on macOS, on Linux and in CI.

**The length of a database path.** The SQLite inside libsql refuses a database whose full path
name is longer than 504 bytes. The full path name is absolute, with every symlink resolved. The
oracle then exits 74 with `Unable to open connection to local database <path>: 14`. The system
SQLite of macOS allows longer paths.

So `gs_open` in `c/gest_sqlite.c` makes the full path name as `unixFullPathname` of that SQLite
(3.45.1) makes it, and refuses a longer one with code 14 (`SQLITE_CANTOPEN`). It refuses before
SQLite opens anything, so it creates no file. The code walks the path one element at a time, as
SQLite does:

- A relative path starts at the current directory.
- `.` is dropped, and `..` removes the last element.
- Each element is checked with `lstat(2)`. A symlink is replaced by its target, also when the
  target does not exist, at most 200 times. A loop of symlinks is refused.
- The bytes are compared as they are. A name in another Unicode form is not normalized, as APFS
  would do.

`realpath(3)` did not do this. It fails on a dangling symlink, and it gives back the name that
is on the disk. Two tests compare the port with the oracle:

- `extra::cross::a_database_path_over_504_bytes_fails_as_the_oracle_does` tries 503, 504 and
  505 bytes, for a local and a global database, and through `/tmp`, which is a symlink.
- `extra::cross::database_paths_through_symlinks_and_unicode_forms_open_as_the_oracle_opens_them`
  tries a dangling `gest.db` symlink, and checks that no target file is created. It also tries a
  loop of symlinks, and directories named in NFC and given in NFD, and the other way round.

**Tests without the oracle.** Every test that runs the oracle now calls `require_oracle` or
`gest.testing.oracle()` first. Without `oracle/gest-rust`, such a test fails, and its stderr
says that the oracle is missing. With `GEST_SKIP_ORACLE=1`, it skips. `gate.sh` does the same
for the step `golden_selftest`, and prints `SKIP golden_selftest`.

**The signal scenario of `self_update_check.py`.** The scenario
`signals_leave_no_child_and_no_extra_temp_file` failed with `SIGQUIT: exit 74`. The cause was
the test, not the port. A shell starts a background job with SIGINT and SIGQUIT ignored, and
gest inherited the ignored SIGQUIT. The port then stops curl, sends itself SIGQUIT, which has
no effect, and exits 74 after 5 s.

The script now gives these signals their default action in the child. Also, its `pgrep -f` marker now holds the name of the run's temp dir, so that one
run no longer kills the curl of another run.

Issue 17 removed the deviation that this run showed. See the section "Issues 17, 19 and 20".

### Web issues, round 9 (#18, #21, #22)

**#21: the timeline sort.** A task with many notes made its page slow. `stable_sort_by_time` in
`web/timeline.blood` was an insertion sort, and notes come newest first, its worst case. It is
now the stable `sort_by` on the same key as Rust's `sort_by_key`. Tests:
`extra::issue21::equal_times_keep_their_input_order` and
`extra::issue21::the_sort_is_not_quadratic` (a step budget, not a clock).

**#18a: the ping from startup.** Binding `web.sock` in `.gest/` is a change, and both binaries
send a ping for it to the `/events` pages already open. notify delivers it about 0.03 s after
the start. The port's watcher held each change for 50 ms more, the default window of `watch`,
so pages that opened up to 0.15 s after the start got the ping too. `watcher_config()` in
`web/server.blood` now sets the window to 0. Pages that connected after the start, ping counts
per run:

| Connected after | Rust | Port before | Port after |
|---|---|---|---|
| 0.03 s | 7/10 | 10/10 | 8/8 |
| 0.04 s | 2/10 | 10/10 | 4/8 |
| 0.07 s | 0/10 | 10/10 | 0/8 |
| 0.11 s | 0/10 | 10/10 | 0/8 |

Test: `extra::issue18::the_gest_dir_watcher_has_no_coalescing_window`.

**#18b: slower local-mode web writes.** A note posted through the web took 0.038 s in the port
and 0.027 s in Rust (medians of 60). The export checks every task file for a tombstone, a file
marked deleted. It parsed each file in full to do so, which took a third of the export.

`is_tombstoned_yaml_file` now returns false without parsing when the text holds neither
`deleted_at` nor a backslash. A key that reads `deleted_at` must spell it, or spell it with a
double-quoted escape. The port now takes 0.034 s. The rest of the gap is the YAML parser and
SQLite. The tombstone test has 8 more cases, with the key in escapes, quotes, an explicit key
and an alias.

**Deviation, open: pings with `--debounce-ms 0`.** With the default debounce of 2000 ms, a
burst of changes gives one ping on both sides. With 0, Rust sends one ping per notify event.
notify turns each FSEvents record into one event per flag it carries. The flags are created,
removed, renamed, modified, inode metadata, Finder info, owner, xattr, rescan, root changed,
mount and unmount. A record marked history-done gives no event.

The port sends one ping per changed path in each batch of `watch`, which keeps one kind per
path. Pings counted in 4 runs each, in a local-mode project:

| Action in `.gest/` | Rust | Port |
|---|---|---|
| create one file | 3 | 1 or 2 |
| append to it | 1 or 3 | 1 |
| create five files | 15 to 17 | 5 |
| append to one file five times | 1 or 3 | 1 |
| remove one file | 1 or 4 | 1 |
| `gest task create` from the command line | 89 to 111 | 16 to 18 |

The port cannot match this. `watch` does not hand out the FSEvents flags of a record, and Rust's
own counts change from run to run. An overflow pings on both sides. notify reports
`MustScanSubDirs` as an `Ok` rescan event, and the port counts an overflow as a change.

**#22, open: a web write and a command-line write can undo each other.** This happens in Rust
too. Each process imports `.gest/` into the database before it writes, and exports after.
`gest serve` holds its write lock only against its own requests. The command line takes no
lock. The import puts back what the files say, so a write that is in the database but not yet
in the files is lost.

Two orders lose data, on both binaries. A run that pauses one process with SIGSTOP at its first
export statement shows both:

1. The command line tags task B (`gest task tag B c1`) and commits. Before its exit export, the
   web updates task A. Its import reads `B.yaml`, which has no `c1`, and deletes the tag. No
   export puts `c1` back, so `B.yaml` and the database both end without it.
2. The web updates task A (tag `w2`) and commits. Before its export, `gest task list` starts.
   Its startup import reads `A.yaml`, which still has `w1`, and puts `w1` back. The web export
   then writes `w1`.

`port/scripts/tag_race_replay.py` replays both orders. In a scratch run, not kept, 30 web
updates of A raced 30 `task tag` commands on B. Rust lost 5 to 7 of B's tags, and the port 7.

No fix is made, since each one changes more than the race:

- A lock across processes, for example `flock` on `.gest/`, held by the web from its import to
  its export and by the command line from its import to its exit export. A web write would then
  wait while a command shows its pager or editor, and a read-only command would hold up web
  writes.
- The same lock, taken by the command line only around its import and from its first write to
  its export, with a hook before every write. Most of its waits fall inside a window where Rust
  loses data, but not all. A web write waits for every command's startup import, also when
  nothing would be lost. A startup import that writes, after a `git pull` for example, holds the
  lock to the exit export. A read-only command such as `task list` would then hold up web
  writes while its pager is open. No data is at risk then, since the web import reads the same
  files again. The lock must also come before `BEGIN IMMEDIATE`, or the two processes deadlock.
- An import that skips a file whose digest matches `sync_digests`, the file being unchanged
  since the last export. This fixes both orders without a lock. It changes the SQL that `-vvv`
  prints, and an edit made to the database outside gest would no longer be undone by the
  import.

**Test harness: the port in the oracle comparisons.** `web_serve_diff.py` replaced every run of
the port's digits with `<PORT>`. With port 2233 the CSRF key `00112233…` became `0011<PORT>…`,
and `extra::serve::the_command_behaves_like_the_oracle_through_the_binaries` failed.
`web_diff.py` had the same flaw. `golden_normalize.py` replaced only `:<port>`, but also when
more digits followed.

All three now call `port_norm.py`, which replaces the port only after a colon or `port = `, and
only when no digit follows. Test:
`extra::serve::the_port_cleanup_leaves_keys_that_contain_the_port_digits` runs
`port_norm_selftest.py`.

### Issues 17, 19 and 20: ignored signals, the clock and test gaps

**Inherited ignored signals (issue 17).** A process can start with a signal set to "ignore". A
background job of a script starts with SIGINT and SIGQUIT ignored, and `nohup` starts its child
with SIGHUP ignored. Rust gest installs no handler, so such a signal does nothing to it. The port
watched all six fatal signals with a `std.sys.SignalWatcher` while curl, tar or mv ran.

The watcher also reports a signal that is ignored. So the port stopped curl, sent itself the signal,
which did nothing, and exited 74 after 5 s.

The port now watches only the signals that are not ignored. `watched_signals()` in
`cli/commands/version.blood` reads the dispositions through `SignalEnv`. That layer answers the
name `=gest.ignored_signals` of `std.sys.Env` with the numbers of the ignored signals, which
`sigaction(2)` reads without a change. `main` wires it, because `std.sys.ProcSys` is an extern
service.

An ignored signal is now left alone, and curl, tar and mv inherit it as ignored. The
other signals still stop the download, as before. Without the layer, as in unit tests, every
fatal signal is watched.

Tests, each against the oracle where the oracle can run:

- `extra::issue17::an_inherited_ignored_signal_does_not_stop_the_update_check` sends SIGINT,
  SIGQUIT, SIGHUP, SIGTERM, SIGUSR1, SIGUSR2 and SIGPIPE, each ignored at the start, to
  `gest version` while it waits on a proxy that never answers.
- `extra::issue17::a_default_signal_ends_the_update_check_like_the_oracle` sends the same signals
  at their default action.
- `extra::issue17::an_inherited_ignored_signal_does_not_stop_the_self_update_download` runs the
  scenario `ignored_signals_do_not_stop_the_download` of `port/scripts/self_update_check.py`. The
  oracle cannot reach the fake server, so this one checks Rust's rule only.

**The clock outside 1970 to 2262 (issue 20).** chrono's `Utc::now()` reads `SystemTime::now()`
as seconds and nanoseconds. The port built `now` from the i64 nanoseconds of
`std.sys.Clock.wall`, which end at 2262-04-11T23:47:16.854775807Z. After that the port wrote
dates of 1677 and later. Before 1970 the port wrote 1969 dates, and the oracle panics.

The oracle, under a faked clock, does this:

| Clock | Oracle |
|---|---|
| before 1970 | panics at chrono's `utc.rs:97:58`: `system time before Unix epoch: SystemTimeError(<duration>)`, exit 101 |
| 1970 to +262142-12-31T23:59:59.999999999Z | the exact date |
| the year 10000 and later | writes `+10000-…` dates, which it cannot read back: `ERROR invalid value: input contains invalid characters`, exit 74 |
| after +262142-12-31T23:59:59.999999999Z | panics at `utc.rs:98:76`: ``called `Option::unwrap()` on a `None` value``, exit 101 |

`<duration>` is Rust's `Debug` form of `UNIX_EPOCH - now`, for example `1ns`, `876.543211ms` or
`9223372036854775807.876543211s`.

The port now does the same. `gest.chrono.RustNow` is a `std.sys.Clock` layer that `main` wires.
It reads `clock_gettime(CLOCK_REALTIME)` whole through the C shim `gs_wall_clock`, as Rust does.

`DateTime.now` asks it through `std.sys.Clock.zone_offset` at two probe instants. `zone_offset` is
the one Clock call that takes a value and gives an i64 back, and gest calls it nowhere else. Probe 1 gives
a mark plus the seconds divided by 2^33. Probe 2 gives the rest of the seconds and the
nanoseconds of one reading. Without the layer, as in unit tests, `now` reads
`std.time.wall_ns()` as before.

On a reading that chrono refuses, the layer writes Rust's panic text and exits 101. First it
closes every open database (`gs_close_all` in `c/gest_sqlite.c`), as Rust's unwinding does. So
an open transaction rolls back, and no `-wal` or `-shm` file stays. The panic text reads
`RUST_BACKTRACE` and the thread id through the shim, because `std.sys.Env` is not shareable and
the clock layer must be. For the same reason `gest.config.dirs.Sys` is now shareable.

Tests:

- `extra::issue20::a_clock_outside_1970_to_2262_acts_as_the_oracle` builds a shim that fakes
  the clock for both binaries. It compares 15 readings from before 1970 to after the year 262142,
  with the output and the files that stay. On macOS the shim loads through
  `DYLD_INSERT_LIBRARIES`, and on Linux through `LD_PRELOAD`. A panic names the cargo home of the
  machine that built the binary, so the test masks the part of the path before `registry/src/`.
- Unit tests in `chrono_tests.blood` check the `Debug` form of the duration, `UNIX_EPOCH - now` for
  negative seconds, the last date chrono takes, and `now` with and without the layer.
- `c/shim_guard_test.c` now checks the out-buffers of `gs_wall_clock` and `gs_rust_backtrace`.

**Test gaps (issue 19).** The final reviews planted mutants, which are small bugs put in on
purpose. Nine of them changed what gest does, and no test failed. A test now fails on each:

| Mutant | Test |
|---|---|
| m20, i64::MAX metadata value is a float (`store/meta.blood`) | `extra::issue19::parse_scalar_keeps_the_i64_edges_as_rust_does`, `extra::issue19::meta_values_at_the_i64_edges_match_the_oracle` |
| m22, a note file's `deleted_at` key is ignored (`store/sync/entities.blood`) | `extra::issue19::a_note_file_with_deleted_at_is_a_deleted_note_like_the_oracle` |
| m24, the first phase of `task create -i` is 0 (`cli/commands/task/create.blood`) | `extra::issue19::task_create_into_an_iteration_starts_at_phase_one_like_the_oracle` |
| m06, a board cap of 30 is taken (`web/handlers/task.blood`) | `extra::issue19::parse_board_limit_gives_ten_for_thirty_and_every_other_count` |
| m14, `link_rel[]` values are trimmed (`web/forms.blood`) | `extra::issue19::extract_link_fields_keeps_the_spaces_of_each_value` |
| m26, an empty `_csrf` field is skipped (`web/csrf.blood`) | `extra::issue19::an_empty_first_csrf_field_is_the_one_read` |
| m30, the keep-alive comes after 16 s (`web/sse.blood`) | `extra::issue19::an_idle_stream_gets_its_keep_alive_after_fifteen_seconds` |
| m25, iterations of one `created_at` are sorted unstably (`web/handlers/graph.blood`) | `extra::issue19::iterations_with_the_same_created_at_keep_their_order` |
| m32, a 9-byte `issued` part of the CSRF cookie is taken (`web/csrf.blood`) | `extra::issue19::the_issued_part_of_the_cookie_is_exactly_eight_bytes` |

`extra::issue19::the_web_cases_match_the_oracle` checks the six web mutants against the oracle
too, through `port/scripts/issue19_web.py`. That script serves a copy of one project with each
binary and sends both the same requests. It signs CSRF cookies itself with a fixed key from the
config, so it can send a cookie with a 9-byte `issued` part.

**Still open.**

- On Linux the two issue 17 tests of `gest version` run the hold proxy in a new network
  namespace (`unshare -rn`), and `nsenter` runs each binary in that namespace. They send SIGUSR1
  and SIGUSR2 as 10 and 12 there. Where Linux allows no user namespace, these tests and the proxy
  test fail with a message that names the missing capability. They never run gest unconfined.

### Review fixes, round 9: the clock under `gest serve`, the Linux CA store

**A clock panic in a web request (finding 1).** Under `gest serve`, a write with the clock
before 1970 made chrono's panic end the whole server with exit 101. In Rust the panic ends only
the task of that one connection. The hook prints `thread 'tokio-rt-worker' (<tid>) panicked at …`,
the connection closes with no answer, nothing is written, and the server goes on.

The port now does the same:

- Each worker marks the start and the end of a request in the C shim (`gs_request_begin`,
  `gs_request_end` in `c/gest_sys.c`), per thread.
- On a refused clock reading, `gest.chrono.RustNow` asks `gs_request_panic`. Inside a request it
  records the panic and goes on with a dummy time. Outside one, as in the command line, it still
  closes every database and exits 101.
- After the panic, the SQL shims refuse every statement but `ROLLBACK` (`gs_panic_refuses`). So
  the transaction rolls back, as Rust's unwinding does, and nothing more is written.
- The worker drops the answer and logs nothing more (`QuietAfterPanic` in `web/server.blood`).
  The serve loop prints the panic text with the worker thread's name and closes the connection.

`gs_close_all` is now reached only outside a request, so a worker never closes a connection that
another worker uses.

**The web layer outside 1970 to 2262 (finding 5).** Four readers of the clock still used
`std.time.wall_ns()`. They now read the clock whole, through `gest.chrono.system_time()`:

- hyper's `date` header (`date_update_at` in `web/server.blood`). hyper renders it at the first
  poll of a connection and again after each whole second. httpdate panics before 1970
  (`date.rs:51:14`) and from the year 10000 (`date.rs:56:13`). That panic resets the connection.
  A clock that goes back keeps the old value.
- the issue time of the CSRF cookie (`unix_secs` in `web/csrf.blood`). It is 0 before 1970.
- the age of a cached avatar (`older_than` in `store/avatar_cache.blood`). A file from the
  future has age 0.
- the wait until the update check's quota resets (`reset_wait` in
  `cli/commands/self_update.blood`). It is at most a day, with the fraction of a second kept.

`port/scripts/clock_web.py` runs both binaries under a clock shim and compares them. It checks a
POST before 1970, a server that starts before 1970, with and without data, a jump to the year
10000, a jump back before 1970, the year 2264, and the avatar cache at each edge. With `--sweep`,
the clock fails after K reads within one POST, for each K. Rust's own end states vary from run
to run, so the oracle runs three times, and each state of the port must be one of Rust's. For 4
routes the port reached the same set of states as Rust.

Tests: `extra::issue20::the_web_server_under_a_clock_outside_1970_to_9999_matches_the_oracle`,
`extra::issue20::the_date_header_follows_hyper_and_httpdate_at_each_edge`,
`extra::issue20::an_avatar_is_stale_only_when_older_than_its_ttl_at_any_clock` and
`extra::issue20::the_quota_reset_wait_follows_self_update_at_each_edge`. `c/shim_guard_test.c`
checks the per-thread request state.

**The Linux CA store (findings 3 and 4).** On Linux, reqwest's rustls verifier loads the
system's CA certificates. The port's copy differed from the crates in four ways:

1. A dangling link at a probed path counted as a file, so the port read it and found no
   certificate. openssl-probe's `Path::exists` follows the link.
2. A file reached by several links was read once per link. rustls-native-certs reads each file
   once, by its device and inode.
3. A PEM file with bytes that are not UTF-8 gave no certificate. The PEM reader works on bytes.
4. The port trimmed each line, so indented `BEGIN` and `END` lines counted. They do not.

`cli/commands/version_roots.blood` now ports the rules of rustls-native-certs 0.8.5,
openssl-probe 0.2.2, the PEM reader of rustls-pki-types 1.16.0 with its error texts, and
webpki 0.103.17's trust-anchor parse. A certificate that webpki cannot parse is now ignored with
the warning `<n> platform CA root certificates were ignored due to errors`, as in
rustls-platform-verifier 0.7.1. A directory is read in readdir order, as Rust's `read_dir`
gives it, through the shim `gs_read_dir`.

`port/scripts/ca_fuzz.py` compares the CA lines of `gest -vv version` on Linux, inside
`unshare -rmn`. It runs the review's cases, then random stores. These hold PEM files with mixed line ends,
broken markers, bad base64 and unknown sections, certificates mutated as DER, and links of each
kind. On revenant, over 1,200 random stores gave the same lines from both binaries. The port
before this fix differed on all 9 review cases and on 20 of 30 random stores.

Tests: `extra::linux::ca_store_edge_cases_and_random_stores_match_the_oracle`, and unit tests in
`cli/commands/version_roots_tests.blood`.

**The watcher test (finding 8).** The old test only read the setting. The new test,
`extra::issue18::a_change_reaches_the_watcher_with_the_clock_stopped`, writes a file under the
watcher with the test clock stopped. With no window the change arrives. With watch's 50 ms
window it never would, and the test fails on its timeout.

**An untracked connection (finding 10).** When the list of open connections could not grow,
`gs_open` kept the connection but left it off the list, so `gs_close_all` missed it. Now the
open fails with `SQLITE_NOMEM` and closes the connection. `c/shim_guard_test.c` makes `realloc`
fail to check this.

**The port mask (finding 9).** `port_norm.py` does not mask `"port": N`, `%3A<port>`, and it
does mask compact JSON `"n":<port>`. No gest output that the comparisons read holds these forms.
A run of `gest serve` names its port only as `http://127.0.0.1:<port>`. So nothing changed.

**A cold gate.** `port/scripts/gate.sh` now builds and tests from an empty Blood store, one for
each package, and deletes it at the end. A stale incremental result can no longer hide a
failure. `GATE_INCREMENTAL=1` keeps the packages' own stores, for development. The last line of
the gate names the mode.

### Review fixes, round 10: hyper's date cache per worker, and loose ends

**The `date` header (findings 1, 2 and 3).** Round 9 kept one `date` cache for the whole
server, and updated it when a request arrived. hyper does neither, and the gaps showed up in
three places:

1. A slow avatar fetch (2.5 s) got the `date` of the moment its request arrived. hyper's is the
   moment the answer leaves.
2. After the clock went back before 1970, the port answered all 160 requests of 8 concurrent
   clients. The oracle reset about 150 of them.
3. With the clock in the year 10000, a write from the command line did not end an open
   `/events` stream. In the oracle the stream's task panics at `date.rs:56:13` and the stream
   closes.

How hyper and tokio do it:

- hyper's `CachedDate` is thread-local. Each tokio worker thread has its own, made at its first
  use. Making it renders the date, so before 1970 or from the year 10000 the first use panics.
  The panic leaves the cache unmade, and the next use on that thread tries again.
- The connection task calls `update_date` at the start of every poll (`dispatch.rs:148`). The
  update renders again when `now > next_update`, where `next_update` is the next whole second.
  The test is strict, so exactly at `next_update` the old value stays.
- tokio parks idle workers on a stack. A new task goes to the worker that parked last. So
  sequential connections stay on one worker, and a worker whose first poll panicked stays on
  top and takes the next connection too.
- A request that waits on I/O, such as the avatar fetch, is polled again when the I/O ends. That
  poll may run on another worker, and it updates that worker's cache first.

What the port does now (`web/server.blood`):

- `Workers` stands for tokio's workers. Each has its own `DateCache`. Their number is
  `TOKIO_WORKER_THREADS` when it is a positive number, else the number of cores, as tokio reads
  it (`worker_count`).
- Each poll of a connection task starts with `begin_poll`. It picks the worker as tokio would
  (`top`, the one that parked last and is not busy in a handler), and updates that worker's
  cache. A panic there ends the task, prints the hook's text and drops the connection.
- A handler holds its worker while it runs. A handler that waited on I/O marks it in the C shim
  (`gs_request_wait`, through the name `REQUEST_WAITS` read by the avatar cache). Its answer is
  then sent from a new poll on the worker idle longest, whose cache is updated first. So the
  `date` is the time the answer leaves.
- The lines that handler logs after the wait are kept (`defer_line`). They are written in that
  new poll, or dropped when its update panics, as Rust's task would never run them.
- `/events` streams are polled with an update on each ping and each catch-up.

In range, the header is the same text as before, rendered once a second.

How close the mapping is. The port's choice of worker follows tokio's rule for the common case.
It does not copy tokio's work stealing, its LIFO slot, or the timing of a loaded machine. So
when several workers are free, the oracle's choice can differ from run to run, and from the
port's. Measured on macOS:

| Case | Oracle, 5 runs | Port |
|---|---|---|
| 8 GETs after the clock went back | all answered | all answered |
| An avatar before 1970, then 6 GETs | all reset | all reset |
| An avatar at the real clock, then the clock goes back | 500, then all answered | the same |
| A POST before 1970, then 6 GETs | first reset, then answered (once all reset) | first reset, then answered |
| 8 clients, 160 requests before 1970 | 0 to 17 answered | 2 to 6 answered |

The flaky-test round found that the oracle differs from itself in these cases under load (6 of
6 runs on revenant), and never with one worker. So the tests compare in two ways:

- Exact records with one worker (`TOKIO_WORKER_THREADS=1`) for both binaries. All cases of
  `clock_web.py` but `concurrent_before_1970` run like this.
- Classes of outcomes with 16 workers. `concurrent_before_1970` checks that most
  connections are reset, that the panics are only at `date.rs:51:14` and `utc.rs:97:58`, and
  that the server answers at the real clock afterwards. It used the default pool, one worker per
  core, until the first CI run. With 16 workers the oracle reset most in every run on 1, 2, 4
  and 16 cores. With 2 to 4 workers the port and the oracle differ, as the next deviation says.

**Deviation, open: the details of tokio's scheduling.** With more than one worker, the port's
choice of worker is a model of tokio's. Which requests are reset after the clock leaves 1970 to
9999 can differ from the oracle's in a given run.

**Deviation, open: with 2 to 4 workers before 1970, the port resets most connections and the
oracle does not.** The difference shows only with the clock before 1970, in
`concurrent_before_1970`.
- With 2 workers, the oracle reset only the 80 POSTs in every run, and no worker panicked at
  `date.rs:51:14`. Probably its warm-up GETs reach both workers; only the outcome was measured. The port's model sends the warm-up to one
  worker, so the other worker panics, and most connections are reset. On revenant this differed
  in 4 runs of 4, and in a second count in 5 runs of 5.
- With 4 workers it differed in 1 run of 6.
- The default pool has one worker per core. The Linux runner of the first CI run had 4 cores,
  and the case failed there once.
- The test now uses 16 workers, where both reset most. The port's worker model is unchanged.

**Deviation, open: a bad `TOKIO_WORKER_THREADS`.** When the value is 0, negative, not a number,
or has a space, every Rust command panics at start and exits 101, also `task list` and `--help`.
With 100000, `serve` panics after 30 s. The port runs normally in each case and uses the number of
cores. The port does the same at a normal clock too.

**Deviation, open: an avatar fetch goes on after the client leaves.** Rust drops the fetch when the
client closes the connection. The port finishes it, writes the avatar cache file and the log line.
Only the avatar cache differs; the database does not.

**Deviation, open: `fdatasync` on Linux.** On Linux the port's SQLite calls `fdatasync` where the
Rust binary's calls `fsync`, the same number of times for each file. Only a syscall trace shows it.
After a power cut, file times might differ; the data does not.

**Deviation, open: an avatar fetch that ends with a panic.** When the poll after a successful
fetch panics, the oracle has not written the cache file. The port has, because the fetch and
the write run before the poll.

**Deviation, open: SQL trace lines after a wait.** The C shim writes the `TRACE` lines of SQL
statements itself. After a wait they are not kept back, so they can come before the lines the
handler logged earlier.

**The log after a panic (mutant M13).** `QuietAfterPanic` drops every line a request logs after
its panic. No route logs after a clock panic today, so the end-to-end cases did not catch the
check being removed. The unit test
`extra::issue20::a_request_logs_nothing_after_its_panic_and_keeps_lines_after_a_wait` does.

Tests:

- `extra::issue20::a_slow_avatar_fetch_dates_its_answer_when_it_leaves`
- `extra::issue20::each_worker_has_its_own_date_cache_so_most_connections_reset_before_1970`
- `extra::issue20::an_events_stream_in_the_year_10000_closes_on_a_write_like_the_oracle`
- `extra::issue20::the_date_header_edges_match_the_oracle_to_the_nanosecond`, and the unit test
  `extra::issue20::the_date_cache_edges_are_exact_to_the_nanosecond`. They check
  `253402300799.999999999` (the last good instant), `253402300800.0` (a made cache keeps its value),
  and `253402300800.000000001` (the first panic).
- `extra::issue20::the_log_after_a_handler_panic_matches_the_oracle_at_each_level`: warn, info,
  debug and trace, for a task create and a note. The project has no local `.gest`, so no file
  watcher runs. On Linux, notify's trace lines are written in pieces and cut into the panic text.
- `extra::issue20::each_worker_keeps_its_own_date_cache_and_the_last_parked_runs_next` and
  `extra::issue20::the_worker_count_follows_tokio_worker_threads`.

**Hollow tests (finding 4).** `reconcile_tests.py` checked for hollow tests only in the files of
the ported areas. It now checks every test in every file of both packages. It flagged 3:

- `extra::io::io_error_debug_follows_decode_error_kind` returned early on Linux. It now reads
  `port/scripts/wp07_ref/errno_debug_linux.tsv`, made by rustc 1.95 on glibc 2.44. It showed a
  real bug. On Linux the port said `Unknown error 6` for `ENXIO`. `gest.io.os_error_message` now
  has glibc's texts for codes 1 to 134.
- The `to_lowercase` test returned when `rustc` was missing. It now checks the checked-in dump
  against its SHA-256 first.
- The `unicode_width` test had all its checks under a condition. It now counts them, and asserts
  the count.

**Other fixes.**

- A DER length in long form below 128 (`81 7f`) is refused, as webpki does. Unit test
  `extra::linux::der_lengths_follow_webpki_at_each_long_form_floor`, and the case
  `long_form_lengths` in `ca_fuzz.py`.
- `extra::store::compat::a fresh port database has the oracle's schema and pragmas` checks
  `synchronous` again. It must be 2 (FULL), the default of the SQLite that libsql-ffi bundles.
- `build_info.py` writes `$` as `$$`, as a Blood string needs, and refuses a path with a control
  character. `build_info_check.py` builds 7 tricky paths and checks that each reads back the same.
- `build.sh` now traps INT, TERM and HUP as well as EXIT. It stops `blood build`, puts the
  placeholder back, and dies of the same signal. dash runs no EXIT trap on a signal.
  `build_signal_check.py` checks dash, bash and sh. revenant has no dash, so there it checks
  bash and sh and says so; macOS and CI's Ubuntu have dash.
- A reload socket path of `sun_path` bytes or more (104 on macOS, 108 on Linux) gave
  `File name too long (os error 63)`. Rust's std refuses it before the bind. The port now warns
  `failed to bind reload socket at <path>: path must be shorter than SUN_LEN`, and serves without
  the socket, as the oracle does. The command line skips the notice. `socket_path_web.py` checks
  103, 104 and 124 bytes.
- CI checks the SHA-256 of the Blood installer script and of the toolchain archive for each
  platform. The installer checks the archive against the release's `SHA256SUMS.txt` before it
  unpacks, and writes the hash to `.archive-sha256`. CI compares that file with the pinned
  value, so a release whose archive and sums were both replaced fails too. The oracle's cache key
  now holds the runner image's name and version.
- `extra::cli_framework::a_signal_during_the_update_check_leaves_no_curl` now starts gest
  through the launcher of the issue 17 tests. Started by a gate run as a `&` job, it ignored
  SIGINT, so it passed without testing it.
- `extra::store::a_held_write_lock_fails_each_command_as_the_oracle_does` holds the lock until
  the command has ended, and counts 5 s waits instead of comparing times to within 1.5 s.

### The first CI run: tests that assumed this Mac and revenant

The first GitHub Actions run failed 1 test on Linux (ubuntu-24.04, 4 cores) and 4 on macOS
(macOS 26 arm64, 3 cores). Most failures were tests that held only on a fast machine with many
cores. The Linux failure is also a difference between the port and the oracle, with 2 to 4
workers before 1970. It is an open deviation, under "Classes of outcomes" above.

- **`each_worker_has_its_own_date_cache_so_most_connections_reset_before_1970` (Linux).** The case
  ran with one worker per core. With 2 workers, the oracle's warm-up GETs reach both workers in
  every run. Then no worker panics at `date.rs:51:14`, and only the 80 POSTs are reset. The port
  resets most. With 4 workers this happened in 1 run of 6. The case now runs both binaries with
  16 workers (`CONCURRENT_WORKERS` in `clock_web.py`), where both reset most. This hides the
  difference from the test. The port's worker model stays as it was.
- **`a_slow_avatar_fetch_dates_its_answer_when_it_leaves` (macOS).** The port's curl never reached
  the local proxy. The clock shim reached curl. gest passes its environment to curl, and with it
  `DYLD_INSERT_LIBRARIES`. That cause is likely, not proved.
  - On a Mac with System Integrity Protection (SIP) on, dyld drops that variable for
    `/usr/bin/curl`. On a Mac with SIP off, dyld would load the arm64 shim into the arm64e curl,
    and stop it. The GitHub runners are thought to have SIP off. SIP is on on this Mac, so this
    was not reproduced. The CI workflow now prints `csrutil status` to check it.
  - The shim now takes its variable out of the environment as it loads.
  - Another cause also fits the log. curl may have ignored the proxy and gone direct, and
    sandbox-exec refused the connection at once. A DNS lookup may then have left the runner
    through mDNSResponder, which sandbox-exec does not block.
  - The evidence supports less. The oracle's request went to the local proxy, and the port's
    request reached no server. No HTTP request left the runner. A DNS lookup cannot be ruled out.
- **`a_write_whose_client_left_while_it_waited_for_the_lock_is_dropped_like_the_oracle` (macOS).**
  The check relied on 6 looping clients to keep the web write lock busy for 30 ms. On the runner
  the oracle saved 1 victim and the port 3. A victim whose write gets the lock before the server
  sees the close is saved by both, so the oracle is not exact here. Now 12 clients keep the lock
  busy, and 60 victims each post and close. The check runs 3 rounds and compares the totals. The
  port may save at most twice as many as the oracle, plus 2. On revenant and on a loaded Mac both
  saved 0 in each of 80 rounds. A lock held by a blocked write did not work. The blocked write
  blocks a tokio worker, and in 4 of 12 runs on 2 cores the oracle then accepted no victim.
- **`a_held_write_lock_fails_each_command_as_the_oracle_does` (macOS).** The test divided the run
  time by 5 s to count the busy timeouts. The oracle once took 9.8 s for one wait, which counted
  as 2. The test now runs gest at the debug level and counts the gaps of 4 s or more between two
  log lines. A slow machine makes a gap longer, but it never makes one gap into two. The debug log
  is also compared line for line. Each of the port's gaps must last at least 4.5 s, and at most
  8 s or 2 s more than the oracle's. Under load the gaps lasted 5.0 s to 5.4 s on both sides.
- **`each_export_loop_records_digests_inside_its_open_statement_like_the_oracle` (macOS).** The
  lock was held for a fixed 8 s, and the export of a correct binary came after it. Now the holder
  lets go when the export's WARN line is in stderr, or 2.5 s after the import's WARN line.

- **`sixteen_concurrent_tag_runs_warn_and_lose_only_what_the_oracle_loses` (revenant, 4 cores).**
  The test asked that the task file list the tags the database has. A run's export can write the
  file from a read that began before another run's tag. The oracle did this in 2 of 60 rounds on
  1 core and 1 of 100 on 2 cores, and the port in 3 of 60 and 5 of 60. The test now asks that the
  file is there and lists only tags of the 16. Then one more `task tag` runs alone, and the file
  must list the tags the database has. The oracle did so in every round, in 60 on 1 core, 150 on
  2 cores and 60 on 4 cores. A second `task tag` alone must then print nothing, because the file
  it reads was written by a lone run. The test does not compare how many tags each side loses,
  because the counts vary too much from run to run.
- **The same test, a half-written task file.** gest writes a task file with `fs::write`. It
  empties the file, then writes it. An import that reads the file in between fails. For an empty
  file the WARN line says `missing field `id``, and for a half-written one `could not find
  expected ':'`. The oracle does both. On 2 cores beside 2 busy loops it printed the second in 2
  of 150 rounds. The port printed it in 1 of 32 rounds in a review. The port writes the file as
  the oracle does. The test now lets both lines pass, on both sides. Two runs that write the file
  at once can also leave it damaged, and the next import prints the second line. Once in 200
  rounds the oracle printed `sync export failed: No such file or directory (os error 2)`, as two
  exports removed the same orphan file. The test lets that line pass too.

Planted bugs that the new tests still catch:

| Bug | Test | Result |
|---|---|---|
| One date cache for all workers | `concurrent_before_1970` | fails |
| Always one worker | `concurrent_before_1970` | fails |
| A write that waits for the lock is never dropped | `abort` | port saves all victims |
| The drop is skipped for a third of the connections | `abort` | port saves 6 or more in 3 rounds, oracle 0 |
| The project upsert reads its statement to the end first | held lock | 2 waits, oracle 1 |
| A busy timeout of 9 s | held lock | port waited 9.0 s, oracle 5.0 s to 5.4 s |
| A busy timeout of 7 s | unit test of `BUSY_TIMEOUT_MS` | fails; the held-lock test passes it |
| The iteration export reads all rows first | export loop | iteration: no export WARN |
| A task file leaves out the last of 3 or more tags | tag race | after the run alone, the file lacks a tag |
| An import fails on a valid file with 12 or more tags | tag race | the second run alone prints a WARN line |

On Linux `clock_web.py` now enters a new user and network namespace at its start, with only the
loopback interface. Before, on Linux, only the proxy variables kept its runs off the network.

### Test names: ported or extra

Every Blood test is either a port of one Rust test or a new test, and its name shows which.

- A **ported test** names its Rust test. Its name holds exactly one id of `port/tests.tsv`, for
  example `cli::commands::init::tests::it_works`.
- An **extra test** is any other test. Its name starts with `extra::`, then an area, then the words of
  the test. The area names the part of the port, for example `extra::store::sqlite::open sets WAL and
  foreign keys`. An extra name holds no id of `port/tests.tsv`.

`port/scripts/reconcile_tests.py` sorts every test that `blood --json test --list` lists, in the root
package and in `tests/integration`. It reports a test that breaks the rule and exits 1:

- `unmarked:` The name holds no id and does not start with `extra::`.
- `mislabelled:` The name starts with `extra::` and holds an id, also after `::`.
- `multi-id:` The name holds more than one id.
- `unmatched:` The list names the test, but the script does not find it in the source, so it cannot sort it.

It also reports a hollow test anywhere in either package. A hollow test has no check, returns
before its first check, has only checks that always hold, or has all its checks under a condition.

So the `reconcile` step of the gate fails on such a test. `port/scripts/reconcile_selftest.py` checks
the rule on 13 names. The script ends with a line of totals. In round 9 it was:

```text
all tests: 2807 compiled, 1339 ported, 1468 extra, 0 unmarked, 0 mislabelled, 0 multi-id, 0 unmatched
```

Before round 9, 129 tests had neither mark. They were renamed to `extra::<area>::<old name>`, where
the area is the path of the test file without `_tests.blood`. Only the names changed, not the bodies.

### The binary is grest

The port's binary is `grest`, not `gest`. The new name is a deliberate difference from the Rust program. The
Rust `self-update` downloads the Rust release of rahuldave/gest, so it would replace the port with the
Rust binary. The owner chose the new name, and the port now updates itself from its own repository.

**What changed.** `port/scripts/build.sh` writes `./grest`. The port says `grest` wherever Rust
prints its own name as the name of the program:

- the version line, `grest 0.6.0 (rahuldave)`
- the help text that names a command, for example "`grest version` also checks for updates" and
  "(see `grest project list --json`)"
- the hints that tell the user what to run, for example "(run `grest init` to initialize)",
  "Run `grest undo` to restore." and "run `grest project attach <id>`"
- the update notice of `version`, "run grest self-update to upgrade"
- the shell completions, the man page and its file name `grest.1`
- `self-update`: the messages "grest release status:", "updated grest" and "grest is already up to
  date", and the archive entry `grest`

Clap takes the name in most usage lines from the file name of the program, `argv[0]`, so `./grest`
prints `Usage: grest …`. Two usage lines come from clap's command name instead, which is now
`grest`:

- the root's usage line in the long help that a run with no subcommand prints, `grest`,
  `grest --no-color` or `grest -v` (Rust calls `Self::command().print_long_help()`)
- the root's usage line when `argv[0]` has no file name, for example `/` (a subcommand's usage line
  then starts with the subcommand, as in Rust)

`self-update` and the update check of `version` ask https://api.github.com/repos/rahuldave/redgwest
for its releases. A release asset of the port is named as the Rust assets are, with the port's
name, for example `grest-aarch64-apple-darwin.tar.gz`. self_update, and so the port, takes
the first asset whose name holds the target. So a release of rahuldave/redgwest must not also
carry `gest-` assets. When a `gest-` asset comes first, `self-update` downloads it and then fails,
because its archive holds `gest` and not `grest`. It does not go on to the `grest-` asset.

While rahuldave/redgwest has no release or is private, GitHub answers 404. `self-update` then fails
as Rust fails on a 404, and `version` shows no notice, as in Rust. The port prints no new message for
this case.

**What stayed `gest`.** The port still reads and writes the projects of the Rust gest and serves
the same web pages. These names did not change:

- the `.gest/` directory, its files, `gest.db`, `.gest.toml` and `gest.toml`
- the `GEST_*` environment variables (a `GREST_*` variable does nothing)
- the config, data, state and cache directories, such as `~/.config/gest` and `~/.local/share/gest`
- the web URLs and the content of the web pages, the `gest_csrf` cookie and the log formats
- the version number 0.6.0, the User-Agent `self-update/1.3.3`, and the documentation URL
  https://rahuldave.com/gest/
- prose that names the product, for example "Initialize gest for the current directory", "not a
  gest project", "starting gest dashboard" and "gest dir"
- the module names, such as `gest.main`, and the release scripts in `release/`, which build the Rust
  gest

**How the tests compare.** The oracle still prints `gest`. Every comparison with the oracle maps
the oracle's output to the port's name with one table, `port/rename.tsv`, and never maps the port's
output. Each row of the table replaces one exact text, for example `gest 0.6.0 (rahuldave)` or
"run `gest init`", so it cannot change a name that stays `gest`.

Each row also has a scope, the command lines whose output it may change. For example, the row for
"updated gest" applies only to the output of `self-update`, so a task titled "updated gest" is
compared as it is. The row for the long help's usage line applies only to a run with no
subcommand. The completion and man page rows apply only to `generate completions` and `generate
man-pages`. So each comparison passes the oracle run's arguments to the map.

`port/scripts/rename.py` applies the table for the Python harnesses and `golden.sh --oracle`. The
Blood tests use `oracle_named`, in `testing.blood` and in `tests/integration/support.blood`. All
three readers refuse a malformed row.

The comparisons run the oracle through a link named `grest`, so the usage lines from `argv[0]` need
no map. The help text of clap is not wrapped to the terminal, so the longer name moves no column.

**How the table is guarded.** The rename is done once, so the table is frozen.
`port/scripts/rename_selftest.py`, a step of the gate, holds a copy of every row with its scope, in
order. The step fails when a row is added, deleted, edited, re-scoped or moved, and it names the
row. A change to the table must change that copy too, in the same reviewed change.

The port's own texts are checked apart from the table. Tests write out each `grest` text of the
table as a literal, so an edit of the table cannot change what the port must print:

- `extra::rename::the port prints each of the map's texts as written out here`, in
  `tests/integration/rename_tests.blood`, runs the port. It covers the version line, the help
  hints, the long help's usage line, the hints of `init`, `purge` and `project unarchive`, the man
  page and every completion row.
- `extra::rename::self_update_names_grest_in_its_outcome_and_its_repository`, in
  `cli/commands/self_update_tests.blood`, checks "updated grest", "grest is already up to date",
  the bin name and the repository URL.
- `port/scripts/self_update_check.py` expects the self-update texts and the update notice as
  literals. A test of `rename_tests.blood` runs it.

The self-test also checks the following:

- Each row only renames the program, and keeps each kept text that it holds.
- The number of `gest` in each capture of the oracle's help, completions and man page, before and
  after the map, is pinned, and each `gest` left is in a kept place.
- No row changes a line of the web templates or of `release/`, a string of the port's sources, or a
  known kept text, for example "Import data from a previous gest version".
- A port that prints `.grest/`, `GREST_`, `grest.db` or `gest 0.6.0` still differs from the mapped
  oracle output.
- The scope `@help` holds for a `help` word at any place, as in `grest project help attach`.
- The oracle as `gest` and as `grest` prints the same help and errors, apart from the name in the
  usage lines. With no subcommand, it prints the command name `gest`, and the map makes it `grest`.

The other tests `extra::rename::…` in `tests/integration/rename_tests.blood` check the
`.gest` directory and the `GEST_*` variables. One test compares a task whose title holds the rows'
texts in both binaries. One compares `project help attach` with the oracle. The stand-in server of
`self_update_check.py` answers only rahuldave/redgwest, and a request for any other repository fails
the scenario.

**Known gaps.** The tests leave these cases open:

- With an `argv[0]` that has no file name, such as `/`, the oracle comparison is not run. No
  harness runs either binary that way. A literal test checks that the port prints `Usage: grest`
  there, for no arguments, `--help`, `-h`, `help` and an unknown subcommand.
- For a flag that is not valid UTF-8, such as `-h\xff`, the Python map and the Blood map can choose
  different scopes. The Blood corpus replay turns the bad bytes into U+FFFD, which hides the `h`.
  No record of the corpus is affected now.
- The update notice of `version` is compared only without colour. With colour, Rust paints the
  parts of "run gest self-update to upgrade" apart, so the row does not match it.

### Issue 26: the memory of `grest serve` on Linux

On Linux `grest serve` held 2 to 6 times the memory of the Rust binary, and it kept that memory
after the load. The cause was the Blood runtime. `std.rt.tune_glibc_mmap` calls `mallopt` once in
every process, when the heap first reaches 128 KiB. It sets glibc's mmap threshold to 32 MiB + 64 KiB
and its trim threshold to 64 MiB + 128 KiB. So every response buffer of the server came from a malloc
arena, and each arena kept up to 64 MiB of free memory. glibc gives each worker thread an arena.

Rust does not call `mallopt`, so it runs with glibc's defaults.

**What changed.** The change is a deliberate difference from the Rust program. Nothing that a user
sees changes apart from memory and speed:

- `gs_web_malloc_tune` in `c/gest_sys.c` calls `mallopt` on Linux with glibc. On macOS and with musl
  it does nothing.
- `run` in `web/server.blood` calls it before the worker pool starts. It sets both thresholds to
  1 MiB (`WEB_MMAP_THRESHOLD`, `WEB_TRIM_THRESHOLD`).
- The serve loop calls `std.mem.trim_heap()` when no request is in flight, an answer went out since
  the last trim, and 1 s has passed (`TRIM_EVERY_NS`). The loop sets its poll timeout so that the
  trim also runs when no more requests come. On Linux the trim is `malloc_trim(0)`, and on macOS it is
  `malloc_zone_pressure_relief`.
- No other command calls `gs_web_malloc_tune` or trims, so they keep the runtime's setting. A short
  command gains speed from that setting.

**When the call skips.** `gs_web_malloc_tune` skips under the runtime's own condition,
`std.rt.env_has_malloc_override`. It skips when an entry of the environment starts with
`MALLOC_MMAP_THRESHOLD_=`, `MALLOC_TRIM_THRESHOLD_=` or `GLIBC_TUNABLES=`, also with an empty value. In
a secure process (AT_SECURE) it ignores the environment, as the runtime does.

The runtime reads the
environment that it saved at the start, and the C code reads the live `environ`. The two agree,
because the port never calls `setenv`. `mallopt` is not safe with other threads, so the call also
skips when `/proc/self/task` shows more than one thread. `grest serve` makes the call with one thread,
in global and in local mode. An in-process server test has more threads, so the call skips there.

The idle trim runs also when the environment sets glibc's options. A trim only gives free memory back.
With glibc's defaults it cut the RSS 15 s after a load from 141 MB to 43 MB, at no cost in throughput.

**Measurements.** The machine is revenant, with the server and the clients on 8 of its 16 cores, so
the server ran 8 workers. The store had 5,000 tasks with 2 notes each, a task with 500 notes and a
100 KB artifact. Each client cycled through eight pages for 45 s, with a new connection for each
request.

"Under load" is the median RSS of the second half of the load, and "after" is 15 s after it.
Each cell is the mean of two rounds in alternating order. Requests per second varied by 3 % or less
between two rounds of one setting.

| setting | 4 clients: under load / after, req/s | 16 clients: under load / after, req/s |
|---|---|---|
| this change (1 MiB thresholds and the idle trim) | 102 / 26 MB, 133 | 116 / 27 MB, 226 |
| `GLIBC_TUNABLES` set (glibc's defaults and the idle trim) | 161 / 63 MB, 188 | 164 / 43 MB, 297 |
| the binary before the change, with `GLIBC_TUNABLES` set | 165 / 134 MB, 189 | 167 / 141 MB, 294 |
| the binary before the change (the runtime's setting) | 343 / 341 MB, 204 | 362 / 355 MB, 324 |
| Rust gest 0.6.0 | 109 / 104 MB, 184 | 137 / 113 MB, 304 |

The 1 MiB thresholds cost 30 % to 35 % of the throughput. A second run separated the two parts of the
change. The binary before the change, with both thresholds set to 1 MiB by environment variables,
served 133 and 227 requests a second, means of two rounds. So the thresholds make the whole cost, and the trim costs
nothing that the run could measure.

A benchmark of one page at a time (`perf_compare.py --only web`) gave the cost by page. At 16
clients the search page lost 46 %, `POST note` 39 %, the board 26 %, the dashboard 15 %, the
artifact 14 % and `/tasks` 9 %. Task pages, the iteration board and the local-mode pages lost
nothing. With `GLIBC_TUNABLES` set, every page served as many requests as before the change, apart
from `/tasks` at 16 clients, 6 % fewer.

The likely reason is page faults. No profile checked it. Each buffer of more than 1 MiB gets new
pages from the system. The report of an earlier prototype gave a cost of about 10 %. These
runs did not repeat that number.

**Tests.** `tests/integration/issue26_tests.blood` runs `port/scripts/issue26_mem.py`.

- `extra::issue26::serve_gives_its_heap_back_after_a_load` makes a store of 10,000 tasks and runs the
  server with 4 workers. Four clients load the heavy pages for 6 s. On Linux the RSS must fall below
  80 MB within 15 s, and the peak must have passed 80 MB. On revenant on 4 cores the fixed binary
  fell to 17 MB from a peak of 156 MB. The binary before the change stayed at 260 MB, and the test
  failed. On macOS the RSS counts pages that the process gave back, so the test checks only that every
  answer is 200 and that the server stops on SIGTERM.
- `extra::issue26::only_serve_sets_the_malloc_thresholds_and_the_environment_overrides_them` loads a
  small library before the binary. The library logs each `mallopt` call with the count of threads,
  and each trim. On Linux, serve in global and in local mode must set both thresholds to 1 MiB with
  one thread, after the runtime's call. With each of the three variables set, serve must make no
  call. Each serve run must trim once after one answer and 2.5 s of idle time. Six other commands must
  show only the runtime's two calls and no trim. On macOS the binary must not import `mallopt`, and
  the trim is checked in the same way. The binary before the change fails the test on both systems.

**Follow-up.** The Blood runtime is the better place for the fix. A runtime that skipped its tuning in
a process with a thread pool would give the server glibc's defaults with no cost in speed. A report
for the Blood project asks for that or for an opt-out.

### Port revisions

The port has a fourth version number of its own, the port revision. It is a deliberate difference
from Rust, and the owner chose it. The port must report gest's version, 0.6.0, so that its output
matches the oracle. But `self-update` and the update check of `version` take only a release that is
newer than the running binary. So after the release `v0.6.0`, no fix of the port could reach a user.

**The scheme.** The port version is the gest version and the port revision, for example `0.6.0.1`.
Revision 0 is written without the fourth number, as `0.6.0`. The source holds revision 0, so every
test and every golden output stays the same as the oracle's. A release build sets the revision:

- `port/scripts/build_info.py` reads the variable `GREST_PORT_REVISION` and writes it into
  `ui/components/molecules/build_info.blood` as `PORT_REVISION`. When the variable is not set, the
  revision is 0. A value that is not a decimal number without a leading zero, or that does not fit a
  `u64`, stops the build with exit 2. `port/scripts/build.sh` puts the checked-in file back after the
  build, as before.
- `gest.cmdline.commands.version.current_version()` gives the port version. The port prints it
  in each place where Rust prints `CARGO_PKG_VERSION`. These places are the line of `--version`
  and `-V`, the version line of the banner of `version`, and the self-update lines "Checking current
  version...", "New release found!", "previous version" and "version". The User-Agent
  `self-update/1.3.3` names the crate's version and does not change.

**Tags and order.** A release tag is `v<semver>` or `v<semver>.<N>`. `PortVersion.parse` in
`cli/commands/version.blood` reads a tag without its leading `v`s:

- A text that semver accepts is a semver version with revision 0. So `0.6.0-rc.1.2` stays a
  pre-release, and `0.6.0+build.1` keeps its build part.
- Otherwise the text must be `MAJOR.MINOR.PATCH.N`, with no pre-release or build part. N is a decimal
  number from 1, without a leading zero, that fits a `u64`. So `0.6.0.0`, `0.6.0.01`, `0.6.0.-1` and
  `0.6.0.1.2` are no port version.
- A tag that is no port version is treated as a tag that is not semver was treated before. The
  listings skip it, and `self-update` fails on it with the same `SemVerError` text.

Port versions are ordered by semver first, with semver's own order, and then by the revision. So
`0.6.1` is newer than `0.6.0.9`, and `0.6.0.2` is newer than `0.6.0.1`. Build metadata takes part
in semver's order, so `0.6.0+b` sorts above `0.6.0.5`.

**Compatible releases.** `self-update` prefers the newest compatible release, by the rule
`bump_is_compatible` of the self_update crate. A release with the same semver and a greater revision
is compatible. For any other pair the crate's rule decides on the semver parts. For example,
`0.6.1` is compatible with `0.6.0.1`, and `0.7.0` is not.

**`--target`.** `self-update --target 0.6.0.2` looks up the tag `v0.6.0.2`, as Rust looks up
`v<target>`. The line "review the changelog" is left out when the target is the running port version.

**Tests.** The unit tests `extra::revision::...` in `cli/commands/version_tests.blood`,
`cli/commands/self_update_tests.blood` and `ui/components/molecules/banner_tests.blood` check the
parse, the order, the rule for compatible releases, the version text and `build_info.py`.

The gate step `port_revision` runs `port/scripts/revision_check.sh`. The script builds a second
binary with `GREST_PORT_REVISION=1` in a private copy of the tree, with a new store, so the build is
cold in both modes of the gate. The step took about 1 minute on the Mac. Then the script runs the
`revision_*` scenarios of `port/scripts/self_update_check.py` against a local release server, with
`./grest` and with the second binary. The integration suite runs the scenarios of the revision-0
binary too.

**Releases.** `.github/workflows/release.yml` takes the revision from the tag, and the section
"Releases" of `DEVELOPING.md` says how to cut one.
