# Scenario for golden.sh (sourced; uses step/cap/shell, $ROOT, $CWD).
# Commands refer to entities by the 8-character short id that `-q` prints, so the normalizer maps them.
# Keep step names stable: the diff between two runs pairs files by name.

# ======================================================= A. no project yet
CWD="$ROOT/other"
step version_flag -- --version
step version_short_flag -- -V
step help_root -- --help
step help_root_short -- -h
step help_task -- help task
step version_cmd -- version
step no_args --
step unknown_command -- frobnicate
step unknown_flag -- task list --bogus
step task_list_uninit -- task list
step task_create_uninit -- task create "x"
step project_uninit -- project
step project_json_uninit -- project --json
step search_uninit -- search anything
step config_show_uninit -- config show
step config_get_uninit -- config get log.level
step project_list_empty -- project list
step tag_list_uninit -- tag list

# ======================================================= B. init (global store)
CWD="$ROOT/proj"
step init -- init
step init_again -- init
step project_show -- project
step project_show_json -- project --json
step project_list -- project list
step project_list_json -- project list --json
step config_show -- config show
step config_get_log_level -- config get log.level
step config_get_unknown -- config get nope.nothing
step config_set_project -- config set log.level info
step config_get_after_set -- config get log.level
step config_set_global -- config set --global serve.port 2400
step config_get_serve_port -- config get serve.port
step config_set_bad_value "GEST_CONFIG=$ROOT/tmp/bad.toml" -- config set --global serve.port notanumber
step config_show_bad_value "GEST_CONFIG=$ROOT/tmp/bad.toml" -- config show
shell config_files "find . \"\$HOME/.config\" \"$ROOT/tmp/bad.toml\" -name '*.toml' | LC_ALL=C sort | while read -r f; do echo \"=== \$f\"; cat \"\$f\"; done"
step config_show_after -- config show
step config_env_override "GEST_LOG__LEVEL=error" -- config get log.level
step config_set_reset -- config set log.level warn

