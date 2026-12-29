#!/usr/bin/env python3
"""Map the Rust oracle's program name to the port's: `gest` -> `grest`, at the places in
port/rename.tsv and nowhere else.

Usage: rename.py [--all | --args-file FILE | [--] ARG...] < ORACLE-OUTPUT > EXPECTED-PORT-OUTPUT

ARG... is the command line of the oracle run whose output this is, without the program name
(`task create x`, `--help`, nothing for a run with no arguments); `--args-file` reads it from FILE,
NUL-separated. A row applies only when its scope matches that command line; `--all` applies every
row (for checks of the table only).

As a module: `forward(text, args)` takes str or bytes and returns the same type; `args` is the list
of arguments, or ALL.

Apply it to the oracle's output only, never to the port's: mapping both sides would hide a port
that prints `gest` where it should print `grest`.
"""
import os
import re
import sys

TABLE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "rename.tsv")
ALL = object()
SPECIAL = ("*", "@bare", "@help", "@version")
PATH_WORD = re.compile(r"[a-z][a-z-]*")
# The commands of gest, the first word of a path scope.
COMMANDS = ("artifact", "config", "generate", "init", "iteration", "migrate", "project", "purge", "search",
            "self-update", "serve", "tag", "task", "undo", "version", "help")


def scope_ok(scope):
    """`scope` is a comma-separated list of `*`, `@bare`, `@help`, `@version` or command paths
    (lower-case words separated by one space, the first a command of gest)."""
    for alt in scope.split(","):
        if alt in SPECIAL:
            continue
        words = alt.split(" ")
        if words[0] not in COMMANDS or not all(PATH_WORD.fullmatch(w) for w in words):
            return False
    return bool(scope)


def load(path=TABLE):
    """The rows of the table as (scope, oracle, port) str triples, in file order."""
    rows = []
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            line = line.rstrip("\n")
            if not line or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) != 3 or not parts[1] or not scope_ok(parts[0]):
                raise SystemExit(f"{path}:{n}: want SCOPE<TAB>ORACLE<TAB>PORT with a valid SCOPE")
            if any(p != p.strip() for p in parts):
                raise SystemExit(f"{path}:{n}: a field starts or ends with a space")
            old, new = (p.replace("<ESC>", "\x1b") for p in parts[1:])
            rows.append((parts[0], old, new))
    return rows


ROWS = load()


def _text(a):
    return a.decode("utf-8", "surrogateescape") if isinstance(a, (bytes, bytearray)) else a


def words(args):
    """The arguments that are not flags, up to `--`: the command path and its positionals."""
    out = []
    for a in map(_text, args):
        if a == "--":
            break
        if not a.startswith("-"):
            out.append(a)
    return out


def _flag(args, short, long):
    for a in map(_text, args):
        if a == "--":
            break
        if a == long or (a.startswith("-") and not a.startswith("--") and short in a[1:]):
            return True
    return False


def in_scope(scope, args):
    """Whether a row of `scope` applies to the output of the oracle run with `args`."""
    if args is ALL:
        return True
    w = words(args)
    for alt in scope.split(","):
        if alt == "*":
            return True
        if alt == "@bare" and not w and not _flag(args, "h", "--help") and not _flag(args, "V", "--version"):
            return True
        if alt == "@help" and (not w or "help" in w or _flag(args, "h", "--help")):
            return True
        if alt == "@version" and (w[:1] == ["version"] or _flag(args, "V", "--version")):
            return True
        if alt not in SPECIAL and w[:len(alt.split(" "))] == alt.split(" "):
            return True
    return False


def forward(text, args):
    """`text` (str or bytes) with each row's oracle text replaced by its port text, in file order,
    for the rows whose scope matches `args`."""
    is_bytes = isinstance(text, (bytes, bytearray))
    for scope, old, new in ROWS:
        if not in_scope(scope, args):
            continue
        if is_bytes:
            text = text.replace(old.encode(), new.encode())
        else:
            text = text.replace(old, new)
    return text


def main():
    argv = sys.argv[1:]
    if argv == ["--all"]:
        args = ALL
    elif argv[:1] == ["--args-file"] and len(argv) == 2:
        with open(argv[1], "rb") as f:
            args = [a.decode("utf-8", "surrogateescape") for a in f.read().split(b"\0")[:-1]]
    else:
        args = argv[1:] if argv[:1] == ["--"] else argv
    sys.stdout.buffer.write(forward(sys.stdin.buffer.read(), args))


if __name__ == "__main__":
    main()
