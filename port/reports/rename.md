# The port's binary is now grest

The port's binary is now `./grest`. The port says `grest` wherever the Rust program prints its own
name as the name of a program. `self-update` and the update check of `version` now ask
rahuldave/redgwest, not rahuldave/gest. Data, settings, web content and the version number stay
`gest`. Every comparison with the oracle maps the oracle's output through one table,
`port/rename.tsv`. A self-test in the gate checks that the table cannot hide a real difference.

## Proof

- **Gate on macOS.** `bash port/scripts/gate.sh` passed all 16 steps, with a cold build, in
  the private copy. The unit suite passed 2,353 of 2,353 tests and the integration suite 485 of 485, with
  0 skipped.
- **Gate on Linux.** The gate passed all 16 steps on revenant, on cores 0-7, with the same counts.
- **Reconcile:** `all tests: 2838 compiled, 1339 ported, 1499 extra, 0 unmarked, 0 mislabelled,
  0 multi-id, 0 unmatched`.
- **Self-test:** `rename_selftest.py` passed 2,253 cases. It failed on each of nine bad tables (see
  "The mapping").
- **Self-update:** `self_update_check.py ./grest` passed all 23 scenarios, the four new ones among
  them.
- **Markdown:** `check.py` finds no new hard finding. README.md has 0 hard. PORTING.md has the same
  3 hard findings as before, all in older sections.

The first Linux gate failed one step, `reconcile`. The self-update test of `rename_tests.blood`
had its checks only in a helper, so reconcile called it hollow. The test now checks the output
itself, and both gates were then run again from the start.

## Inventory

Each row is one place where the Rust program prints or uses the word `gest`, with the Rust source.
"Changed" means that the port now says `grest` there.

| Place | Rust source | Port | Why |
|---|---|---|---|
| clap root name | `src/cli.rs:32` `name = "gest"` | changed, `cmd("grest")` in `cli/app.blood` | The name of the program. It shows in the root usage line of the long help printed with no subcommand (`src/cli.rs:90`), and at the root when `argv[0]` has no file name. Round 2 fixed the first. |
| Usage lines of help and errors | clap, from `argv[0]` | follows `argv[0]`, so `./grest` prints `Usage: grest` | The same as clap. No code change. The tests run the oracle as `grest` too. |
| `'gest task' requires a subcommand` | clap, from `argv[0]` | follows `argv[0]` | The same as clap. |
| version line | `src/cli/commands/version.rs:74` | changed, `grest 0.6.0 (rahuldave)` | The program's name. |
| `-V` help | `src/cli.rs:45` "`gest version` also checks for updates" | changed | A command for the user to run. |
| `project attach` help | `src/cli/commands/project/attach.rs:15` "(see `gest project list --json`)" | changed | A command for the user to run. |
| not a project | `src/cli.rs:165` "not a gest project (run `gest init` to initialize)" | the command changed, "not a gest project" kept | The first `gest` names the product and its `.gest` data. The second is a command. |
| undo hint | `src/cli/commands/purge.rs:217`, `summary.rs:281` "Run `gest undo` to restore." | changed | A command. |
| unarchive hint | `src/cli/commands/project/unarchive.rs:59` "run `gest project attach …`" | changed | A command. |
| update notice | `src/ui/components/molecules/update_notice.rs:45` "gest self-update" | changed | A command. |
| completions | `src/cli/commands/generate/completions.rs:32` `generate(…, "gest", …)` | changed in every shell (function names, `complete -c`, `#compdef` and so on) | The name of the command that the script completes. |
| man page | `src/cli/commands/generate/man_pages.rs:40` `gest.1`, clap_mangen `.TH gest`, `\fBgest\fR`, `gest\-task(1)` | changed, file `grest.1` | The page of the program `grest`. |
| self-update repository | `src/cli/commands/self_update.rs:34-36`, `version.rs:39-40` `repo_name("gest")` | changed to `redgwest` | The task's rule 3. |
| self-update bin name | `self_update.rs:36` `bin_name("gest")`: the archive entry, "\ngest release status:", the archive error | changed to `grest` | The port's release holds `grest`. |
| self-update messages | `self_update.rs:71,76` "updated gest", "gest is already up to date" | changed | Messages about the program. |
| asset name | chosen by target and `.tar.gz` in self_update 1.3.3 | `grest-<target>.tar.gz` by convention | The match is by target, so only the release's naming changes. |
| User-Agent | self_update `self-update/1.3.3` | kept | It holds no program name. |
| about and long help | "Initialize gest for the current directory", "gest stores it", "Gest provides", "Import data from a previous gest version" | kept | Product prose. |
| banner | the ASCII art GEST | kept | Product art. |
| docs and changelog URL | `https://rahuldave.com/gest/` | kept | A web address. |
| init output | "gest dir  .gest/" | kept | Names the `.gest` directory. |
| serve | "starting gest dashboard", web titles, nav brand, `gest_csrf`, `gest-avatar-cache` | kept | Web content and URLs. |
| web sync message | "gest could not write …; … next gest command" | kept | Web content. |
| remote database | "not supported in this build of gest" | kept | Product prose. |
| undo of an old format | "because gest recorded it in an older format" | kept | Product prose. |
| directories | `.gest/`, `gest.db`, `.gest.toml`, `gest.toml`, `~/.config/gest`, data, state and cache `gest`, `migrate`'s v0.4 path | kept | The task's rule 4. |
| environment | `GEST_*` | kept | The task's rule 4. |
| SQL | `SAVEPOINT gest_undo` | kept | Internal, and in trace logs. |
| release scripts | `release/` (install.sh, Justfile) | kept | They build and install the Rust gest, and ported tests check them. |
| modules | `gest.main`, `c/gest_sqlite.c` | kept | Internal names. |

