# Handover: the state of the port on 30 December 2026

The port of gest 0.6.0 to Blood is complete and in use, as the binary `grest`. It covers all
commands and the web server. The gate passes on macOS and on Linux, and CI runs it on each
push to `main`.

Twelve follow-up issues are open. One of them, issue 22, can lose data. It loses tags when the web
server and the command line write at the same moment, and Rust gest has the same race. Five decisions wait for the owner.

Read `AGENTS.md` first for the rules of the work and the words that this page uses. This page gives
the state.

## What is done

- **The port.** All 93 commands and the web server, with 2,858 tests. Of these, 1,339 port the
  Rust tests, and 1,519 are extra tests. The gate compares the port's output with 300 recorded
  command outputs of the oracle.
- **Linux.** The port builds and passes the gate on Arch Linux and on Ubuntu 24.04, x86_64.
- **CI.** `.github/workflows/ci.yml` runs the cold gate on Ubuntu and on macOS. It builds the oracle
  from `rahuldave/gest` at commit c684949 and keeps it in a cache.
- **The rename.** The binary is `grest`. `self-update` and the update check of `version` ask the
  releases of `rahuldave/redgwest`, and never the Rust releases.
- **Memory of the web server on Linux.** `grest serve` gives its memory back. The section "Memory of
  the web server on Linux" of `README.md` gives the numbers, and the start line that keeps glibc's
  own settings.

The main commits, newest first, are in the table. Two other commits, `012a6fd` and `d141383`, only
update the tracker.

| Commit | What it did |
|---|---|
| `8fe936c` | Gave the web server's memory back on Linux (issue 26) |
| `637707b` | Made help as fast under the name `grest` as before the rename |
| `446abb1` | Renamed the binary to `grest` (issue 32) |
| `1f2cf2c` | Made five tests hold on small, slow CI runners |
| `39260b1` | Fixed issues 17 to 21, added Linux support and CI, marked the extra tests |
| `63c1216` | The port itself |

## How the port compares with Rust

`port/reports/perf-linux.md` and `port/reports/perf-mac.md` have the full tables. Both runs came after
the memory fix. The Mac was busy during its run. In short:

- **Command line.** On a store of 100 tasks, the port takes 0.86 to 1.12 times the time of Rust,
  apart from Markdown output. On a store of 50,000 tasks it is faster on `task list`, `task show`
  and `search`. It is 5 to 20 times faster on `task list`, 91 to 96 times on `task show` and 33 to
  37 times on `search`.
- **Slower in the port.** Markdown output takes 1.2 to 1.5 times the time of Rust (issue 24). The
  search and kanban pages are slower for one client on a store of 5,000 tasks (issue 25). They take
  1.6 to 1.7 times the time of Rust on macOS, and 2.6 to 2.9 times on Linux. Before the memory fix,
  Linux was at 1.5 to 1.6. The Linux run pinned its programs to 8 cores and the earlier run did not,
  so the two Linux numbers are not a clean comparison. Local-mode commands take up to 1.11 times the
  time of Rust (issue 18). On macOS, `task list --json` takes 1.1 to 1.2 times the time of Rust on
  stores of 5,000 and 50,000 tasks.
- **Memory of the web server.** On Linux, on a store of 5,000 tasks, the port holds 116 MB under load
  and 27 MB 15 s after it. Rust holds 137 MB and 113 MB. The setting that gives the memory back costs
  16 % to 35 % of the throughput when every worker is busy. `port/reports/memory-investigation.md`
  and `port/reports/memory-fix.md` give the cause and the measurements.
- **Size and build.** The binary is about 7 MB, and Rust's is 24 to 30 MB. The port is smaller
  because it uses the system's SQLite and `curl`. A clean build takes about 24 s, and Rust's about
  190 s.

To measure again, run `python3 port/scripts/perf_compare.py oracle/gest-rust ./grest --out DIR` on a
quiet machine. The full run takes about one hour on the Mac.

## Open issues

Each issue is in the GitHub repository `rahuldave/redgwest`. Each one has a task in the tracker with
the same title.

| Issue | What it is | A first step |
|---|---|---|
| 25 | Web search and kanban pages are slower than Rust for one client | Profile the column reads in `store/sqlite.blood`, which check and copy each text value |
| 24 | Markdown output builds all 120 colour styles on each call | Build the styles once in `ui/style.blood` |
| 23 | A build with link-time optimisation was 14 % to 38 % faster on heavy reads | Add `--lto=thin` to `port/scripts/build.sh` and measure |
| 33 | `serve` could use glibc's own settings for about 3 % of its speed, but the Blood runtime gives no way to turn off its own setting. The issue also lists four small follow-ups of the memory test and the trim | Send the report in `port/reports/blood-upstream-report-draft.md`, then change the default |
| 18 | Local-mode web writes take 0.035 s, and Rust's take 0.027 to 0.029 s. The extra reload ping that the title names is fixed | Measure the YAML parser and the SQLite calls of a local-mode write |
| 22 | The web server and the command line can lose tags when both write at once | Rust has the same race. Report it to gest, and copy its fix |
| 27 | An avatar fetch goes on after the client leaves | Cancel the `curl` child when the connection closes |
| 28 | A bad `TOKIO_WORKER_THREADS` value makes Rust exit with 101, and the port runs | Copy Rust's check at the start of every command |
| 30 | With 2 to 4 workers and a clock before 1970, the port resets most connections and Rust does not | Fix the model of small worker pools in `web/server.blood` |
| 29 | The check for empty tests accepts a test whose checks are always true, and two rules of the workers have no test | Make `port/scripts/reconcile_tests.py` reject constant checks |
| 31 | Seven small gaps in the tests | The issue and its comment list each one |
| 34 | Four gaps of the releases: the macOS binary needs macOS 15, an Intel Mac or an arm64 Linux machine gets the wrong archive, the glibc that the Linux binary needs is not measured, and `self-update` needs a public repository. Item 1, the version scheme, is done: see "Port revisions" in `PORTING.md` | Check whether Blood uses `MACOSX_DEPLOYMENT_TARGET` |

