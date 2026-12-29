# Port inventory for gest

This directory holds the inventory and the specification for the port of gest from Rust to Blood. The
source is `<gest>`, a checkout of gest, at commit c684949, version 0.6.0. The **oracle** is the Rust binary
built from that commit, `oracle/gest-rust`. Scripts in `port/scripts/` made most files here. Run a script
again to refresh its output, and do not edit generated files by hand.

## Files

| File | What it holds | Made by |
|---|---|---|
| `modules.md` | Every file in `src/`, its code and test lines, gest and crate dependencies, layers, and the 12 work packages | `scripts/modules.py`, `scripts/tests.py`, `scripts/modules_md.py`; rules in `scripts/packages.py` |
| `modules.json` | The raw data behind `modules.md` | `scripts/modules.py` |
| `tests.tsv` | One row per test, 1339 rows | `scripts/tests.py` |
| `tests.cargo-list.txt` | `cargo test --all-targets --all-features -- --list`, raw | cargo |
| `tests.rust-baseline.txt` | Pass or fail of every test in one upstream run; `.raw.txt` is the cargo output | cargo, node |
| `cli.md`, `cli-help/` | The command line: help texts of all 93 commands, aliases, variables, exit codes, completions, man page | `scripts/cli_help.py`, `scripts/cli_generate.sh`, `scripts/cli_md.py` |
| `web.md` | Routes, middleware, SSE, static files, templates and the structs that feed them | `scripts/web_routes.py`, `scripts/web_templates.py`, `scripts/web_md_splice.py` |
| `storage.md`, `storage/` | Schema dump, pragmas, migrations, SQL features, `.gest/` layout, sync file formats with real examples, config | `scripts/schema_dump.sh`, `scripts/migrations_dump.py`, `scripts/sql_features.py`, `scripts/sync_examples.sh` |
| `output.md` | Terminal output: components, theme, color rules, width, pager, JSON envelope, nondeterminism, golden outputs | `scripts/ui_components.py`, `scripts/theme_tokens.py`, `scripts/output_modes.py` |
| `golden/rust/` | 300 normalized command records from the oracle | `scripts/golden.sh`, `scripts/golden_scenario.sh`, `scripts/golden_normalize.py` |
| `golden/rust-linux/` | The same records from the oracle built on Linux x86_64. The gate uses them on Linux, where the oracle prints its platform as `linux-x86_64` and 9 fraction digits in timestamps | the same scripts |

## Tests

`tests.tsv` has 1339 tests:

| kind | count | where |
|---|---|---|
| unit | 936 | `#[cfg(test)]` modules in `src/` |
| integration | 383 | `tests/integration/`, which runs the binary through `assert_cmd` |
| script | 18 | `tests/install.rs` (8) and `tests/release.rs` (10) |
| js | 2 | `tests/js/*.js`, run by node in the CI lint job, not by cargo |

The 1337 Rust ids match the cargo list exactly. The two JS tests are the whole difference. In the baseline
run on macOS arm64, all 1339 tests passed, and no test is ignored. 338 tests are async (`#[tokio::test]`).
7 tests use insta snapshots, all in `tests/integration/commands/iteration/when_graphing.rs`.

## Work packages

`modules.md` has the full table. The sizes count code lines plus test lines, including integration tests
and templates.

| Layer | Packages |
|---|---|
| 0 | WP01 core-config (4.4k) |
| 1 | WP02 store-core (4.4k) |
| 2 | WP03 sync and purge (6.1k), WP04 ui-components (7.0k), WP05 repo-A (5.6k) |
| 3 | WP06 repo-B (7.0k) |
| 4 | WP07 cli-framework (4.1k), WP11 web-core (7.6k) |
| 5 | WP08 cmd-task (5.9k), WP09 cmd-artifact-iteration (6.9k), WP10 cmd-admin (7.0k), WP12 web-entities (5.3k) |

Three dispatch points cross the layers. The port stubs them and fills them later. `main.rs` and `cli.rs` name
every command. The router in `web.rs` names the WP12 handlers. `Db` in `store.rs` calls the sync code of WP03.

The unit tests of WP03 and WP05 use repository code of WP06. Those tests can run only after WP06 lands.

## Surprises

- **Network.** `gest version` asks `api.github.com` for the latest release on every run, and there is no switch
  to turn this off. `self-update` downloads from GitHub. `serve` fetches Gravatar images, and its pages load
  Mermaid from cdn.jsdelivr.net. No storage path uses the network. A `database.url` setting makes gest fail.
  The golden run blocks the network through proxy variables, and it never runs `self-update`.
- **Nondeterminism.** Ids are 32 random letters from `k` to `z`, and no variable fixes them or the clock.
  The length of the bold unique prefix of an id depends on the other ids. Some lists and the Mermaid graph sort
  by id. CSRF tokens and CSP nonces change per request. `config show` prints a `[colors]` map in random order.
- **Compile-time values.** `build.rs` runs `date +%Y-%m-%d` and `git rev-parse --short HEAD`, and puts them
  in `BUILD_DATE` and `GIT_SHA` for the `gest version` banner. askama compiles the HTML templates into the
  binary, and rust-embed embeds the files that `/static/` serves.
- **Platform code.** The web reload signal uses a Unix socket, `.gest/web.sock` or `<data dir>/web.sock`,
  under `#[cfg(unix)]`. Its path must fit in 104 bytes on macOS. The file watcher uses FSEvents on macOS and
  inotify on Linux, which report events differently. The `dir_spec` crate uses the XDG variables on macOS
  too, so the global database is `$XDG_DATA_HOME/gest/gest.db`. The code has no `unsafe` blocks.
- **Every command opens the store**, even `generate`. In an empty HOME it creates the global database.
  Only `--version` and `--help` run before the store opens.
- **Color config has no effect.** clap builds the long help during parsing, and that fixes the theme before
  gest loads the config. The port must copy this to keep output identical. `CLICOLOR_FORCE` forces color
  even when `NO_COLOR` is set. gest does not read `COLUMNS` or `TERM`. The width is 80 when no stream is a terminal.
- **Byte traps.** `iteration show` prints no final newline. Grid rows keep their trailing spaces. JSON shows
  the status `inprogress`, and text shows `in-progress`. askama escapes `"` as `&#34;`. A broken pipe panics with exit 101.
- **Storage.** `init --local` puts the database in `.gest/gest.db`, inside the directory that users commit.
  The migrations run on every start without a transaction. `user_version` stays 0, and the table
  `_migrations` tracks the version instead. Timestamps mix `Z` and `+00:00` and 3, 6 or 9 fraction digits.
- **Help text error.** `init --help` names `project.json`, but the file is `project.yaml`.
- **Bug in `forms.js`.** The relationship picker of the web forms sends an iteration as `artifacts/<id>`.
- **Script tests.** `tests/install.rs` tests `scripts/install.sh` against a fake release. It puts stubs of
  `uname` and `curl` on the PATH, and needs `sh`, `tar`, `cut`, `sed` and `shasum`. `tests/release.rs` tests
  `scripts/release_tag.py`, `scripts/rust.just`, the `Justfile` and `.github/workflows/build.yml` in scratch git
  repositories. It needs `git`, `just` and `uv`, and `uv run --with pyyaml==6.0.2` may download from PyPI.
  One test checks the git blob hash of `scripts/release_tag.py` against an upstream commit. Neither file
  runs the gest binary. The port can keep both files as they are, with Rust or a shell harness to run them.
- **Stale binary.** `<gest>/target/release/gest` in the checkout used was version 0.5.6. Use `oracle/gest-rust`, built from the source.