## The mapping

The table `port/rename.tsv` has 34 rows. Each row is `KIND<TAB>ORACLE<TAB>PORT`, and each row is
one exact text, not the word `gest` alone. The 14 `text` rows apply to every oracle output. The 20
`generated` rows apply only to completion scripts and the man page, where short tokens such as
`_gest` or `gest,` are the program's name. The map applies the text rows, then the generated
rows, in file order, as a plain replace of each text.

The map applies only to the oracle's side. The port's output is never changed. Three copies apply
the table, all from the one file:

- `port/scripts/rename.py` for the Python harnesses (`self_update_check.py`, `cli_fuzz.py`,
  `wp08_diff.py`, `web_serve_diff.py`) and for `golden.sh --oracle`
- `oracle_named` and `oracle_named_bytes` in `tests/integration/support.blood`
- `oracle_named` in `testing.blood`, for the completion tests of the root package

The test `extra::rename::the blood and python maps agree on the oracle's captures` checks that the
Blood and Python copies give the same text on all 102 captures.

**Why the map cannot hide a difference.**

- The tests run the oracle through a link named `grest`. clap then prints `Usage: grest` itself, so
  no usage line is mapped. clap has no `wrap_help` here, so the length of the name moves no column.
  The self-test runs the oracle as `gest` and as `grest` on 10 command lines, plain and coloured. It
  checks that the output differs only in the usage name.
- No row holds a name that stays `gest` (`.gest`, `GEST_`, `gest.db`, config and data paths, web
  content). A port that prints `.grest/`, `GREST_`, `grest.db`, `grest_csrf` or `<title>… grest`
  still differs from the mapped oracle output.
- A row's port text holds no row's oracle text, so the order of the rows does not matter and a
  second pass changes nothing.
- On the oracle's help, completions and man page, every `gest` left after the map is in a kept
  place, for example "Initialize gest for the current directory" or "`.gest/`".
