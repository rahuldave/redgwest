#!/usr/bin/env python3
"""Report gest namespaces that can shadow a package or a std module.

Inside namespace N, Blood resolves a qualified name `X.name` to `N.X.name` when that definition exists, and
only otherwise to the package or std module `X`. So a namespace segment equal to a package name hides that
package from code in the parent namespace. This script lists every `namespace` line under the package root
whose segments (after the leading `gest`) include a reserved name: `std`, `cli`, every package in
package.lock, and the extra names below that the port expects to add or that agents tend to write.

Usage: python3 port/scripts/namespace_collisions.py [ROOT]   (exit 1 when a collision is found)
"""
import os
import re
import sys

# Names that are not locked yet but are reserved: Blood packages gest may add, and std module names that a
# reader would take for a package.
EXTRA = {"std", "cli", "json", "time", "log", "regex", "diff", "fuzzy", "config", "csv", "terminal", "ui"}
# Reserved names that existing gest namespaces may keep, because the package is not a dependency and the
# namespace mirrors a Rust module with that name. Adding the package later needs a rename first.
ALLOWED = {"config", "ui"}
SKIP_DIRS = {".blood", ".git", ".gest", "oracle", "spike", "target", "node_modules"}


def locked_packages(root):
    path = os.path.join(root, "package.lock")
    if not os.path.exists(path):
        return set()
    text = open(path, encoding="utf-8").read()
    return set(re.findall(r'name:\s*"([A-Za-z0-9_]+)"', text))


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    reserved = (locked_packages(root) | EXTRA) - ALLOWED
    bad = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not os.path.exists(os.path.join(dirpath, d, "package.blood"))]
        for name in filenames:
            if not name.endswith(".blood"):
                continue
            path = os.path.join(dirpath, name)
            with open(path, encoding="utf-8") as f:
                for line in f:
                    m = re.match(r"\s*namespace\s+([A-Za-z0-9_.]+)", line)
                    if m:
                        segs = m.group(1).split(".")
                        hits = [s for s in segs[1:] if s in reserved]
                        if hits:
                            bad.append(f"{os.path.relpath(path, root)}: namespace {m.group(1)} uses {', '.join(hits)}")
                        break
    for b in bad:
        print(b)
    print(f"reserved: {' '.join(sorted(reserved))}", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
