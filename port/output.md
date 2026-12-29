# How gest writes terminal output

This spec describes every byte that gest writes to a terminal or a pipe. It is for the agents that port gest to
another language, where the output must stay byte-identical. It covers the source at commit `c684949`
(version 0.6.0).

Terms used here:

- **TTY**: a file descriptor that is connected to a terminal. A pipe or a file is not a TTY.
- **SGR**: the ANSI escape `ESC [ <codes> m` that sets color and weight. `ESC` is byte `0x1B`, written `\e` below.
- **OSC 8**: the escape that makes a terminal hyperlink, `\e]8;;URL<ST>text\e]8;;<ST>`. `<ST>` ends the escape.
- **Plain mode**: color is off. **Color mode**: color is on.

Three scripts in `scripts/` extract the tables below from the source. Each script names its own usage line.

- `scripts/ui_components.py` lists every component struct with file and line, and the commands that use it.
- `scripts/theme_tokens.py` lists every theme token with its default style and its exact SGR bytes.
- `scripts/output_modes.py` lists, per command file, the output flags, the print helpers, the pager, the prompts and
  the components.

Use the binary `target/debug/gest` for any check against the source. The binary `target/release/gest` is older. It
reports version 0.5.6 and prints a different `--version` line.

## 1. The ui component tree

### How a component renders

Each component is a Rust struct that implements `std::fmt::Display`. The struct gets its data from a builder. Its
`fmt` writes text with `write!`. Nothing renders through any other trait. `ConfirmPrompt` is the one exception. It
has no `Display` and writes to stdout from its `confirm()` method.

A component paints text with the yansi call `text.paint(style)`. In plain mode a painted span writes only the text. In color
mode it writes the SGR prefix, the text and `\e[0m`. Section 2 gives the exact bytes.

The tree has three tiers under `src/ui/components/`:

- **Atoms** are single styled fragments, such as a badge, an icon, an ID or a label.
- **Molecules** combine atoms into a line or a block, such as a row, a list or a message.
- **Views** render one whole screen for one command.

`src/ui/components.rs` exports the views and a few molecules. Commands import the names from there.

### Atoms

| atom | file:line | renders |
|---|---|---|
| `Badge` | `atoms/badge.rs:8` | text painted with one style |
| `Column` | `atoms/column.rs:10` | a cell of a `Row`. Width intent `Fixed(n)`, `Flex(weight)` or `Natural`. `Display` writes the content as is |
| `Icon` | `atoms/icon.rs:8` | one glyph. See the icon table below |
| `Id` | `atoms/id.rs:18` | the first 8 characters of an ID. The first `prefix_len` characters (default 2) use token `id.prefix`, the rest use `id.rest` |
| `Label` | `atoms/label.rs:10` | text, then spaces up to `pad_to`. The pad counts bytes (`str::len`), not columns |
| `Separator` | `atoms/separator.rs:10` | a rule of `─` (U+2500), or `╌` (U+254C) for `dashed`, with an optional centered label |
| `Tag` | `atoms/tag.rs:8` | each label as `#label`, joined by two spaces, each painted separately |
| `Title` | `atoms/title.rs:10` | text with an optional cut to `max_width` and pad to `pad_to` |
| `Value` | `atoms/value.rs:8` | text painted with one style |

Icons:

| call | glyph | token |
|---|---|---|
| `Icon::status("open")` and any unknown status | `○` U+25CB | `task.list.icon.open` |
| `Icon::status("in-progress")` | `◐` U+25D0 | `task.list.icon.in_progress` |
| `Icon::status("done")` | `●` U+25CF | `task.list.icon.done` |
| `Icon::status("cancelled")` | `⊘` U+2298 | `task.list.icon.cancelled` |
| `Icon::blocked()` | `⊗` U+2297 | `indicator.blocked` |
| `Icon::blocking()` | `!` | `indicator.blocking` |
| `Icon::phase()` | `◆` U+25C6 | `iteration.graph.phase.icon` |

`Separator` rules:

- The width is the `width` that the caller set, or else the terminal width from section 4.
- Without a label it writes `width` copies of the character as one painted span.
- With a label it writes `left`, a space, the label, a space and `right`. Here `left = (width - (len(label)+2)) / 2`
  with integer division, and `right = width - (len(label)+2) - left`. Both subtractions stop at 0. `len` counts
  bytes. The two lines and the label are three separately painted spans with the same style.

`Title` rules:

- `visible` is the display width of the text with ANSI escapes removed (section 4).
- If `max_width` is set and `visible > max_width`, keep the first `max_width - 1` characters (Unicode scalar
  values, not columns) and add `…` (U+2026).
- The result is painted as one span. Then spaces pad it to `pad_to` columns, outside the painted span.

### Molecules

| molecule | file:line | renders |
|---|---|---|
| `Banner` | `molecules/banner.rs:25` | the 6-line ASCII-art logo, with an optional author line and version line. See section 8 |
| `ConfirmPrompt` | `molecules/confirm_prompt.rs:27` | a yes or no prompt. See section 8 |
| `EmptyList` | `molecules/empty_list.rs:10` | `  no <entity>` in token `muted` |
| `ErrorMessage` | `molecules/error_message.rs:9` | `ERROR` in token `error`, a space, the message unstyled |
| `FieldList` | `molecules/field_list.rs:14` | one line per field: two spaces, the label padded to the longest label (bytes) in token `muted`, two spaces, the value in token `config.value`. A `styled_field` value is written as is. Lines join with `\n`, and there is no final newline. An empty list writes nothing |
| `Grid` | `molecules/grid.rs:16` | rows of a `Row`. For each column position it takes the largest width of the `Natural` cells and makes each cell `Fixed` at that width. Rows join with `\n` |
| `GroupedList` | `molecules/grouped_list.rs:8` | `heading` in `list.heading`, two spaces, `summary` in `list.summary`. If there are rows: `\n`, then `\n<row>` for each row |
| `Indicators` | `molecules/indicators.rs:10` | `! blocking` and `blocked-by <Id>` parts joined by two spaces |
| `PhaseHeader` | `molecules/phase_header.rs:13` | `◆  Phase N  ──` |
| `Row` | `molecules/row.rs:9` | cells joined by `spacing` spaces (default 2). Each cell is padded with spaces to its resolved width, the last cell too |
| `StatusBadge` | `molecules/status_badge.rs:10` | icon, a space, the status label. `in-progress` shows as `in progress`. `blocked` uses the blocked icon |
| `SuccessMessage` | `molecules/success_message.rs:16` | `  ✓  <action>`, then `  <Id>` if set, then `\n\n<FieldList>` if there are fields |
| `Summary` | `molecules/summary.rs:26` | a count table used by `purge` |
| `TaskRow` | `molecules/task_row.rs:21` | one task line of the iteration graph |
| `UpdateNotice` | `molecules/update_notice.rs:9` | two lines about a newer release. See section 8 |

`Row` width rules (`row.rs:89`):

1. `available` is the row's `max_width`, or else the terminal width. Subtract `(n-1) * spacing`.
2. Each `Fixed(w)` cell gets `w`. Each `Natural` cell gets its display width. Subtract both from `available`, and
   stop at 0.
3. Each `Flex(weight)` cell gets `remaining * weight / total_weight`, in integer arithmetic.
4. A cell narrower than its width gets trailing spaces. A wider cell is not cut.