- Paths and temp names are not mapped. No row matches `/gest/`, `.gest`, `gest-` or a temp prefix.
  The one path row is `/gest.1`, the man page file.
- The map changes the self-update URL `api.github.com/repos/rahuldave/gest/releases` and the
  self-update messages as exact texts. The stand-in server answers only `/repos/rahuldave/redgwest`. A request for any
  other repository fails the scenario, so a port that asked upstream would fail.

`port/scripts/rename_selftest.py` checks these points in 2,253 cases and is a step of the gate. To test the
self-test, I changed the table in nine ways. I added a row for `.gest/`, `GEST_`, `Usage: gest`,
`gest dir`, `initialized gest`, a web title, or a bare `gest`. I also deleted the man page row,
and the version row. The self-test failed on each change, and passed on the real table.

## The tests

- **New tests.** `tests/integration/rename_tests.blood` has six tests `extra::rename::…`. They
  check the version line, the help and errors, and the completions and man page. They also check
  the `.gest` directory with the `GEST_*` and `GREST_*` variables, and self-update against the
  stand-in server. The last one checks that the Blood and Python maps agree.
- **New self-update scenarios.** `self_update_check.py` has four new scenarios. With no release
  yet, the server answers 404. Then `self-update` exits 74 with self_update's `NotFoundError` for the
  redgwest URL, and `version` shows no notice. With an empty listing, `version` shows no notice.
  With a newer release, `version` shows "run grest self-update to upgrade". An archive that holds
  only `gest` is refused. Each scenario checks the exact paths that the binary asked for.
- **Ported tests.** They keep their names and ids. Where a test checks the program's name, it now
  checks `BIN_NAME` (`grest`), with the same strength. The checks are of the version line, the undo hint, the
  completions and the man page file name.
- **The replay corpus.** `cli_fuzz.py rename-corpus` first checked that the oracle still prints the
  stored bytes of all 1,734 records. It then stored the mapped output, run as `grest`.
- **Golden records.** `port/golden/rust` and `port/golden/rust-linux` were made again with
  `golden.sh oracle/gest-rust OUT --oracle`. Against the old records, every changed line differs
  only in the name, except the checksums of the completions and the man page, which are now of the
  mapped scripts.

## Files changed

All paths are in <repo>. The copy holds 611 files, of which 607 changed and 4 are new.
No tracked file was renamed or deleted.

- **New:** `port/rename.tsv`, `port/scripts/rename.py`, `port/scripts/rename_selftest.py`,
  `tests/integration/rename_tests.blood`
- **Program:** `cli.blood`, `cli/app.blood`, `cli/help.blood`, `cli/help_styled.blood`,
  `cli/commands/version.blood`, `cli/commands/self_update.blood`, `cli/commands/purge.blood`,
  `cli/commands/project/unarchive.blood`, `cli/commands/generate/man_pages.blood`,
  `cli/commands/generate/captures.blood`, `ui/components/molecules/update_notice.blood`
- **Unit tests:** `testing.blood`, `actions_tests.blood`, `cli_app_tests.blood`, `cli_tests.blood`,
  `cli/commands/version_tests.blood`, `cli/commands/self_update_tests.blood`,
  `cli/commands/generate/completions_tests.blood`, `ui/components/molecules/update_notice_tests.blood`
- **Integration tests:** `tests/integration/support.blood`, `cli_corpus.txt`,
  `cli_framework_tests.blood`, `cli_parity_tests.blood`, `cross_review_tests.blood`,
  `wp09_oracle_tests.blood`, `wp10_oracle_tests.blood`, `wp10_survivors_tests.blood`,
  `commands/wp08_oracle_tests.blood`, `commands/generate_tests.blood`,
  `behavior/global_flags_tests.blood`, `behavior/purging_tests.blood`