Issues 23, 24 and 25 are the speed work that the owner put off until the port was done. Issues 27, 28
and 30 need an unusual setup, such as a wrong clock.

## Decisions that wait for the owner

- **Send the report to the Blood project?** The report is `port/reports/blood-upstream-report.md`, and the owner sends it.
  It asks the runtime to skip its setting of glibc's malloc in a program with a thread pool. Nobody
  has sent it.
- **Make the repository public?** A tag `v0.6.0` or `v0.6.0.N` publishes a release through
  `.github/workflows/release.yml`. The section "Releases" of `DEVELOPING.md` says how. But
  `grest self-update` sends no credentials, so it finds a release only when `rahuldave/redgwest` is
  public. The owner chose the version scheme of issue 34, and it is built. A fix of the port gets the
  next port revision, for example `0.6.0.1`, and the section "Port revisions" of `PORTING.md` gives
  the rules. A release must not hold an asset that starts with `gest-`, nor a second asset with
  `tar.gz` in its name. The section "The binary is grest" of `PORTING.md` gives the reason for the
  first.
- **Report issue 22 to gest?** The recommendation is yes.
- **Add the owner's name and year to `LICENSE`?** It holds the MIT text of gest with its author's
  copyright only.
- **Keep the copyright lines of libyaml in `THIRD_PARTY_NOTICES.md`?** They come from Homebrew's copy
  of the licence, because the Rust crate has none. The recommendation is to keep them.

## Known risks

- **The memory test has a small margin.** `extra::issue26::serve_gives_its_heap_back_after_a_load`
  needs the server to pass 80 MB under load and to fall below 80 MB after. On 4 cores of the Linux
  host, the peak was 154 to 197 MB in 20 runs. If the test fails in CI, raise the load before you move
  the limit.
- **Timing tests on CI.** The first CI run failed five tests that pass on fast machines.
  `port/reports/ci-first-run-fixes.md` tells how each was fixed. A new test of time or of threads can
  fail the same way.
- **The macOS runner probably has System Integrity Protection off.** The first CI run fits that
  cause, but nobody has proved it. CI prints `csrutil status` in its macOS step, so the log of a run
  shows the state. With the protection off, a library that a test loads into `grest` can reach its
  child processes. The clock library removes its own variable for that reason.
- **Blood is pinned.** CI checks the SHA-256 of the installer and of each archive of Blood 0.0.19. A
  new version of Blood needs a new version and new hashes in `.github/workflows/ci.yml`.
- **Paths in the reports.** Some files in `port/reports/` name a path that starts with `<scratchpad>`.
  That directory was temporary and is gone. `<repo>` stands for the repository. The two reports of
  earlier speed runs that they name, `perf_linux_final.md` and `perf_mac_final/perf.md`, are not in
  the repository.

## What is not in git

- **The oracle**, `oracle/gest-rust`. Build it as `DEVELOPING.md` says.
- **The Blood stores**, `.blood/` in the root and in `tests/integration`.
- **The Linux working copy**, `~/Projects/redgwest-linux` on `revenant`. Its oracle was built from
  `~/Projects/gest-oracle-src` into `~/Projects/gest-oracle-target`.
- **Old output of speed runs** on `revenant`, `~/perf_out` and `~/perf_run.log`. You can delete them.

## A new version of gest or of Blood

Nobody has done either yet, so this section is a plan and not a record.

For a new version of gest:

1. Build the new oracle, and set the new commit in `DEVELOPING.md` and in `.github/workflows/ci.yml`.
2. Run the scripts that `port/README.md` names to make the inventory again. Compare `port/tests.tsv`
   with the old one to find the new and the changed tests.
3. Record the golden outputs again on each system. On macOS the command is
   `port/scripts/golden.sh oracle/gest-rust port/golden/rust --oracle`. On Linux the directory is
   `port/golden/rust-linux`.
4. Run the gate. Each failure names a place where the port must follow the new behaviour.

For a new version of Blood, install it, run the cold gate, and read the section "Traps" of
`PORTING.md` again. Then set the new version and the new hashes in the CI file.