All list views use only `Natural` cells inside a `Grid`. So their output does not depend on the terminal width. But
the last cell of a row gets trailing spaces when another row has a wider cell in the same position. Keep those
spaces. A row with fewer cells gets no padding for the missing cells.

`SuccessMessage` bytes, plain mode, for `SuccessMessage::new("created task").id(id).field("title", "x")`:

```text
  ✓  created task  uolsworx

  title  x
```

The `✓` uses token `message.success.icon`. The action uses token `success`.

`TaskRow` bytes (`task_row.rs:91`):

- Each of the `total_cols` branch columns writes the status icon at `col_index` (blocked icon if `blocked_by` is not
  empty), else `│` in `iteration.graph.branch`. A space follows every column but the last.
- Two spaces and the `Id`.
- If `priority_pad > 0`: two spaces, `[P<n>]` in `task.list.priority` or nothing, then spaces to `priority_pad`.
- Two spaces and the `Title` with `max_width(35)` and `pad_to(35)`. A cancelled task uses `task.list.title.cancelled`.
- Two spaces and the `StatusBadge`. The status is `blocked` if `blocked_by` is not empty.
- If the `Indicators` text is not empty, two spaces and that text follow.

### Views

| view | file:line | renders | used by |
|---|---|---|---|
| `ArtifactDetail` | `views/artifact_detail.rs:15` | one artifact with its markdown body and notes | `artifact show` |
| `ArtifactListView` | `views/artifact_list.rs:25` | `GroupedList` "artifacts" of id, title, tags, `[archived]` | `artifact list` |
| `IterationDetail` | `views/iteration_detail.rs:14` | id, title, phase count, task counts | `iteration show` |
| `IterationGraphView` | `views/iteration_graph.rs:31` | phases and tasks as a branch graph | `iteration graph` |
| `IterationListView` | `views/iteration_list.rs:23` | `GroupedList` "iterations" of id, title, summary | `iteration list` |
| `MetaGet` | `views/meta_get.rs:8` | one metadata value in `meta.value` | `<entity> meta get` (`actions/meta.rs`) |
| `ProjectListView` | `views/project_list.rs:23` | `GroupedList` "projects" of id, root, `[archived]` | `project list` |
| `ProjectShow` | `views/project_show.rs:13` | `FieldList` of `id` and `root` | `project` with no subcommand |
| `SearchResults` | `views/search_results.rs:17` | results grouped by tasks, artifacts, iterations, with `search_result::Component` per hit | `search` |
| `TaskDetail` | `views/task_detail.rs:22` | one task with its markdown description | `task show` |
| `TaskListView` | `views/task_list.rs:33` | `GroupedList` "tasks" of icon, id, priority, title, status, indicators, tags | `task list` |

The data structs `ArtifactEntry`, `IterationEntry`, `ProjectEntry`, `TaskEntry`, `GraphTask` and `TaskCounts` sit
in the same files. They have no `Display`.

Each list view writes `EmptyList` (`  no tasks`, `  no artifacts` and so on) when it has no entries. Otherwise it
writes `<heading>  <N> <noun or nouns>`, a blank line, and the grid. The noun is singular when N is 1.

Plain `task list` example (the last cell has no trailing spaces here because both status cells are 6 columns wide):

```text
tasks  2 tasks

○  qlwoxlqm  [P1]  second one longer title  ○ open
○  klvlulps        hello                    ○ open
```

`TaskListView` row cells come in this order:

1. icon, `Id`, priority badge or empty, `Title`, `StatusBadge`;
2. the indicators cell, if not empty;
3. the tags cell, if not empty.

The indicators cell and the tags cell can share a column position in different rows. The `Grid` aligns by position, so keep that behaviour.

`TaskDetail` layout (`task_detail.rs:232`):

- The `Id`, `\n`, `\n`.
- Lines `  <label><2 spaces><value>\n` for `title`, `status`, then `priority` (`P<n>`), `phase`, `assigned`,
  `tags` and `links` when set. Labels pad to the longest label in use. The `task show` command sets only title,
  status, priority, tags and body. `phase`, `assigned` and `links` are set only in unit tests.
- A body adds this sequence. `\n`, then `  ` and a labeled separator `description`, then `\n\n`. Then each
  rendered markdown line as `  <line>\n`, then `\n`, then `  ` and a rule, with no newline after the rule.
- Both separators here have no width set, so they use the full terminal width. With the two-space indent the line
  is 2 columns wider than the terminal.
- The command prints the view with `println!`. So a task without a body ends with an empty line.

`ArtifactDetail` layout (`artifact_detail.rs:150`):

- The `Id`, `\n`, `\n`, then `  title    <title>\n`. The label pads to 9 bytes.
- `  tags     <tags>\n` if there are tags.
- A body adds this sequence. `\n`, then `  ` and a labeled separator `content` of width `terminal_width - 2`,
  then `\n\n`. Then the markdown lines at width `terminal_width - 2`, each as `  <line>\n`. Then `\n`, `  `, a
  rule of width `terminal_width - 2` and `\n`.
- Notes add `\n`, then `  ` and a labeled separator `notes`, then `\n`. Each note then adds `\n`,
  `  note     <Id>\n` and `  body     <body>\n`.
- `artifact show` sends the view to the pager with no extra newline. The view ends in `\n`.

`IterationDetail` writes `<Id>\n\n  title   <title>\n  phases  <n>\n  tasks   <counts>`. The label pads to 8 bytes.
The counts line is `<total> · <d> done · <p> in progress · <o> open · <b> blocked`. Each ` · ` is in token `muted`.
The view ends without a newline, and `iteration show` adds none. So `iteration show` output has no final newline.

`IterationGraphView` layout (`iteration_graph.rs:77`):

- `\n`, `  <title>\n` in `iteration.graph.title`.
- With no tasks: `\n  no tasks in this iteration\n`, and stop.
- `  <P> phase(s) · <T> task(s)\n` in `list.summary`, then `\n`.
- Each phase, in ascending phase number, starts with `  <PhaseHeader>\n`. If the phase has more than one task, a line
  `  ├` followed by `─╮` per extra task. Then one `  <TaskRow>\n` per task. If more than one task, a closing line
  `  ╰` (last phase) or `  ├` (other phases), followed by `─╯` per extra task. Between phases, a line `  │`.

`SearchResults` layout (`search_results.rs:100`):

- No hits: `\n  no results`.
- Else `\n  found <N> result(s) for '<query>'\n`. N uses `search.summary`, the query uses `search.query`.
- Each non-empty group, in the order tasks, artifacts, iterations, writes `\n`, then `  ` and a labeled separator
  `tasks (<n>)` at the full terminal width, then `\n`. Then each hit writes `\n` and the hit.
- A hit is `  <type>  <Id>  <title>`, then `  <status>` for tasks and iterations. The type word is `task`,
  `artifact` or `iteration`, in tokens `status.in_progress`, `status.open` and `status.done`.
- With `--expand` a hit starts with `  ` and a dashed separator `<type> <full 8-char id>` and `\n`, and ends with
  `\n\n` and each body line as `    <line>\n` in `muted`. The body is the raw text, not rendered markdown.
- The command sends the view and one `\n` to the pager.

Other command output is built inline from `SuccessMessage`, `FieldList`, `Value` and `Id`. Run
`scripts/output_modes.py` for the full matrix of commands, print helpers and components.

## 2. Color and theme

### yansi

