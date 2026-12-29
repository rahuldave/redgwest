#!/usr/bin/env python3
"""Render port/cli.md from port/cli-help/index.tsv plus fixed prose.

Usage: python3 port/scripts/cli_help.py oracle/gest-rust port/cli-help
       port/scripts/cli_generate.sh oracle/gest-rust port/cli-help/generate
       python3 port/scripts/cli_md.py
"""

import csv
import re
from pathlib import Path

PORT = Path(__file__).resolve().parent.parent
rows = list(csv.DictReader(open(PORT / "cli-help/index.tsv"), delimiter="\t"))


def fname(cmd):
    return cmd.replace(" ", "_")


def flags(cmd):
    text = (PORT / f"cli-help/{fname(cmd)}.help.txt").read_text()
    out = []
    for m in re.finditer(r"^\s+(?:(-\w), )?(--[\w-]+)(?: <([^>]+)>)?", text, re.M):
        f = m.group(2)
        if f in ("--no-color", "--no-pager", "--verbose", "--help"):
            continue
        out.append((m.group(1) + "/" if m.group(1) else "") + f)
    return ", ".join(dict.fromkeys(out))


L = []
w = L.append
w("""# CLI surface

This page describes the command line of gest as the built binary shows it. The help texts come from the
oracle binary `oracle/gest-rust` (gest 0.6.0, commit c684949), not from the source.

- `port/scripts/cli_help.py` runs `--help` and `-h` for every command, through a link named `gest`, so the
  usage lines say `gest`. Each output is in `port/cli-help/<command path>.help.txt`, with spaces as `_`.
  A `.h.txt` file exists only where `-h` differs from `--help`, for the root command and `migrate`.
- `port/scripts/cli_generate.sh` captures the shell completions and the man page in `port/cli-help/generate/`.
- `port/scripts/cli_md.py` writes this page from `port/cli-help/index.tsv`.

The port must print every help text byte for byte. The captures ran with stdout and stderr to files and
`NO_COLOR=1`, so they hold no escape codes and no terminal width applies.

## Global flags

Every command accepts these flags, before or after the subcommand (`global = true` in `src/cli.rs:39-51`).

| Flag | Effect |
|---|---|
| `--no-color` | Turns off ANSI color. |
| `--no-pager` | Turns off the pager for long output. |
| `-v`, `--verbose` | Counts: `-v` info, `-vv` debug, `-vvv` trace. Logs go to stderr. |
| `-h`, `--help` | Help. The root and `migrate` have a short form for `-h`. |
| `-V`, `--version` | Root only. Prints `gest 0.6.0 (rahuldave)` and exits before config or store load (`src/main.rs`). |

Most leaf commands also take `-j/--json`, `-q/--quiet` and `-r/--raw`. `search` has `-j/--json` only, and
`project` has `--json` for its default view. `output.md` describes these modes.

## Commands

The table lists all 93 command paths. "aliases" lists the visible aliases that help shows. The next section
lists the hidden ones. Every command group also has a `help` subcommand from clap, for example `gest task help list`.

| command | visible aliases | about | flags besides the global ones |
|---|---|---|---|""")
for r in rows:
    w(f"| `{r['command']}` | {r['aliases']} | {r['about']} | {flags(r['command'])} |")
