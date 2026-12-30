# The help of `grest` starts as fast as before the rename

## Summary

`--help`, `-h`, `help <cmd>` and a run with no arguments are again as fast under the name `grest` as
they were under `gest` before the rename. On revenant `--help` takes 1.41 ms, against 1.99 ms for the
current binary and 1.43 ms for the binary before the rename. The output did not change by one byte in
10,640 cases on each machine. Both cold gates pass.

## Terms

- **The current binary** is the tree at `<repo>` as it was today, with its
  uncommitted work, built in the private copy.
- **The fixed binary** is that tree with this change.
- **The binary before the rename** is commit 012a6fd. Its binary is named `gest`.
- **A tree build** is one call of `tree()` or `tree_for(bin)` in `cli.blood`. It builds the whole clap
  command tree.

## The cause

The cause is the two tree builds in `help_text_for`, as the earlier report guessed. revenant has no
profiler, so I tested the cause with a build. The build returned the stored help text at once for every
name, so it skipped the two tree builds and nothing else. Its output is wrong for names other than
`gest`, so it served only for the timing. On core 3 of revenant, 200 runs each, medians in ms:

| binary | `--help` | no arguments |
|---|---|---|
| before the rename, as `gest` | 1.420 | 2.207 |
| current, as `gest` | 1.410 | 2.778 |
| current, as `grest` | 1.982 | 2.792 |
| the test build, as `grest` | 1.407 | 2.192 |

The test build took back the whole 0.58 ms of `--help` and the whole 0.6 ms of the run with no
arguments.

## The change

`build_for` in `cli/build.blood` gives the root the usage name `bin`. Each subcommand gets the usage
name of its parent, then the required arguments of its parent, then its own name. Only the root's part
depends on the program name. So a usage name for the name `b` is `b` followed by the rest of the usage
name for `gest`.

`help_text_for` now uses this rule and builds no tree:

- With a program name `b`, it replaces the first `Usage: gest` of the stored text with `Usage: b`.
  In styled text, the match also holds the styles before the name.
- With no program name, at the root, the name is the root's own name, `grest`.
- With no program name, below the root, it still builds the trees as before. This happens only when
  `argv[0]` has no file name, for example `/`.

The old code is now the function `usage_renamed`. It takes the two built trees. The slow case above
calls it, and so does the new test.

The files changed, copied back to `<repo>`:

- `cli.blood`: `help_text_for` and the new `usage_renamed`.
- `cli/app.blood`: the constant `ROOT_NAME`, `"grest"`, which `root()` now uses.
- `cli_tests.blood`: the test "extra::cli::the quick usage rename agrees with the trees for every
  capture".

The change adds no stored text, so the pins of `rename_selftest.py` did not change. The self-test
passes, with 3,139 cases.

## The new test

The test compares the new `help_text_for` with `usage_renamed` and both trees. It runs every one of the
93 commands, short and long help, plain and styled, and the root with and without the banner. The 11 names are none, `grest`, `gest`, `gx`, an empty name, `a b`, `$x`, `gest-rust`, `grestgest`,
`Usage: gest` and `grést`. It also checks that each plain text names the program on its usage line. So
a text that neither function renames fails too. The test makes 4,136 comparisons.

The test takes about 8 s in the dev build. With the root's name changed to `gres` in the new code, the
test failed.

## Same output

`help_matrix.py` ran the current and the fixed binary in a temp HOME, XDG directories and TMPDIR, and
compared stdout, stderr and the exit code. The matrix is 14 names × 380 forms × 2 colour settings,
which is 10,640 cases:

- **Names** (`argv[0]`): `grest`, `gest`, `gx`, `/usr/local/bin/grest`, `./grest`, `/`, the empty
  name, `..`, `a b`, the bytes `\xff\xfe` (not UTF-8), `grést`, `Usage: gest`, `gest-rust` and
  `grest/`.
- **Forms**: no arguments, `--no-color`, `-v`, `help`, `help help`, `--help extra`, `task`,
  `iteration`, `project help attach` and `task help help`. Each of the 93 commands in `port/cli-help`
  runs as `<cmd> --help` and `<cmd> -h`, and below the root also as `help <cmd>` and
  `<parent> help <last>`.
- **Colour**: off with `NO_COLOR=1`, on with `CLICOLOR_FORCE=1`.

On the Mac and on revenant, 0 cases differ.

## Timings on revenant

Each binary ran 500 times for each command on core 3, in blocks of 50 that alternated between the
binaries. Each binary was named as its program is meant to be run. Medians in ms, with p10 and p90:

| command | before the rename, as `gest` | current, as `grest` | fixed, as `grest` | Rust oracle, as `gest` |
|---|---|---|---|---|
| `--help` | 1.431 (1.414–1.470) | 1.990 (1.964–2.030) | 1.411 (1.390–1.456) | 1.574 (1.541–1.647) |
| `task --help` | 1.494 (1.476–1.537) | 2.003 (1.981–2.040) | 1.478 (1.459–1.525) | 1.611 (1.573–1.696) |
| `help task` | 1.734 (1.713–1.780) | 2.241 (2.216–2.297) | 1.716 (1.692–1.767) | 1.846 (1.804–1.935) |
| no arguments | 2.218 (2.193–2.278) | 2.807 (2.773–2.876) | 2.206 (2.176–2.266) | 2.595 (2.541–2.717) |
| `--version` | 1.526 (1.505–1.575) | 1.511 (1.489–1.566) | 1.496 (1.472–1.553) | 1.595 (1.556–1.676) |

The fixed binary is as fast as the binary before the rename, and faster than Rust, in every row.

## Gates

Both cold gates pass all 16 steps, on the Mac and on revenant (`gate.sh`, run under `taskset -c 0-7` on
revenant), in the private copies.

The first gate on revenant failed at `blood lint`. The new test copied values inside its loops
(`clone_in_loop`). I moved the copies out of the loops and ran both gates again from the start. Only the
test changed, so the binaries, the timings and the output matrix stayed valid.

## Not done

- No adversarial review ran, because nothing was committed. The global rules ask for one before the
  commit.
- The timing ran only on revenant. The Mac was not timed.
- I did not run `blood check` in `<repo>` after the copy back, so its own
  store is not synced. The three files there are byte for byte the files that passed both gates.

## Cleanup

The private copies, the binaries and the gate logs are deleted on both machines. These files stay:

- this report
- `<scratchpad>/l11_help.diff`, the diff of the three files
- `<scratchpad>/wph_tools/help_matrix.py`, the matrix script
