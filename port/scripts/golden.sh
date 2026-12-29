#!/usr/bin/env bash
# Golden-output scenario for gest. Runs a fixed sequence of commands against a gest binary in a fresh temp
# HOME and project dir with a fixed environment, and writes one record per step.
#
# Usage: port/scripts/golden.sh <gest-binary> <out-dir> [--keep-raw] [--oracle]
#   <out-dir>/NNN_<name>.txt  one file per step: command, cwd, stdin, exit code, stdout, stderr (normalized)
#   <out-dir>/index.tsv       step, name, exit code, command
# With --keep-raw the un-normalized outputs stay in <out-dir>.raw/.
# The binary runs as `grest`, the port's name, through a link of that name: clap prints argv[0]'s file name
# in usage lines. Give --oracle for the Rust oracle: each raw output is then mapped with port/rename.tsv
# (port/scripts/rename.py) as the output of its command line before it is kept and normalized, so the
# records show what the port must print, `grest` where Rust prints its own name `gest` (PORTING.md, "The
# binary is grest"). A `shell` step's output is mapped as the output of the words after its first `grest`.
# The completion scripts and the man page go through the map ($NAMEMAP ARGS) before their checksums; for
# the port $NAMEMAP copies its input. Never give --oracle for the port: the map would hide a `gest` the
# port prints.
# <out-dir> must not exist or be a previous output (index.tsv, no subdirectories); anything else is refused
# with exit 2 and left untouched. The new output is built next to it and swapped in only when complete.
#
# Compare two runs: diff -r port/golden/rust port/golden/<other>
# Requirements: bash, python3, curl, sqlite3 (optional), a free TCP port on 127.0.0.1.
# The run never uses the network: proxies point at a closed port, and `self-update`/`version` see that as offline.
set -u
[ $# -ge 2 ] || { echo "usage: $0 <gest-binary> <out-dir> [--keep-raw]" >&2; exit 2; }
BIN=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
KEEP_RAW=
ORACLE=
for a in "${@:3}"; do
  case $a in
    --keep-raw) KEEP_RAW=--keep-raw ;;
    --oracle) ORACLE=1 ;;
    *) echo "unknown option: $a" >&2; exit 2 ;;
  esac
done
SCRIPTS=$(cd "$(dirname "$0")" && pwd)
[ -x "$BIN" ] || { echo "not executable: $BIN" >&2; exit 2; }

# <out-dir> is replaced at the end, so it must be absent or a previous golden output: a directory with
# index.tsv and no subdirectories. Anything else is refused and left alone. The same rule, without
# index.tsv, holds for <out-dir>.raw (a flat directory of step files) when --keep-raw is given.
# is_flat DIR [MARKER]: DIR is a plain directory (not a symlink) with no subdirectories (and holds MARKER).
is_flat() {
  [ -d "$1" ] && [ ! -L "$1" ] || return 1
  [ -z "$(find "$1" -mindepth 1 \( -type d -o -type l \) -print -quit)" ] || return 1
  [ -z "${2:-}" ] || [ -f "$1/$2" ]
}
OUT_PARENT=$(cd "$(dirname "$2")" 2>/dev/null && pwd) || { echo "parent of <out-dir> does not exist: $2" >&2; exit 2; }
OUT="$OUT_PARENT/$(basename "$2")"
case $(basename "$2") in .|..|/) echo "refusing <out-dir> $2: name a directory" >&2; exit 2;; esac
if [ -e "$OUT" ] || [ -L "$OUT" ]; then
  is_flat "$OUT" index.tsv || { echo "refusing to replace $OUT: not a previous golden output (index.tsv, no subdirectories)" >&2; exit 2; }
fi
if [ "$KEEP_RAW" = "--keep-raw" ] && { [ -e "$OUT.raw" ] || [ -L "$OUT.raw" ]; }; then
  is_flat "$OUT.raw" || { echo "refusing to replace $OUT.raw: not a previous raw output (no subdirectories)" >&2; exit 2; }
fi

# A short path under /tmp: the web reload socket path must fit in SUN_LEN (104 bytes on macOS).
ROOT=$(mktemp -d /tmp/gg.XXXXXX)
ROOT=$(cd "$ROOT" && pwd -P)
RAW="$ROOT/raw"
mkdir -p "$ROOT/bin" "$ROOT/home" "$ROOT/proj" "$ROOT/local" "$ROOT/other" "$ROOT/attach" "$ROOT/legacy" "$RAW"
ln -s "$BIN" "$ROOT/bin/grest"
# A git that answers `git config user.name` / `user.email` from the fixed config below; the real git is used.
cat >"$ROOT/home/.gitconfig" <<'EOF'
[user]
	name = Golden Tester
	email = golden@example.com
EOF
# `false` as editor: any step that would open an editor fails the same way (exit 70).
GENV=(
  "PATH=$ROOT/bin:/usr/bin:/bin"
  "HOME=$ROOT/home"
  "USER=golden"
  "LANG=C.UTF-8"
  "TZ=UTC"
  "TERM=dumb"
  "COLUMNS=100"
  "EDITOR=false"
  "VISUAL=false"
  "GIT_CONFIG_GLOBAL=$ROOT/home/.gitconfig"
  "GIT_CONFIG_NOSYSTEM=1"
  "XDG_CONFIG_HOME=$ROOT/home/.config"
  "XDG_DATA_HOME=$ROOT/home/.local/share"
  "XDG_STATE_HOME=$ROOT/home/.local/state"
  "XDG_CACHE_HOME=$ROOT/home/.cache"
  "TMPDIR=$ROOT/tmp"
  "HTTPS_PROXY=http://127.0.0.1:9"
  "HTTP_PROXY=http://127.0.0.1:9"
  "ALL_PROXY=http://127.0.0.1:9"
  "https_proxy=http://127.0.0.1:9"
  "http_proxy=http://127.0.0.1:9"
)
if [ -n "$ORACLE" ]; then
  GENV+=("NAMEMAP=$(command -v python3) $SCRIPTS/rename.py --")