# ======================================================= C. tasks
step task_list_empty -- task list
step task_list_empty_json -- task list --json
cap T1 task_create_q -- task create "Write the parser" -q
cap T2 task_create_desc_prio -- task create "Design the schema" -d "Tables and keys" -p high -q
step task_create_human -- task create "Plain human create" -d "Shown in human form"
cap T3 task_create_json_q -- task create "Ship release" -p 0 -s in-progress --tag release,urgent -m owner=ops -m size.points=3 -q
step task_create_json -- task create "JSON shaped" -d "body" --json
step task_create_raw -- task create "Raw shaped" -d "body" -r
cap T4 task_create_metajson -- task create "Meta JSON" --metadata-json '{"a":{"b":[1,2]},"flag":true}' --assign "Golden Tester" -q
cap T5 task_create_link -- task create "Child task" -l "child-of:$T1" -q
STDIN=$'# Piped heading title\n\nBody from **stdin**.\n- item one\n- item two\n' cap T6 task_create_stdin -- task create -q
STDIN=$'{"title":"Batch one","priority":2}\n{"title":"Batch two","tags":["batch"]}\n' step task_create_batch -- task create --batch
STDIN=$'{"title":"Batch bad"\n' step task_create_batch_bad -- task create --batch
step task_create_bad_priority -- task create "Bad" -p 9
step task_create_bad_status -- task create "Bad" -s nope
step task_create_bad_link -- task create "Bad" -l "nope:$T1"
step task_create_no_title -- task create
step task_list -- task list
step task_list_all -- task list --all
step task_list_json -- task list --json
step task_list_quiet -- task list -q
step task_list_raw -- task list -r
step task_list_status -- task list -s in-progress
step task_list_tag -- task list -t release
step task_list_limit -- task list --limit 2
step task_list_assigned -- task list --assigned-to "Golden Tester"
step task_list_alias_ls -- task ls
step task_show -- task show "$T2"
step task_show_json -- task show "$T2" --json
step task_show_raw -- task show "$T2" -r
step task_show_stdin_body -- task show "$T6"
step task_show_meta -- task show "$T4"
step task_show_alias_view -- task view "$T3"
step task_show_notfound -- task show kkkkkkkk
step task_show_badprefix -- task show 'AB!'
step task_update_title -- task update "$T1" -t "Write the parser v2"
step task_update_many -- task update "$T1" -d "New description" -p low -m reviewer=ana --tag parser
step task_update_json -- task update "$T1" -s open --json
step task_update_quiet -- task update "$T1" -p medium -q
step task_update_bad_status -- task update "$T1" -s nope
step task_claim -- task claim "$T1"
step task_claim_as -- task claim "$T2" --as agent-007
step task_claim_json -- task claim "$T4" --json
step task_complete -- task complete "$T2"
step task_complete_again -- task complete "$T2"
step task_cancel -- task cancel "$T4" --json
step task_block -- task block "$T1" "$T5"
step task_link_relates -- task link "$T3" "$T6"
step task_link_rel_blocks -- task link "$T6" "$T5" --rel blocks --json
step task_link_bad_rel -- task link "$T6" "$T5" --rel sideways
step task_show_links -- task show "$T5"
step task_unlink -- task unlink "$T3" "$T6"
step task_unlink_missing -- task unlink "$T3" "$T6"
step task_tag -- task tag "$T6" docs
step task_tag_multi -- task tag "$T6" alpha,beta
step task_untag -- task untag "$T6" alpha
step task_untag_json -- task untag "$T6" beta --json
step task_meta_set -- task meta set "$T6" review.state approved
step task_meta_set_num -- task meta set "$T6" review.score 42
step task_meta_set_json -- task meta set "$T6" data '[1,{"x":null}]' --as-json
step task_meta_set_badjson -- task meta set "$T6" data '{oops' --as-json
step task_meta_get -- task meta get "$T6" review.state
step task_meta_get_obj -- task meta get "$T6" review
step task_meta_get_json -- task meta get "$T6" review --json
step task_meta_get_raw -- task meta get "$T6" review.score -r
step task_meta_get_missing -- task meta get "$T6" no.such.key
step task_meta_unset -- task meta unset "$T6" review.score
step task_meta_delete_alias -- task meta delete "$T6" data
step task_note_add -- task note add "$T1" -b "First note on the parser"
cap N1 task_note_add_q -- task note add "$T1" -b "Second note" --agent claude -q
step task_note_add_json -- task note add "$T1" -b "Third note" --json
step task_note_list -- task note list "$T1"
step task_note_list_json -- task note list "$T1" --json
step task_note_list_limit -- task note list "$T1" --limit 1
step task_note_show -- task note show "$N1"
step task_note_show_json -- task note show "$N1" --json
step task_note_update -- task note update "$N1" -b "Second note, edited"
step task_note_update_editor -- task note update "$N1" -b -
step task_note_delete_noyes -- task note delete "$N1"
step task_note_delete -- task note delete "$N1" --yes
step task_show_notes -- task show "$T1"
step task_delete_noyes -- task delete "$T5"
step task_delete -- task delete "$T5" --yes
step task_delete_json -- task delete "$T6" --yes --json
step task_list_after_delete -- task list --all

