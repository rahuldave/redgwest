#!/usr/bin/env python3
"""Check the program-name map, port/rename.tsv, that every oracle comparison applies.

Usage: port/scripts/rename_selftest.py [ORACLE]

The port's binary is `grest`, Rust's is `gest` (PORTING.md, "The binary is grest"). The map turns
the oracle's output into what the port must print. It must not be able to hide a real
difference, and it must not rename a name that stays `gest`, so this script checks:

  frozen    the table is exactly FROZEN, below: every row with its scope, in order. The rename is
            done once, so the table does not change; an added, deleted, re-scoped, reordered or
            edited row fails here and names the row. Changing the table means changing FROZEN too,
            in the same reviewed change. The port's own texts are pinned apart from the table, as
            literals in tests/integration/rename_tests.blood, cli/commands/self_update_tests.blood
            and port/scripts/self_update_check.py.
  rows      each row only renames (its port text is its oracle text with `gest` made `grest`, or
            `redgwest` in the repository path); a row keeps each kept text it holds (`.gest`,
            `GEST_`, `gest.db`, paths, web content, product prose); and no port text holds an
            oracle text, so one pass is final.
  scopes    the scope of a run: `@help` holds for a `help` word anywhere (`project help attach`).
  captures  on the oracle's captures in port/cli-help, mapped as the output of the command line
            that printed them, the number of `gest` before and after the map is pinned (PINS),
            and every `gest` left is in a kept place (KEPT). The captures were taken as `gest`, so
            their argv[0] usage lines are first made `grest`, as clap prints them for the harnesses
            that run the oracle as `grest`; the root help mapped as a run with no arguments keeps
            its clap-name usage line, which the map must turn into `grest`.
  keep      under every row but those only for `generate` (whatever their scope), these come out
            unchanged: KEEP, every line of the web templates and of release/ that holds `gest`,
            and every string literal that holds `gest` in the port's sources (but the captures).
            The rows only for `generate` apply to nothing but the completion scripts and the man
            page, whose every `gest` the captures check pins
  reject    a port that prints `grest` where `gest` must stay (`.grest/`, `GREST_`, `grest.db`, a
            web title), or `gest` where it must say `grest`, still differs from the mapped output
  argv0     with ORACLE (default oracle/gest-rust): the oracle run as `gest` and as `grest`
            differs only in the program name of usage lines, so the name's length moves no
            column; with no arguments, and at the root with an argv[0] that has no file name, it
            prints clap's command name `gest`, and the map makes the long help's usage line
            `grest`. Without the
            oracle this prints a SKIP line, and fails unless GEST_SKIP_ORACLE=1

It prints one line per failing case, then `ok N cases`, and exits 1 when any case failed.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
import rename  # noqa: E402

failures = []
count = 0


def check(cond, what):
    global count
    count += 1
    if not cond:
        failures.append(what)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


def forward_rows(text, args, rows):
    """`rename.forward` with the table `rows`."""
    saved, rename.ROWS = rename.ROWS, rows
    try:
        return rename.forward(text, args)
    finally:
        rename.ROWS = saved


# Texts that stay `gest` (the task's rule 4 and the kept prose), as they appear in output.
STAYS = [".gest", "GEST_", "gest.db", "gest.toml", "gest/config", "share/gest", "Support/gest", "cache/gest",
         "gest-avatar", "gest_csrf", "<title>", "nav-brand", "term-title", "for the current directory", "stores it",
         "rahuldave.com/gest", "initialized gest", "gest dir", "a gest project", "gest dashboard", "gest could not",
         "gest command", "build of gest", "because gest", "previous gest", "-- gest", "· gest", "gest --"]

def help_args(name):
    """The command line that printed the help capture `name` (`gest_task_create.h.txt`)."""
    key, kind = name.split(".", 1)
    return key.split("_")[1:] + (["-h"] if kind == "h.txt" else ["--help"])


def captures_list():
    """(label, text, arguments, argv0 usage lines) for each capture of the oracle."""
    out = []
    for name in sorted(os.listdir(os.path.join(ROOT, "port", "cli-help"))):
        if name.endswith(".txt"):
            out.append((name, read(f"port/cli-help/{name}"), help_args(name), True))
    for shell in ["bash", "elvish", "fish", "powershell", "zsh"]:
        out.append((f"generate/completions/{shell}.txt", read(f"port/cli-help/generate/completions/{shell}.txt"),
                    ["generate", "completions", shell], False))
    out.append(("generate/man/gest.1", read("port/cli-help/generate/man/gest.1"), ["generate", "man-pages"], False))
    out.append(("gest.help.txt (no arguments)", read("port/cli-help/gest.help.txt"), [], False))
    return out


# The table as the rename left it: (scope, oracle text, port text), in file order.
FROZEN = [
    ('@version', 'gest 0.6.0 (rahuldave)', 'grest 0.6.0 (rahuldave)'),
    ('@help,generate completions,generate man-pages', '`gest version` also checks for updates', '`grest version` also checks for updates'),
    ('@help,generate completions,generate man-pages', '(see `gest project list --json`)', '(see `grest project list --json`)'),
    ('@bare', 'Usage: gest [OPTIONS] [COMMAND]', 'Usage: grest [OPTIONS] [COMMAND]'),
    ('@bare', 'Usage:\x1b[0m \x1b[1mgest\x1b[0m [OPTIONS] [COMMAND]', 'Usage:\x1b[0m \x1b[1mgrest\x1b[0m [OPTIONS] [COMMAND]'),
    ('*', 'not a gest project (run `gest init` to initialize)', 'not a gest project (run `grest init` to initialize)'),
    ('purge', 'Run `gest undo` to restore.', 'Run `grest undo` to restore.'),
    ('project unarchive', 'run `gest project attach', 'run `grest project attach'),
    ('version', 'run gest self-update to upgrade', 'run grest self-update to upgrade'),
    ('self-update', 'gest release status:', 'grest release status:'),
    ('self-update', 'the required path in the archive: "gest"', 'the required path in the archive: "grest"'),
    ('self-update', 'updated gest', 'updated grest'),
    ('self-update', 'gest is already up to date', 'grest is already up to date'),
    ('self-update,version', 'api.github.com/repos/rahuldave/gest/releases', 'api.github.com/repos/rahuldave/redgwest/releases'),
    ('generate man-pages', '/gest.1', '/grest.1'),
    ('generate man-pages', 'output  gest.1', 'output  grest.1'),
    ('generate completions', 'compdef _gest gest', 'compdef _grest grest'),
    ('generate completions', '#compdef gest', '#compdef grest'),
    ('generate completions', '_gest', '_grest'),
    ('generate completions', 'cmd="gest', 'cmd="grest'),
    ('generate completions', 'gest__', 'grest__'),
    ('generate completions', 'gest,', 'grest,'),
    ('generate completions', 'gest)', 'grest)'),
    ('generate completions', '-o default gest', '-o default grest'),
    ('generate completions', 'complete -c gest -n', 'complete -c grest -n'),
    ('generate completions', 'arg-completer[gest]', 'arg-completer[grest]'),
    ('generate completions', "'gest'", "'grest'"),
    ('generate completions', "'gest;", "'grest;"),
    ('generate completions', "-t commands 'gest", "-t commands 'grest"),
    ('generate completions', ':gest-', ':grest-'),
    ('generate completions', '->gest"', '->grest"'),
    ('generate completions', '\\`gest version\\`', '\\`grest version\\`'),
    ('generate man-pages', '.TH gest 1  "gest "', '.TH grest 1  "grest "'),
    ('generate man-pages', 'gest \\- Manage', 'grest \\- Manage'),
    ('generate man-pages', '\\fBgest\\fR', '\\fBgrest\\fR'),
    ('generate man-pages', 'gest\\-', 'grest\\-'),
]


def frozen():
    table = list(rename.ROWS)
    check(len(table) == len(FROZEN), f"frozen: the table has {len(table)} rows, FROZEN has {len(FROZEN)}")
    for row in FROZEN:
        check(row in table, f"frozen: the row {row!r} was deleted or edited")
    for row in table:
        check(row in FROZEN, f"frozen: the row {row!r} was added, or is an edit of a frozen row")
    for i, (row, want) in enumerate(zip(table, FROZEN)):
        check(row == want, f"frozen: row {i + 1} is {row!r}, FROZEN has {want!r} there")


def scopes():
    for args in (["project", "help", "attach"], ["help", "project", "attach"], ["project", "attach", "--help"],
                 ["task", "-h"], [], ["help"]):
        check(rename.in_scope("@help", args), f"scopes: @help does not hold for {args}")
    for args in (["project", "attach", "abc"], ["task", "list"], ["task", "--", "-h"]):
        check(not rename.in_scope("@help", args), f"scopes: @help holds for {args}")
    attach = read("port/cli-help/gest_project_attach.help.txt")
    got = rename.forward(attach, ["project", "help", "attach"])
    check("(see `grest project list --json`)" in got and "(see `gest project" not in got,
          "scopes: the attach help of `project help attach` keeps `gest project list`")


def rows():
    for i, (scope, old, new) in enumerate(rename.ROWS):
        back = new.replace("redgwest", "gest").replace("grest", "gest")
        check(back == old, f"rows: {old!r} -> {new!r} is not a rename of gest")
        check("gest" in old and ("grest" in new or "redgwest" in new), f"rows: {old!r} names no program")
        for s in STAYS:
            check(old.count(s) == new.count(s), f"rows: {old!r} renames the kept text {s!r}")
        for _, other, _ in rename.ROWS:
            check(other not in new, f"rows: the port text {new!r} holds the oracle text {other!r}")


# The places where `gest` stays in the captures after the map, with the context that shows why.
KEPT = [
    re.compile(r"Initialize gest for the current directory"),
    re.compile(r"\\?`\.gest/?\\?`"),
    re.compile(r"rahuldave\.com/gest/"),
    re.compile(r"throwaway files, gest stores it"),
]
USAGE0 = re.compile(r"(Usage:(?:\x1b\[0m)? (?:\x1b\[1m)?)gest(?=[ \x1b\n])")

PINS = {
    'generate/completions/bash.txt': (961, 0),
    'generate/completions/elvish.txt': (348, 3),
    'generate/completions/fish.txt': (2172, 4),
    'generate/completions/powershell.txt': (348, 3),
    'generate/completions/zsh.txt': (1027, 4),
    'generate/man/gest.1': (24, 3),
    'gest.h.txt': (3, 2),
    'gest.help.txt': (5, 4),
    'gest.help.txt (no arguments)': (5, 3),
    'gest_artifact.help.txt': (1, 1),
    'gest_artifact_archive.help.txt': (1, 1),
    'gest_artifact_create.help.txt': (1, 1),
    'gest_artifact_delete.help.txt': (1, 1),
    'gest_artifact_list.help.txt': (1, 1),
    'gest_artifact_meta.help.txt': (1, 1),
    'gest_artifact_meta_get.help.txt': (1, 1),
    'gest_artifact_meta_set.help.txt': (1, 1),
    'gest_artifact_meta_unset.help.txt': (1, 1),
    'gest_artifact_note.help.txt': (1, 1),
    'gest_artifact_note_add.help.txt': (1, 1),
    'gest_artifact_note_delete.help.txt': (1, 1),
    'gest_artifact_note_list.help.txt': (1, 1),
    'gest_artifact_note_show.help.txt': (1, 1),
    'gest_artifact_note_update.help.txt': (1, 1),
    'gest_artifact_show.help.txt': (1, 1),
    'gest_artifact_tag.help.txt': (1, 1),
    'gest_artifact_untag.help.txt': (1, 1),
    'gest_artifact_update.help.txt': (1, 1),
    'gest_config.help.txt': (1, 1),
    'gest_config_get.help.txt': (1, 1),
    'gest_config_set.help.txt': (1, 1),
    'gest_config_show.help.txt': (1, 1),
    'gest_generate.help.txt': (1, 1),
    'gest_generate_completions.help.txt': (1, 1),
    'gest_generate_man-pages.help.txt': (1, 1),
    'gest_init.help.txt': (3, 3),
    'gest_iteration.help.txt': (1, 1),
    'gest_iteration_add.help.txt': (1, 1),
    'gest_iteration_advance.help.txt': (1, 1),
    'gest_iteration_cancel.help.txt': (1, 1),
    'gest_iteration_complete.help.txt': (1, 1),
    'gest_iteration_create.help.txt': (1, 1),
    'gest_iteration_delete.help.txt': (1, 1),
    'gest_iteration_graph.help.txt': (1, 1),
    'gest_iteration_link.help.txt': (1, 1),
    'gest_iteration_list.help.txt': (1, 1),
    'gest_iteration_meta.help.txt': (1, 1),
    'gest_iteration_meta_get.help.txt': (1, 1),
    'gest_iteration_meta_set.help.txt': (1, 1),
    'gest_iteration_meta_unset.help.txt': (1, 1),
    'gest_iteration_next.help.txt': (1, 1),
    'gest_iteration_remove.help.txt': (1, 1),
    'gest_iteration_reopen.help.txt': (1, 1),
    'gest_iteration_show.help.txt': (1, 1),
    'gest_iteration_status.help.txt': (1, 1),
    'gest_iteration_tag.help.txt': (1, 1),
    'gest_iteration_unlink.help.txt': (1, 1),
    'gest_iteration_untag.help.txt': (1, 1),
    'gest_iteration_update.help.txt': (1, 1),
    'gest_migrate.h.txt': (1, 1),
    'gest_migrate.help.txt': (2, 2),
    'gest_project.help.txt': (1, 1),
    'gest_project_archive.help.txt': (1, 1),
    'gest_project_attach.help.txt': (2, 1),
    'gest_project_delete.help.txt': (1, 1),
    'gest_project_detach.help.txt': (1, 1),
    'gest_project_list.help.txt': (1, 1),
    'gest_project_unarchive.help.txt': (1, 1),
    'gest_purge.help.txt': (1, 1),
    'gest_search.help.txt': (1, 1),
    'gest_self-update.help.txt': (1, 1),
    'gest_serve.help.txt': (1, 1),
    'gest_tag.help.txt': (1, 1),
    'gest_tag_add.help.txt': (1, 1),
    'gest_tag_list.help.txt': (1, 1),
    'gest_tag_remove.help.txt': (1, 1),
    'gest_task.help.txt': (1, 1),
    'gest_task_block.help.txt': (1, 1),
    'gest_task_cancel.help.txt': (1, 1),
    'gest_task_claim.help.txt': (1, 1),
    'gest_task_complete.help.txt': (1, 1),
    'gest_task_create.help.txt': (1, 1),
    'gest_task_delete.help.txt': (1, 1),
    'gest_task_link.help.txt': (1, 1),
    'gest_task_list.help.txt': (1, 1),
    'gest_task_meta.help.txt': (1, 1),
    'gest_task_meta_get.help.txt': (1, 1),
    'gest_task_meta_set.help.txt': (1, 1),
    'gest_task_meta_unset.help.txt': (1, 1),
    'gest_task_note.help.txt': (1, 1),
    'gest_task_note_add.help.txt': (1, 1),
    'gest_task_note_delete.help.txt': (1, 1),
    'gest_task_note_list.help.txt': (1, 1),
    'gest_task_note_show.help.txt': (1, 1),
    'gest_task_note_update.help.txt': (1, 1),
    'gest_task_show.help.txt': (1, 1),
    'gest_task_tag.help.txt': (1, 1),
    'gest_task_unlink.help.txt': (1, 1),
    'gest_task_untag.help.txt': (1, 1),
    'gest_task_update.help.txt': (1, 1),
    'gest_undo.help.txt': (1, 1),
    'gest_version.help.txt': (1, 1),
}


def kept_only(text, name):
    """Every `gest` in `text` lies inside one of the KEPT places."""
    spans = [m.span() for rx in KEPT for m in rx.finditer(text)]
    for m in re.finditer("gest", text):
        if not any(a <= m.start() and m.end() <= b for a, b in spans):
            check(False, f"captures: {name}: `gest` left at {text[max(0, m.start() - 30):m.end() + 30]!r}")
            return
    check(True, name)


def captures():
    seen = set()
    for name, raw, args, argv0 in captures_list():
        seen.add(name)
        out = rename.forward(raw, args)
        check(PINS.get(name) == (raw.count("gest"), out.count("gest")),
              f"captures: {name}: `gest` {raw.count('gest')} -> {out.count('gest')} times, pinned {PINS.get(name)}")
        # As the harnesses run the oracle, through a link named `grest`.
        kept_only(rename.forward(USAGE0.sub(r"\1grest", raw), args) if argv0 else out, name)
    check(seen == set(PINS), f"captures: pinned {sorted(set(PINS) - seen)} not found, {sorted(seen - set(PINS))} not pinned")
    for shell in ["bash", "elvish", "fish", "powershell", "zsh"]:
        out = rename.forward(read(f"port/cli-help/generate/completions/{shell}.txt"), ["generate", "completions", shell])
        check(out.count("grest") > 300, f"captures: completions/{shell} names grest only {out.count('grest')} times")
    man = rename.forward(read("port/cli-help/generate/man/gest.1"), ["generate", "man-pages"])
    check(".TH grest 1" in man and "\\fBgrest\\fR" in man and "grest\\-task(1)" in man, "captures: the man page names grest")
    root = read("port/cli-help/gest.help.txt")
    check("`grest version` also checks for updates" in rename.forward(root, ["--help"]), "captures: the help names grest version")
    check("Usage: gest [OPTIONS] [COMMAND]" in rename.forward(root, ["--help"]),
          "captures: the argv[0] usage line of --help was mapped; it is clap's, from argv[0]")
    bare = rename.forward(root, [])
    check("Usage: grest [OPTIONS] [COMMAND]" in bare and "Usage: gest" not in bare,
          "captures: the long help of a run with no arguments must name grest")
    for args in (["--no-color"], ["-v", "-v"], ["--no-pager"]):
        check("Usage: grest [OPTIONS] [COMMAND]" in rename.forward(root, args), f"captures: {args} is a run with no subcommand")


KEEP = [
    "  \u2713  initialized project  abcdefgh\n\n  root      /r/proj/local\n  gest dir  .gest/\n",
    "ERROR not a gest project",
    "GEST_CONFIG=/r/gest.toml GEST_PROJECT_DIR=/r/.gest GEST_STORAGE__DATA_DIR=/r/.gest-data\n",
    "/h/.local/share/gest/gest.db\n/h/.config/gest/config.toml\n/h/Library/Application Support/gest\n",
    "/tmp/gest-avatar-cache/x.png\n",
    "<title>tasks -- gest</title>\n<span class=\"nav-brand\">gest</span>\n",
    "set-cookie: gest_csrf=abc; Path=/\n",
    "  \u2713  starting gest dashboard\n",
    "gest could not write the .gest/ directory: x. The change may be lost on the next gest command.",
    "database.url is set, but remote databases are not supported in this build of gest.",
    "it cannot be undone, because gest recorded it in an older format (v)",
    "Usage: grest task create [OPTIONS] [TITLE]\n",
    "init  Initialize gest for the current directory\n",
    "Import data from a previous gest version into the current project store.",
    "review the changelog: https://rahuldave.com/gest/changelog.html#v0.6.1\n",
    "  * New exe release: \"gest-aarch64-apple-darwin.tar.gz\"\n",
    "  * New exe release: \"gest-x86_64-unknown-linux-gnu.tar.gz\"\n",
    "  * New exe release: \"gest-x86_64-apple-darwin.tar.gz\"\n",
    "git clone https://github.com/rahuldave/gest ../gest\n",
    "  \u2713  updated task\n",
    "suggest a gesture\n",
    "error: unrecognized subcommand 'gest'\n",
    "Gest provides a lightweight, file-based system",
    "throwaway files, gest stores it in a structured, version-controlled directory",
]

# String literals of the port that hold an oracle text of the map, with the reason they may.
LITERAL_OK = {
    "man/gest.1": "the key of the oracle's man page among the captures, not output",
}
NOT_OUTPUT = ("cli/help.blood", "cli/help_styled.blood", "cli/commands/generate/captures.blood")
STRING = re.compile(r'"((?:[^"\\\n]|\\.)*)"')


def keep_texts():
    """(label, text) for every kept text: KEEP, the web templates, release/, the port's literals."""
    out = [("KEEP", t) for t in KEEP]
    for base in ("templates", "release"):
        for d, _, files in os.walk(os.path.join(ROOT, base)):
            for f in sorted(files):
                p = os.path.join(d, f)
                try:
                    text = open(p, encoding="utf-8").read()
                except UnicodeDecodeError:
                    continue
                out += [(os.path.relpath(p, ROOT), line) for line in text.splitlines() if "gest" in line]
    for d, dirs, files in os.walk(ROOT):
        dirs[:] = [x for x in dirs if not x.startswith(".") and x not in ("oracle", "spike", "tests", "port", "templates", "release")]
        for f in sorted(files):
            rel = os.path.relpath(os.path.join(d, f), ROOT)
            if not f.endswith(".blood") or f.endswith("_tests.blood") or rel in NOT_OUTPUT:
                continue
            for m in STRING.finditer(read(rel)):
                if "gest" in m.group(1) and m.group(1) not in LITERAL_OK:
                    out.append((rel, m.group(1)))
    return out


