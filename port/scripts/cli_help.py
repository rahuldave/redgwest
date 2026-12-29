#!/usr/bin/env python3
"""Capture the complete CLI help surface of a gest binary.

Usage: python3 port/scripts/cli_help.py <gest-binary> <out-dir>

Runs `--help` and `-h` for every command path found under "Commands:", recursively, through a symlink
named `gest` so usage lines read `gest ...` whatever the binary is called. Writes:
  <out-dir>/<a>_<b>_<c>.help.txt   output of `gest a b c --help`
  <out-dir>/<a>_<b>_<c>.h.txt      output of `gest a b c -h` (only when it differs from --help)
  <out-dir>/index.tsv              path, aliases, about, has -h variant
The root command is named `gest`.
"""

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

binary = Path(sys.argv[1]).resolve()
out = Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
tmp = Path(tempfile.mkdtemp())
link = tmp / "bin" / "gest"
link.parent.mkdir()
link.symlink_to(binary)
home = tmp / "home"
home.mkdir()
ENV = {"PATH": f"{link.parent}:/usr/bin:/bin", "HOME": str(home), "NO_COLOR": "1", "TERM": "dumb",
       "XDG_CONFIG_HOME": str(home / ".config"), "XDG_DATA_HOME": str(home / ".local/share"),
       "XDG_STATE_HOME": str(home / ".local/state"), "XDG_CACHE_HOME": str(home / ".cache"), "COLUMNS": "100"}


def run(args):
    p = subprocess.run(["gest", *args], env=ENV, cwd=tmp, capture_output=True, text=True)
    return p.stdout + (("\n--- stderr ---\n" + p.stderr) if p.stderr else ""), p.returncode


rows = []


def walk(path):
    name = "_".join(["gest", *path])
    full, rc = run([*path, "--help"])
    (out / f"{name}.help.txt").write_text(full)
    short, _ = run([*path, "-h"])
    has_h = short != full
    if has_h:
        (out / f"{name}.h.txt").write_text(short)
    m = re.search(r"^Commands:\n((?:  .*\n?)+)", full, re.M)
    subs = []
    if m:
        for line in m.group(1).splitlines():
            mm = re.match(r"  (\S+)\s+(.*)", line)
            if mm and mm.group(1) != "help":
                subs.append((mm.group(1), mm.group(2)))
    for sub, about in subs:
        alias = re.search(r"\[aliases?: ([^\]]*)\]", about)
        rows.append((" ".join(["gest", *path, sub]), alias.group(1) if alias else "", re.sub(r"\s*\[aliases?:[^\]]*\]", "", about), ""))
        walk([*path, sub])
    rows_h[" ".join(["gest", *path])] = "y" if has_h else "n"


rows_h = {}
walk([])
with open(out / "index.tsv", "w") as f:
    f.write("command\taliases\tabout\t-h differs from --help\n")
    f.write(f"gest\t\t(root)\t{rows_h['gest']}\n")
    for cmd, alias, about, _ in rows:
        f.write(f"{cmd}\t{alias}\t{about}\t{rows_h.get(cmd, '?')}\n")
print(len(rows) + 1, "commands")