- **Scripts:** `port/scripts/build.sh`, `gate.sh`, `golden.sh`, `golden_scenario.sh`,
  `self_update_check.py`, `cli_fuzz.py`, `stub_gate.py`, `wp08_diff.py`, `web_serve_diff.py`,
  `perf_compare.py`, `tag_race_replay.py`
- **Golden records:** the 301 files of `port/golden/rust` and the 301 files of
  `port/golden/rust-linux`. 562 of these changed.
- **Docs and config:** `README.md`, `PORTING.md` (new section "The binary is grest"), `.gitignore`
  (adds `/grest`)

`.github/workflows/ci.yml` needed no change, because it runs `gate.sh`. The old untracked build
output `./gest` in the repository root was left in place. It is ignored by git, and the next build
writes `./grest`.

## Kept as gest, and why

These names fit neither rule clearly, so they stay `gest`:

- "not a gest project" in the error that now says "run `grest init`". It names the product and its
  `.gest` data.
- "gest dir  .gest/" in the output of `init --local`.
- The ASCII banner GEST and "Gest provides" in the long help.
- The release scripts in `release/`, which build and install the Rust gest.
- The names of the self_update_check scenarios `the_first_entry_named_gest_wins` and
  `a_nested_gest_is_not_found`. Their archives now hold `grest`.

## Round 2

The review in `l10_rename_review.md` found five problems. All five are fixed. The work was done in
new private copies, and the changed files were copied into the repository again.

### 1. With no arguments, `grest` printed `Usage: gest`

With no subcommand, Rust prints `Self::command().print_long_help()` (`src/cli.rs:90`). That help
takes clap's command name, not `argv[0]`. Two root usage lines come from the command name. One is
this long help, the other an error at the root when `argv[0]` has no file name. A subcommand's usage line with
such an `argv[0]` starts with the subcommand, in Rust and in the port.

- **Port.** `print_long_help` and `print_long_help_checked` in `cli.blood` now take the root's
  usage name from the command, which is `grest`.
- **Map.** Two rows with the scope `@bare` map the oracle's line, plain and styled. `@bare` is a
  run with no subcommand and without `-h`, `--help`, `-V` or `--version`. There is no broad
  `Usage: gest` row.
- **Records.** The corpus was mapped again with `cli_fuzz.py rename-corpus --before @bare`. It
  first checked every record against the table without the new rows. 14 records changed. `007_no_args`
  changed in `port/golden/rust` and in `port/golden/rust-linux`.
- **Self-test.** `Usage: gest` is gone from `KEPT` and `STAYS`. The `argv0` cases now hold `[]`,
  `--no-color`, `-v` and `--bogus`. At the root, they run the oracle as `/` too.
- **Test.** The new test `extra::rename::with no arguments the long help names grest` checks `[]`,
  `--no-color` and `-v`, plain and styled.
- **Planted bug.** I put back `help_text(["gest"], …)` and built. Four tests failed: the new rename
  test, `cli_parity::no subcommand prints the long help`, the corpus replay and
  `cli_framework::startup_side_effects`. The golden step failed on `007_no_args` too.
- **Docs.** The PORTING.md sentence and the inventory row are corrected.

### 2. The self-test accepted harmful rows

The self-test now pins the number of `gest` in each of 102 captures, before and after the map. It
checks that each row keeps each kept text that it holds, and that each row is needed. A row is
needed when, without it, the map of a capture or of a WITNESS output changes. No row may change
these kept texts:

- every line of `templates/` and of `release/` that holds `gest`
- every string literal of the port's sources that holds `gest`, except the captures
- a KEEP list, which now holds the `previous gest` prose, the x86_64 asset names and the
  repository URL of rahuldave/gest

Each mutation below was added to a copy of the table, or applied to one. The self-test rejected
all 30:

| Mutation | First reason given |
|---|---|
| `gest task list` | pinned count of `gest_task_list.help.txt` |
| `gest artifact show` | pinned count of `gest_artifact_show.help.txt` |
| `gest -- dashboard` | renames the kept text `gest --` |
| `· gest` | renames the kept text `· gest` |
| `gest stores` (man page scope) | pinned count of the man page |
| `previous gest` | renames the kept text `previous gest` |
| `gest serve` | pinned count of `gest_serve.help.txt` |
| `gest version` | pinned count of `gest_version.help.txt`, and the KEEP text "previous gest version" |
| `gest.1` | the title test of the keep step, and the row is not needed |
| `gest-x86_64` | the KEEP asset names |
| `rahuldave/gest` | `release/install.sh`, `release/Cargo.toml` and the KEEP clone URL |
| `.gest/` | renames the kept text `.gest` |
| `Usage: gest` | pinned counts of 100 captures |
| `gest dir` | renames the kept text `gest dir` |
| `initialized gest` | renames the kept text `initialized gest` |
| `<title>tasks -- gest` | renames the kept text `-- gest` |
| a bare `gest` | 442 failures, for example pinned counts |
| `- gest` | 17 template lines and the KEEP title |
| `gest could` | the KEEP text and `web/sync_export.blood` |
| `next gest` | the KEEP text and `web/sync_export.blood` |
| `gest-aarch64` | the KEEP asset name |
| `Initialize gest for` | pinned count of `gest.h.txt` |
| `@bare Usage: gest` | the row is not needed |
| `gest` in the completion scope | a port text then holds an oracle text |
| `gest version` in the `version` scope | pinned count of `gest_version.help.txt` |
| `GEST_` → `GREST_` | not a rename of `gest` |
| the man page row `gest\-` deleted | pinned count of the man page |
| the version row deleted | the reject case for `gest 0.6.0` |
| the plain `@bare` row deleted | pinned count of the root help run with no arguments |
| `updated gest` widened to `*` | the title in the output of `task show` was mapped |

The self-test passes 3,057 cases on the real table.

### 3. Text rows could rewrite user data

Each row now has a scope, the command lines whose output it may change. port/rename.tsv explains
the scopes. For example, `updated gest` applies only to `self-update`, `/gest.1` only to
`generate man-pages`, and the version line only to `-V`, `--version` and `version`. One row keeps
`*`, the long "not a gest project (run `gest init` to initialize)". Every comparison passes the
oracle run's arguments to the map. In `golden.sh`, a `shell` step passes the words after its first
`grest`.

- **Test.** The new test `extra::rename::a task title that holds the map's texts is compared as it
  is` creates the same task in both binaries. Its title holds the short rows' texts. The test
  compares `task show`, `task show --json`, `task list`, `search` and `task update`. When I widened
  `updated gest` to `*`, it failed. With the real table it passes.
- **Self-test.** It checks the same title against four command lines.

### 4. The Blood readers skipped a bad row

`rename_table` in `testing.blood` and in `tests/integration/support.blood` now fails on a bad row,
as `rename.py` does. A bad row has a wrong number of fields, an empty oracle text, a field with a
space at either end, or a bad scope. A path scope must start with a command of gest, so an old
`text` row is refused.

- **Blood test.** `extra::testing::the map's reader refuses a malformed row` gives 11 bad tables
  and one good table.
- **Python check.** The self-test gives the same tables to `rename.py`.
- **Scope test.** `extra::testing::a row of the map applies only in its scope` checks the scopes.

### 5. A release must not carry `gest-` assets

PORTING.md now says so. self_update takes the first asset whose name holds the target. A `gest-`
asset that comes first is downloaded, and the update fails, because its archive holds `gest`.

### Proof of round 2

- **Gate on macOS.** `bash port/scripts/gate.sh` passed all 16 steps with a cold build. The unit
  suite passed 2,355 of 2,355 tests and the integration suite 487 of 487.
- **Gate on Linux.** The gate passed all 16 steps on revenant, on cores 0-7, with the same counts.
- **Reconcile:** `all tests: 2842 compiled, 1339 ported, 1503 extra, 0 unmarked, 0 mislabelled,
  0 multi-id, 0 unmatched`.