All styling goes through the yansi crate, version 1.0.1, with features `detect-env`, `detect-tty` and `hyperlink`.
yansi keeps one global on or off switch. A painted span checks the switch each time it renders.

The SGR bytes that yansi writes for a style:

- Nothing at all when the style has no color and no attribute.
- Else `\e[`, then the attribute codes in the order bold `1`, dim `2`, italic `3`, underline `4`, then the
  background, then the foreground, joined by `;`, then `m`. An RGB foreground is `38;2;R;G;B`.
- After the text, `\e[0m`.

Example: token `markdown.heading` is bold, underline and RGB (78,168,224). It writes
`\e[1;4;38;2;78;168;224m# Title\e[0m`.

gest paints many spans next to each other. Each span has its own prefix and its own `\e[0m`. Do not merge them. For
example, the banner paints each character, spaces included, as its own span.

### Palette

The theme has 11 palette slots. Each token draws its default color from one slot.

| slot | config key | default |
|---|---|---|
| Accent | `accent` | #D05830 (208,88,48) |
| Border | `border` | #30323A (48,50,58) |
| Error | `error` | #D03838 (208,56,56) |
| Primary | `primary` | #4EA8E0 (78,168,224) |
| PrimaryDark | `primary.dark` | #3278B0 (50,120,176) |
| PrimaryLight | `primary.light` | #7CC4F0 (124,196,240) |
| Success | `success` | #36BE78 (54,190,120) |
| Text | `text` | #C4C8D4 (196,200,212) |
| TextDim | `text.dim` | #585E6E (88,94,110) |
| TextMuted | `text.muted` | #7C8294 (124,130,148) |
| Warning | `warning` | #CC9820 (204,152,32) |

### Tokens

The theme has 120 tokens (`src/ui/style.rs`). The table comes from `scripts/theme_tokens.py`. `\e` is byte `0x1B`.
The alias is a second config key for the same token. A dash in the slot column means that a palette override does
not change the token.

