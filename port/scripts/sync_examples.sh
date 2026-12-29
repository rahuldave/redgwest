#!/usr/bin/env bash
# Produce one real example of every .gest/ sidecar file kind with the oracle binary.
# Uses a throwaway HOME, XDG_* dirs, git identity and project dir; never touches real data.
# Output: port/storage/examples/.gest/** (gest.db excluded) and port/storage/examples/commands.log
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="$HERE/../storage/examples"
BIN="${GEST_BIN:-$HERE/../../oracle/gest-rust}"

T="$(mktemp -d "${TMPDIR:-/tmp}/gest-examples.XXXXXX")"
trap 'rm -rf "$T"' EXIT
mkdir -p "$T/home" "$T/proj"
printf '[user]\n\tname = Example Human\n\temail = human@example.com\n' > "$T/home/.gitconfig"

LOG="$T/commands.log"
g() { # run the oracle in the temp project with a clean environment; print the bare output
  echo "\$ gest $*" >> "$LOG"
  (cd "$T/proj" && env -i PATH=/usr/bin:/bin \
    HOME="$T/home" USER=example \
    GIT_CONFIG_NOSYSTEM=1 \
    XDG_CONFIG_HOME="$T/home/xdg-config" \
    XDG_DATA_HOME="$T/home/xdg-data" \
    XDG_CACHE_HOME="$T/home/xdg-cache" \
    XDG_STATE_HOME="$T/home/xdg-state" \
    GEST_CONFIG="$T/home/xdg-config/gest/config.toml" \
    NO_COLOR=1 EDITOR=true \
    "$BIN" --no-color --no-pager "$@" </dev/null) | tee -a "$LOG"
}

g init --local >/dev/null
T1=$(g task create "First task" -d "Do the first thing" -p high --tag backend,api -m owner=alice -m size=3 -q)
T2=$(g task create "Second task" -d "Depends on the first" -p 3 --tag backend -q)
T3=$(g task create "Doomed task" -q)
g task note add "$T1" --body "A note by the human." -q >/dev/null
g task note add "$T1" --body "A note by an agent." --agent claude -q >/dev/null
g task meta set "$T1" review.done true >/dev/null
g task block "$T1" "$T2" >/dev/null
A1=$(g artifact create "Design spec" -b $'# Design spec\n\nBody of the spec.\n' -t spec -m kind=adr -q)
g artifact note add "$A1" --body "Artifact note." -q >/dev/null
g task link "$T2" "$A1" --artifact --rel relates-to >/dev/null
I1=$(g iteration create "Sprint 1" -d "First sprint" -t sprint -m goal=ship -q)
g iteration add "$I1" "$T1" -p 1 >/dev/null
g iteration add "$I1" "$T2" -p 2 >/dev/null
g iteration note add "$I1" --body "Iteration note." -q >/dev/null 2>&1 || echo "(no iteration note command)" >> "$LOG"
g task claim "$T1" >/dev/null 2>&1 || true
g task delete "$T3" --yes >/dev/null 2>&1 || g task delete "$T3" >/dev/null 2>&1 || echo "(task delete failed)" >> "$LOG"

rm -rf "$OUT"
mkdir -p "$OUT"
(cd "$T/proj" && find .gest -type f ! -name 'gest.db*' -print0 | xargs -0 -I{} rsync -R {} "$OUT/")
(cd "$T/proj" && find .gest | sort) > "$OUT/tree.txt"
sed "s#$T#<tmp>#g" "$LOG" > "$OUT/commands.log"
# Raw rows of the same store, to show how ids, timestamps and JSON look inside SQLite.
DB="$T/proj/.gest/gest.db"
{
  for t in projects authors tags entity_tags tasks notes artifacts iterations iteration_tasks relationships \
           transactions transaction_events sync_digests; do
    echo "== $t"
    sqlite3 -header -separator ' | ' "$DB" "SELECT * FROM $t ORDER BY rowid;" | sed "s#$T#<tmp>#g"
    echo
  done
} > "$OUT/db_rows.txt"
echo "wrote $OUT"
