#!/bin/sh
# Build ./grest (the port's binary; Rust's is gest, see PORTING.md "The binary is grest") with the
# build date and git revision that gest's build.rs embeds.
# build_info.py writes ui/components/molecules/build_info.blood; the checked-in placeholder
# (both values "unknown") comes back after the build, so the tree stays unchanged. It comes back
# on SIGINT, SIGTERM and SIGHUP too (dash runs no EXIT trap when a signal ends it): the build is
# stopped, the placeholder restored, and the script ends by the same signal.
set -eu
root=$(cd "$(dirname "$0")/../.." && pwd)
cd "$root"
target=ui/components/molecules/build_info.blood
saved=$(mktemp "${TMPDIR:-/tmp}/build_info.XXXXXX")
cp "$target" "$saved"
child=
restore() {
  if [ -n "$saved" ]; then
    cp "$saved" "$target"
    rm -f "$saved"
    saved=
  fi
}
stop() {
  trap '' INT TERM HUP
  if [ -n "$child" ]; then
    # A command started with `&` ignores SIGINT in a shell without job control: send SIGTERM.
    kill -TERM "$child" 2>/dev/null || true
    wait "$child" 2>/dev/null || true
  fi
  restore
  trap - EXIT "$1"
  kill -s "$1" $$
  # Not reached unless the signal is ignored in this shell's parent: exit as the shells do.
  exit 1
}
trap restore EXIT
trap 'stop INT' INT
trap 'stop TERM' TERM
trap 'stop HUP' HUP
python3 port/scripts/build_info.py
blood build -o grest "$@" &
child=$!
wait "$child"