| token | alias | default style | SGR prefix | palette slot |
|---|---|---|---|---|
| `artifact.detail.label` |  | fg TextMuted #7C8294 | `\e[38;2;124;130;148m` | text.muted |
| `artifact.detail.separator` |  | fg Border #30323A | `\e[38;2;48;50;58m` | border |
| `artifact.detail.value` |  | fg Text #C4C8D4 | `\e[38;2;196;200;212m` | text |
| `artifact.list.archived.badge` |  | fg TextDim #585E6E | `\e[38;2;88;94;110m` | text.dim |
| `artifact.list.tag.archived` |  | fg TextDim #585E6E | `\e[38;2;88;94;110m` | text.dim |
| `artifact.list.title` |  | fg Text #C4C8D4 | `\e[38;2;196;200;212m` | text |
| `artifact.list.title.archived` |  | fg TextDim #585E6E | `\e[38;2;88;94;110m` | text.dim |
| `banner.author` |  | fg Accent #D05830 +bold | `\e[1;38;2;208;88;48m` | accent |
| `banner.gradient.end` |  | #44A9D3 | `\e[38;2;68;169;211m` | — |
| `banner.gradient.start` |  | #18B29B | `\e[38;2;24;178;155m` | — |
| `banner.shadow` |  | #0E8270 | `\e[38;2;14;130;112m` | — |
| `banner.update.command` |  | fg Text #C4C8D4 | `\e[38;2;196;200;212m` | text |
| `banner.update.hint` |  | fg TextMuted #7C8294 | `\e[38;2;124;130;148m` | text.muted |
| `banner.update.message` |  | fg Warning #CC9820 | `\e[38;2;204;152;32m` | warning |
| `banner.update.version` |  | fg Warning #CC9820 +bold | `\e[1;38;2;204;152;32m` | warning |
| `banner.version` |  | fg Text #C4C8D4 | `\e[38;2;196;200;212m` | text |
| `banner.version.date` |  | fg Primary #4EA8E0 | `\e[38;2;78;168;224m` | primary |
| `banner.version.revision` |  | fg Success #36BE78 | `\e[38;2;54;190;120m` | success |
| `border` |  | fg Border #30323A | `\e[38;2;48;50;58m` | border |
| `config.heading` |  | fg Primary #4EA8E0 +bold +underline | `\e[1;4;38;2;78;168;224m` | primary |
| `config.label` |  | fg TextMuted #7C8294 | `\e[38;2;124;130;148m` | text.muted |
| `config.no_overrides` |  | fg TextDim #585E6E | `\e[38;2;88;94;110m` | text.dim |
| `config.value` |  | fg Text #C4C8D4 | `\e[38;2;196;200;212m` | text |
| `confirm.description` |  | fg TextMuted #7C8294 | `\e[38;2;124;130;148m` | text.muted |
| `confirm.indicator` |  | fg Primary #4EA8E0 +bold | `\e[1;38;2;78;168;224m` | primary |
| `confirm.selected` |  | fg Primary #4EA8E0 +bold | `\e[1;38;2;78;168;224m` | primary |
| `confirm.unselected` |  | fg TextDim #585E6E | `\e[38;2;88;94;110m` | text.dim |
| `emphasis` |  | fg Primary #4EA8E0 +bold | `\e[1;38;2;78;168;224m` | primary |
| `error` |  | fg Error #D03838 +bold | `\e[1;38;2;208;56;56m` | error |
| `id.prefix` |  | fg Primary #4EA8E0 +bold | `\e[1;38;2;78;168;224m` | primary |
| `id.rest` |  | fg TextMuted #7C8294 | `\e[38;2;124;130;148m` | text.muted |
| `indicator.blocked` |  | fg Error #D03838 +bold | `\e[1;38;2;208;56;56m` | error |
| `indicator.blocked_by.id` |  | fg Primary #4EA8E0 | `\e[38;2;78;168;224m` | primary |
| `indicator.blocked_by.label` |  | fg TextMuted #7C8294 | `\e[38;2;124;130;148m` | text.muted |
| `indicator.blocking` |  | fg Warning #CC9820 +bold | `\e[1;38;2;204;152;32m` | warning |
| `init.command.prefix` |  | fg Border #30323A | `\e[38;2;48;50;58m` | border |
| `init.label` |  | fg TextMuted #7C8294 | `\e[38;2;124;130;148m` | text.muted |
| `init.section` |  | fg TextMuted #7C8294 | `\e[38;2;124;130;148m` | text.muted |
| `init.value` |  | fg Text #C4C8D4 | `\e[38;2;196;200;212m` | text |
| `iteration.detail.count.blocked` |  | fg Error #D03838 +bold | `\e[1;38;2;208;56;56m` | error |
| `iteration.detail.count.done` |  | fg Success #36BE78 | `\e[38;2;54;190;120m` | success |
| `iteration.detail.count.in_progress` |  | fg Warning #CC9820 | `\e[38;2;204;152;32m` | warning |
| `iteration.detail.count.open` |  | fg Text #C4C8D4 | `\e[38;2;196;200;212m` | text |
| `iteration.detail.label` |  | fg TextMuted #7C8294 | `\e[38;2;124;130;148m` | text.muted |
| `iteration.detail.value` |  | fg Text #C4C8D4 | `\e[38;2;196;200;212m` | text |
| `iteration.graph.branch` |  | fg Border #30323A | `\e[38;2;48;50;58m` | border |
| `iteration.graph.phase.icon` |  | fg Primary #4EA8E0 +bold | `\e[1;38;2;78;168;224m` | primary |
| `iteration.graph.phase.label` |  | fg Primary #4EA8E0 +bold +underline | `\e[1;4;38;2;78;168;224m` | primary |
| `iteration.graph.phase.name` |  | fg TextMuted #7C8294 | `\e[38;2;124;130;148m` | text.muted |
| `iteration.graph.separator` |  | fg Border #30323A | `\e[38;2;48;50;58m` | border |
| `iteration.graph.title` |  | fg Text #C4C8D4 +bold | `\e[1;38;2;196;200;212m` | text |
| `iteration.list.summary` |  | fg TextMuted #7C8294 | `\e[38;2;124;130;148m` | text.muted |
| `iteration.list.title` |  | fg Text #C4C8D4 | `\e[38;2;196;200;212m` | text |
| `iteration.status.label` |  | fg TextMuted #7C8294 | `\e[38;2;124;130;148m` | text.muted |
| `iteration.status.progress` |  | fg Primary #4EA8E0 | `\e[38;2;78;168;224m` | primary |
| `iteration.status.value` |  | fg Text #C4C8D4 | `\e[38;2;196;200;212m` | text |
| `list.heading` |  | fg Primary #4EA8E0 +bold +underline | `\e[1;4;38;2;78;168;224m` | primary |
| `list.summary` |  | fg TextMuted #7C8294 | `\e[38;2;124;130;148m` | text.muted |
| `log.debug` |  | fg PrimaryLight #7CC4F0 | `\e[38;2;124;196;240m` | primary.light |
| `log.error` |  | fg Error #D03838 | `\e[38;2;208;56;56m` | error |
| `log.info` |  | fg Primary #4EA8E0 | `\e[38;2;78;168;224m` | primary |
| `log.timestamp` |  | fg TextDim #585E6E | `\e[38;2;88;94;110m` | text.dim |
| `log.trace` |  | fg TextDim #585E6E | `\e[38;2;88;94;110m` | text.dim |
| `log.warn` |  | fg Warning #CC9820 | `\e[38;2;204;152;32m` | warning |
| `markdown.alert.caution.border` | `md.alert.caution.border` | fg Error #D03838 | `\e[38;2;208;56;56m` | error |
| `markdown.alert.important.border` | `md.alert.important.border` | #9B59B6 | `\e[38;2;155;89;182m` | — |
| `markdown.alert.note.border` | `md.alert.note.border` | fg Primary #4EA8E0 | `\e[38;2;78;168;224m` | primary |
| `markdown.alert.tip.border` | `md.alert.tip.border` | fg Success #36BE78 | `\e[38;2;54;190;120m` | success |
| `markdown.alert.warning.border` | `md.alert.warning.border` | fg Warning #CC9820 | `\e[38;2;204;152;32m` | warning |
| `markdown.blockquote` | `md.blockquote` | fg TextMuted #7C8294 +italic | `\e[3;38;2;124;130;148m` | text.muted |
| `markdown.blockquote.border` | `md.blockquote.border` | fg TextDim #585E6E | `\e[38;2;88;94;110m` | text.dim |
| `markdown.code.block` | `md.code.block` | fg Text #C4C8D4 | `\e[38;2;196;200;212m` | text |
| `markdown.code.border` | `md.code.border` | fg PrimaryDark #3278B0 | `\e[38;2;50;120;176m` | primary.dark |
| `markdown.code.inline` | `md.code` | fg Accent #D05830 | `\e[38;2;208;88;48m` | accent |
| `markdown.emphasis` | `md.emphasis` | no color +italic | `\e[3m` | — |
| `markdown.heading` | `md.heading` | fg Primary #4EA8E0 +bold +underline | `\e[1;4;38;2;78;168;224m` | primary |
| `markdown.link` | `md.link` | fg Primary #4EA8E0 +underline | `\e[4;38;2;78;168;224m` | primary |
| `markdown.rule` | `md.rule` | fg Border #30323A | `\e[38;2;48;50;58m` | border |
| `markdown.strong` | `md.strong` | no color +bold | `\e[1m` | — |
| `meta.not_set` |  | fg TextDim #585E6E +italic | `\e[3;38;2;88;94;110m` | text.dim |
| `meta.value` |  | fg Text #C4C8D4 | `\e[38;2;196;200;212m` | text |
| `message.created.label` |  | fg Text #C4C8D4 | `\e[38;2;196;200;212m` | text |
| `message.success.icon` |  | fg Success #36BE78 +bold | `\e[1;38;2;54;190;120m` | success |
| `message.updated.label` |  | fg Text #C4C8D4 | `\e[38;2;196;200;212m` | text |
| `migrate.count` |  | fg Primary #4EA8E0 +bold | `\e[1;38;2;78;168;224m` | primary |
| `muted` |  | fg TextMuted #7C8294 | `\e[38;2;124;130;148m` | text.muted |
| `note.detail.label` |  | fg TextMuted #7C8294 | `\e[38;2;124;130;148m` | text.muted |
| `note.detail.separator` |  | fg Border #30323A | `\e[38;2;48;50;58m` | border |
| `note.detail.value` |  | fg Text #C4C8D4 | `\e[38;2;196;200;212m` | text |
| `note.list.body` |  | fg TextMuted #7C8294 | `\e[38;2;124;130;148m` | text.muted |
| `note.list.id` |  | fg Primary #4EA8E0 | `\e[38;2;78;168;224m` | primary |
| `project.list.archived.badge` |  | fg TextDim #585E6E | `\e[38;2;88;94;110m` | text.dim |
| `project.list.root` |  | fg Text #C4C8D4 | `\e[38;2;196;200;212m` | text |
| `project.list.root.archived` |  | fg TextDim #585E6E | `\e[38;2;88;94;110m` | text.dim |
| `project.show.value` |  | fg Text #C4C8D4 | `\e[38;2;196;200;212m` | text |
| `search.expand.separator` |  | fg Border #30323A | `\e[38;2;48;50;58m` | border |
| `search.no_results.hint` |  | fg TextDim #585E6E | `\e[38;2;88;94;110m` | text.dim |
| `search.query` |  | fg Text #C4C8D4 | `\e[38;2;196;200;212m` | text |
| `search.summary` |  | fg TextMuted #7C8294 | `\e[38;2;124;130;148m` | text.muted |
| `search.type.label` |  | fg TextMuted #7C8294 | `\e[38;2;124;130;148m` | text.muted |
| `serve.url` |  | fg Primary #4EA8E0 +underline | `\e[4;38;2;78;168;224m` | primary |
| `status.cancelled` |  | fg TextDim #585E6E | `\e[38;2;88;94;110m` | text.dim |
| `status.done` |  | fg Success #36BE78 | `\e[38;2;54;190;120m` | success |
| `status.in_progress` |  | fg Warning #CC9820 | `\e[38;2;204;152;32m` | warning |
| `status.open` |  | fg Text #C4C8D4 | `\e[38;2;196;200;212m` | text |
| `success` |  | fg Success #36BE78 +bold | `\e[1;38;2;54;190;120m` | success |
| `tag` |  | fg Primary #4EA8E0 +italic | `\e[3;38;2;78;168;224m` | primary |
| `tag.list.count` |  | fg TextMuted #7C8294 | `\e[38;2;124;130;148m` | text.muted |
| `tag.list.heading` |  | fg Primary #4EA8E0 +bold +underline | `\e[1;4;38;2;78;168;224m` | primary |
| `task.detail.label` |  | fg TextMuted #7C8294 | `\e[38;2;124;130;148m` | text.muted |
| `task.detail.separator` |  | fg Border #30323A | `\e[38;2;48;50;58m` | border |
| `task.detail.title` |  | fg Text #C4C8D4 | `\e[38;2;196;200;212m` | text |
| `task.detail.value` |  | fg Text #C4C8D4 | `\e[38;2;196;200;212m` | text |
| `task.list.icon.cancelled` |  | fg TextDim #585E6E | `\e[38;2;88;94;110m` | text.dim |
| `task.list.icon.done` |  | fg Success #36BE78 | `\e[38;2;54;190;120m` | success |
| `task.list.icon.in_progress` |  | fg Warning #CC9820 | `\e[38;2;204;152;32m` | warning |
| `task.list.icon.open` |  | fg Text #C4C8D4 | `\e[38;2;196;200;212m` | text |
| `task.list.priority` |  | fg TextMuted #7C8294 | `\e[38;2;124;130;148m` | text.muted |
| `task.list.title` |  | fg Text #C4C8D4 | `\e[38;2;196;200;212m` | text |
| `task.list.title.cancelled` |  | fg TextDim #585E6E | `\e[38;2;88;94;110m` | text.dim |

