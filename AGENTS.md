# Instructions for agents

This repository is a port of gest 0.6.0 from Rust to the Blood language. gest is a command line issue
tracker with a web dashboard. The port's binary is `grest`. The port is complete, and it passes its
gate on macOS and on Linux. The work that remains is maintenance. It covers the open issues, speed, and
new versions of gest or of Blood.

Read `HANDOVER.md` next. It gives the state of the work, the open issues and the decisions that wait
for the owner.

## Words this page uses

- **The owner** is the person who owns this repository and the two machines that the section
  "Machines" describes.
- **The port** is the Blood code in this repository, and its binary `./grest`.
- **The oracle** is the Rust gest 0.6.0 binary at `oracle/gest-rust`. The tests run it next to the port
  and compare the results. It is not in git. The section "Get the oracle" of `DEVELOPING.md` says how to
  build it.
- **The gate** is `port/scripts/gate.sh`. It runs every check of the port in order.
- **A ported test** is a Blood test that ports one of the 1,339 Rust tests. **An extra test** is any
  other test.
- **A store** is the build cache of Blood, the directory `.blood/` of a package. The root of this
  repository is one package, and `tests/integration` is another.
- **The tracker** is the gest project in `.gest/` of this repository. It holds the tasks of the port.
- **The Linux host** is the owner's Linux machine, `revenant`. The section "Machines" below describes it.

## The contract of the port

The port behaves like the Rust program. It prints the same bytes, writes the same database rows and
`.gest/` files, and serves the same web URLs. So follow these rules:

- **Copy Rust's behaviour, its quirks and its bugs too.** If the port and the oracle differ, the port
  is wrong. The one exception is a difference that `PORTING.md` records as deliberate.
- **Record each deliberate difference in `PORTING.md`**, with the reason.
- **Do not change the data.** The `.gest/` directory, `gest.db`, the `GEST_*` variables, the config
  and data directories, the web URLs and the version number 0.6.0 stay as in Rust.
- **Print `grest` only where Rust prints its own program name.** The section "The binary is grest" of
  `PORTING.md` lists each place. The tests map the oracle's output to the new name with the table
  `port/rename.tsv`. The table is frozen, and `port/scripts/rename_selftest.py` fails on any change
  to it.

## Where things are

| Path | What it holds |
|---|---|
| `README.md` | For users: how to install `grest` and how to use it |
| `DEVELOPING.md` | How to install Blood, build the port, build the oracle, run the gate and cut a release |
| `PORTING.md` | The handbook: Blood conventions, how each Rust library was replaced, test rules, traps, and an addendum for each round of work with its deviations |
| `HANDOVER.md` | The state of the work and the open items |
| `port/README.md` | The inventory of gest: modules, tests, command line, web routes, storage |
| `port/tests.tsv` | One row for each of the 1,339 Rust tests |
| `port/golden/rust`, `port/golden/rust-linux` | 300 recorded command outputs of the oracle, for macOS and for Linux |
| `port/scripts/` | The gate, the build, and the scripts that compare the port with the oracle |
| `port/reports/` | Reports of the last rounds: speed, memory, the rename, the first CI run |
| `tests/integration/` | A nested Blood package of tests that run the binary |
| `c/` | C code for SQLite and system calls |
| `.github/workflows/ci.yml` | CI: the gate on Ubuntu and on macOS |

The Blood source is in the root package. `cli/` holds the commands, `store/` the database and the sync
files, `web/` the server, `ui/` the terminal output and `config/` the settings. A file `x_tests.blood`
holds the unit tests of `x.blood`.

## Blood

Blood is a young language, and the version here is 0.0.19. You probably do not know it, so look things
up before you write code.

- Run `blood guide` for the syntax and the laws of the language.
- Run `blood guide std` for the typed signatures of the standard library.
- Run `blood guide list` for all topics.
- Read the sections "Rust to Blood" and "Traps" of `PORTING.md`. Each trap there happened to an
  earlier agent, and the table gives its fix.

Put `~/.blood/bin` on your `PATH`. Run `blood check` and `blood test` after edits.

## Build and test

Run each command from the repository root. In a new copy of the tree, first run `blood pkg fetch`. It
fetches the Blood packages that the port uses.

```sh
port/scripts/build.sh                          # writes ./grest
GATE_INCREMENTAL=1 bash port/scripts/gate.sh   # fast, while you develop
bash port/scripts/gate.sh                      # cold, before you hand work back
```

The gate prints one line for each step, `PASS` or `FAIL` with the path of a log. It exits 0 only when
every step passes. In its cold mode it builds from an empty store and deletes that store at the end.
So an old cached result cannot hide a failure. Its incremental mode uses the stores of the packages.

On the Mac, the incremental gate took about 11 minutes in a new copy of the tree. The gate keeps its
logs in the directory that its last line names. Delete that directory when you no longer need it.

- **While you develop**, use one store and build incrementally. A check after an edit of one file
  takes less than a second.
- **For a check that must be independent**, such as the last check before a commit or a review, use
  the cold gate.
- **To run the tests of one file**, give the file to `blood test`, for example
  `BLOOD_NO_VERDICT_CACHE=1 blood test store.blood`. Run it in the root package, or in
  `tests/integration` after you build `./grest`. `-k TEXT` selects tests by name. Blood keeps the
  result of each test and skips a test whose code did not change. `BLOOD_NO_VERDICT_CACHE=1` turns
  that off.

## Test rules

