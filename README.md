# grest

`grest` is a command line issue tracker with a web dashboard, made for work with AI coding agents.
It keeps tasks, artifacts and iterations next to your code. An **artifact** is a document that an
agent writes, such as a spec or a plan. An **iteration** is a group of tasks in phases, and the tasks
of one phase can run at the same time.

`grest` is gest 0.6.0, ported from Rust to the Blood language. It behaves like gest. It takes the
same commands, prints the same output, writes the same data and serves the same web pages. The Rust
source is https://github.com/rahuldave/gest.

## Install

A release has a binary for macOS on Apple Silicon and for Linux on x86_64.

On macOS:

```sh
url=https://github.com/rahuldave/redgwest/releases/latest/download
curl -fsSLO "$url/grest-aarch64-apple-darwin.tar.gz"
curl -fsSLO "$url/grest-aarch64-apple-darwin.sha256"
shasum -a 256 -c grest-aarch64-apple-darwin.sha256
tar -xzf grest-aarch64-apple-darwin.tar.gz
mkdir -p ~/.local/bin && mv grest ~/.local/bin/
```

On Linux:

```sh
url=https://github.com/rahuldave/redgwest/releases/latest/download
curl -fsSLO "$url/grest-x86_64-unknown-linux-gnu.tar.gz"
curl -fsSLO "$url/grest-x86_64-unknown-linux-gnu.sha256"
sha256sum -c grest-x86_64-unknown-linux-gnu.sha256
tar -xzf grest-x86_64-unknown-linux-gnu.tar.gz
mkdir -p ~/.local/bin && mv grest ~/.local/bin/
```

The directory `~/.local/bin` must be on your `PATH`. Run `grest --version` to check the install. It
prints `grest 0.6.0 (rahuldave)`.

What the binary needs:

- **macOS:** macOS 15 or later, on Apple Silicon.
- **Linux:** x86_64, glibc 2.34 or later, and the system library `libsqlite3.so.0`.
- **Both:** `curl`. `grest` runs it for `grest self-update`, for the check for a new version, and to
  fetch the avatars of the web dashboard.

For any other system, build `grest` from the source. `DEVELOPING.md` says how.

## Quick start

Run these commands in the directory of your project. The file `auth-spec.md` stands for any Markdown
file that you have:

```sh
grest init                                      # make the current directory a project
grest task create "Implement auth middleware"
grest artifact create "Auth spec" --source auth-spec.md
grest iteration create "Ship auth"
grest search "auth"
grest task list
```

An artifact needs a title. `--source` reads only the body from the file, so give the title too.

`grest serve` starts the web dashboard and opens it in the browser. Its address is
http://127.0.0.1:2300. Use `--port` for another port, and `--no-open` to keep the browser closed.

`grest --help` lists the commands, and `grest <command> --help` describes one command. The
documentation of gest, at https://rahuldave.com/gest/, applies to `grest` too, with the name `grest`
in place of `gest`.

## Run tasks in parallel

An agent often makes a plan of 15 to 20 tasks and then does them one at a time. An iteration puts
the tasks in phases. Put tasks that do not depend on each other in one phase, so that several agents
can do them at the same time:

```sh
grest task create "Add export data types"
grest task create "Add CSV formatter"
grest task create "Add JSON formatter"
grest task create "Wire up CLI command"

grest iteration create "Implement export command"

# Phase 1: three tasks that can run at the same time
grest iteration add <iteration-id> <data-types-id> --phase 1
grest iteration add <iteration-id> <csv-id>        --phase 1
grest iteration add <iteration-id> <json-id>       --phase 1

# Phase 2: a task that needs the other three
grest iteration add <iteration-id> <cli-id>        --phase 2
grest task link <cli-id> <data-types-id> --rel blocked-by
grest task link <cli-id> <csv-id>        --rel blocked-by
grest task link <cli-id> <json-id>       --rel blocked-by

grest iteration graph <iteration-id>
```

Each `create` command prints the id of what it made. The graph shows the tasks of each phase and
their status.

An agent takes a task with `grest iteration next <iteration-id> --claim`. The command picks an open
task of the lowest phase and marks it in progress. The agent runs `grest task complete <task-id>`
when it finishes. A phase does not wait for the phase before it to finish. When every task of phase 1
is claimed, `next` hands out phase 2. The `blocked-by` links make the CLI task wait until the three
tasks are done.

To let agents in several git worktrees share one project, attach each worktree to it:

```sh
grest project --json           # in the main checkout: the "id" field is the project id
grest project attach <id>      # in each new worktree
grest project detach           # before you remove the worktree
```

`project attach` needs the full id of 32 characters. `grest project` without `--json` prints only
the first 8, and `attach` refuses them.

## Where the data is

`grest` keeps its data in a SQLite database, `gest.db`, in your user data directory. On macOS that
is `~/Library/Application Support/gest/`, and on Linux `~/.local/share/gest/`. When `XDG_DATA_HOME`
is set, it is `$XDG_DATA_HOME/gest/` on both systems. `grest init` writes nothing into the project
directory. The database gives fast queries, search, undo and the web dashboard.