w("""
## Hidden aliases

clap accepts these aliases, but help does not show them (`alias =`, not `visible_alias =`).

| alias | command | source |
|---|---|---|
| `a` | `artifact` | `src/cli.rs:230` |
| `i` | `iteration` | `src/cli.rs:239` |
| `grep` | `search` | `src/cli.rs:249` |
| `s` | `serve` | `src/cli.rs:255` |
| `t` | `task` | `src/cli.rs:260` |
| `u` | `undo` | `src/cli.rs:263` |
| `delete` | `task meta unset`, `artifact meta unset`, `iteration meta unset` | `src/cli/commands/*/meta.rs` |
| `--host` | `serve --bind` | `src/cli/commands/serve.rs:24` |

The visible aliases are `p` (project), `new` (create), `rm` (delete, and `iteration remove`), `ls` (list),
`view` (show), `edit` (update), and `--archived-only` for `artifact list --archived`.

gest has no hidden subcommands. A grep for `hide = true` and `hidden` in `src/` finds none.
`src/cli/commands/task/priority.rs` is a helper module, not a command.

## Environment variables

| Variable | Read in | Effect |
|---|---|---|
| `GEST_CONFIG` | `src/config/env.rs:9` | Path of the global config file. The default is `$XDG_CONFIG_HOME/gest/config.toml`. |
| `GEST_LOG__LEVEL` | `src/config/env.rs:13` | Log level name or 0 to 5. Beats `[log].level`. |
| `GEST_STORAGE__DATA_DIR` | `src/config/env.rs:20` | Data directory. The default is `$XDG_DATA_HOME/gest`. The global database is `gest.db` in it. |
| `GEST_STORAGE__CACHE_DIR` | `src/config/env.rs:17` | Cache directory. The default is `$XDG_CACHE_HOME/gest`. |
| `GEST_STORAGE__SYNC` | `src/config/env.rs:24` | `false` turns off the `.gest/` file sync. |
| any `GEST_<A>__<B>` | `src/config/loader.rs:116-160` | Sets config key `a.b`. `__` separates levels, and keys are lowercased. The value gets the type that the key expects. A name for a table, such as `GEST_PAGER`, is skipped. |
| `GEST_PAGER`, then `PAGER` | `src/io/pager.rs:126-132` | Pager command. |
| `EDITOR`, then `VISUAL` | `src/io/editor.rs:50-52` | Editor for bodies and descriptions. |
| `USER` | `src/io/git.rs:45` | Author name when `git config user.name` is unset. |
| `CLICOLOR_FORCE` | `src/ui.rs:21` | Any value except `0` forces color when stdout is not a terminal. |
| `NO_COLOR`, `CLICOLOR` | yansi `detect-env` feature | Color detection, see `output.md`. gest does not read `TERM` or `COLUMNS`. |
| `HOME`, `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, `XDG_CACHE_HOME`, `XDG_STATE_HOME` | `dir_spec` crate | Base directories. dir_spec uses the XDG variables on macOS too. |
| `HTTPS_PROXY`, `HTTP_PROXY`, `ALL_PROXY` | reqwest | Proxy for `version`, `self-update` and avatar fetches. |
| `TMPDIR` | `src/web/state.rs:49` | `std::env::temp_dir()`: the avatar cache is `$TMPDIR/gest-avatar-cache`. |

The integration tests also set `GEST_PROJECT_DIR` and `GEST_STATE_DIR` (`tests/integration/support/helpers.rs:18-19`).
No code reads them as variables. The generic `GEST_*` rule turns them into the config keys `project_dir`
and `state_dir`, which the config ignores.

No variable fixes the time or the random ids. `output.md` lists every source of nondeterminism.

The build puts `CARGO_PKG_VERSION` (0.6.0), `CARGO_PKG_DESCRIPTION`, and `BUILD_DATE` and
`GIT_SHA` from `build.rs` into the binary. The last two appear only in the `gest version` banner.

## Exit codes

`cli::Error::exit_code_u8` in `src/cli.rs:203-223` maps errors to sysexits codes. `src/main.rs` prints the
error to stderr through `ErrorMessage` and exits with the code.

| Code | Name | Errors |
|---|---|---|
| 0 | success | |
| 2 | clap usage error | Unknown command or flag, bad enum value, missing required argument. clap prints its own message. |
| 64 | EX_USAGE | `Argument`, `Store(InvalidPrefix)` |
| 65 | EX_DATAERR | `Serialize`, `TomlSerialize`, `Store(Serialization or Yaml)` |
| 66 | EX_NOINPUT | `NotFound`, `MetaKeyNotFound`, `Store(NotFound or Ambiguous)` |
| 69 | EX_UNAVAILABLE | `InvalidState`, `Store(NothingToUndo)` |
| 70 | EX_SOFTWARE | `Editor` |
| 74 | EX_IOERR | `Io`, `Store(Database, InvalidValue or Io)` |
| 75 | EX_TEMPFAIL | `NoTasksAvailable` (`iteration next` with no task) |
| 78 | EX_CONFIG | `Config`, `UninitializedProject`, `Store(Config)` |

`tests/integration/behavior/when_exit_codes.rs` tests one command for each code. `src/cli.rs` has the unit
tests in `mod error_exit_code`. A panic exits with 101, for example `generate completions` into a closed pipe.
The golden run in `port/golden/rust/index.tsv` gives the exit code of 300 real commands.

## Shell completions and man page

| Command | Output | Saved in |
|---|---|---|
| `gest generate completions bash` | script on stdout | `cli-help/generate/completions/bash.txt` |
| `gest generate completions elvish` | script on stdout | `cli-help/generate/completions/elvish.txt` |
| `gest generate completions fish` | script on stdout | `cli-help/generate/completions/fish.txt` |
| `gest generate completions powershell` | script on stdout | `cli-help/generate/completions/powershell.txt` |
| `gest generate completions zsh` | script on stdout | `cli-help/generate/completions/zsh.txt` |
| `gest generate man-pages [DIR]` | one file, `DIR/gest.1` (default DIR `man`), and a success message | `cli-help/generate/man/gest.1`, `man-pages.stdout` |

clap_complete and clap_mangen generate these files from the clap command tree. The port must copy them
byte for byte, or generate them with the same algorithm. Any change to a help text also changes these files.
The man page covers only the root command. Its `.TH` line has an empty version, `.TH gest 1  "gest "`.

Both commands open the store first, like every command. In an empty HOME they create
`$XDG_DATA_HOME/gest/gest.db` (`cli-help/generate/home-after.txt`).
""")
(PORT / "cli.md").write_text("\n".join(L))
print(len(rows), "commands")
