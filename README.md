# gest in Blood

This repository is a port of gest 0.6.0 from Rust to the Blood language. gest is a command line issue
tracker with a web dashboard. The port behaves like the Rust program. It prints the same bytes, writes
the same database rows and `.gest/` files, and serves the same web URLs. The Rust source is
https://github.com/rahuldave/gest, at commit c684949.

The port passes its tests on macOS on Apple Silicon and on Linux x86_64 (Arch Linux and Ubuntu 24.04).

## What you need

- **Blood 0.0.19.** Install it with the installer of https://github.com/anomalyco/blood, and put
  `~/.blood/bin` on your `PATH`. Run `blood --version` and make sure that it prints `blood 0.0.19`.
- **Tools for the build and the tests.** The tests require `python3`, `node`, `sqlite3`, `git`, `curl`,
  `just`, `uv` and `clang` (the Xcode Command Line Tools). One script test runs `uv run --with pyyaml==6.0.2`, which can
  download pyyaml from PyPI.
- **macOS tools.** Some tests use `sandbox-exec`, `script`, `hdiutil` and `lsof`.
- **Rust 1.95.0 with `cargo`.** Only the build of the oracle needs it.

## Build

Run the build script from the repository root:

```sh
port/scripts/build.sh
```

It writes the binary `./grest`.

The port's binary is named `grest`, so that it does not take the place of the Rust `gest`. The
port prints `grest` where Rust prints its own name, and `self-update` installs the releases of
rahuldave/redgwest. The data stays the same. The port still uses the `.gest/` directory, `gest.db`,
the `GEST_*` variables and the same web pages. The section "The binary is grest" of `PORTING.md`
lists each change.

## Get the oracle

The **oracle** is the Rust gest 0.6.0 binary at `oracle/gest-rust`. The differential tests run it next
to the port and compare the results. The oracle names itself `gest`, so the tests map its output to
the name `grest` with the table `port/rename.tsv` before they compare. The oracle is not in the
repository, so build it once:

```sh
git clone https://github.com/rahuldave/gest ../gest
git -C ../gest checkout c684949
CARGO_TARGET_DIR="$PWD/oracle/target" cargo +1.95.0 build --release --locked --manifest-path ../gest/Cargo.toml
cp oracle/target/release/gest oracle/gest-rust
```

The scripts in `port/scripts/` look for the gest source at `../gest`. Set `GEST_SRC` to use another path.

A Rust panic message names the source path of the machine that built the binary.
`port/scripts/build.sh` reads that path from the oracle, so the port prints the same panic
messages as an oracle that you build. The addendum "Final review fixes" of `PORTING.md` explains
this.
## Run the gate

The **gate** runs every check of the port in order. It builds the port, runs both test suites, the type
checks and the lints, reconciles the 1339 Rust tests, and compares the golden outputs. Run it from the repository
root:

```sh
bash port/scripts/gate.sh
```

Each step prints one line, `PASS` or `FAIL`. The gate exits 0 only when every step passes.

The gate builds and tests from an empty Blood store, so an old incremental result cannot hide a
failure. It deletes that store when it ends. The last line names the mode, `cold build`. For a
faster run while you develop, keep the packages' own stores with `GATE_INCREMENTAL=1`:

```sh
GATE_INCREMENTAL=1 bash port/scripts/gate.sh
```

Each test name shows whether the test ports a Rust test. A ported test holds the id of its Rust
test from `port/tests.tsv`, and every other test starts with `extra::`. The `reconcile` step fails on
a test with neither mark. The section "Test names: ported or extra" of `PORTING.md` gives the rule.

If you do not have the oracle, set `GEST_SKIP_ORACLE=1`:

```sh
GEST_SKIP_ORACLE=1 bash port/scripts/gate.sh
```

The tests that compare the port with the oracle then skip, and the gate prints
`SKIP golden_selftest`. The ported Rust tests still run. They include two JavaScript tests, which
need `node` and never skip. Without the oracle and without `GEST_SKIP_ORACLE=1`, each differential test fails, and its
message names the missing oracle.

## Memory of the web server on Linux

On Linux, `grest serve` sets two options of glibc's malloc before it starts its worker threads.
It sets the mmap threshold and the trim threshold to 1 MiB. The **mmap threshold** is the size from
which a block gets its own memory mapping, and the **trim threshold** is the free memory that each
malloc arena may keep. The server also gives its free heap memory back when no request is in flight,
at most once a second. The other commands keep the setting of the Blood runtime, which is 32 MiB and
64 MiB. On macOS the server only gives its free heap memory back.

The setting costs throughput. Under a load that keeps all workers busy, the server answers about 30 %
fewer requests than with the runtime's setting. The cost depends on the page. The search page and
`POST note` lose about 40 %, and a task page loses nothing.
A later session measured a smaller cost under the same load, 16 % to 19 %, so the cost varies from 16 % to 35 %.

The setting suits a server that is idle most of the time. With a burst of requests of 5 s every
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
The machine had 8 cores and the server ran 8 workers. Sixteen clients loaded eight pages for 45 s. Each
number is the mean of two rounds.

| setting | RSS under load | RSS 15 s after the load | requests per second |
|---|---|---|---|
| default, 1 MiB thresholds | 116 MB | 27 MB | 226 |
| `GLIBC_TUNABLES` set, glibc's defaults | 164 MB | 43 MB | 297 |
| before this change, the runtime's setting | 362 MB | 355 MB | 324 |
| Rust gest 0.6.0 | 137 MB | 113 MB | 304 |

With 4 clients the default served 133 requests a second, glibc's defaults 188, and the runtime's
setting 204. PORTING.md, in the section "Issue 26", gives the reasons and the measurements.

## Releases

A release is a GitHub release of rahuldave/redgwest. `grest self-update` installs one, and
`grest version` tells the user about a newer one. The version of a release is the gest version,
0.6.0, and a port revision. The port revision is a fourth number for fixes of the port, for example
`0.6.0.1`. Revision 0 has no fourth number. The section "Port revisions" of `PORTING.md` gives the
rules.

To cut a release, do these steps:

1. Make sure that the CI run of the commit passed. The release workflow does not run the gate.
2. Choose the next tag. It is `v0.6.0` for revision 0, and `v0.6.0.N` for revision N, where N is
   one more than the last revision and has no leading zero.
3. Tag the commit and push the tag, for example `git tag v0.6.0.1 && git push origin v0.6.0.1`.

The tag starts `.github/workflows/release.yml`. The workflow refuses a tag of another shape, and a
tag whose gest version is not the version of the source. It builds `grest` on Linux and on macOS
with the revision of the tag in `GREST_PORT_REVISION`. Then it checks that `grest --version`
reports the version of the tag. Last, it publishes the release with the two archives
`grest-<target>.tar.gz` and their checksum files.

`self-update` finds a release only when these conditions hold:

- The repository is public, because `self-update` sends no credentials.
- The release is newer than the running binary. The order is by the gest version first, and then
  by the revision.
- The release has an archive whose name holds the target, for example
  `grest-aarch64-apple-darwin.tar.gz`, with one entry `grest`. No other asset may have `tar.gz` in
  its name, and no asset may start with `gest-`.

## Read more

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
