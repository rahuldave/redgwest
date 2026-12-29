"""Work package assignment: ordered (prefix, package) rules, first match wins.

Paths are relative to the gest repo root. Edit here, then rerun modules_md.py and tests.py.
"""

PACKAGES = {
    "WP01": "core-config: config, logging, theme/style, editor and git helpers",
    "WP02": "store-core: Db open, migrations, model and primitives, meta, search query parser, avatar cache",
    "WP03": "sync: YAML/JSON sidecar export and import under .gest/, tombstones; purge repo (uses sync paths)",
    "WP04": "ui-components: terminal atoms, molecules, views, markdown renderer",
    "WP05": "repo-A: transaction log (undo), id resolution, author, note, relationship, tag, search",
    "WP06": "repo-B: task, artifact, iteration, project, entity delete",
    "WP07": "cli-framework: AppContext, main, cli::Error, App parser, actions, JSON envelope, pager, test harness",
    "WP08": "cmd-task: task, tag, search, undo commands and their integration tests",
    "WP09": "cmd-artifact-iteration: artifact and iteration commands and their integration tests",
    "WP10": "cmd-admin: project, config, init, migrate, purge, generate, self-update, version; behavior tests; release/install script tests",
    "WP11": "web-core: axum app, router, middleware (CSRF, nonce, headers, log), SSE, assets, templates, forms, timeline, dashboard/search/avatar/api handlers, JS tests",
    "WP12": "web-entities: task, artifact, iteration, graph web handlers; serve command",
}

RULES = [
    # WP01
    ("src/config.rs", "WP01"), ("src/config/", "WP01"), ("src/logging.rs", "WP01"), ("src/ui/style.rs", "WP01"),
    ("src/io.rs", "WP01"), ("src/io/editor.rs", "WP01"), ("src/io/git.rs", "WP01"),
    # WP02
    ("src/store.rs", "WP02"), ("src/store/migration", "WP02"), ("src/store/model", "WP02"),
    ("src/store/search_query.rs", "WP02"), ("src/store/meta.rs", "WP02"), ("src/store/avatar_cache.rs", "WP02"),
    # WP03
    ("src/store/sync", "WP03"), ("src/store/repo/purge.rs", "WP03"),
    # WP04
    ("src/ui.rs", "WP04"), ("src/ui/components", "WP04"), ("src/ui/markdown", "WP04"),
    # WP05
    ("src/store/repo.rs", "WP05"), ("src/store/repo/transaction.rs", "WP05"), ("src/store/repo/resolve.rs", "WP05"),
    ("src/store/repo/author.rs", "WP05"), ("src/store/repo/note.rs", "WP05"),
    ("src/store/repo/relationship.rs", "WP05"), ("src/store/repo/tag.rs", "WP05"), ("src/store/repo/search.rs", "WP05"),
    # WP06
    ("src/store/repo/", "WP06"),
    # WP07
    ("src/main.rs", "WP07"), ("src/cli.rs", "WP07"), ("src/cli/limit.rs", "WP07"), ("src/cli/meta_args.rs", "WP07"),
    ("src/cli/prompt.rs", "WP07"), ("src/cli/tag_arg.rs", "WP07"), ("src/cli/web_notify.rs", "WP07"),
    ("src/cli/commands.rs", "WP07"), ("src/cli/commands/helpers.rs", "WP07"), ("src/cli/commands/version.rs", "WP07"),
    ("src/ui/envelope.rs", "WP07"), ("src/ui/json.rs", "WP07"), ("src/actions", "WP07"), ("src/io/pager.rs", "WP07"),
    ("tests/integration/main.rs", "WP07"), ("tests/integration/support", "WP07"),
    ("tests/integration/commands.rs", "WP07"), ("tests/integration/behavior.rs", "WP07"),
    # WP08
    ("src/cli/commands/task", "WP08"), ("src/cli/commands/tag", "WP08"), ("src/cli/commands/search", "WP08"),
    ("src/cli/commands/undo", "WP08"),
    ("tests/integration/commands/task", "WP08"), ("tests/integration/commands/tag", "WP08"),
    ("tests/integration/commands/search", "WP08"), ("tests/integration/commands/undo", "WP08"),
    # WP09
    ("src/cli/commands/artifact", "WP09"), ("src/cli/commands/iteration", "WP09"),
    ("tests/integration/commands/artifact", "WP09"), ("tests/integration/commands/iteration", "WP09"),
    # WP12 (before WP10/WP11 catch-alls)
    ("src/cli/commands/serve.rs", "WP12"), ("src/web/handlers/task.rs", "WP12"),
    ("src/web/handlers/artifact.rs", "WP12"), ("src/web/handlers/iteration.rs", "WP12"),
    ("src/web/handlers/graph.rs", "WP12"),
    # WP10
    ("src/cli/commands/", "WP10"), ("tests/integration/commands/", "WP10"), ("tests/integration/behavior", "WP10"),
    ("tests/install.rs", "WP10"), ("tests/release.rs", "WP10"),
    # WP11
    ("src/web", "WP11"), ("tests/js/", "WP11"), ("templates/", "WP11"),
]


def package_of(rel):
    for prefix, pkg in RULES:
        if rel == prefix or rel.startswith(prefix):
            return pkg
    raise KeyError(rel)