else
  # `sh -c cat ARGS...` copies stdin and ignores ARGS.
  GENV+=("NAMEMAP=sh -c cat")
fi
mkdir -p "$ROOT/tmp" "$ROOT/args"

N=0
CWD="$ROOT/proj"
LAST=""

# step NAME [VAR=VAL ...] -- ARGS...   run `grest ARGS` in $CWD; extra env before `--`.
# Set STDIN to a string to feed it on stdin (else stdin is /dev/null).
step() {
  local name=$1; shift
  local extra=()
  while [ $# -gt 0 ] && [ "$1" != "--" ]; do extra+=("$1"); shift; done
  shift
  N=$((N + 1))
  local id; id=$(printf '%03d_%s' "$N" "$name")
  local f="$RAW/$id"
  {
    printf 'cmd: grest'; printf ' %q' "$@"; printf '\n'
    printf 'cwd: %s\n' "$CWD"
    [ ${#extra[@]} -gt 0 ] && printf 'env: %s\n' "${extra[*]}"
    [ -n "${STDIN:-}" ] && printf 'stdin: %q\n' "$STDIN"
  } >"$f.cmd"
  # The command line, for the map of the oracle's output (rename.py --args-file).
  { [ $# -eq 0 ] || printf '%s\0' "$@"; } >"$ROOT/args/$id"
  if [ -n "${STDIN:-}" ]; then
    (cd "$CWD" && printf '%s' "$STDIN" | env -i "${GENV[@]}" ${extra[@]+"${extra[@]}"} grest "$@" >"$f.out" 2>"$f.err")
  else
    (cd "$CWD" && env -i "${GENV[@]}" ${extra[@]+"${extra[@]}"} grest "$@" </dev/null >"$f.out" 2>"$f.err")
  fi
  echo $? >"$f.code"
  LAST=$f
}

# cap VAR NAME -- ARGS...   like step, then set VAR to stdout with whitespace removed (for -q id capture).
# Not run in $(...): a subshell would lose the step counter.
cap() {
  local var=$1; shift
  step "$@"
  printf -v "$var" '%s' "$(tr -d '[:space:]' <"$LAST.out")"
}

# shell STEP-NAME COMMAND...   record an arbitrary shell command (curl, ls) as a step
shell() {
  local name=$1; shift
  N=$((N + 1))
  local id; id=$(printf '%03d_%s' "$N" "$name")
  local f="$RAW/$id"
  printf 'sh: %s\ncwd: %s\n' "$*" "$CWD" >"$f.cmd"
  # The words after the first `grest`, for the map of the oracle's output; `sh` when none.
  python3 -c 'import shlex, sys; w = sys.argv[1].replace(";", " ; ").split(); w = w[w.index("grest") + 1:] if "grest" in w else ["sh"]; sys.stdout.write("".join(x + "\0" for x in w))' "$*" >"$ROOT/args/$id"
  (cd "$CWD" && env -i "${GENV[@]}" bash -c "$*" </dev/null >"$f.out" 2>"$f.err")
  echo $? >"$f.code"
  LAST=$f
}

# ---------------------------------------------------------------- scenario
# shellcheck source=golden_scenario.sh
. "$SCRIPTS/golden_scenario.sh"

# ---------------------------------------------------------------- the oracle's name
if [ -n "$ORACLE" ]; then
  for f in "$RAW"/*.out "$RAW"/*.err; do
    python3 "$SCRIPTS/rename.py" --args-file "$ROOT/args/$(basename "${f%.*}")" <"$f" >"$f.named" && mv "$f.named" "$f" || { echo "rename.py failed on $f" >&2; rm -rf "$ROOT"; exit 1; }
  done
fi

# ---------------------------------------------------------------- normalize
# Write into a fresh directory next to <out-dir>, then swap it in. The old output is removed only after the
# new one is complete, and only after checking again that it is still a previous golden output.
NEW=$(mktemp -d "$OUT.tmp.XXXXXX") || { echo "cannot create a temp dir next to $OUT" >&2; rm -rf "$ROOT"; exit 2; }
chmod 755 "$NEW"
if ! python3 "$SCRIPTS/golden_normalize.py" "$RAW" "$NEW" "$ROOT"; then
  echo "normalize failed; $OUT left unchanged" >&2; rm -rf "$NEW" "$ROOT"; exit 1
fi
# replace DEST NEWDIR [MARKER]: move NEWDIR to DEST, removing a previous flat DEST first
replace() {
  if [ -e "$1" ] || [ -L "$1" ]; then
    is_flat "$1" ${3:+"$3"} || { echo "refusing to replace $1: it changed during the run" >&2; rm -rf "$2"; return 2; }
    local old; old=$(mktemp -d "$1.old.XXXXXX") && mv "$1" "$old/x" && mv "$2" "$1" && rm -rf "$old"
  else
    mv "$2" "$1"
  fi
}
replace "$OUT" "$NEW" index.tsv || { rm -rf "$ROOT"; exit 2; }
if [ "$KEEP_RAW" = "--keep-raw" ]; then
  NEWRAW=$(mktemp -d "$OUT.raw.tmp.XXXXXX") && chmod 755 "$NEWRAW" && cp -R "$RAW/." "$NEWRAW/" && replace "$OUT.raw" "$NEWRAW" || { rm -rf "$ROOT"; exit 2; }
fi
rm -rf "$ROOT"
echo "golden: $N steps -> $OUT"