GENERATE = {"generate completions", "generate man-pages"}


def keep():
    texts = keep_texts()
    check(len(texts) > 300, f"keep: only {len(texts)} kept texts found")
    rows_ = [r for r in rename.ROWS if not set(r[0].split(",")) <= GENERATE]
    check(len(rows_) >= 12, f"keep: only {len(rows_)} rows outside generate")
    for label, text in texts:
        got = forward_rows(text, rename.ALL, rows_)
        check(got == text, f"keep: {label}: {text[:120]!r} became {got[:120]!r}")
    for b in [b"\xff gest 0.6.0 (rahuldave) \xfe\n", b".gest/\xff"]:
        check(rename.forward(b, ["-V"]) == rename.forward(b.decode("utf-8", "surrogateescape"), ["-V"]).encode("utf-8", "surrogateescape"),
              f"keep: bytes and text disagree on {b!r}")


def reject():
    cases = [
        # (arguments, oracle output, what a wrong port prints)
        (["init", "--local"], "  gest dir  .gest/\n", "  gest dir  .grest/\n"),
        (["init", "--local"], "  gest dir  .gest/\n", "  grest dir  .gest/\n"),
        (["task", "list"], "WARN GEST_LOG_LEVEL is not a level\n", "WARN GREST_LOG_LEVEL is not a level\n"),
        (["task", "list"], "/h/.local/share/gest/gest.db\n", "/h/.local/share/grest/gest.db\n"),
        (["task", "list"], "/h/.local/share/gest/gest.db\n", "/h/.local/share/gest/grest.db\n"),
        (["config", "show"], "/h/.config/gest/config.toml\n", "/h/.config/grest/config.toml\n"),
        (["serve"], "<title>tasks -- gest</title>\n", "<title>tasks -- grest</title>\n"),
        (["serve"], "set-cookie: gest_csrf=abc\n", "set-cookie: grest_csrf=abc\n"),
        (["-V"], "gest 0.6.0 (rahuldave)\n", "gest 0.6.0 (rahuldave)\n"),
        (["-V"], "gest 0.6.0 (rahuldave)\n", "grest 0.6.1 (rahuldave)\n"),
        (["purge"], "  Run `gest undo` to restore.\n", "  Run `gest undo` to restore.\n"),
        (["task", "list"], "ERROR not a gest project (run `gest init` to initialize)\n",
         "ERROR not a grest project (run `grest init` to initialize)\n"),
        (["--help"], "  -V, --version     Print the version and platform on one line. `gest version` also checks for updates\n",
         "  -V, --version     Print the version and platform on one line. `gest version` also checks for updates\n"),
        (["task", "create", "--bogus"], "Usage: grest task create [OPTIONS] [TITLE]\n", "Usage: gest task create [OPTIONS] [TITLE]\n"),
        ([], "\nUsage: gest [OPTIONS] [COMMAND]\n", "\nUsage: gest [OPTIONS] [COMMAND]\n"),
        (["--no-color"], "\nUsage: gest [OPTIONS] [COMMAND]\n", "\nUsage: gest [OPTIONS] [COMMAND]\n"),
        (["--help"], "\nUsage: grest [OPTIONS] [COMMAND]\n", "\nUsage: gest [OPTIONS] [COMMAND]\n"),
        (["-vv", "version"], "TransportError: error sending request for url (https://api.github.com/repos/rahuldave/gest/releases/latest)\n",
         "TransportError: error sending request for url (https://api.github.com/repos/rahuldave/gest/releases/latest)\n"),
        (["self-update"], 'InternalError: Could not find the required path in the archive: "gest"\n',
         'InternalError: Could not find the required path in the archive: "gest"\n'),
    ]
    for args, oracle, wrong in cases:
        check(rename.forward(oracle, args) != wrong, f"reject: the map hides {wrong!r} (oracle {oracle!r}, {args})")
    bash = read("port/cli-help/generate/completions/bash.txt")
    check(bash.replace("gest", "grest") == rename.forward(bash, ["generate", "completions", "bash"]),
          "reject: bash has no kept gest, so its map is every gest")
    fish = read("port/cli-help/generate/completions/fish.txt")
    want = rename.forward(fish, ["generate", "completions", "fish"])
    check(fish.replace("gest", "grest") != want, "reject: a blind replace in fish would rename `.gest`")
    check(rename.forward(fish, ["task", "list"]) == fish, "reject: the completion rows apply outside generate completions")