`grest init --local` keeps the database in the project, at `.gest/gest.db`. It also writes each
task, artifact and iteration to a YAML or Markdown file in `.gest/`, so the data can go into git
with your code. `grest` reads these files when it starts and writes them when it ends.

## grest and gest

`grest` and the Rust `gest` can be installed together, because the binaries have different names.
They use the same data:

- **The same places.** Both read the `.gest/` directory, the database `gest.db`, the `GEST_*`
  variables, and the same settings file and data directory. So a project that you made with `gest`
  opens in `grest`, and a change in one shows in the other.
- **The same output.** `grest` prints its own name where `gest` prints its program name, for example
  in the help text and in `grest --version`. The tests compare the rest of the output with gest's,
  byte for byte. Texts that name the product still say gest, such as the banner of `grest version`
  and the error "not a gest project".

These things differ on purpose:

- **Updates.** `grest self-update` installs the releases of this repository, not those of gest.
- **Versions.** A fix of the port gets a fourth number, for example `0.6.0.1`. The first three
  numbers are the gest version that `grest` matches.
- **Memory.** On Linux, `grest serve` gives its free memory back to the system. The section "Memory
  of the web server on Linux" below gives the cost.

`PORTING.md` records every other known difference, in its section "Addenda".

## Update

```sh
grest self-update              # install the newest release
grest version                  # print the version, and say if a newer release exists
```

`grest self-update` replaces the binary that you run. It needs write access to that file.

## Memory of the web server on Linux

On Linux, `grest serve` sets two options of glibc's malloc before it starts its worker threads.
It sets the mmap threshold and the trim threshold to 1 MiB. The **mmap threshold** is the size from
which a block gets its own memory mapping, and the **trim threshold** is the free memory that each
malloc arena may keep. The server also gives its free heap memory back when no request is in flight,
at most once a second. The other commands keep the setting of the Blood runtime, which is 32 MiB and
64 MiB. On macOS the server only gives its free heap memory back.

The 1 MiB setting costs throughput. Under a load that keeps all workers busy, the server answered 16 % to
35 % fewer requests than with the runtime's setting, in two sessions of measurement. The cost
depends on the page. The search page and `POST note` lost about 40 %, and a task page lost nothing.

The 1 MiB setting suits a server that is idle most of the time. With a burst of requests of 5 s every
30 s, the server held 38 MB on average. With the runtime's setting it held 367 MB, and Rust gest
held 111 MB.

To keep glibc's own defaults, start the server with `GLIBC_TUNABLES` set:

```sh
GLIBC_TUNABLES=glibc.malloc.tcache_count=7 grest serve
```

Any value of `GLIBC_TUNABLES` works. This value sets the size of the thread cache to glibc's default,
so it changes nothing else. When `GLIBC_TUNABLES`, `MALLOC_MMAP_THRESHOLD_` or `MALLOC_TRIM_THRESHOLD_`
is set, neither the server nor the Blood runtime changes the thresholds. So explicit values of
`MALLOC_MMAP_THRESHOLD_` and `MALLOC_TRIM_THRESHOLD_` are kept.

The table gives the resident memory (RSS) of the server and its throughput on a store of 5,000 tasks.
It comes from the session with the larger cost. The server and the clients ran on 8 cores of a
Linux machine, and the server ran 8 workers. Sixteen clients loaded eight pages for 45 s. Each number
is the mean of two rounds.

| setting | RSS under load | RSS 15 s after the load | requests per second |
|---|---|---|---|
| `grest serve`, the 1 MiB setting | 116 MB | 27 MB | 226 |
| `GLIBC_TUNABLES` set, glibc's defaults | 164 MB | 43 MB | 297 |
| an earlier build with the runtime's setting | 362 MB | 355 MB | 324 |
| Rust gest 0.6.0 | 137 MB | 113 MB | 304 |

With 4 clients the 1 MiB setting served 133 requests a second, glibc's defaults 188, and the runtime's
setting 204. The section "Issue 26" of `PORTING.md` gives the reasons and the measurements.

## Read more

- `DEVELOPING.md` says how to build the port, how to run its tests and how to cut a release.
- `AGENTS.md` gives the rules for an agent or a person who works on the port. `HANDOVER.md` gives the
  state of the work, the open issues and the decisions that wait for the owner.
- `port/reports/` holds the reports of the last rounds of work, on speed, memory, the rename and CI.
- `PORTING.md` is the handbook of the port. It covers the toolchain, the package layout, how each part
  of gest maps to Blood, and the traps.
- The section "Addenda" of `PORTING.md` records each known difference from the Rust program and the
  reason for it.
- `port/README.md` describes the inventory of the port. It lists the modules, the tests and the
  specifications.
- `LICENSE` is the MIT licence of gest. `THIRD_PARTY_NOTICES.md` lists the other projects that the port
  translates or copies, with their licences.
