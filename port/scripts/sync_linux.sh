#!/bin/sh
# Copy this working tree, one way, to a Linux host for a gate run there.
# Usage: port/scripts/sync_linux.sh [HOST] [DEST]
#   HOST  an ssh host name (default: revenant)
#   DEST  a path on the host, relative to its home (default: Projects/redgwest-linux)
# It leaves out .git, the Blood stores, both binaries and the oracle: the host has its own oracle,
# built there, at DEST/oracle/gest-rust. It deletes files on the host that are gone here.
set -eu
root=$(cd "$(dirname "$0")/../.." && pwd)
host=${1:-revenant}
dest=${2:-Projects/redgwest-linux}
rsync -a --delete \
  --exclude .git --exclude /oracle/ --exclude /gest --exclude /grest --exclude '.gest/gest.db*' \
  --exclude .blood/ --exclude .blood-cache --exclude /spike/ --exclude __pycache__ --exclude target/ \
  "$root/" "$host:$dest/"
