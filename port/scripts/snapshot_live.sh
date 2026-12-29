#!/usr/bin/env bash
# Print mtime (with its fraction of a second) and md5 of every file and directory under the live
# gest locations, to compare before and after a test run: the repo's .gest/,
# ~/Library/Application Support/gest and ~/.config/gest.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
for d in "$ROOT/.gest" "$HOME/Library/Application Support/gest" "$HOME/.config/gest"; do
  if [ -e "$d" ]; then
    find "$d" \( -type f -o -type d -o -type l \) -print0 | sort -z | while IFS= read -r -d '' f; do
      if [ -f "$f" ] && [ ! -L "$f" ]; then sum=$(md5 -q "$f"); else sum=$(stat -f %HT "$f" | tr ' ' _); fi
      printf '%s %s %s\n' "$(stat -f %Fm "$f")" "$sum" "$f"
    done
  else
    echo "absent $d"
  fi
done
