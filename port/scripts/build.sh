#!/bin/sh
# Build ./gest with the build date and git revision that gest's build.rs embeds.
# build_info.py writes ui/components/molecules/build_info.blood; the checked-in placeholder
# (both values "unknown") comes back after the build, so the tree stays unchanged.
set -eu
root=$(cd "$(dirname "$0")/../.." && pwd)
cd "$root"
target=ui/components/molecules/build_info.blood
saved=$(mktemp "${TMPDIR:-/tmp}/build_info.XXXXXX")
cp "$target" "$saved"
trap 'cp "$saved" "$target"; rm -f "$saved"' EXIT
python3 port/scripts/build_info.py
blood build -o gest "$@"
