#!/bin/sh
# The end-to-end check of port revisions (PORTING.md, "Port revisions"): build a binary with
# GREST_PORT_REVISION=1, then run the revision scenarios of self_update_check.py with the
# revision-0 binary ./grest and with that binary.
#
# Usage: port/scripts/revision_check.sh
#
# ./grest must be built already (the gate's build step). The revision-1 binary is built in a
# private copy of the tree in a new temporary directory, never over ./grest: the copy leaves out
# .git, the Blood stores, the binaries, the oracle and the live .gest/, and takes only the fetched
# packages (.blood/pkgs) of the root package. Its store is new, so the build is cold in either mode
# of the gate. The copy, its store and its binary are deleted at the end, pass or fail.
set -eu
root=$(cd "$(dirname "$0")/../.." && pwd)
test -x "$root/grest" || { echo "revision_check.sh: $root/grest is missing; build it first"; exit 1; }
copy=$(mktemp -d "${TMPDIR:-/tmp}/grest-rev.XXXXXX")
trap 'rm -rf "$copy"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP
# Python's copytree, not rsync: the CI runners need nothing more than the gate needs already.
python3 -I - "$root" "$copy/tree" <<'PY'
import os, shutil, sys
src, dst = sys.argv[1], sys.argv[2]
TOP = {".git", "oracle", "gest", "grest", ".gest", "spike"}
ANY = {".blood", ".blood-cache", "__pycache__", "target"}
def ignore(d, names):
    top = os.path.samefile(d, src)
    return {n for n in names if n in ANY or (top and n in TOP)}
shutil.copytree(src, dst, symlinks=True, ignore=ignore)
PY
mkdir "$copy/tree/.blood"
cp -R "$root/.blood/pkgs" "$copy/tree/.blood/pkgs"
# The real blood first on PATH: the cold gate's wrapper would give this build the gate's store of
# the root package. The copy's own store, $copy/tree/.blood, starts empty.
oracle=${GEST_ORACLE:-$root/oracle/gest-rust}
(
  cd "$copy/tree"
  export PATH="$HOME/.blood/bin:$PATH"
  if [ -f "$oracle" ]; then export GEST_ORACLE="$oracle"; fi
  GREST_PORT_REVISION=1 sh port/scripts/build.sh
)
rev1="$copy/grest-rev1"
mv "$copy/tree/grest" "$rev1"
rm -rf "$copy/tree"
out=$(python3 -I "$root/port/scripts/self_update_check.py" "$root/grest" --revision-binary "$rev1" 'revision_*') && rc=0 || rc=$?
printf '%s\n' "$out"
if [ "$rc" -ne 0 ]; then
  exit "$rc"
fi
# Every revision scenario ran and passed: none skipped, none missing.
want=$(python3 -I "$root/port/scripts/self_update_check.py" --list 'revision_*' | wc -l | tr -d ' ')
got=$(printf '%s\n' "$out" | grep -c '^PASS revision_' || true)
if [ "$want" -lt 8 ] || [ "$got" != "$want" ] || printf '%s\n' "$out" | grep -q '^SKIP\|^FAIL'; then
  echo "revision_check.sh: $got of $want revision scenarios passed"
  exit 1
fi
echo "revision_check.sh: all $got revision scenarios passed"
