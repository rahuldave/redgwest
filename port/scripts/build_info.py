#!/usr/bin/env python3
"""Write ui/components/molecules/build_info.blood, as gest's build.rs sets BUILD_DATE and GIT_SHA.

build.rs runs `date +%Y-%m-%d` and `git rev-parse --short HEAD` in the package directory. This
script runs the same two commands in the repository root, with the same fallbacks:

- BUILD_DATE: "unknown" when `date` cannot start or its output is not UTF-8. Otherwise its
  output trimmed, even when `date` failed (build.rs does not check the exit status).
- GIT_SHA: "unknown" when `git` cannot start, exits non-zero, writes text that is not UTF-8,
  or writes only white space.

It also writes CARGO_REGISTRY_SRC, the cargo registry source directory that a Rust panic in a
crate names, as in `<cargo home>/registry/src/index.crates.io-<hash>`. Rust embeds the path of the
machine that built the binary, so the port takes the one of the oracle it is compared with:

- the environment variable GEST_CARGO_REGISTRY_SRC, when it is set (a control character in it
  is refused: exit 2, and nothing is written);
- else the path found in the oracle binary, `$GEST_ORACLE` or `oracle/gest-rust`, when it exists;
- else the placeholder `<cargo home>/registry/src/index.crates.io-1949cf8c6b5b557f`.

It also writes PORT_REVISION, the port's own fourth version number (PORTING.md, "Port
revisions"), from the environment variable GREST_PORT_REVISION: 0 when it is unset, else a
decimal number without a leading zero that fits a u64. Any other value is refused: exit 2, and
nothing is written.

Usage: build_info.py [--out FILE] [--cwd DIR]
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TARGET = os.path.join(ROOT, "ui", "components", "molecules", "build_info.blood")

# Rust's `str::trim` removes chars with the White_Space property; Python's `str.strip()` also
# removes U+001C..U+001F, which are not White_Space.
RUST_WHITE_SPACE = (
    "\t\n\x0b\x0c\r \x85\xa0          "
    "      　"
)


def run(argv, cwd):
    """`Command::new(argv[0]).args(..).output()`: None when the program cannot start."""
    try:
        return subprocess.run(argv, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True)
    except OSError:
        return None


def build_date(cwd):
    out = run(["date", "+%Y-%m-%d"], cwd)
    if out is None:
        return "unknown"
    try:
        text = out.stdout.decode("utf-8")
    except UnicodeDecodeError:
        return "unknown"
    return text.strip(RUST_WHITE_SPACE)


def git_short_sha(cwd):
    out = run(["git", "rev-parse", "--short", "HEAD"], cwd)
    if out is None or out.returncode != 0:
        return "unknown"
    try:
        text = out.stdout.decode("utf-8")
    except UnicodeDecodeError:
        return "unknown"
    text = text.strip(RUST_WHITE_SPACE)
    return text if text else "unknown"


PLACEHOLDER_REGISTRY_SRC = "<cargo home>/registry/src/index.crates.io-1949cf8c6b5b557f"
REGISTRY_RE = re.compile(rb"/registry/src/index\.crates\.io-[0-9a-f]+/")


def registry_src_in(binary):
    """The cargo registry source directory that `binary` names in its panic locations, or None.
    The locations are stored without separators, so the bytes before each `/registry/src/` differ
    but for the cargo home itself: the cargo home is the longest text that ends every one of them
    and starts with `/`."""
    try:
        with open(binary, "rb") as f:
            data = f.read()
    except OSError:
        return None
    hits = list(REGISTRY_RE.finditer(data))
    if not hits:
        return None
    tails = {m.group(0) for m in hits}
    if len(tails) != 1:
        return None
    befores = [data[max(0, m.start() - 4096):m.start()] for m in hits]
    common = befores[0]
    for b in befores[1:]:
        n = 0
        while n < min(len(common), len(b)) and common[-1 - n] == b[-1 - n]:
            n += 1
        common = common[len(common) - n:]
    slash = common.find(b"/")
    if slash < 0:
        return None
    home = common[slash:]
    if not re.fullmatch(rb"/[\x21-\x7e]+(?:[ ][\x21-\x7e]+)*", home):
        return None
    return (home + tails.pop()[:-1]).decode("ascii")


class BadRegistry(Exception):
    pass


def cargo_registry_src():
    env = os.environ.get("GEST_CARGO_REGISTRY_SRC")
    if env:
        if any(ord(ch) < 0x20 or 0x7F <= ord(ch) < 0xA0 for ch in env):
            # A panic location with a control character in it is no path a build names.
            raise BadRegistry("GEST_CARGO_REGISTRY_SRC holds a control character: %r" % env)
        return env.rstrip("/")
    oracle = os.environ.get("GEST_ORACLE") or os.path.join(ROOT, "oracle", "gest-rust")
    return registry_src_in(oracle) or PLACEHOLDER_REGISTRY_SRC


class BadRevision(Exception):
    pass


U64_MAX = 2 ** 64 - 1


def port_revision():
    """GREST_PORT_REVISION as a number: 0 when unset; `0` or `[1-9][0-9]*` within a u64."""
    env = os.environ.get("GREST_PORT_REVISION")
    if env is None:
        return 0
    if not re.fullmatch(r"0|[1-9][0-9]*", env, flags=re.ASCII) or int(env) > U64_MAX:
        raise BadRevision("GREST_PORT_REVISION must be a decimal number without a leading zero, "
                          "at most %d: %r" % (U64_MAX, env))
    return int(env)


def blood_str(s):
    """A Blood string literal for `s`: `"` and `\\` escaped with a backslash, `$` doubled (Blood's
    `${..}` is interpolation, and `\\$` is no escape), a newline as `\\n` and other control
    characters as `\\u{..}`."""
    out = []
    for ch in s:
        if ch in '"\\':
            out.append("\\" + ch)
        elif ch == "$":
            out.append("$$")
        elif ch == "\n":
            out.append("\\n")
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append("\\u{%X}" % ord(ch))
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def render(date, sha, registry=PLACEHOLDER_REGISTRY_SRC, revision=0):
    return (
        "namespace gest.ui.components.molecules.build_info\n"
        "\n"
        "// Generated by port/scripts/build_info.py, which port/scripts/build.sh runs before\n"
        "// `blood build`. It stands for gest's build.rs: the values are what `date +%Y-%m-%d` and\n"
        "// `git rev-parse --short HEAD` printed, or \"unknown\". The checked-in copy holds the\n"
        "// fallbacks, and port revision 0.\n"
        "\n"
        "/// `env!(\"BUILD_DATE\")`.\n"
        f"pub const BUILD_DATE: str = {blood_str(date)}\n"
        "\n"
        "/// `env!(\"GIT_SHA\")`.\n"
        f"pub const GIT_SHA: str = {blood_str(sha)}\n"
        "\n"
        "/// The cargo registry source directory of the machine that built the oracle, which Rust\n"
        "/// panics in a crate name; the checked-in copy holds a placeholder.\n"
        f"pub const CARGO_REGISTRY_SRC: str = {blood_str(registry)}\n"
        "\n"
        "/// The port revision (PORTING.md, \"Port revisions\"): `GREST_PORT_REVISION` at build time, 0 when\n"
        "/// it is unset. The checked-in copy holds 0, so the port reports gest's own version.\n"
        f"pub const PORT_REVISION: u64 = {int(revision)}\n"
    )


def main(argv):
    out = TARGET
    cwd = ROOT
    i = 0
    while i < len(argv):
        if argv[i] == "--out" and i + 1 < len(argv):
            out = argv[i + 1]
            i += 2
        elif argv[i] == "--cwd" and i + 1 < len(argv):
            cwd = argv[i + 1]
            i += 2
        else:
            sys.stderr.write(__doc__)
            return 2
    try:
        registry = cargo_registry_src()
        revision = port_revision()
    except (BadRegistry, BadRevision) as e:
        sys.stderr.write("build_info.py: %s\n" % e)
        return 2
    text = render(build_date(cwd), git_short_sha(cwd), registry, revision)
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