# ======================================================= D. artifacts
printf '# Spec from file\n\nA *source* file body.\n\n```rust\nfn main() {}\n```\n' >"$ROOT/proj/spec.md"
cap A1 artifact_create_q -- artifact create "Architecture decision" -b $'## Context\n\nWe need a store.\n\n> quoted\n\n1. one\n2. two\n' -t adr,design -q
step artifact_create_source_notitle -- artifact create --source spec.md
cap A2 artifact_create_source -- artifact create "Spec from file" --source spec.md -q
STDIN=$'# Stdin artifact\n\nPiped body text.\n' cap A3 artifact_create_stdin -- artifact create -m kind=note -q
step artifact_create_json -- artifact create "JSON artifact" -b "x" --json
step artifact_create_human -- artifact create "Human artifact" -b "y"
STDIN=$'{"title":"Batch art","body":"b1"}\n{"title":"Batch art 2","body":"b2","tags":["x"]}\n' step artifact_create_batch -- artifact create --batch
step artifact_create_missing_source -- artifact create --source nope.md
step artifact_list -- artifact list
step artifact_list_json -- artifact list --json
step artifact_list_tag -- artifact list -t adr
step artifact_list_limit -- artifact list --limit 1
step artifact_show -- artifact show "$A1"
step artifact_show_json -- artifact show "$A1" --json
step artifact_show_raw -- artifact show "$A2" -r
step artifact_show_stdin -- artifact show "$A3"
step artifact_update -- artifact update "$A2" -T "Spec from file v2" -b "Replaced body" -m status=final
step artifact_update_tags -- artifact update "$A2" -t one,two --json
step artifact_update_edit -- artifact update "$A2" -e
step artifact_tag -- artifact tag "$A3" research
step artifact_untag -- artifact untag "$A3" research
step artifact_meta_set -- artifact meta set "$A3" owner.name "Ana"
step artifact_meta_get -- artifact meta get "$A3" owner.name
step artifact_meta_unset -- artifact meta unset "$A3" owner
step artifact_note_add -- artifact note add "$A1" -b "Artifact note"
cap AN artifact_note_add_q -- artifact note add "$A1" -b "Another" -q
step artifact_note_list -- artifact note list "$A1"
step artifact_note_show -- artifact note show "$AN"
step artifact_note_update -- artifact note update "$AN" -b "Another, edited"
step artifact_note_delete -- artifact note delete "$AN" --yes
step artifact_archive -- artifact archive "$A3"
step artifact_archive_again -- artifact archive "$A3"
step artifact_list_after_archive -- artifact list
step artifact_list_archived -- artifact list --archived
step artifact_list_all -- artifact list --all --json
step artifact_delete -- artifact delete "$A2" --yes
step artifact_show_deleted -- artifact show "$A2"

# ======================================================= E. iterations
cap I1 iteration_create_q -- iteration create "Sprint one" -d "First sprint" -t sprint -q
step iteration_create_json -- iteration create "Sprint json" --json
cap I2 iteration_create_second -- iteration create "Sprint two" -q
cap P1 it_task_p1a -- task create "Phase one A" -q
cap P2 it_task_p1b -- task create "Phase one B" -p 1 -q
cap P3 it_task_p2 -- task create "Phase two" -i "$I1" --phase 2 -q
step iteration_add -- iteration add "$I1" "$P1" -p 1
step iteration_add_json -- iteration add "$I1" "$P2" -p 1 --json
step iteration_add_again -- iteration add "$I1" "$P1" -p 1
STDIN=$(printf '{"task":"%s","phase":3}\n' "$T3") step iteration_add_batch -- iteration add "$I1" --batch
step task_block_in_iteration -- task block "$P1" "$P3"
step iteration_list -- iteration list
step iteration_list_json -- iteration list --json
step iteration_list_all -- iteration list --all
step iteration_list_available -- iteration list --has-available
step iteration_list_tag -- iteration list -t sprint
step iteration_show -- iteration show "$I1"
step iteration_show_json -- iteration show "$I1" --json
step iteration_status -- iteration status "$I1"
step iteration_status_json -- iteration status "$I1" --json
step iteration_graph -- iteration graph "$I1"
step iteration_graph_json -- iteration graph "$I1" --json
step iteration_next -- iteration next "$I1"
step iteration_next_json -- iteration next "$I1" --json
step iteration_next_agent_noclaim -- iteration next "$I1" --agent bot
step iteration_next_claim -- iteration next "$I1" --claim --agent bot
step iteration_advance_blocked -- iteration advance "$I1"
step iteration_advance_force -- iteration advance "$I1" --force
step iteration_status_after_advance -- iteration status "$I1"
step iteration_update -- iteration update "$I1" -t "Sprint one (renamed)" -m goal=ship
step iteration_tag -- iteration tag "$I1" q4
step iteration_untag -- iteration untag "$I1" q4
step iteration_meta_get -- iteration meta get "$I1" goal
step iteration_link -- iteration link "$I1" "$I2" --rel blocks
step iteration_link_artifact -- iteration link "$I1" "$A1" --artifact
step iteration_unlink -- iteration unlink "$I1" "$I2"
step iteration_remove -- iteration remove "$I1" "$P2"
step iteration_remove_again -- iteration remove "$I1" "$P2"
step task_delete_member -- task delete "$P1" --yes
step iteration_complete -- iteration complete "$I2"
step iteration_reopen -- iteration reopen "$I2"
step iteration_cancel -- iteration cancel "$I2" --json
step iteration_advance_inactive -- iteration advance "$I2"
cap I3 iteration_create_empty -- iteration create "Empty sprint" -q
step iteration_next_empty -- iteration next "$I3"
step iteration_delete -- iteration delete "$I3" --yes
step iteration_show_after_delete -- iteration show "$I3"

