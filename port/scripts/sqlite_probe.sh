#!/bin/sh
# Compares the SQLite that the oracle runs (bundled by libsql 0.9.30, at the version in gest's
# Cargo.lock) with the system libsqlite3 that the port links: sqlite_version(), PRAGMA
# compile_options, connection PRAGMAs before and after WAL, and every SQLITE_LIMIT_* value.
# Usage: sh port/scripts/sqlite_probe.sh [GEST_SRC]   (default $GEST_SRC, else ../gest next to this repository)
# Needs cargo with the crates already in ${CARGO_HOME:-~/.cargo} (it builds --offline) and clang.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
src=${1:-${GEST_SRC:-$here/../../../gest}}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cp -R "$here/sqlite_probe/." "$work/"
cp "$src/Cargo.lock" "$work/Cargo.lock"
(cd "$work" && HTTPS_PROXY=http://127.0.0.1:9 HTTP_PROXY=http://127.0.0.1:9 CARGO_TARGET_DIR="$work/target" cargo build --release --offline -q)
clang -o "$work/sys" "$work/sys.c" -lsqlite3
"$work/target/release/gest" "$work/libsql.db" | sed 's/ = Text("\(.*\)")$/ = \1/; s/ = Integer(\(.*\))$/ = \1/' | sort > "$work/libsql.txt"
"$work/sys" "$work/sys.db" | grep -v ' max = ' | sort > "$work/sys.txt"
echo "--- libsql (oracle)  +++ system (port)"
diff "$work/libsql.txt" "$work/sys.txt" || true