Non-test code never reads these 31 tokens. `banner.version`, `config.heading`, `config.label`, `config.no_overrides`,
`confirm.indicator`, `emphasis`, `indicator.blocked_by.id`, `init.command.prefix`, `init.label`, `init.section`,
`init.value`, `iteration.graph.phase.name`, `iteration.list.summary`, `iteration.status.label`,
`iteration.status.progress`, `iteration.status.value`, `log.timestamp`, `markdown.blockquote`, `meta.not_set`,
`message.created.label`, `message.updated.label`, `migrate.count`, `note.detail.label`, `note.detail.separator`,
`note.detail.value`, `note.list.body`, `note.list.id`, `search.no_results.hint`, `serve.url`, `tag.list.count` and
`tag.list.heading`. A port must still accept them as config keys.

### Config overrides, and why they have no effect

The `[colors]` config table has two maps (`src/config/colors.rs`):

- `[colors.palette]`: a slot key from the palette table, and a color. An unknown slot key prints
  `warning: unknown palette key "<key>"` to stderr with `eprintln!`, unless the loader is in its probe pass.
- `[colors.overrides]`: a token key (or alias), and a value. The value is a color string, or a table with `fg`,
  `bg`, `bold`, `dim`, `italic` and `underline`. An unknown token key logs ``WARN  unknown color token `"<key>"` `` at
  warn level. A key from an env var is lowercased first.
- A color is `#RRGGBB` (exactly six ASCII hex digits, either case), or one of 16 names in any case. The names are `black`,
  `red`, `green`, `yellow`, `blue`, `magenta`, `cyan`, `white`, and `bright_` plus each of those.
- Env vars `GEST_COLORS__PALETTE__<SLOT>` and `GEST_COLORS__OVERRIDES__<TOKEN>` set the same keys. See section 3
  for the env overlay.
- `Theme::from_config` applies the palette first, to every token whose slot matches. Then it applies each override
  on top. An override only adds. It sets the colors and the attributes that it names, and never removes one.

But in the CLI none of this changes the output. The cause is the start-up order:

1. `App::parse()` runs in `main.rs` before the config loads.
2. clap builds the command during the parse, and so it calls `long_about()` (`cli.rs:367`).
3. `long_about()` calls `style::global()`, which fixes the global theme to `Theme::default()`.
4. Later `style::set_global(Theme::from_config(..))` runs. It is a no-op once the theme is set.

A check with `target/debug/gest` confirms this. With `GEST_COLORS__PALETTE__PRIMARY=#FF0000`, or with
`"list.heading" = "red"` in `[colors.overrides]`, the `task list` heading still writes `\e[1;4;38;2;78;168;224m`.
A byte-identical port must ignore the color config for rendering, but still parse it and print its warnings.

### When color is on

`ui::init()` (`src/ui.rs:18`) runs first in `run()`, before parsing:

1. If `CLICOLOR_FORCE` is set to any value other than `0`, color is on. This wins over `NO_COLOR`.
2. Else color is on only if all of these hold:
   - stdout is a TTY and stderr is a TTY. Both must be TTYs.
   - `CLICOLOR` is unset, or set to any value other than `0`.
   - `NO_COLOR` is unset, or set to `0`. An empty `NO_COLOR=` counts as set, and turns color off.
3. The result of step 2 is computed once and then cached.

`TERM` is not read. `COLUMNS` is not read. There is no `GEST_*` variable for color.

`--no-color` is a global flag that works before or after the subcommand. `App::call` runs `yansi::disable()` when
it is set (`cli.rs:85`). That happens after the config loads and the store opens. So an error from those steps,
and any warn log line before dispatch, can still be colored even with `--no-color`.

clap writes help, usage and parse errors with its own color logic, not yansi. clap 4 colors when the stream is a
TTY and honours `NO_COLOR`, `CLICOLOR` and `CLICOLOR_FORCE`. The long help embeds the yansi-painted banner, so its
colors follow the yansi rules above. The `--no-color` flag has no effect on `--help`, because clap prints help
during the parse. The caller's `cli-help/` captures cover help text.

### Hyperlinks (OSC 8)

gest writes hyperlinks in two places, and only when yansi color is on:

- The long help links the docs URL with yansi's `link()`. The bytes are `\e]8;;https://rahuldave.com/gest/\e\\` + painted text + `\e]8;;\e\\`. The terminator is `ESC \`.
- Markdown links (`render.rs:195`) write `\e]8;;<url>\x07` + painted label + `\e]8;;\x07`. The terminator is
  BEL (`0x07`).

In plain mode a markdown link writes only its label text. The URL does not appear at all.

## 3. TTY and piped output

| behaviour | condition |
|---|---|
| color | section 2: `CLICOLOR_FORCE`, or stdout and stderr both TTYs and no `NO_COLOR` |
| pager | stdout is a TTY, plus the rules in section 5 |
| terminal width | the first TTY among stdout, stderr, stdin. See section 4 |
| confirm prompt | stdin TTY: an interactive raw-mode prompt. Else a line read from stdin. See section 8 |
| editor | `task create` and `artifact create` with a title and no description open `$EDITOR` (then `$VISUAL`) when stdin is a TTY. With piped stdin they read the description from stdin |
| spinners and progress | none in gest itself. `self-update` turns on the download progress of the `self_update` crate |
| banner | only in `gest version` and the long help. Not affected by TTY |
| update notice | only in `gest version`. Not affected by TTY |

Environment variables that change output:

| variable | effect |
|---|---|
| `CLICOLOR_FORCE` | not `0`: color on |
| `CLICOLOR` | `0`: color off |
| `NO_COLOR` | set and not `0`: color off, unless `CLICOLOR_FORCE` |
| `GEST_PAGER` | pager command (read directly, not through the config) |
| `PAGER` | pager command, after `GEST_PAGER` |
| `EDITOR`, `VISUAL` | editor for create commands on a TTY |
| `GEST_LOG__LEVEL` | log level for stderr log lines. Default `warn` |
| `GEST_CONFIG` | path of the global config file |
| `GEST_STORAGE__DATA_DIR`, `GEST_STORAGE__CACHE_DIR`, `GEST_STORAGE__SYNC` | storage location and sync. Paths appear in some output |
| `GEST_<TABLE>__<KEY>` | config overlay (`config/loader.rs:115`). `__` separates levels, and segments are lowercased. Examples: `GEST_PAGER__ENABLED=false`, `GEST_PAGER__COMMAND=cat`. A name that matches a whole table, such as `GEST_PAGER`, is skipped by the overlay |
| `USER` | author name when `git config user.name` is unset |
| `HOME`, `XDG_*` | default config and data paths |