# ======================================================= F. tags and search
step tag_root -- tag
step tag_list -- tag list
step tag_list_task -- tag list --task
step tag_list_artifact -- tag list --artifact --json
step tag_list_iteration -- tag list --iteration
step tag_add -- tag add "$P2" red,green
step tag_add_artifact -- tag add "$A1" green
step tag_remove -- tag remove "$P2" red
step tag_remove_json -- tag remove "$P2" green --json
step search_text -- search parser
step search_json -- search parser --json
step search_is_task -- search "is:task"
step search_tag -- search "tag:release"
step search_neg_tag -- search "is:task -tag:release"
step search_status -- search "status:done"
step search_all -- search "status:done" --all
step search_expand -- search store --expand
step search_limit -- search "is:task" --limit 1
step search_none -- search zzzznothing
step search_alias_grep -- grep schema

# ======================================================= G. undo
step undo -- undo
step undo_two -- undo 2
step undo_json -- undo --json
step task_list_after_undo -- task list --all

# ======================================================= H. colors, global flags
step color_force_task_list "CLICOLOR_FORCE=1" -- task list
step color_force_task_show "CLICOLOR_FORCE=1" -- task show "$T1"
step color_force_artifact_show "CLICOLOR_FORCE=1" -- artifact show "$A1"
step color_force_iteration_graph "CLICOLOR_FORCE=1" -- iteration graph "$I1"
step color_force_no_color_flag "CLICOLOR_FORCE=1" -- --no-color task list
step color_no_color_env "CLICOLOR_FORCE=1" "NO_COLOR=1" -- task list
step color_force_error "CLICOLOR_FORCE=1" -- task show kkkkkkkk
step verbose_v -- -v task list
step no_pager -- --no-pager task list --all
step pager_env "GEST_PAGER=cat" -- task list --all
step width_40 "COLUMNS=40" -- task list --all
step width_200 "COLUMNS=200" -- task show "$T1"

