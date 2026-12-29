#!/usr/bin/env python3
"""Differential test of the web entity routes (tasks, artifacts, iterations, graphs): the Rust
oracle against the Blood port, byte for byte, with the database rows and `.gest/` files after each
write. Called through web_diff.py:

    web_diff.py setup-entities ROOT MODE
        Make a sandbox in ROOT, run the oracle's `init --local` in ROOT/proj and, for MODE `full`,
        add tasks (every status, priorities, tags, links, notes, an assignee, 11 done tasks for the
        board cap), artifacts (one archived) and iterations (phases, one completed, one empty).
        Also a cancelled task in two iterations, and an iteration titled `<b>&"'quoted it`.
        MODE `empty` adds nothing. The database is ROOT/proj/.gest/gest.db.
    web_diff.py entities ROOT PORT SOCKET MODE
        The port's server already listens on 127.0.0.1:PORT on that database. Snapshot
        ROOT/proj/.gest, run the case list against `oracle serve`, stop it, put the snapshot back,
        run the same list against the port, and compare: each response (date, nonce, CSRF token,
        port, fresh ids and timestamps normalised), and after each write the rows of every table
        and every file under `.gest/` (fresh ids and timestamps normalised). Prints each
        difference; exits 1 on any.

Fresh ids (made during the run) are named by their table and rowid order, which both servers
share because they run the same writes in the same order.
"""
import os, re, shutil, socket, sqlite3, subprocess, sys, time

import web_diff as wd

ID = re.compile(r"[k-z]{32}")
RFC = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})")
WHEN = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}(?: UTC)?")