def run(path, argv0, args, env, cwd):
    p = subprocess.run([argv0, *args], executable=path, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                       capture_output=True, timeout=60)
    return p.returncode, p.stdout, p.stderr


def argv0(oracle):
    """The oracle as `gest`, as `grest` and as `/`."""
    cases = [[], ["--no-color"], ["-v"], ["--help"], ["-h"], ["task", "create", "--help"], ["task", "note", "-h"],
             ["help", "self-update"], ["task", "create", "--bogus"], ["nosuch"], ["task"], ["-V"], ["--bogus"],
             ["generate", "completions", "zsh"]]
    tmp = tempfile.mkdtemp(prefix="rnself.")
    try:
        for d in ["bin", "home", "tmp", "work"]:
            os.makedirs(os.path.join(tmp, d))
        for name in ["gest", "grest"]:
            os.symlink(os.path.abspath(oracle), os.path.join(tmp, "bin", name))
        env = {"PATH": "/usr/bin:/bin", "HOME": tmp + "/home", "TMPDIR": tmp + "/tmp", "NO_COLOR": "1",
               "XDG_CONFIG_HOME": tmp + "/home/.config", "XDG_DATA_HOME": tmp + "/home/.local/share",
               "XDG_STATE_HOME": tmp + "/home/.local/state", "XDG_CACHE_HOME": tmp + "/home/.cache",
               "HTTPS_PROXY": "http://127.0.0.1:9", "HTTP_PROXY": "http://127.0.0.1:9", "ALL_PROXY": "http://127.0.0.1:9"}
        usage = re.compile(rb"(Usage:(?:\x1b\[0m)? (?:\x1b\[1m)?)grest(?=[ \x1b\n])")
        for colour in ({}, {"CLICOLOR_FORCE": "1"}):
            e = {**env, **colour}
            for args in cases:
                ca, oa, ea = run(os.path.join(tmp, "bin", "gest"), os.path.join(tmp, "bin", "gest"), args, e, tmp + "/work")
                cb, ob, eb = run(os.path.join(tmp, "bin", "grest"), os.path.join(tmp, "bin", "grest"), args, e, tmp + "/work")
                same = ca == cb and usage.sub(rb"\1gest", ob) == oa and usage.sub(rb"\1gest", eb) == ea
                check(same, f"argv0: {args} {colour}: the oracle as grest differs from gest beyond the usage name")
                # An argv[0] with no file name: at the root clap uses the command's own name, `gest`,
                # as with no subcommand, so the output equals the run as `gest`. (A subcommand's
                # usage line then starts with the subcommand.)
                if not rename.words(args):
                    cc, oc, ec = run(os.path.abspath(oracle), "/", args, e, tmp + "/work")
                    check((cc, oc, ec) == (ca, oa, ea), f"argv0: {args} {colour}: the oracle as `/` differs from `gest`")
                bare = rename.forward(ob, args)
                if args in ([], ["--no-color"], ["-v"]):
                    check(b"Usage: gest" in ob.replace(b"\x1b[0m \x1b[1m", b" ") and b"Usage: grest" not in ob.replace(b"\x1b[0m \x1b[1m", b" "),
                          f"argv0: {args} {colour}: the long help as grest should name clap's `gest`")
                    plain = bare.replace(b"\x1b[0m \x1b[1m", b" ")
                    check(b"Usage: grest" in plain and b"Usage: gest" not in plain,
                          f"argv0: {args} {colour}: the map leaves the long help's usage line `gest`")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


