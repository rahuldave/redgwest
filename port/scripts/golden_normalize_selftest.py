#!/usr/bin/env python3
"""Check that golden_normalize.py masks only what varies from run to run.

Usage: port/scripts/golden_normalize_selftest.py <raw-dir> <golden-dir>

<raw-dir> is the raw output of one oracle run (`golden.sh oracle/gest-rust OUT --keep-raw` leaves it in
OUT.raw), and <golden-dir> the checked-in normalized records (port/golden/rust). The script normalizes
the raw run as it is, then with planted changes, and prints one line per case. Each "same" case must
normalize to <golden-dir> exactly, and each "differs" case must not. It exits 1 when any case fails.

The cases:
  same     the run as recorded
  same     one chrono timestamp printed with 3 fraction digits (AutoSi on a whole millisecond)
  differs  the last letter of one full id changed (a new id, not a random one)
  differs  one short id changed to another id's short form
  differs  a 6-digit fraction printed with 9 digits (on Linux: a 9-digit one with 12)
  differs  every fraction of the run printed with 3 digits (a binary that keeps milliseconds only)
  differs  updated_at moved one microsecond (on Linux one nanosecond) away from created_at in one record
  differs  an English word ("nonstops") added beside an id label
  same     the build date and revision of `gest version` as `unknown` (a build outside git)
  differs  the version of `gest version` changed (v0.6.1)
  differs  the platform of `gest version` changed

The oracle prints 6 fraction digits on macOS and 9 on Linux, where the clock counts nanoseconds,
so the fraction cases use the digit count of the platform that runs the script.
"""
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
raw, golden = Path(sys.argv[1]), Path(sys.argv[2])
roots = set(re.findall(r"/(?:private/)?tmp/gg\.[A-Za-z0-9]+", "".join(
    p.read_text(errors="replace") for p in raw.iterdir())))
root = sorted(roots, key=len)[0] if roots else "/tmp/none"
LINUX = sys.platform.startswith("linux")
DIGITS = 9 if LINUX else 6
TS6 = re.compile(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.)(\d{%d})(Z|\+00:00)" % DIGITS)
FULL = re.compile(r"(?<![A-Za-z0-9_])[k-z]{32}(?![A-Za-z0-9_])")


def normalize(src):
    out = Path(tempfile.mkdtemp(prefix="gns."))
    try:
        subprocess.run([sys.executable, str(HERE / "golden_normalize.py"), str(src), str(out / "n"), root], check=True)
        return all((out / "n" / p.name).read_bytes() == p.read_bytes() for p in golden.iterdir()) and \
            sorted(p.name for p in (out / "n").iterdir()) == sorted(p.name for p in golden.iterdir())
    finally:
        shutil.rmtree(out)


def first_file(rx):
    for p in sorted(raw.iterdir()):
        if p.suffix in (".out", ".err") and rx.search(p.read_text(errors="replace")):
            return p.name
    sys.exit(f"no raw file matches {rx.pattern}")


def planted(edit):
    """A copy of the raw run with `edit(dir)` applied."""
    d = Path(tempfile.mkdtemp(prefix="gnr."))
    shutil.copytree(raw, d / "raw")
    edit(d / "raw")
    return d


def sub_once(path, rx, repl):
    text = path.read_text()
    new, n = rx.subn(repl, text, count=1)
    assert n == 1, path
    path.write_text(new)


def three_digits(d):
    # An instant whose microseconds are a whole millisecond prints as AutoSi does, with 3 digits,
    # wherever it is printed.
    m = TS6.search((raw / first_file(TS6)).read_text(errors="replace"))
    stamp = m.group(1) + m.group(2)
    for p in d.iterdir():
        text = p.read_text(errors="replace")
        if stamp in text:
            p.write_text(text.replace(stamp, m.group(1) + m.group(2)[:3]))


def id_tail(d):
    name = first_file(FULL)
    sub_once(d / name, FULL, lambda m: m.group(0)[:31] + ("k" if m.group(0)[31] != "k" else "l"))


def short_swap(d):
    # The first short id (in sorted order) that an `id` line prints alone; the ids are random,
    # so the smallest one need not be printed that way.
    shorts = sorted({f[:8] for p in raw.iterdir() for f in FULL.findall(p.read_text(errors="replace"))})
    for a in shorts:
        rx = re.compile(r"(?m)^(\s*id\s{2,})" + a + r"\s*$")
        if any(p.suffix in (".out", ".err") and rx.search(p.read_text(errors="replace")) for p in raw.iterdir()):
            b = next(s for s in shorts if s != a)
            sub_once(d / first_file(rx), rx, lambda m: m.group(1) + b)
            return
    sys.exit("no `id` line prints a short id alone")


def nine_digits(d):
    name = first_file(TS6)
    sub_once(d / name, TS6, lambda m: m.group(1) + m.group(2) + "000" + m.group(3))


def all_three(d):
    for p in d.iterdir():
        if p.suffix in (".out", ".err"):
            p.write_text(TS6.sub(lambda m: m.group(1) + m.group(2)[:3] + m.group(3), p.read_text(errors="replace")))


def split_instant(d):
    rx = re.compile(r'("created_at": "[^"]*\.)(\d{%d})(Z",\s*(?:"[a-z_]+": [^\n]*\n\s*)*?"updated_at": "[^"]*\.)(\d{%d})Z"' % (DIGITS, DIGITS))
    for p in sorted(d.iterdir()):
        text = p.read_text(errors="replace")
        m = rx.search(text)
        if m and m.group(2) == m.group(4):
            moved = str((int(m.group(4)) + 1) % 10 ** DIGITS).zfill(DIGITS)
            p.write_text(text[:m.start(4)] + moved + text[m.end(4):])
            return
    sys.exit("no record with equal created_at and updated_at")


def english_word(d):
    rx = re.compile(r"(?m)^(\s*title\s{2,})(.*)$")
    name = first_file(rx)
    sub_once(d / name, rx, lambda m: m.group(1) + m.group(2) + " nonstops")


BUILD = re.compile(r"(?m)^(v)(\d+\.\d+\.\d+)( )(\S+)( \()([^()\n]*)( revision )([^()\n]*)(\))$")


def build_unknown(d):
    sub_once(d / first_file(BUILD), BUILD, lambda m: m.expand(r"\1\2\3\4\5unknown\7unknown\9"))


def build_version(d):
    sub_once(d / first_file(BUILD), BUILD, lambda m: m.expand(r"\g<1>0.6.1\3\4\5\6\7\8\9"))


def build_platform(d):
    other = "macos-aarch64" if LINUX else "linux-x86_64"
    sub_once(d / first_file(BUILD), BUILD, lambda m: m.expand(r"\1\2\3" + other + r"\5\6\7\8\9"))


cases = [("same", "as recorded", None), ("same", "3-digit fraction", three_digits),
         ("differs", "id tail changed", id_tail), ("differs", "short id swapped", short_swap),
         ("differs", "12-digit fraction" if LINUX else "9-digit fraction", nine_digits), ("differs", "all fractions 3 digits", all_three),
         ("differs", "updated_at split from created_at", split_instant),
         ("differs", "English word added to a title", english_word),
         ("same", "build date and revision unknown", build_unknown),
         ("differs", "version changed", build_version), ("differs", "platform changed", build_platform)]
bad = 0
for want, name, edit in cases:
    if edit is None:
        same = normalize(raw)
    else:
        d = planted(edit)
        try:
            same = normalize(d / "raw")
        finally:
            shutil.rmtree(d)
    ok = same == (want == "same")
    bad += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {want:7} {name}")
sys.exit(1 if bad else 0)