- **Self-test:** 3,057 cases pass. All 30 mutations above are rejected.
- **Planted bug.** Four tests and the golden step catch it, as finding 1 shows.
- **Markdown:** `check.py` finds no new hard finding in PORTING.md, the same 3 older ones.

The first gate of round 2 failed `lint_integration` on both machines, with three `clone_in_loop`
warnings in my new code. I removed the copies, and both gates then passed from the start.

The `snapshot_before` step counted 6 live entries on the Mac in round 2, against 158 in round 1.
Something outside this work changed the live gest directories between the rounds. Every run of
mine used temp directories, and `live_unchanged` passed in each gate.

### Files of round 2

30 files changed in round 2 (29 changed, 1 new), in <repo>:

- **New:** `testing_tests.blood`
- **Program:** `cli.blood`
- **Map and scripts:** `port/rename.tsv`, `port/scripts/rename.py`, `rename_selftest.py`,
  `golden.sh`, `golden_scenario.sh`, `cli_fuzz.py`, `self_update_check.py`, `web_serve_diff.py`,
  `wp08_diff.py`
- **Blood tests:** `testing.blood`, `cli/commands/generate/completions_tests.blood`,
  `tests/integration/support.blood`, `rename_tests.blood`, `cli_parity_tests.blood`,
  `cli_framework_tests.blood`, `cross_review_tests.blood`, `wp10_oracle_tests.blood`,
  `wp10_survivors_tests.blood`, `cli_corpus.txt`
- **Golden records:** `007_no_args.txt`, `282_generate_completions_cksum.txt`,
  `284_generate_man.txt` and `index.tsv`, in `port/golden/rust` and in `port/golden/rust-linux`
- **Docs:** `PORTING.md`

The whole change now holds 612 files, of which 607 are changed and 5 are new.

## Round 3

The second review, in `l10_rename_review2.md`, found seven problems. Most of them were in the
guards of the table. So the guard design changed. The table is now frozen, and the port's texts are
pinned as literals apart from it. Findings 5 and 6 are recorded as known gaps and not fixed, as the
coordinator asked.

### The table is frozen (findings 3 and 4)

`rename_selftest.py` holds `FROZEN`, a literal list of the 36 rows, each with its scope, in file
order. The step `frozen` compares the table with it. A deleted, added, edited, re-scoped or moved
row fails, and the message names the row.

The freeze makes two older checks redundant, so they are deleted:

- `WITNESS` and the check that each row is needed. They guarded against a table edit, which
  `frozen` now refuses.
- The title check in `keep()`. It guarded scopes, which `frozen` now pins.

The other checks stay, because they test the frozen rows against the oracle and the sources. The kept
checks are the reader, the rename shape of each row, the pinned counts of the captures, the kept texts,
`reject()` and the `argv0` runs.

### Literal witnesses (finding 4)

The port's `grest` texts are now written out in tests, not taken from the table:

- New test `extra::rename::the port prints each of the map's texts as written out here`. It runs
  the port for the version line, the two help hints and the bare usage line. It also checks the hints of `init`,
  `purge` and `project unarchive`, the man page name and its four rows, and all 22 (shell, text)
  pairs of the completion rows.
- New unit test `extra::rename::self_update_names_grest_in_its_outcome_and_its_repository`. To
  make it possible, the message of `self-update` moved into a new function `outcome` in
  `cli/commands/self_update.blood`. The test checks "updated grest", "grest is already up to date",
  `BIN_NAME` and `REPO_API`.
- `self_update_check.py` no longer imports `rename`. Its expected texts are literals, which cover
  the release status, the archive entry, the two messages, the 404 URL and the update notice.

The row `output  gest.1` has no port witness. It names a man page in an empty directory name, and
clap refuses an empty `OUTPUT_DIR`, in Rust and in the port. So no run prints it. The freeze still
pins the row.

