#!/usr/bin/env bash
# Capture shell completions and man pages of a gest binary.
# Usage: port/scripts/cli_generate.sh <gest-binary> <out-dir>
# Writes <out-dir>/completions/<shell>.txt (stdout), <shell>.stderr, and <out-dir>/man/*.1
set -u
bin=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
out=$(mkdir -p "$2" && cd "$2" && pwd)
tmp=$(mktemp -d)
mkdir -p "$tmp/bin" "$tmp/home" "$tmp/proj"
ln -s "$bin" "$tmp/bin/gest"
export PATH="$tmp/bin:/usr/bin:/bin" HOME="$tmp/home" NO_COLOR=1 TERM=dumb
export XDG_CONFIG_HOME="$tmp/home/.config" XDG_DATA_HOME="$tmp/home/.local/share" XDG_STATE_HOME="$tmp/home/.local/state" XDG_CACHE_HOME="$tmp/home/.cache"
mkdir -p "$out/completions" "$out/man"
cd "$tmp/proj"
for sh in bash elvish fish powershell zsh; do
  gest generate completions "$sh" >"$out/completions/$sh.txt" 2>"$out/completions/$sh.stderr"
  echo "exit=$?" >>"$out/completions/$sh.stderr"
done
rm -rf "$out/man"
gest generate man-pages "$out/man" >"$out/man-pages.stdout" 2>"$out/man-pages.stderr"
echo "exit=$?" >>"$out/man-pages.stderr"
# the stdout names the output dir; replace it so reruns compare equal
sed -i.bak "s#$out/man#<OUT>/man#g" "$out/man-pages.stdout" && rm -f "$out/man-pages.stdout.bak"
(cd "$tmp/home" && find . | sort) >"$out/home-after.txt"
rm -rf "$tmp"