BAD_TABLES = ["text\tgest x\tgrest x\n", "*\tgest x\n", "*\tgest x\tgrest x\textra\n", "*\t\tgrest\n",
              "*\tgest x \tgrest x\n", "*\t gest x\tgrest x\n", "* \tgest x\tgrest x\n", "@nothing\tgest x\tgrest x\n",
              "Self-update\tgest x\tgrest x\n", "generate  completions\tgest x\tgrest x\n", ",\tgest x\tgrest x\n"]


def reader():
    """rename.py refuses each malformed table that testing_tests.blood gives the Blood reader."""
    d = tempfile.mkdtemp(prefix="rnread.")
    try:
        for i, t in enumerate(BAD_TABLES + ["*\tgest 0.6.0\tgrest 0.6.0\n"]):
            p = os.path.join(d, f"{i}.tsv")
            with open(p, "w", encoding="utf-8") as f:
                f.write(t)
            try:
                rename.load(p)
                refused = False
            except SystemExit:
                refused = True
            check(refused == (i < len(BAD_TABLES)), f"reader: {t!r} {'accepted' if not refused else 'refused'}")
    finally:
        shutil.rmtree(d, ignore_errors=True)


def main():
    reader()
    frozen()
    scopes()
    rows()
    captures()
    keep()
    reject()
    oracle = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "oracle", "gest-rust")
    if os.path.isfile(oracle):
        argv0(oracle)
    elif os.environ.get("GEST_SKIP_ORACLE") == "1":
        print(f"SKIP argv0: {oracle} is missing (GEST_SKIP_ORACLE=1)")
    else:
        failures.append(f"argv0: {oracle} is missing; set GEST_SKIP_ORACLE=1 to skip the cases that need it")
    for f in failures:
        print("FAIL", f)
    if failures:
        sys.exit(1)
    print(f"ok {count} cases")


if __name__ == "__main__":
    main()