# ======================================================= I. projects
PID=$(cd "$ROOT/proj" && env -i "${GENV[@]}" grest project --json 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')
step project_archive_noyes -- project archive "${PID:0:8}"
CWD="$ROOT/attach"
step project_attach_prefix -- project attach "${PID:0:8}"
step project_attach -- project attach "$PID"
step project_attach_show -- project
step task_list_from_attached -- task list
step project_detach -- project detach
step project_detach_again -- project detach
CWD="$ROOT/proj"
step project_archive -- project archive "${PID:0:8}" --yes
step project_list_after_archive -- project list
step project_list_all -- project list --all --json
step task_list_archived_project -- task list
step project_unarchive -- project unarchive "${PID:0:8}"
step project_list_after_unarchive -- project list

# ======================================================= J. purge
step purge_nothing_selected -- purge
step purge_dry_run -- purge --dry-run --tasks --iterations --artifacts --relationships
step purge_tasks_noyes -- purge --tasks
step purge_tasks -- purge --tasks --yes
step purge_all_kinds -- purge --iterations --artifacts --relationships --tombstones --yes
step task_list_after_purge -- task list --all

# ======================================================= K. local mode and sidecar files
CWD="$ROOT/local"
step local_init -- init --local
cap L1 local_task -- task create "Local task" -d "Lives in .gest" -p 2 --tag local -m k=v -q
step local_task_note -- task note add "$L1" -b "Local note"
cap LA local_artifact -- artifact create "Local artifact" -b $'# Heading\n\nBody.\n' -t doc -q
cap LI local_iteration -- iteration create "Local sprint" -q
step local_iteration_add -- iteration add "$LI" "$L1" -p 1
step local_link -- task link "$L1" "$LA" --artifact
step local_task_list -- task list
shell local_files "find .gest -type f | LC_ALL=C sort"
shell local_files_content "find .gest -type f ! -name '*.db*' | LC_ALL=C sort | while read -r f; do echo \"=== \$f\"; cat \"\$f\"; echo; done"
step local_delete_task -- task delete "$L1" --yes --force
shell local_files_after_delete "find .gest -type f | LC_ALL=C sort"
step local_sync_off "GEST_STORAGE__SYNC=false" -- task create "Not exported" -q
shell local_files_after_sync_off "find .gest -type f | LC_ALL=C sort"
step local_project -- project
step local_config_show -- config show

# ======================================================= L. migrate, generate
CWD="$ROOT/legacy"
step migrate_no_from -- migrate
step migrate_missing_path -- migrate --from v0.4 --path nowhere
step migrate_uninit -- migrate --from v0.4
CWD="$ROOT/proj"
step migrate_nothing -- migrate --from v0.4
shell generate_completions_cksum "for s in bash elvish fish powershell zsh; do printf '%s ' \$s; grest generate completions \$s | \$NAMEMAP generate completions | cksum; done"
step generate_completions_bad -- generate completions tcsh
shell generate_man "grest generate man-pages \"$ROOT/tmp/man\" && ls -d \"$ROOT/tmp/man\"/* && cat \"$ROOT/tmp/man\"/*.1 | \$NAMEMAP generate man-pages | cksum"

# ======================================================= M. web server
PORT=$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()')
cd "$ROOT/proj" || exit 1
env -i "${GENV[@]}" grest serve --no-open --port "$PORT" >"$ROOT/serve.out" 2>"$ROOT/serve.err" &
SERVE_PID=$!
# Stop the server on every way out of the run, not only after the last web step.
trap 'kill "$SERVE_PID" 2>/dev/null; wait "$SERVE_PID" 2>/dev/null' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP
cd / || exit 1
# Wait until it takes connections (at most 180 s: a loaded machine can be slow to start it), and
# stop waiting if it exited.
for _ in $(seq 1 1800); do
  curl -s -o /dev/null "http://127.0.0.1:$PORT/" && break
  kill -0 "$SERVE_PID" 2>/dev/null || break
  sleep 0.1
done
C="curl -s -i --noproxy '*' --max-time 5"
shell web_dashboard "$C http://127.0.0.1:$PORT/"
shell web_tasks "$C http://127.0.0.1:$PORT/tasks"
shell web_task_detail "$C http://127.0.0.1:$PORT/tasks/$T1"
shell web_task_board "$C http://127.0.0.1:$PORT/tasks/board"
shell web_artifacts "$C http://127.0.0.1:$PORT/artifacts"
shell web_artifact_detail "$C http://127.0.0.1:$PORT/artifacts/$A1"
shell web_iterations "$C http://127.0.0.1:$PORT/iterations"
shell web_iteration_detail "$C http://127.0.0.1:$PORT/iterations/$I1"
shell web_search "$C 'http://127.0.0.1:$PORT/search?q=parser'"
shell web_api_search "$C 'http://127.0.0.1:$PORT/api/search?q=parser'"
shell web_graphs "$C http://127.0.0.1:$PORT/graphs"
shell web_not_found "$C http://127.0.0.1:$PORT/no/such/page"
shell web_task_missing "$C http://127.0.0.1:$PORT/tasks/kkkkkkkk"
shell web_post_no_csrf "$C -X POST -d title=x http://127.0.0.1:$PORT/tasks"
shell web_static_missing "$C http://127.0.0.1:$PORT/static/nope.css"
kill "$SERVE_PID" 2>/dev/null
wait "$SERVE_PID" 2>/dev/null
trap - EXIT INT TERM HUP
sleep 0.3
N=$((N + 1)); f="$RAW/$(printf '%03d_%s' "$N" serve_output)"
printf 'cmd: grest serve --no-open --port <PORT> (background, killed)\ncwd: %s\n' "$ROOT/proj" >"$f.cmd"
printf '%s\0' serve --no-open --port "$PORT" >"$ROOT/args/$(basename "$f")"
cp "$ROOT/serve.out" "$f.out"; cp "$ROOT/serve.err" "$f.err"; echo "-" >"$f.code"