Log lines go to stderr as `<LEVEL> <message>\n`. The level is one of the 5-character words `ERROR`, `WARN `, `INFO `, `DEBUG`,
`TRACE`. It uses tokens `log.*`. There is no timestamp. `-v`, `-vv` and `-vvv` set info, debug and trace.

If stdout closes early, for example `gest task list | head -1`, Rust's `println!` panics. stderr gets
`thread 'main' (...) panicked at ...: failed printing to stdout: Broken pipe (os error 32)` and the exit code is
101.

## 4. Width

The terminal width comes from `row::terminal_width()` (`row.rs:185`):

1. Call `terminal_size::terminal_size()` (crate version 0.4). It asks stdout, then stderr, then stdin. It uses the
   first one that is a TTY and reports more than 0 rows and more than 0 columns.
2. If none does, the width is 80.

So output to a file still uses the terminal width when stderr or stdin is a terminal. For a fixed width of 80, make
stdin, stdout and stderr all non-TTYs, e.g. `</dev/null >out 2>err`. `COLUMNS` and `LINES` are ignored.

Code that depends on the width:

- `Separator` with no explicit width, in task detail and in search groups.
- `ArtifactDetail`: separators and markdown at `width - 2`.
- `TaskDetail`: markdown at `width - 2`.
- Markdown rules (`---`) at the markdown width.
- `Row` with `Flex` cells. No current view uses `Flex`, so lists do not depend on the width.
- The pager height test (section 5).

Width measurement:

