#!/usr/bin/env bash
# The finish gate of the port, every step in order. Each step prints one line,
#   PASS <step> (<seconds> s)   or   FAIL <step> (<seconds> s): <log file>
# and the script exits 1 when any step failed, else 0. The logs stay in a temp dir, named on the
# last line.
#
# Usage: port/scripts/gate.sh
#
# Steps: the live gest locations (the repo's .gest/ by hash and mtime, ~/Library/Application
# Support/gest, ~/.config/gest) are recorded first; then the build (port/scripts/build.sh), the
# unit suite and the integration suite (no verdict cache), `blood check` and `blood lint` in both
# packages, the reconcile self-test and reconcile_tests.py over all 12 work packages, the
# namespace and stub gates, golden.sh with the port diffed against port/golden/rust, the
# normalizer self-test on a fresh oracle run, and last the live locations again, which must be
# unchanged. Without oracle/gest-rust the oracle tests and the normalizer self-test fail; with
# GEST_SKIP_ORACLE=1 they skip, and the self-test prints a SKIP line.
set -u
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
SCRIPTS="$ROOT/port/scripts"
export PATH="$HOME/.blood/bin:$PATH"
LOGS=$(mktemp -d "${TMPDIR:-/tmp}/gate.XXXXXX")
failed=0

# step NAME COMMAND...: runs COMMAND in ROOT with its output in LOGS/NAME.log.
step() {
  local name=$1
  shift
  local log="$LOGS/$name.log"
  local start=$SECONDS
  if (cd "$ROOT" && "$@") >"$log" 2>&1; then
    printf 'PASS %s (%d s)\n' "$name" $((SECONDS - start))
  else
    printf 'FAIL %s (%d s): %s\n' "$name" $((SECONDS - start)) "$log"
    failed=1
  fi
}

unit_suite() { BLOOD_NO_VERDICT_CACHE=1 blood test; }
integration_suite() { cd tests/integration && BLOOD_NO_VERDICT_CACHE=1 blood test; }
check_integration() { cd tests/integration && blood check; }
lint_integration() { cd tests/integration && blood lint; }
reconcile() {
  python3 "$SCRIPTS/reconcile_tests.py" WP01 WP02 WP03 WP04 WP05 WP06 WP07 WP08 WP09 WP10 WP11 WP12 &&
    ! grep -Eq '^(missing|duplicate|trivial check|no check|multi-id|not compiled):' "$LOGS/reconcile.log"
}
golden() {
  local out
  out=$(mktemp -d "${TMPDIR:-/tmp}/gate-golden.XXXXXX") || return 1
  rmdir "$out"
  bash "$SCRIPTS/golden.sh" "$ROOT/gest" "$out" && diff -r "$ROOT/port/golden/rust" "$out"
  local rc=$?
  rm -rf "$out"
  return $rc
}
golden_selftest() {
  if [ ! -f "$ROOT/oracle/gest-rust" ]; then
    echo "oracle/gest-rust is missing; set GEST_SKIP_ORACLE=1 to skip the tests that need it"
    return 1
  fi
  local out
  out=$(mktemp -d "${TMPDIR:-/tmp}/gate-oracle.XXXXXX") || return 1
  rmdir "$out"
  bash "$SCRIPTS/golden.sh" "$ROOT/oracle/gest-rust" "$out" --keep-raw &&
    python3 "$SCRIPTS/golden_normalize_selftest.py" "$out.raw" "$ROOT/port/golden/rust"
  local rc=$?
  rm -rf "$out" "$out.raw"
  return $rc
}
live_unchanged() { diff "$LOGS/live_before.txt" "$LOGS/live_after.txt"; }

bash "$SCRIPTS/snapshot_live.sh" >"$LOGS/live_before.txt" 2>&1 || {
  echo "FAIL snapshot_before: $LOGS/live_before.txt"
  exit 1
}
echo "PASS snapshot_before ($(wc -l <"$LOGS/live_before.txt" | tr -d ' ') entries)"
step build sh "$SCRIPTS/build.sh"
step unit_suite unit_suite
step integration_suite integration_suite
step check blood check
step check_integration check_integration
step lint blood lint
step lint_integration lint_integration
step reconcile_selftest python3 "$SCRIPTS/reconcile_selftest.py"
step reconcile reconcile
step namespace_collisions python3 "$SCRIPTS/namespace_collisions.py"
step stub_gate python3 "$SCRIPTS/stub_gate.py"
step golden golden
if [ ! -f "$ROOT/oracle/gest-rust" ] && [ "${GEST_SKIP_ORACLE:-}" = 1 ]; then
  echo "SKIP golden_selftest: oracle/gest-rust is missing (GEST_SKIP_ORACLE=1)"
else
  step golden_selftest golden_selftest
fi
bash "$SCRIPTS/snapshot_live.sh" >"$LOGS/live_after.txt" 2>&1
step live_unchanged live_unchanged
if [ $failed -eq 0 ]; then echo "gate: all steps passed; logs in $LOGS"; else echo "gate: FAILED; logs in $LOGS"; fi
exit $failed
