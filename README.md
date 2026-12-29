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

## Read more

- `PORTING.md` is the handbook of the port. It covers the toolchain, the package layout, how each part
  of gest maps to Blood, and the traps.
- The section "Addenda" of `PORTING.md` records each known difference from the Rust program and the
  reason for it.
- `port/README.md` describes the inventory of the port. It lists the modules, the tests and the
  specifications.
- `LICENSE` is the MIT licence of gest. `THIRD_PARTY_NOTICES.md` lists the other projects that the port
  translates or copies, with their licences.
