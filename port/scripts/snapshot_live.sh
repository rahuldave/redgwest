#!/usr/bin/env bash
# Print mtime (with its fraction of a second) and md5 of every file and directory under the live
# gest locations, to compare before and after a test run: the repo's .gest/,
# ~/Library/Application Support/gest, the XDG data dir's gest/ (~/.local/share/gest by default,
# where gest keeps its global database on Linux and macOS) and ~/.config/gest.
# Runs on macOS (BSD stat, md5) and Linux (GNU stat, md5sum). The output differs between the
# two, so compare only snapshots taken on the same machine.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
if stat -c %Y / >/dev/null 2>&1; then
  mtime() { stat -c %.9Y "$1"; }
  ftype() { stat -c %F "$1"; }
  sum() { md5sum <"$1" | cut -d ' ' -f 1; }
else
  mtime() { stat -f %Fm "$1"; }
  ftype() { stat -f %HT "$1"; }
  sum() { md5 -q "$1"; }
fi
for d in "$ROOT/.gest" "$HOME/Library/Application Support/gest" \
  "${XDG_DATA_HOME:-$HOME/.local/share}/gest" "${XDG_CONFIG_HOME:-$HOME/.config}/gest"; do
  if [ -e "$d" ]; then
    find "$d" \( -type f -o -type d -o -type l \) -print0 | sort -z | while IFS= read -r -d '' f; do
      if [ -f "$f" ] && [ ! -L "$f" ]; then s=$(sum "$f"); else s=$(ftype "$f" | tr ' ' _); fi
      printf '%s %s %s\n' "$(mtime "$f")" "$s" "$f"
    done
  else
    echo "absent $d"
  fi
done