**The coordinated mutation now fails in three places.** The mutation puts `"updated gest"` and
`"gest is already up to date"` back in `self_update.blood` and deletes the two rows:

- `rename_selftest.py` reports `frozen: the table has 34 rows, FROZEN has 36` and names both rows.
- The new unit test fails.
- `self_update_check.py` fails `success_keeps_the_old_mode` ("no success message") and
  `the_listing_says_up_to_date`.

Both files were then restored. The self-test and both scenarios passed again.

### `help` below the root (finding 1)

The scope `@help` now holds for a `help` word at any place in the words, in all three readers
(`rename.py`, `testing.blood`, `tests/integration/support.blood`). The self-test has a new step
`scopes` with `project help attach` and five other cases. `testing_tests.blood` has two new asserts.
The new test `extra::rename::a help word below the root is compared with the oracle` compares
`project help attach`, `help project attach` and `project attach --help`, plain and styled.

### `argv[0]` with no file name (finding 2)

The header of `port/rename.tsv` now names both outputs that use clap's command name. The new test
`extra::rename::with an argv0 that has no file name the usage names grest` runs the port as `/`
with no arguments, `--help`, `-h`, `help` and `nosuch`. Each prints `Usage: grest [OPTIONS]
[COMMAND]`. No existing scope can tell an `argv[0]` of `/` apart, so the oracle is not mapped for it.
PORTING.md lists this under known gaps.

### The other findings

- Finding 7. The unused `VERSION_LINE` in `cli.blood` is deleted. It was already unused before the
  rename.
- Findings 5 and 6. They are listed under "Known gaps" in PORTING.md, and not fixed.
- PORTING.md describes the new guards, with the frozen table and the literal witnesses. `check.py`
  gives the same 3 older hard findings.

### Proof of round 3

**Mutations.** I made 171 one-row edits of `port/rename.tsv`, and the self-test rejected all 171.
Each first failure was a `frozen` message that named the row.

| Kind | Count |
|---|---|
| Widen the scope to `*` | 35 |
| Widen a path scope to its parent | 27 |
| Add the scope `task` | 35 |
| Delete the row | 36 |
| Edit the port text back to `gest` | 36 |
| Swap two rows | 1 |
| Add a row | 1 |

These kinds cover every kind among the reviewer's 51 accepted mutations, for every row. Four of
the reviewer's named cases were also run by hand, and all four are rejected:

- the styled `@bare` row with the scope `@bare,@help`
- `#compdef gest` swapped with `_gest`
- `task` added to the scope of the update notice row
- `project unarchive` widened to `project`

The mutation runs set `GEST_SKIP_ORACLE=1`, because the step `frozen` does not use the oracle.

**Gates.** `bash port/scripts/gate.sh` passed all 16 steps with a cold build, on macOS and on
revenant (cores 0-7). On both machines, the unit suite passed 2,356 of 2,356 tests, and the
integration suite passed 490 of 490. The self-test passed 3,136 cases.

**Reconcile:** `all tests: 2846 compiled, 1339 ported, 1507 extra, 0 unmarked, 0 mislabelled,
0 multi-id, 0 unmatched`. The four new tests are all `extra`.

### Files of round 3

12 files changed in round 3, in <repo>. None is new and none is deleted.

- **Program:** `cli.blood`, `cli/commands/self_update.blood`
- **Map and scripts:** `port/rename.tsv`, `port/scripts/rename.py`, `port/scripts/rename_selftest.py`,
  `port/scripts/self_update_check.py`
- **Tests:** `cli/commands/self_update_tests.blood`, `testing.blood`, `testing_tests.blood`,
  `tests/integration/rename_tests.blood`, `tests/integration/support.blood`
- **Docs:** `PORTING.md`

The whole change still holds 612 files, of which 607 are changed and 5 are new.