- `row::display_width(s)` removes ANSI escapes, then takes the `unicode-width` 0.2 width of the rest. It removes
  CSI escapes (`ESC [` up to the first ASCII letter) and OSC escapes (`ESC ]` up to BEL or `ESC \`).
- In `unicode-width` 0.2 string width, each character up to U+00A0 counts 1, control characters too. East Asian
  wide and fullwidth characters count 2. Ambiguous-width characters count 1.
- Markdown `word_wrap` measures each word with `unicode-width` and does not remove escapes first. In color mode a
  styled word (inline code, emphasis, strong, link) carries its escape bytes, and each byte counts 1 column. So
  color mode wraps such lines earlier than plain mode. A port must count the escapes the same way.
- `Label`, `FieldList` and the `Separator` label measure with the byte length, not the display width.

Truncation happens only in `Title` with `max_width`, used by the iteration graph at 35 columns. The cut keeps
`max_width - 1` characters and adds `…`. Nothing else truncates. Long values overflow.

## 5. Pager

`io::pager::page(content, context)` (`src/io/pager.rs:43`) decides in this order:

1. If stdout is not a TTY, print the content with `print!`.
2. If `--no-pager` (a global flag) is set, print.
3. If `pager.enabled = false` is in the config, or `GEST_PAGER__ENABLED=false` is set, print.
4. If the terminal height is known and `lines <= rows - 1`, print. `lines` counts `str::lines()`. An unknown height
   counts as too tall, so it pages.
5. Choose the command: `pager.command` from the config if not empty, else `$GEST_PAGER` if not empty, else `$PAGER`
   if not empty, else `less -R`.
6. Split the command with shell-word rules. If the split fails or gives nothing, print.
7. Spawn the program with stdin piped, write the content, and wait. A spawn error falls back to print. A write
   error, such as the user quitting early, is ignored.

`print!` adds no newline, so each caller adds its own. Commands that use the pager:

| command | content |
|---|---|
| `task list` | `TaskListView` + `\n` |
| `artifact list` | `ArtifactListView` + `\n` |
| `iteration list` | `IterationListView` + `\n` |
| `project list` | `ProjectListView` + `\n` |
| `tag list` | `  #<label>\n` per tag, or `  no tags\n` |
| `search` | `SearchResults` + `\n` |
| `artifact show` | `ArtifactDetail`, which ends in `\n` |
| `iteration show` | `IterationDetail`, with no final newline |
| `task note list`, `artifact note list` | per note a `FieldList` of `id` and `body` + `\n`, notes split by a blank line; or `  no notes\n` |

`task show` and all other commands print with `println!` and never page. The paged content keeps its color escapes,
which is why the default is `less -R`.

## 6. Output modes and `--json`

### Flags

`ui::json::Flags` (`src/ui/json.rs:10`) adds three flags to a command:

- `-j`, `--json`: pretty JSON.
- `-q`, `--quiet`: short IDs only, or nothing.
- `-r`, `--raw`: the raw value, for commands that have one.

When more than one is given, `--json` wins, then the order depends on the helper (see the table). `search` has its
own `-j/--json` and no quiet flag. The commands that flatten `Flags` are listed by `scripts/output_modes.py`. They
are nearly all of `task`, `artifact`, `iteration`, `project`, `tag`, `config get` and `config show`. These commands have no JSON mode. They are `init`, `config set`, `generate`, `migrate`, `project` with no subcommand, `project attach`,
`project detach`, `purge`, `self-update`, `serve`, `undo`, `version`.

| helper | `--json` | `--raw` | `--quiet` | normal |
|---|---|---|---|---|
| `print_envelope` | one envelope | (ignored) | short ID | view |
| `print_envelopes` | array of envelopes | raw text | nothing | view |
| `print_envelopes_with_short_ids` | array of envelopes | (ignored) | short IDs, one per line | view |
| `print_entity` | the entity | (ignored) | short ID | view |
| `print_entities` | array of entities | (ignored) | short IDs | view |
| `print_raw_or` | the value | raw text | nothing | view |
| `print_delete` | `{}` | (ignored) | nothing | view |

Each helper writes with `println!`, so the output ends with `\n`. List commands check `--quiet` first and print
short IDs one per line (`tag list -q` prints labels). The short ID is the first 8 characters of the 32-character ID.

### JSON format

- `serde_json::to_string_pretty`: two-space indent, `"key": value`, `[]` and `{}` for empty containers, non-ASCII
  text written as is.
- A struct writes its fields in declaration order. The models declare fields in alphabetical order.
- A `serde_json::Value` map, such as `metadata` or the `search` object, writes its keys sorted.
- A `HashMap`, such as `colors.overrides` in `config show --json`, writes its keys in a random order per run.
- IDs are the full 32 characters. Timestamps are RFC 3339 in UTC with `Z`, with the fraction digits that chrono
  needs (6 were seen on macOS).
- Enums: task status is lowercase without a separator, so `in-progress` becomes `"inprogress"`. Relationship type
  is kebab case, such as `"blocked-by"`. Entity type is lowercase.

### Envelope

`Envelope` (`src/ui/envelope.rs:23`) flattens the entity fields, then adds `notes` (only when loaded with notes),
`relationships` and `tags`. `show` and `delete` load notes. `list` and most mutations do not.

Single envelope, `task show <id> --json`:

```json
{
  "assigned_to": null,
  "created_at": "2026-12-28T04:03:46.829432Z",
  "description": "",
  "id": "uolsworxvvyzylzpvlksmznsyknrtwmn",
  "metadata": {},
  "priority": null,
  "project_id": "kzslqlwzrvpvymotyqsxwtsrxzlyruzn",
  "resolved_at": null,
  "status": "open",
  "title": "x",
  "updated_at": "2026-12-28T04:03:46.829432Z",
  "notes": [],
  "relationships": [],
  "tags": []
}
```

A list (`task list --json`) is an array of the same objects without `notes`.

A note in `notes` has `body`, `created_at`, `id`, `updated_at`. A relationship has `created_at`, `id`, `rel_type`,
`source_id`, `target_id`, `target_type`, `updated_at`. `tags` is an array of label strings.

Bare entity, `task note add <id> --body hi --json` (`print_entity`):

```json
{
  "author_id": "nssquyvqvtxzopzppprkmoyuwntorpow",
  "body": "hi",
  "created_at": "2026-12-28T04:03:51.080434Z",
  "entity_id": "uolsworxvvyzylzpvlksmznsyknrtwmn",
  "entity_type": "task",
  "id": "mtuzrurzktyskpmwqwmszovrqyrwxsxp",
  "updated_at": "2026-12-28T04:03:51.080434Z"
}
```

Bare entity array, `project list --json`:

```json
[
  {
    "archived_at": null,
    "created_at": "2026-12-28T04:03:46.759137Z",
    "id": "kzslqlwzrvpvymotyqsxwtsrxzlyruzn",
    "root": "/private/tmp/example/p",
    "updated_at": "2026-12-28T04:03:46.759137Z"
  }
]
```

Search object, `search x --json`: the keys come out sorted, and each array holds bare models without envelopes.

```json
{
  "artifacts": [],
  "iterations": [],
  "query": "x",
  "tasks": [ ...task models... ]
}
```

Delete with `print_delete` (`tag remove`, `<entity> note delete`) writes `{}`. The `task`, `artifact`, `iteration`
and `project` delete commands instead write the envelope that they captured before the delete.
`iteration graph --json` builds its own `json!` object with sorted keys, including a `tasks` array.

### Errors

Every error from a command reaches `main`, which writes `ErrorMessage` to stderr:

```text
ERROR <message>
```

`ERROR` uses token `error`. The message is not styled. JSON mode makes no difference. There is no JSON error object, and stdout stays empty. The exit code follows `cli::Error::exit_code_u8` (`cli.rs`):

| code | errors |
|---|---|
| 64 | `Argument`, store `InvalidPrefix` |
| 65 | `Serialize`, `TomlSerialize`, store `Serialization`, `Yaml` |
| 66 | `MetaKeyNotFound`, `NotFound`, store `Ambiguous`, `NotFound` |
| 69 | `InvalidState`, store `NothingToUndo` |
| 70 | `Editor` |
| 74 | `Io`, store `Database`, `InvalidValue`, `Io` |
| 75 | `NoTasksAvailable` |
| 78 | `Config`, `UninitializedProject`, store `Config` |

A clap parse error is written by clap and exits with code 2. A broken pipe panics with code 101 (section 3).

## 7. Markdown in the terminal

`ui::markdown::render(input, width)` parses with pulldown-cmark 0.13 and `Options::all()`, then renders blocks
(`src/ui/markdown/render.rs`). Task and artifact detail views use it. Search `--expand` and note lists show raw
text.

Blocks are joined with one `\n`. Each block below ends as shown, so a blank line appears between most blocks.

| element | output |
|---|---|
| heading level N | `#` repeated N times, a space, the inline text. The whole line uses `markdown.heading`. It ends with `\n\n`, so two blank lines follow it |
| paragraph | inline text, word-wrapped to `width`, then `\n` |
| soft break | a space |
| hard break | `\n` inside the paragraph. Wrapping restarts after it |
| unordered list | each item as `• ` and its body. Later lines of an item get two spaces. Items have no blank line between them |
| ordered list | `1. `, `2. ` and so on, always from 1, whatever the source number. Later lines get spaces to the marker width |
| nested list | rendered inside the item, at the item's width minus the marker width |
| code block | each line as `| ` in `markdown.code.border`, then the line in `markdown.code.block`. No wrap. The language tag is ignored. One final `\n` is removed from the content first |
| block quote | inner blocks at `width - 2`, then each line as `| ` in the border token and the line |
| GitHub alerts `[!NOTE]` and others | a block quote whose border uses `markdown.alert.<kind>.border` |
| rule | `─` repeated `width` times in `markdown.rule`, then `\n` |
| inline code | the text in `markdown.code.inline`, no backticks |
| emphasis | the text in `markdown.emphasis` |
| strong | the text in `markdown.strong` |
| link | the label in `markdown.link`, wrapped in OSC 8 with BEL when color is on. Plain mode shows only the label |

Word wrap (`render.rs:290`):

1. A width of 0 means no wrap.
2. Split the text at `\n`. Wrap each part on its own.
3. Split a part on whitespace, so runs of spaces collapse to one.
4. Add a word to the line if `line_width + 1 + word_width <= width`. Else start a new line. A word longer than the
   width stays whole on its own line.

Elements that are not in the table are not rendered as such:

- Tables, strikethrough, images, footnotes, task list markers, math and metadata blocks have no handler.
- Their text events still flow into the nearest paragraph. Table cells run together with no separator. An image
  shows its alt text.
- HTML blocks and inline HTML are dropped.

The detail views split the rendered string with `str::lines()` and write each line as `  <line>\n`. So an empty
line becomes two spaces of indent, and a trailing empty line from a final heading also appears.

Plain example at width 78, from the body `# Head`, a paragraph with `*em*` and a link, a two-item list and a
fenced code block, as `artifact show` writes it:

```text
  # Head
  
  
  Some em text and a link.
  
  • a
  • b
  
  | code
```

## 8. Banner, update notice, messages and prompts

### Banner

`Banner` is six lines of box-drawing art (`banner.rs:8`). Lines 3 to 6 have no trailing spaces. Each character is
its own painted span:

- The characters `╗ ╚ ╝ ╔ ║` use `banner.shadow`.
- Every other character, spaces included, uses the row color. Row `i` (0 to 5) blends from `banner.gradient.start`
  to `banner.gradient.end` with `t = i / 5` in 32-bit floats, and truncates each channel to an integer.

| row | RGB |
|---|---|
| 0 | 24,178,155 |
| 1 | 32,176,166 |
| 2 | 41,174,177 |
| 3 | 50,172,188 |
| 4 | 59,170,199 |
| 5 | 68,169,211 |

`with_author()` adds `\n` and `                   by @aaronmallen` (19 spaces). Only `aaronmallen` is painted, in
`banner.author`.

`with_version()` adds `\n`, then `\nv<version> <os>-<arch> (<date> revision <sha>)`. `os` and `arch` are Rust's
`std::env::consts` values, e.g. `macos-aarch64`. `date` is the build host's local date from `date +%Y-%m-%d`, in
`banner.version.date`. `sha` is `git rev-parse --short HEAD` at build time, or `unknown`, in
`banner.version.revision`. The banner itself has no final newline.

Where the banner appears:

- `gest --help` and `gest` with no subcommand show it in the long help, with the author line.
- `gest version`: with the author line and the version line, then `\n` from `println!`.

`gest --version` and `gest -V` print only `gest 0.6.0 (rahuldave)` and stop before the config loads.

### Update notice and the network

`gest version` checks for a newer release every time it runs. There is no cache and no env var to turn it off.

1. On a blocking thread it fetches the GitHub release list of `rahuldave/gest` through the `self_update` crate.
2. It prints the banner at once, without waiting for the check.
3. It waits for the check. If the latest release is a higher semver than the current version, it prints `\n`, the
   notice and `\n`.
4. Any network or parse error is silent and prints nothing.

The notice:

```text
a newer version is available <version>
run gest self-update to upgrade
```

The first line uses `banner.update.message` and `banner.update.version`. The second uses `banner.update.hint` for
`run ` and ` to upgrade`, and `banner.update.command` for `gest self-update`.

`gest self-update` also uses the network. It prints `review the changelog: https://rahuldave.com/gest/changelog.html#v<version>`
when the target version differs. Then it prints a `SuccessMessage`. It is `updated gest` with `previous version` and
`new version`, or `gest is already up to date` with `version`. No other command uses the network, except that
`serve` binds a local port and a mutating command may notify a running local `serve`.

### Success messages

Mutating commands print a `SuccessMessage` through `println!` (section 1 gives the bytes). The action text is
lowercase, e.g. `created task`, `deleted task`, `initialized project`. `--quiet` prints the short ID instead, and
`--json` prints JSON.

### Confirm prompt

`prompt::confirm_destructive(action, target, yes)` guards `purge` and the `delete` commands of task, artifact,
iteration and project, and `project archive`. `--yes` skips it. The description is
`About to <action> <target>. Continue?`.

When stdin is not a TTY (`confirm_prompt.rs:75`):

1. Write `  <description> [y/N] ` to stdout with no newline and no color, and flush.
2. Read one line from stdin. End of input means no.
3. Trim it and lowercase it. `y` and `yes` mean yes. Anything else means no.

When stdin is a TTY:

1. Turn on raw mode with crossterm.
2. Write `  <description>\n` in `confirm.description`.
3. Write `\r\e[2K`, then the buttons `  ` + yes label + ` ` + no label. The selected label is ` › <Text> ` in
   `confirm.selected`. The other is `   <Text>  ` in `confirm.unselected`. `No` starts selected.
4. Keys: left, `h` or `k` select Yes. Right, `l` or `j` select No. Enter confirms the selection. `y` and `n` decide
   at once. Esc and Ctrl+C mean no. Each change redraws step 3.
5. Turn off raw mode and write `\n`.

A "no" answer makes the command return with exit code 0 and print nothing more. In piped mode the output then ends
with the prompt text and no newline.

## 9. Sources of nondeterminism

No environment variable fixes IDs, time or randomness. The code reads no seed, no fake clock and no
`SOURCE_DATE_EPOCH`. A golden test must normalize the fields below.

| field | where it appears | format | how to normalize |
|---|---|---|---|
| entity ID | JSON (32 chars), text views and `-q` (8 chars) | `[k-z]{32}`. The short form is the first 8 characters. Random bytes from `rand::rng()`, each nibble mapped to `z` down to `k` | Map each full ID to a placeholder in order of first appearance, and map its 8-character prefix to the same placeholder. An 8-letter word made only of `k` to `z` is rare but possible |
| colored ID split | color mode `Id` | the bold prefix length (1 to 8) depends on the other IDs in the project | Join the `id.prefix` and `id.rest` spans before you compare, or compare plain mode only |
| timestamps | JSON only: `created_at`, `updated_at`, `resolved_at`, `archived_at` | RFC 3339 UTC, `2026-12-28T04:03:46.829432Z`. Fraction digits vary | Regex `\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?Z` |
| relative times | none | gest prints no "3 minutes ago" text in the CLI | none |
| list order | all lists | `ORDER BY created_at DESC`. Two rows with the same timestamp have no fixed order | Create test data with distinct times |
| absolute paths | `init`, `project`, `project list`, `config show`, `serve`, JSON `root` | canonical paths, e.g. `/private/tmp/...` on macOS | Replace the temp root with a placeholder |
| version, OS, arch, build date, git SHA | `gest version` banner; `--version` has the version only | see section 8 | Replace, or skip `gest version` |
| network result | `gest version` update notice, `self-update` | depends on GitHub | Skip these commands, or block the network |
| terminal width and height | separators, markdown wrap, pager | section 4 | Run with all three standard streams as non-TTYs, for width 80 |
| author | stored on notes; `author_id` in note JSON is a random ID | name from `git config user.name`, else `$USER` | Set `HOME` or `GIT_CONFIG_GLOBAL`, and `USER` |
| HashMap order | `config show --json` and `config show` when `[colors]` has more than one entry | random per run | Avoid more than one color entry, or sort |
| `serve` | URL and port, CSRF data | random or chosen at run time | Skip |

The text views of the CLI show no timestamp. `ArtifactDetail` can show `created` and `updated`, but only unit tests
set them.

## Golden outputs

`port/scripts/golden.sh` runs a fixed scenario of 300 steps against a gest binary and records each step.
The steps are in `port/scripts/golden_scenario.sh`. They cover every subcommand and alias group, with and
without `--json`, `-q` and `-r`, the error cases for each exit code, forced color, local mode with a listing
of the `.gest/` files, and 15 HTTP requests to `gest serve`.

```sh
port/scripts/golden.sh oracle/gest-rust port/golden/rust      # the reference, already run
port/scripts/golden.sh <blood-binary> port/golden/blood
diff -r port/golden/rust port/golden/blood
```

The script makes a fresh root under `/tmp` and calls the binary through a link named `gest`. It runs each step
with `env -i` and a fixed environment. `HOME` and the `XDG_*` variables point inside the root. `TZ` is `UTC`,
`EDITOR` is `false`, and a git config names the user "Golden Tester". Every proxy variable points at a closed
port, so `version` and avatar fetches fail fast and offline. Stdin is `/dev/null` unless the step pipes text.

Each step gives one file, `port/golden/rust/NNN_<name>.txt`, with the command, the working directory,
the extra environment, the stdin, the exit code, stdout and stderr. `index.tsv` lists the step, exit code and command.

`port/scripts/golden_normalize.py` replaces the parts that change from run to run:

| Part | Placeholder |
|---|---|
| the temp root, with or without `/private` | `<ROOT>` |
| a 32-letter id, its 8-letter short form | `<IDn>`, `<idn>`, numbered by first appearance in the run |
| a Mermaid node name `T_` plus 12 id letters | `T_<idn><m12>` |
| an RFC 3339 timestamp, an ISO date, the `YYYY-MM` event directory | `<TS>`, `<DATE>`, `<YYYY-MM>` |
| the git sha in the version banner | `<SHA>` |
| the server port, CSP nonces, CSRF tokens and the CSRF cookie, the HTTP `date` header | `<PORT>`, `<NONCE>`, `<CSRF>`, `<HTTPDATE>` |
| a panic thread id | `<TID>` |
| durations such as `12ms` | `<DUR>` |

Some outputs list items in id order, and ids are random. For steps whose name contains `files`, and for
`web_graphs`, the normalizer names each id that the step shows for the first time `<IDnew>`, then sorts the
sections or lines. In color steps the bold unique prefix of an id has a random length. The normalizer keeps
the escape codes but moves them after the placeholder, so the golden files do not check that length. The
unit and integration tests for prefix highlighting check it instead.

Three runs of the oracle gave identical results. The scenario does not run `self-update`, because with a
network it could replace the binary.
