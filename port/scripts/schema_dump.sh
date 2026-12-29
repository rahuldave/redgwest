#!/usr/bin/env bash
# Dump the schema and pragmas of a fresh gest database made by the oracle binary.
# Runs `init` (global store) and `init --local` (project-local store) in a throwaway HOME,
# with every XDG_* and GEST_* path pointed inside it, and never touches real user data.
# Output: port/storage/schema.sql, port/storage/pragmas.txt, port/storage/fresh_layout.txt
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="$HERE/../storage"
BIN="${GEST_BIN:-$HERE/../../oracle/gest-rust}"
mkdir -p "$OUT"

T="$(mktemp -d "${TMPDIR:-/tmp}/gest-schema.XXXXXX")"
trap 'rm -rf "$T"' EXIT
mkdir -p "$T/home" "$T/proj-global" "$T/proj-local"

run() { # run <cwd> <args...> with a clean environment
  local cwd="$1"; shift
  (cd "$cwd" && env -i PATH=/usr/bin:/bin \
    HOME="$T/home" \
    XDG_CONFIG_HOME="$T/home/xdg-config" \
    XDG_DATA_HOME="$T/home/xdg-data" \
    XDG_CACHE_HOME="$T/home/xdg-cache" \
    XDG_STATE_HOME="$T/home/xdg-state" \
    GEST_CONFIG="$T/home/xdg-config/gest/config.toml" \
    NO_COLOR=1 \
    "$BIN" --no-color --no-pager "$@")
}

run "$T/proj-global" init >/dev/null
run "$T/proj-local" init --local >/dev/null

{
  echo "# files created under the temp root after 'init' (global) and 'init --local'"
  (cd "$T" && find . -type f -o -type d | sort | sed 's#^\./##')
} > "$OUT/fresh_layout.txt"

GLOBAL_DB="$T/home/xdg-data/gest/gest.db"
LOCAL_DB="$T/proj-local/.gest/gest.db"

dump_pragmas() {
  local db="$1"
  for p in user_version journal_mode foreign_keys page_size encoding application_id auto_vacuum \
           synchronous schema_version freelist_count; do
    printf '%-16s %s\n' "$p" "$(sqlite3 "$db" "PRAGMA $p;")"
  done
}

{
  echo "-- .schema of a fresh global store: \$XDG_DATA_HOME/gest/gest.db"
  sqlite3 "$GLOBAL_DB" .schema
  echo
  echo "-- _migrations contents (version|name|applied_at)"
  sqlite3 "$GLOBAL_DB" "SELECT version, name, applied_at FROM _migrations ORDER BY version;" | sed 's/^/-- /'
  echo
  echo "-- user tables: $(sqlite3 "$GLOBAL_DB" "SELECT count(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';")"
  echo "-- indexes (explicit): $(sqlite3 "$GLOBAL_DB" "SELECT count(*) FROM sqlite_master WHERE type='index' AND sql IS NOT NULL;")"
  echo "-- row counts after init:"
  for t in $(sqlite3 "$GLOBAL_DB" "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;"); do
    echo "--   $t $(sqlite3 "$GLOBAL_DB" "SELECT count(*) FROM \"$t\";")"
  done
  echo
  if diff <(sqlite3 "$GLOBAL_DB" .schema) <(sqlite3 "$LOCAL_DB" .schema) >/dev/null; then
    echo "-- the .gest/gest.db made by 'init --local' has the identical .schema"
  else
    echo "-- WARNING: .gest/gest.db schema differs from the global one"
  fi
} > "$OUT/schema.sql"

{
  echo "## global store: \$XDG_DATA_HOME/gest/gest.db (read with sqlite3 CLI, a new connection)"
  dump_pragmas "$GLOBAL_DB"
  echo
  echo "## local store: <project>/.gest/gest.db"
  dump_pragmas "$LOCAL_DB"
  echo
  echo "## per-connection settings the code applies (grep PRAGMA/busy_timeout in src, non-test):"
  # The gest source checkout: $GEST_SRC, else ../gest next to this repository; shown as <gest>.
  GEST_SRC="${GEST_SRC:-$HERE/../../../gest}"
  (cd "$GEST_SRC" && grep -rn --include='*.rs' -E 'PRAGMA|busy_timeout\(' src/store.rs) \
    | grep -v '^\s*//' | grep -vE ':[0-9]+:\s*//' | sed 's#^#<gest>/#' || true
  echo
  echo "## foreign_keys is per-connection; sqlite3 CLI shows 0, gest sets ON in Db::connect (src/store.rs)."
  echo "## journal_mode=WAL is persistent in the file; gest also sets it on every connection to a file db."
} > "$OUT/pragmas.txt"

echo "wrote $OUT/schema.sql $OUT/pragmas.txt $OUT/fresh_layout.txt"
