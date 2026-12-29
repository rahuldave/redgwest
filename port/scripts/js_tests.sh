#!/bin/sh
# Runs the Rust repo's two JavaScript tests (tests/js/*.js, copied byte for byte) with node
# against the port's copies of templates/forms.js and templates/live.js, as gest's CI does.
# The Blood tests js::forms_preview and js::live_update_draft run the same checks against the
# embedded copies (web/assets/embedded.blood). Exits 0 with a note when node is absent.
set -eu
cd "$(dirname "$0")/../.."
if ! command -v node >/dev/null 2>&1; then
  echo "skipped: node is not installed"
  exit 0
fi
node tests/js/forms_preview.js templates/forms.js
node tests/js/live_update_draft.js templates/live.js
echo "js tests: 2 passed"