def cli(root, *args):
    r = subprocess.run([os.path.abspath(wd.ORACLE), *args], cwd=f"{root}/proj", env=wd.env_for(root),
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    if r.returncode != 0:
        sys.exit(f"oracle {' '.join(args)} failed: {r.stderr.decode(errors='replace')}")
    return r.stdout.decode()


def db_path(root):
    return f"{root}/proj/.gest/gest.db"


def ids(root, table):
    c = sqlite3.connect(db_path(root))
    try:
        return {t: i for i, t in c.execute(f"SELECT id, title FROM {table}")}
    finally:
        c.close()


def setup(root, mode):
    for d in ["home", "proj", "tmp", "home/.local/share", "home/.config", "home/.cache", "home/.local/state"]:
        os.makedirs(os.path.join(root, d), exist_ok=True)
    with open(f"{root}/home/.gitconfig", "w") as f:
        f.write("[user]\n\tname = Probe Tester\n\temail = probe@example.com\n")
    cli(root, "init", "--local")
    if mode != "full":
        return
    cli(root, "task", "create", "Alpha <b>&\"quoted\"</b>", "-d",
        "# Head\n\n**bold** <i>raw</i> and `code`\n\n- [ ] todo\n- [x] done\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n~~gone~~ __CSRF_TOKEN__",
        "-p", "1", "--tag", "a,b", "-q")
    cli(root, "task", "create", "Beta task", "-s", "in-progress", "-p", "high", "-d", "beta", "-q")
    cli(root, "task", "create", "Gamma done", "-s", "done", "-d", "", "-q")
    cli(root, "task", "create", "Delta cancelled", "-s", "cancelled", "-d", "", "-q")
    cli(root, "task", "create", "Epsilon open with a title of quite a few words \"q\" \\ end", "-p", "0", "-d", "", "-q")
    for n in range(11):
        cli(root, "task", "create", f"Done {n:02}", "-s", "done", "-d", "", "-q")
    t = ids(root, "tasks")
    t1, t2, t5 = t["Alpha <b>&\"quoted\"</b>"], t["Beta task"], t["Epsilon open with a title of quite a few words \"q\" \\ end"]
    cli(root, "artifact", "create", "Alpha spec", "--body", "# Spec\n\nsome *text*\n\n| x | y |\n|---|---|\n| 1 | 2 |", "--tag", "spec,doc", "-q")
    cli(root, "artifact", "create", "Old doc", "--body", "", "-q")
    a = ids(root, "artifacts")
    cli(root, "artifact", "archive", a["Old doc"], "-q")
    cli(root, "task", "link", t1, t2, "--rel", "blocks", "-q")
    cli(root, "task", "link", t5, t1, "--rel", "child-of", "-q")
    cli(root, "task", "link", t2, a["Alpha spec"], "--artifact", "-q")
    cli(root, "iteration", "create", "Sprint alpha", "-d", "iteration *desc*", "--tag", "sprint", "-q")
    cli(root, "iteration", "create", "Sprint beta", "-q")
    cli(root, "iteration", "create", "Old sprint", "-s", "completed", "-q")
    i = ids(root, "iterations")
    cli(root, "iteration", "add", i["Sprint alpha"], t1, "--phase", "1", "-q")
    cli(root, "iteration", "add", i["Sprint alpha"], t2, "--phase", "1", "-q")
    cli(root, "iteration", "add", i["Sprint alpha"], t5, "--phase", "2", "-q")
    cli(root, "iteration", "add", i["Sprint alpha"], t["Gamma done"], "--phase", "2", "-q")
    cli(root, "task", "note", "add", t1, "--body", "note **one** <script>x</script>", "-q")
    cli(root, "task", "note", "add", t1, "--body", "agent note", "--agent", "bot-7", "-q")
    cli(root, "artifact", "note", "add", a["Alpha spec"], "--body", "artifact note", "-q")
    cli(root, "task", "claim", t5, "-q")
    # A cancelled task inside an iteration (the graph leaves out done and cancelled tasks), and an
    # iteration whose title needs escaping on the board and in the graph's section titles.
    cli(root, "iteration", "add", i["Sprint alpha"], t["Delta cancelled"], "--phase", "2", "-q")
    cli(root, "iteration", "create", "<b>&\"'quoted it", "-d", "x", "-q")
    i = ids(root, "iterations")
    cli(root, "iteration", "add", i["<b>&\"'quoted it"], t["Delta cancelled"], "--phase", "1", "-q")
    cli(root, "iteration", "add", i["<b>&\"'quoted it"], t5, "--phase", "1", "-q")


def gest_files(root):
    out = {}
    base = f"{root}/proj/.gest"
    for d, _, fs in os.walk(base):
        for f in fs:
            p = os.path.join(d, f)
            rel = os.path.relpath(p, base)
            if rel.startswith("gest.db") or rel == "web.sock":
                continue
            with open(p, "rb") as h:
                out[rel] = h.read().decode(errors="replace")
    return out


def tables(root):
    c = sqlite3.connect(db_path(root))
    try:
        names = [n for (n,) in c.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
        out = {}
        for n in names:
            out[n] = [tuple(r) for r in c.execute(f"SELECT * FROM {n} ORDER BY rowid")]
        return out
    finally:
        c.close()


def snapshot(root):
    """Copy `.gest/`, the database through SQLite's backup (the oracle has it open)."""
    snap = f"{root}/snap"
    shutil.rmtree(snap, ignore_errors=True)
    shutil.copytree(f"{root}/proj/.gest", snap, ignore=shutil.ignore_patterns("web.sock", "gest.db*"))
    src = sqlite3.connect(db_path(root))
    dst = sqlite3.connect(f"{snap}/gest.db")
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def restore(root):
    shutil.rmtree(f"{root}/proj/.gest")
    shutil.copytree(f"{root}/snap", f"{root}/proj/.gest")


class Names:
    """Fresh ids of one run, named by table and rowid order."""

    def __init__(self, known):
        self.known = known
        self.map = {}

    def learn(self, root):
        # A fresh id is named after the table whose primary key it is and its place among that
        # table's new rows, so the name does not depend on the random id itself (a JSON object
        # keyed by ids lists them in id order).
        tabs = tables(root)
        counts = {}
        for table, rows in tabs.items():
            for row in rows:
                v = row[0] if row else None
                if isinstance(v, str) and ID.fullmatch(v) and v not in self.known and v not in self.map:
                    counts[table] = counts.get(table, 0) + 1
                    self.map[v] = f"<{table.upper()}{counts[table]}>"
        for table, rows in tabs.items():
            for row in rows:
                for v in row:
                    if isinstance(v, str):
                        for m in ID.findall(v):
                            if m not in self.known and m not in self.map:
                                self.map[m] = f"<NEW{len(self.map)}>"

    def apply(self, text):
        for full, name in self.map.items():
            text = text.replace(full, name)
            text = text.replace(full[:8], name[:-1] + "_short>")
        return text


def norm_text(text, names):
    text = names.apply(text)
    text = RFC.sub("<TS>", text)
    text = WHEN.sub("<WHEN>", text)
    return text


def get(path, extra=""):
    return f"GET {path} HTTP/1.1\r\nhost: x\r\n{extra}connection: close\r\n\r\n"


def post(path, body, ctype="application/x-www-form-urlencoded", token=True):
    tok = "_csrf={TOKEN}&" if token else ""
    return (f"POST {path} HTTP/1.1\r\nhost: x\r\ncookie: gest_csrf={{COOKIE}}\r\ncontent-type: {ctype}\r\n"
            f"content-length: {{LEN}}\r\nconnection: close\r\n\r\n{tok}{body}")


def read_cases(root, mode):
    c = [
        ("tasks", get("/tasks")), ("tasks_open", get("/tasks?status=open")),
        ("tasks_in_progress", get("/tasks?status=in-progress")), ("tasks_done", get("/tasks?status=done")),
        ("tasks_cancelled", get("/tasks?status=cancelled")), ("tasks_all", get("/tasks?status=all")),
        ("tasks_bogus", get("/tasks?status=bogus")), ("tasks_upper", get("/tasks?status=DONE")),
        ("tasks_empty_status", get("/tasks?status=")), ("tasks_dup", get("/tasks?status=a&status=b")),
        ("tasks_fragment", get("/tasks/_list?status=done")), ("tasks_board", get("/tasks/board")),
        ("tasks_board_caps", get("/tasks/board?done=20&cancelled=50")), ("tasks_board_bad", get("/tasks/_board?done=5&cancelled=x")),
        ("tasks_board_dup", get("/tasks/board?done=1&done=2")), ("tasks_new", get("/tasks/new")),
        ("tasks_head", get("/tasks").replace("GET", "HEAD", 1), True),
        ("task_unknown", get("/tasks/zzzzzzzz")), ("task_malformed", get("/tasks/!!!-bad")),
        ("task_bad_utf8", get("/tasks/%ff")), ("task_unknown_fragment", get("/tasks/zzzzzzzz/_detail")),
        ("task_unknown_edit", get("/tasks/zzzzzzzz/edit")), ("task_one_char", get("/tasks/k")),
        ("artifacts", get("/artifacts")), ("artifacts_all", get("/artifacts?status=all")),
        ("artifacts_archived", get("/artifacts?status=archived")), ("artifacts_bogus", get("/artifacts?status=x")),
        ("artifacts_fragment", get("/artifacts/_list")), ("artifacts_new", get("/artifacts/new")),
        ("artifact_unknown", get("/artifacts/zzzzzzzz")), ("artifact_unknown_edit", get("/artifacts/llllllll/edit")),
        ("iterations", get("/iterations")), ("iterations_active", get("/iterations?status=active")),
        ("iterations_completed", get("/iterations?status=completed")), ("iterations_cancelled", get("/iterations?status=cancelled")),
        ("iterations_bogus", get("/iterations?status=x")), ("iterations_fragment", get("/iterations/_list?status=all")),
        ("iteration_unknown", get("/iterations/kkkkkkkk")), ("iteration_unknown_board", get("/iterations/kkkkkkkk/board")),
        ("graphs", get("/graphs")), ("graphs_relationships", get("/graphs/relationships?all=1&direction=LR&single=yes")),
        ("graphs_rel_all", get("/graphs/relationships?all=true&direction=RL")), ("graphs_phases", get("/graphs/phases")),
        ("graphs_phases_all", get("/graphs/phases?all=yes&direction=sideways&single=1")), ("graphs_dup", get("/graphs?all=1&all=2")),
        ("graphs_bt", get("/graphs?direction=BT&all=0")), ("graphs_td", get("/graphs/phases?direction=TD&all=all")),
        ("method_put_task", f"PUT /tasks/board HTTP/1.1\r\nhost: x\r\ncontent-length: 0\r\nconnection: close\r\n\r\n"),
        ("post_tasks_board_no_csrf", f"POST /tasks/board HTTP/1.1\r\nhost: x\r\ncontent-length: 0\r\nconnection: close\r\n\r\n"),
    ]
    if mode == "full":
        t, a, i = ids(root, "tasks"), ids(root, "artifacts"), ids(root, "iterations")
        for title, tid in sorted(t.items()):
            if title.startswith("Done "):
                continue
            k = re.sub(r"\W+", "_", title)[:12]
            c += [(f"task_{k}", get(f"/tasks/{tid}")), (f"task_{k}_frag", get(f"/tasks/{tid}/_detail")),
                  (f"task_{k}_edit", get(f"/tasks/{tid}/edit")), (f"task_{k}_prefix", get(f"/tasks/{tid[:8]}"))]
        for title, aid in sorted(a.items()):
            k = re.sub(r"\W+", "_", title)
            c += [(f"artifact_{k}", get(f"/artifacts/{aid}")), (f"artifact_{k}_frag", get(f"/artifacts/{aid}/_detail")),
                  (f"artifact_{k}_edit", get(f"/artifacts/{aid}/edit"))]
        for title, iid in sorted(i.items()):
            k = re.sub(r"\W+", "_", title)
            c += [(f"iteration_{k}", get(f"/iterations/{iid}")), (f"iteration_{k}_frag", get(f"/iterations/{iid}/_detail")),
                  (f"iteration_{k}_board", get(f"/iterations/{iid}/board")), (f"iteration_{k}_board_frag", get(f"/iterations/{iid}/_board"))]
        c += [("task_in_tasks_by_iteration_id", get(f"/tasks/{i['Sprint alpha']}")),
              ("artifact_prefix", get(f"/artifacts/{a['Alpha spec'][:6]}"))]
    return c


def write_cases(root, mode):
    """(name, request, follow): `follow` also fetches the redirect's Location."""
    if mode != "full":
        return [
            ("w_create_first", post("/tasks", "title=First+on+web&description=d&priority=low"), True),
            ("w_artifact_first", post("/artifacts", "title=Doc&body=%23+B"), True),
            ("w_note_unknown", post("/tasks/zzzzzzzz/notes", "body=x"), False),
        ]
    t, a = ids(root, "tasks"), ids(root, "artifacts")
    t1, t2, t5 = t["Alpha <b>&\"quoted\"</b>"], t["Beta task"], t["Epsilon open with a title of quite a few words \"q\" \\ end"]
    a1, a2 = a["Alpha spec"], a["Old doc"]
    q = lambda s: s.replace("/", "%2F")
    return [
        ("w_create", post("/tasks", "title=Made+%3Cb%3Eon%3C%2Fb%3E+web&description=**md**+text&priority=2"), True),
        ("w_create_repeated_title", post("/tasks", "title=First+title&title=Second+title&description=&priority="), True),
        ("w_create_bad_priority", post("/tasks", "title=bad&description=keep+this&priority=9"), False),
        ("w_create_label_priority", post("/tasks", "title=Lab&priority=CRITICAL&priority=+3"), True),
        ("w_create_empty_priority", post("/tasks", "title=&description=&priority="), True),
        ("w_create_minus_priority", post("/tasks", "title=neg&priority=-1"), False),
        ("w_create_no_csrf", post("/tasks", "title=nope", token=False), False),
        ("w_create_bad_csrf", post("/tasks", "_csrf=forged&title=nope", token=False), False),
        ("w_update_no_csrf", post(f"/tasks/{t2}", "title=nope", token=False), False),
        ("w_artifact_archive_no_csrf", post(f"/artifacts/{a2}/archive", "", token=False), False),
        ("w_update", post(f"/tasks/{t1}", "title=Alpha+renamed&description=new+*d*&status=done&priority=high&tags=x,+y,,x"
                           f"&link_rel%5B%5D=blocks&link_ref%5B%5D={q('tasks/' + t2)}&link_rel%5B%5D=relates-to&link_ref%5B%5D={q('artifacts/' + a1)}"
                           f"&link_rel%5B%5D=bogus&link_ref%5B%5D={q('tasks/' + t5)}&link_rel%5B%5D=blocks&link_ref%5B%5D=widgets%2Fx"
                           f"&link_rel%5B%5D=blocks"), True),
        ("w_update_bad_status", post(f"/tasks/{t2}", "title=Beta+task&status=bogus"), False),
        ("w_update_bad_priority", post(f"/tasks/{t2}", "title=Beta+task&status=open&priority=99"), False),
        ("w_update_unknown", post("/tasks/zzzzzzzz", "title=x"), False),
        ("w_update_unchanged", post(f"/tasks/{t2}", f"title=Beta+task&description=beta&status=&priority=1&tags="
                                     f"&link_rel%5B%5D=relates-to&link_ref%5B%5D={q('artifacts/' + a1)}&link_rel%5B%5D=blocked-by&link_ref%5B%5D={q('tasks/' + t1)}"), True),
        ("w_update_prefix_in_progress", post(f"/tasks/{t5[:8]}", "title=Eps&description=&status=in_progress&priority=0&tags=solo"), True),
        ("w_update_empty_body", post(f"/tasks/{t2}", ""), True),
        ("w_note", post(f"/tasks/{t1}/notes", "body=hello+**there**"), True),
        ("w_note_by_prefix", post(f"/tasks/{t1[:8]}/notes", "body=posted+by+a+prefix"), True),
        ("w_note_missing_body", post(f"/tasks/{t1}/notes", "text=x"), False),
        ("w_note_dup_body", post(f"/tasks/{t1}/notes", "body=a&body=b"), False),
        ("w_note_unknown", post("/tasks/zzzzzzzz/notes", "body=x"), False),
        ("w_note_text_plain", post(f"/tasks/{t1}/notes", "body=x", ctype="text/plain"), False),
        ("w_artifact_create", post("/artifacts", "title=New+art&body=%23+B%0A%0Atext&tags=t1,+t2,t1"), True),
        ("w_artifact_create_no_tags", post("/artifacts", "title=Bare"), True),
        ("w_artifact_create_no_title", post("/artifacts", "body=b"), False),
        ("w_artifact_create_dup", post("/artifacts", "title=a&title=b"), False),
        ("w_artifact_create_text", post("/artifacts", "title=a", ctype="text/plain"), False),
        ("w_artifact_update", post(f"/artifacts/{a1}", f"title=Spec+2&body=changed&tags=doc,new&link_rel%5B%5D=relates-to&link_ref%5B%5D={q('tasks/' + t1)}"), True),
        ("w_artifact_update_same", post(f"/artifacts/{a1}", f"title=Spec+2&body=changed&tags=doc,new&link_rel%5B%5D=relates-to&link_ref%5B%5D={q('tasks/' + t1)}"), True),
        ("w_artifact_note", post(f"/artifacts/{a1}/notes", "body=an+artifact+note"), True),
        ("w_artifact_note_missing", post(f"/artifacts/{a1}/notes", ""), False),
        ("w_artifact_archive", post(f"/artifacts/{a1}/archive", ""), True),
        ("w_artifact_archive_again", post(f"/artifacts/{a2}/archive", ""), True),
        ("w_artifact_archive_unknown", post("/artifacts/zzzzzzzz/archive", ""), False),
        ("w_artifact_update_unknown", post("/artifacts/zzzzzzzz", "title=x"), False),
    ]


def after_cases(root, mode):
    c = [("after_tasks", get("/tasks?status=all")), ("after_artifacts", get("/artifacts?status=all")),
         ("after_iterations", get("/iterations")), ("after_board", get("/tasks/board"))]
    if mode == "full":
        t, a = ids(root, "tasks"), ids(root, "artifacts")
        for title in ["Beta task", "Epsilon open with a title of quite a few words \"q\" \\ end"]:
            c.append((f"after_task_{title[:4]}", get(f"/tasks/{t[title]}")))
        c.append(("after_task_edit", get(f"/tasks/{t['Beta task']}/edit")))
        c.append(("after_artifact", get(f"/artifacts/{a['Old doc']}")))
    return c


def location(raw):
    m = re.search(rb"\r\nlocation: ([^\r]*)", raw)
    return m.group(1).decode() if m else None


def run_all(port, root, mode, names_known):
    cookie, token = wd.tokens(port)
    out = {}
    for case in read_cases(root, mode):
        name, text = case[0], case[1]
        head_only = case[2] if len(case) > 2 else False
        out[name] = wd.exchange(port, wd.build(text, cookie, token), head_only)
    later = after_cases(root, mode)
    steps = []
    for name, text, follow in write_cases(root, mode):
        raw = wd.exchange(port, wd.build(text, cookie, token))
        out[name] = raw
        loc = location(raw)
        if follow and loc and loc.startswith("/"):
            out[name + "_follow"] = wd.exchange(port, get(loc).encode())
        steps.append((name, tables(root), gest_files(root)))
    for name, text in later:
        out[name] = wd.exchange(port, wd.build(text, cookie, token))
    names = Names(names_known)
    names.learn(root)
    responses = {k: norm_text(wd.normalise(v, port).decode(errors="replace"), names) for k, v in out.items()}
    # Each step's rows and files, normalised with the run's final names.
    normed = []
    for name, tabs, files in steps:
        nt = {}
        for table, rows in tabs.items():
            nrows = []
            for row in rows:
                vals = []
                for v in row:
                    if isinstance(v, str):
                        v = norm_text(v, names)
                        if table == "sync_digests" and re.fullmatch(r"[0-9a-f]{64}", v):
                            v = "<DIGEST>"
                    vals.append(v)
                nrows.append(tuple(vals))
            # The export writes files, and the import reads them, in id order, and fresh ids are
            # random: the rows these rewrite are compared as a set.
            nt[table] = sorted(nrows, key=repr) if table in ("sync_digests", "entity_tags") else nrows
        nf = {norm_text(k, names): norm_text(v, names) for k, v in files.items()}
        normed.append((name, nt, nf))
    return responses, normed


def known_ids(root):
    known = set()
    for rows in tables(root).values():
        for row in rows:
            for v in row:
                if isinstance(v, str):
                    known.update(ID.findall(v))
    for v in gest_files(root).values():
        known.update(ID.findall(v))
    return known


def compare(root, port, sock, mode):
    # The snapshot is taken once the oracle is up, after the start-up import `gest serve` runs
    # (main's `import_if_needed`, which the port's test ran before its server started).
    oport = wd.free_port()
    out = open(f"{root}/serve.out", "wb")
    err = open(f"{root}/serve.err", "wb")
    p = wd.proc_guard.popen([os.path.abspath(wd.ORACLE), "serve", "--no-open", "--port", str(oport)], cwd=f"{root}/proj",
                            env=wd.env_for(root), stdin=subprocess.DEVNULL, stdout=out, stderr=err)
    try:
        if not wd.wait_listening(p, oport):
            print(f"web_entities: the oracle's serve did not take connections (exit {p.poll()})")
            return 1
        snapshot(root)
        known = known_ids(root)
        rust, rust_steps = run_all(oport, root, mode, known)
        if p.poll() is not None:
            print(f"web_entities: the oracle's serve exited ({p.returncode}) before the cases ended")
            return 1
    finally:
        wd.proc_guard.stop(p)
    restore(root)
    blood, blood_steps = run_all(port, root, mode, known)
    bad = 0
    for name in rust:
        if not rust[name].startswith("HTTP/1.1 "):
            bad += 1
            print(f"--- {name}: the oracle gave no response: {rust[name][:200]!r}")
        if rust[name] != blood.get(name):
            bad += 1
            r, b = rust[name], blood.get(name) or ""
            i = next((k for k in range(min(len(r), len(b))) if r[k] != b[k]), min(len(r), len(b)))
            print(f"--- {name}: differs at byte {i}")
            print("rust : " + repr(r[max(0, i - 300):i + 300]))
            print("blood: " + repr(b[max(0, i - 300):i + 300]))
    for (name, rt, rf), (_, bt, bf) in zip(rust_steps, blood_steps):
        for table in sorted(set(rt) | set(bt)):
            if rt.get(table) != bt.get(table):
                bad += 1
                print(f"--- {name}: table {table} differs")
                rrows, brows = rt.get(table) or [], bt.get(table) or []
                for k in range(max(len(rrows), len(brows))):
                    a = rrows[k] if k < len(rrows) else None
                    b = brows[k] if k < len(brows) else None
                    if a != b:
                        print(f"  row {k} rust : {a!r}"[:1500])
                        print(f"  row {k} blood: {b!r}"[:1500])
        for f in sorted(set(rf) | set(bf)):
            if rf.get(f) != bf.get(f):
                bad += 1
                print(f"--- {name}: file {f} differs")
                print("rust : " + repr(rf.get(f)))
                print("blood: " + repr(bf.get(f)))
    codes = {}
    for v in rust.values():
        k = v[9:12]
        codes[k] = codes.get(k, 0) + 1
    print(f"web_entities: {len(rust)} responses (status counts {sorted(codes.items())}), {len(rust_steps)} write steps, {bad} differ")
    return 1 if bad else 0