- **Name each new test.** A ported test holds the id of its Rust test from `port/tests.tsv`. Every
  other test starts with `extra::`, for example `extra::issue26::serve_gives_its_heap_back_after_a_load`.
  The `reconcile` step of the gate fails on a test with neither mark.
- **Give each test real checks.** The `reconcile` step also fails on a test that asserts nothing.
- **Compare with the oracle, not with your reading of the Rust source.** Run both binaries on the same
  input. Map the oracle's output, and only the oracle's, with the helpers that read `port/rename.tsv`.
  They are `oracle_named` in `testing.blood` and in `tests/integration/support.blood`, and
  `port/scripts/rename.py` for the scripts.
- **Do not weaken a test to make it pass.** If a test fails only on a slow machine, first find out
  what the oracle does on that machine.
- **Show that a new test catches its bug.** Put the bug in a private copy and run the test. A reviewer
  will do the same.
- **Make a test hold on a small machine.** The CI runners have 3 or 4 cores and are slow. On the Linux
  host, `taskset -c 0-3` or `taskset -c 0-1` imitates them.

## Safety rules

The owner uses gest for real work on these machines. A mistake here can damage that work.

- **Do not run a test binary against real gest data.** Give every run of `./grest` or of the oracle a
  temporary `HOME`, `XDG_*`, `GEST_*` and `TMPDIR`. Run it from a directory outside this repository,
  because gest looks for `.gest/` from its current directory upward. `port/scripts/golden.sh` shows
  how.
- **Do not touch the real data.** On macOS it is in `~/Library/Application Support/gest`. On Linux it
  is in `~/.local/share/gest` and `~/.config/gest`. The `.gest/` of this repository is real data too.
  The gate records these places before and after its run, and its last step fails if one of them
  changed.
- **Do not replace or shadow the `gest` on the `PATH`.** It is the owner's Rust install.
- **Do not send a request to an outside host from a test.** `grest version` and `grest self-update`
  ask GitHub. The tests use local servers in their place, and proxy variables that block the network.
- **Run `self-update` only on a copy of the binary that you can lose.**
- **Do not change the system clock, and do not use `sudo`.** The clock tests load a small library
  that changes the time for one process.
- **Stop only your own processes, by their process id.** Do not use a broad `pkill`.
- **Do not edit the gest source checkout** that `GEST_SRC` or `../gest` names. It is for reading.
- **Keep the owner's name, email and paths out of requests to outside services.**

## The tracker and GitHub

Each task of this project is in the tracker. Each top-level task is also an issue in the GitHub
repository `rahuldave/redgwest`, with the same title.

- **To add work**, open the issue with `gh issue create`. Then, from the repository root, run
  `gest task create "<title>" -d "See GitHub issue <n>." -m github.issue=<n>`, where `<n>` is the
  issue number.
- **To finish work**, write `Closes #<n>` in the commit message and run `gest task complete <id>`.
  `<id>` is the task id, or its first letters, that `gest task list` shows.
- **Use the owner's `gest` for the tracker**, from the repository root. It is the one case where a
  gest binary runs on the live `.gest/` directory.
- **Commit the files that gest writes under `.gest/`.** The database `.gest/gest.db` is not in git.

## Before each commit

1. Run the cold gate on macOS and on Linux. `port/scripts/sync_linux.sh` copies the tree to the Linux
   host, to `~/Projects/redgwest-linux`. Then run the gate there, for example with
   `ssh revenant 'cd Projects/redgwest-linux && bash port/scripts/gate.sh'`.
2. Give the change to a reviewer that did not write it, a subagent on the strongest model. Ask it to
   break the change, and give it the code but not your conclusion. Ask it to put bugs in a private
   copy and to see which tests still pass.
3. Fix each finding that can lose data or break a documented behaviour, and add a test. Record each
   other finding as an issue.
4. Review again after the fixes. If the number of findings does not fall, stop and redesign the part
   that gives them. Stop after five rounds in any case, and take the open list to the owner.
5. Push, and watch the CI run. CI runs the gate on Ubuntu and on macOS for each push to `main` and
   for each pull request to `main`.

## Several agents at once

- **Give each agent its own copy of the tree.** A syntax error in one file stops `blood test` for
  every agent that shares the tree. Copy the tree without `.git` and `.blood`, copy `oracle/gest-rust`,
  and run `blood pkg fetch`.
- **Let only one agent write to git.** The other agents hand back a list of the files that they
  changed.
- **Delete each private copy when its work ends**, with its store and its binaries. A store takes 0.6
  to 3 GB, and many copies once filled the disk.
- **Pin runs that measure time to their own cores** when two agents share the Linux host.

## Machines

- **The Mac** is the owner's machine, Apple Silicon. It is often busy, so its timings are noisy.
- **The Linux host** is `revenant`, x86_64 with 16 cores, reached with `ssh revenant`. The working copy
  is `~/Projects/redgwest-linux`, with its own oracle at `oracle/gest-rust`. Use it for timing and
  for memory measurements.

## How the owner wants reports

- Be short. Give the answer first.
- End each report of work with four lines, in this order:
  - **Done**, and how you checked it.
  - **Not done**.
  - **Issues**: each problem, listed the moment you find it.
  - **For you**: what the owner must decide.
- Tell the owner when a milestone lands. Ask a question only when the work cannot go on without the
  answer.
- Write Markdown for people in plain English. Use short sentences and one term for one thing, and
  define each technical term.
