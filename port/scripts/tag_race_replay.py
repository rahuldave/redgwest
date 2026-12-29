#!/usr/bin/env python3
"""Replay the two orders in which a web write and a command-line write undo each other (#22).

Usage: port/scripts/tag_race_replay.py port/scripts BINARY

BINARY is `./grest` or `oracle/gest-rust`; it runs in a sandbox under /tmp. One writer is paused
with SIGSTOP at the first export statement after its tag write, seen in its -vvv trace.

I1: the command line tags B (c1) and is paused before its exit export; the web updates A (tag
    w1), which imports .gest/ first; the command line resumes and exports.
I2: the web updates A (tag w2) and is paused before its export; `task list` runs, with its
    startup import; the web resumes and exports.
Prints the tags of A and B after each, from the database and from .gest/. A serial order would
leave B with c1 after I1 and A with w2 after I2; both binaries lose them."""
import os, signal, sqlite3, subprocess, sys, tempfile, shutil, socket, threading, time, urllib.parse
sys.path.insert(0, sys.argv[1])
import web_serve_load as L
import web_diff

BIN = os.path.abspath(sys.argv[2])


def run(binary, root, *args):
    # `task create` reads a description from a non-terminal stdin, so give it an empty one.
    return subprocess.run([binary, *args], cwd=f"{root}/proj", env=web_diff.env_for(root), capture_output=True,
                          stdin=subprocess.DEVNULL, timeout=120)


MARK = b"INSERT OR IGNORE INTO entity_tags"
# The first statement of the export after the write: the write has committed by then.
AFTER = b"FROM sync_digests"


def stop_at_mark(p, hits, skip_secs=0.0):
    """Read p's stderr; SIGSTOP p at the `hits`-th tag write. Returns an Event set on the stop."""
    ev = threading.Event()
    armed = threading.Event()

    def reader():
        n = 0
        for line in p.stderr:
            if not armed.is_set():
                continue
            if MARK in line:
                n += 1
            elif n >= hits and AFTER in line and not ev.is_set():
                os.kill(p.pid, signal.SIGSTOP)
                ev.set()
    threading.Thread(target=reader, daemon=True).start()
    # Skip what the trace already holds (a server's startup import writes tags too).
    time.sleep(skip_secs)
    armed.set()
    return ev


def tags(root, title):
    c = sqlite3.connect(f"{root}/proj/.gest/gest.db")
    tid = c.execute("select id from tasks where title=?", (title,)).fetchone()[0]
    db = sorted(r[0] for r in c.execute("select t.label from tags t join entity_tags e on e.tag_id=t.id where e.entity_id=?", (tid,)))
    c.close()
    y = open(f"{root}/proj/.gest/task/{tid}.yaml").read()
    ys = y.split("tags:", 1)[1].split("\n", 1)[0] if "tags:" in y else ""
    rest = y.split("tags:", 1)[1].split("\n") if "tags:" in y else []
    items = [l.strip()[2:] for l in rest[1:] if l.startswith("- ") or l.startswith("  - ")]
    return db, (ys.strip() or items)


def post_a(port, aid, cookie, token, tag):
    form = urllib.parse.urlencode({"_csrf": token.decode(), "title": "A", "description": "", "status": "open",
                                   "priority": "", "tags": tag}).encode()
    s = socket.create_connection(("127.0.0.1", port), timeout=60)
    s.sendall(f"POST /tasks/{aid} HTTP/1.1\r\nhost: x\r\nconnection: close\r\ncookie: gest_csrf=".encode() + cookie +
              b"\r\ncontent-type: application/x-www-form-urlencoded\r\ncontent-length: " + str(len(form)).encode() + b"\r\n\r\n" + form)
    out = b""
    while True:
        d = s.recv(65536)
        if not d: break
        out += d
    s.close()
    return out.split(b"\r\n", 1)[0]


root = tempfile.mkdtemp(prefix="gtr", dir="/tmp")
try:
    for d in ["home/.local/share", "home/.config", "home/.cache", "home/.local/state", "proj", "tmp"]:
        os.makedirs(f"{root}/{d}", exist_ok=True)
    open(f"{root}/home/.gitconfig", "w").write("[user]\n\tname = P\n\temail = p@example.com\n")
    env = web_diff.env_for(root)
    run(BIN, root, "init", "--local")
    run(BIN, root, "task", "create", "A", "-q")
    bid = run(BIN, root, "task", "create", "B", "-q").stdout.decode().strip()
    c = sqlite3.connect(f"{root}/proj/.gest/gest.db"); aid = c.execute("select id from tasks where title='A'").fetchone()[0]; c.close()

    # I1 ----------------------------------------------------------------------------------------
    p, port = L.start(BIN, root)
    cookie, token = web_diff.tokens(port)
    cli = subprocess.Popen([BIN, "-vvv", "task", "tag", bid, "c1", "-q"], cwd=f"{root}/proj", env=env,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    assert stop_at_mark(cli, 1).wait(30), "CLI never wrote its tag"
    print("I1 web answer:", post_a(port, aid, cookie, token, "w1").decode())
    os.kill(cli.pid, signal.SIGCONT); cli.wait()
    L.stop(p)
    print("I1 after: A", tags(root, "A"), " B", tags(root, "B"))

    # I2 ----------------------------------------------------------------------------------------
    sp = L.start(BIN, root, "-vvv", stderr=subprocess.PIPE)
    p, port = sp
    cookie, token = web_diff.tokens(port)
    ev = stop_at_mark(p, 1, 0.5)
    res = {}
    th = threading.Thread(target=lambda: res.setdefault("a", post_a(port, aid, cookie, token, "w2")))
    th.start()
    assert ev.wait(30), "web never wrote its tag"
    r = run(BIN, root, "task", "list", "-q")
    os.kill(p.pid, signal.SIGCONT); th.join()
    print("I2 web answer:", res["a"].decode(), " cli exit", r.returncode)
    L.stop(p)
    print("I2 after: A", tags(root, "A"), " B", tags(root, "B"))
finally:
    shutil.rmtree(root, ignore_errors=True)
