#!/usr/bin/env python3
"""Differential load checks of `gest serve`: the Rust oracle against the port's binary.

    web_serve_load.py PORT_BINARY [CHECK ...]

CHECK is one of the names below (all of them when none is given). Each runs the oracle, then the
port, each in its own sandbox (HOME, XDG_*, TMPDIR inside it, the network blocked by proxy
variables): `abort` and `hol` in copies of one local-mode project, `emfile` and `trace` in fresh
global-mode ones. Every server started is stopped. Exits 1 when a check fails.

- `abort`: a local project with many tasks; 12 clients post notes in a loop, so writes queue on
  the web write lock, while 60 more clients (the victims) each post a note and close 30 ms
  later. tokio drops a write whose client closed while it waited for the lock. A victim whose
  write got the lock before the server saw the close is saved, by both sides: on the 3-core
  GitHub macOS runner, with 6 looping clients and 20 victims, the oracle saved 1 and the port 3.
  So the check runs 3 rounds and compares the totals: the port may save at most twice as many
  as the oracle, plus 2. On revenant (2 and 4 cores) and on a loaded Mac, the oracle and the port
  saved 0 in each of 80 rounds. A port that skips the drop for a third of its connections saved
  0 to 17 a round, and at least 6 in any 3 rounds in a row (one that never drops saves all 60).
  A lock held some other way does not help: a write blocked inside the lock blocks a tokio
  worker, and the oracle then may not accept the victims.
- `hol`: 12 clients post notes in a loop while one client fetches `/static/forms.js` 8 times. A
  write waiting for the lock must not hold up a read: the port's median read time must stay
  within 5 times the oracle's plus 50 ms.
- `emfile`: the server runs with a limit of 64 descriptors and 80 clients hold connections
  open. Both must log `accept error: Too many open files (os error 24)` (axum's
  `handle_accept_error`, once a second) and leave the extra clients waiting, not reset.
- `trace`: `gest -vvv serve` with a probe connection, one request, three connections that end in
  an error (400, a head cut short, 431), an `/events` stream, a reload signal and the stream's
  close. stderr must match line for line once the mio token, the port
  and the sandbox path are normalised.
"""
import os, re, resource, shutil, signal, socket, sqlite3, statistics, subprocess, sys, tempfile, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import web_diff  # noqa: E402

ORACLE = os.path.abspath(web_diff.ORACLE)
TASKS = 80


def run(binary, root, *args):
    return subprocess.run([binary, *args], cwd=f"{root}/proj", env=web_diff.env_for(root), capture_output=True, timeout=120)


def make_local(root):
    """A local-mode project with TASKS tasks with long descriptions, made by the oracle."""
    for d in ["home/.local/share", "home/.config", "home/.cache", "home/.local/state", "proj", "tmp"]:
        os.makedirs(f"{root}/{d}", exist_ok=True)
    with open(f"{root}/home/.gitconfig", "w") as f:
        f.write("[user]\n\tname = Probe Tester\n\temail = probe@example.com\n")
    run(ORACLE, root, "init", "--local")
    for k in range(TASKS):
        run(ORACLE, root, "task", "create", f"T{k}", "-d", "x" * 2000, "-q")


def copy_of(pristine):
    root = tempfile.mkdtemp(prefix="gsl", dir="/tmp")
    shutil.rmtree(root)
    subprocess.run(["rsync", "-a", "--exclude", "web.sock", pristine + "/", root + "/"], check=True)
    return root


def start(binary, root, *extra, preexec=None, stderr=subprocess.DEVNULL):
    # Rust leaves the reload socket behind on SIGTERM; each run starts without it.
    for stale in (f"{root}/home/.local/share/gest/web.sock", f"{root}/proj/.gest/web.sock"):
        if os.path.exists(stale):
            os.remove(stale)
    port = web_diff.free_port()
    p = web_diff.proc_guard.popen([binary, *extra, "serve", "--no-open", "--port", str(port)], cwd=f"{root}/proj",
                         env=web_diff.env_for(root), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=stderr, preexec_fn=preexec)
    for _ in range(400):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            break
        except OSError:
            time.sleep(0.05)
    return p, port


def stop(p):
    if p.poll() is None:
        p.send_signal(signal.SIGTERM)
    try:
        p.wait(timeout=20)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()


def note_post(port, root, body):
    c = sqlite3.connect(f"{root}/proj/.gest/gest.db")
    tid = c.execute("select id from tasks order by title limit 1").fetchone()[0]
    c.close()
    cookie, token = web_diff.tokens(port)

    def post(text):
        form = b"_csrf=" + token + b"&body=" + text.encode()
        return (f"POST /tasks/{tid}/notes HTTP/1.1\r\nhost: x\r\nconnection: close\r\ncookie: gest_csrf=".encode() + cookie +
                b"\r\ncontent-type: application/x-www-form-urlencoded\r\ncontent-length: " + str(len(form)).encode() +
                b"\r\n\r\n" + form)
    return post


def writers_loop(port, post, n, stop_flag, label):
    def writer(w):
        k = 0
        while not stop_flag[0]:
            try:
                s = socket.create_connection(("127.0.0.1", port), timeout=60)
                s.sendall(post(f"{label}{w}x{k}"))
                while s.recv(65536):
                    pass
                s.close()
            except OSError:
                pass
            k += 1
    ts = [threading.Thread(target=writer, args=(w,)) for w in range(n)]
    for t in ts:
        t.start()
    return ts


# `abort`: the clients that keep the web write lock busy, and the victims.
ABORT_WRITERS = 12
ABORT_VICTIMS = 60
ABORT_ROUNDS = 3


def abort_once(binary, pristine):
    root = copy_of(pristine)
    try:
        p, port = start(binary, root)
        try:
            post = note_post(port, root, "")
            flag = [False]
            ts = writers_loop(port, post, ABORT_WRITERS, flag, "w")
            time.sleep(1.0)
            for j in range(ABORT_VICTIMS):
                s = socket.create_connection(("127.0.0.1", port))
                s.sendall(post(f"victim{j}"))
                time.sleep(0.03)
                s.close()
            time.sleep(0.5)
            flag[0] = True
            for t in ts:
                t.join()
            time.sleep(2.0)
        finally:
            stop(p)
        c = sqlite3.connect(f"{root}/proj/.gest/gest.db")
        victims = c.execute("select count(*) from notes where body like 'victim%'").fetchone()[0]
        writes = c.execute("select count(*) from notes where body like 'w%'").fetchone()[0]
        integrity = c.execute("pragma integrity_check").fetchone()[0]
        c.close()
        return victims, writes, integrity
    finally:
        shutil.rmtree(root, ignore_errors=True)


def check_abort(port_bin, pristine):
    saved = {"rust": 0, "blood": 0}
    ok = True
    for k in range(ABORT_ROUNDS):
        r = abort_once(ORACLE, pristine)
        b = abort_once(port_bin, pristine)
        print(f"abort {k}: rust victims={r[0]} writes={r[1]} {r[2]}; blood victims={b[0]} writes={b[1]} {b[2]}")
        saved["rust"] += r[0]
        saved["blood"] += b[0]
        ok = ok and r[1] > 0 and b[1] > 0 and b[2] == "ok"
    # The totals of the rounds, not each count: see the module's docstring.
    return ok and saved["blood"] <= 2 * saved["rust"] + 2


def hol_once(binary, pristine):
    root = copy_of(pristine)
    try:
        p, port = start(binary, root)
        try:
            post = note_post(port, root, "")
            flag = [False]
            ts = writers_loop(port, post, 12, flag, "h")
            time.sleep(1.5)
            lat = []
            for _ in range(8):
                t0 = time.time()
                s = socket.create_connection(("127.0.0.1", port), timeout=120)
                s.sendall(b"GET /static/forms.js HTTP/1.1\r\nhost: x\r\nconnection: close\r\n\r\n")
                while s.recv(65536):
                    pass
                s.close()
                lat.append(time.time() - t0)
                time.sleep(0.1)
            flag[0] = True
            for t in ts:
                t.join()
        finally:
            stop(p)
        return statistics.median(lat)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def check_hol(port_bin, pristine):
    best = None
    for _ in range(3):
        r = hol_once(ORACLE, pristine)
        b = hol_once(port_bin, pristine)
        print(f"hol: read median rust={r:.4f}s blood={b:.4f}s")
        if b <= 5 * r + 0.05:
            return True
        best = b if best is None else min(best, b)
    return False


def emfile_once(binary, root):
    err_path = f"{root}/emfile.err"
    with open(err_path, "wb") as err:
        p, port = start(binary, root, preexec=lambda: resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64)), stderr=err)
        socks = []
        try:
            for _ in range(80):
                s = socket.create_connection(("127.0.0.1", port), timeout=2)
                s.sendall(b"GET / HTTP/1.1\r\nx: ")
                socks.append(s)
            time.sleep(2.5)
            states = {}
            for s in socks[64:]:
                s.settimeout(0.3)
                try:
                    d = s.recv(10)
                    k = "closed" if not d else "answered"
                except socket.timeout:
                    k = "pending"
                except ConnectionResetError:
                    k = "reset"
                states[k] = states.get(k, 0) + 1
        finally:
            for s in socks:
                s.close()
            time.sleep(0.3)
            stop(p)
    lines = open(err_path).read().splitlines()
    return states, sorted(set(lines)), len(lines)


def fresh(fn, binary):
    """`fn(binary, root)` in a fresh sandbox made by web_diff's `setup` (a global-mode project,
    whose recorded root is the sandbox's own path, so it cannot be copied)."""
    root = tempfile.mkdtemp(prefix="gsg", dir="/tmp")
    try:
        web_diff.setup(root)
        return fn(binary, root)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def check_emfile(port_bin):
    r = fresh(emfile_once, ORACLE)
    b = fresh(emfile_once, port_bin)
    print(f"emfile: rust {r[0]} {r[1]} x{r[2]}; blood {b[0]} {b[1]} x{b[2]}")
    want = ["ERROR accept error: Too many open files (os error 24)"]
    return r[1] == want and b[1] == want and b[0] == r[0] and b[2] >= 1


def trace_once(binary, root):
    sock_path = f"{root}/home/.local/share/gest/web.sock"
    err_path = f"{root}/trace.err"
    with open(err_path, "wb") as err:
        p, port = start(binary, root, "-vvv", stderr=err)
        try:
            for _ in range(200):
                if os.path.exists(sock_path):
                    break
                time.sleep(0.05)
            time.sleep(0.3)
            s = socket.create_connection(("127.0.0.1", port))
            s.sendall(b"GET /static/forms.js HTTP/1.1\r\nhost: x\r\nconnection: close\r\n\r\n")
            while s.recv(65536):
                pass
            s.close()
            time.sleep(0.3)
            # Connections that end in an error: a bad header (400), a head cut short by the
            # client's close, and a head over the buffer limit (431).
            for data, read in [(b"GET / HTTP/1.1\r\nbad header\r\n\r\n", True), (b"GET / HTTP/1.1\r\nhost: x\r\n", False),
                               (b"GET / HTTP/1.1\r\nx-a: " + b"a" * 1000000 + b"\r\n\r\n", True)]:
                c = socket.create_connection(("127.0.0.1", port), timeout=5)
                try:
                    c.sendall(data)
                    while read and c.recv(65536):
                        pass
                except OSError:
                    pass
                c.close()
                time.sleep(0.3)
            e = socket.create_connection(("127.0.0.1", port))
            e.sendall(b"GET /events HTTP/1.1\r\nhost: x\r\n\r\n")
            time.sleep(0.3)
            u = socket.socket(socket.AF_UNIX)
            u.connect(sock_path)
            u.close()
            time.sleep(0.3)
            e.close()
            time.sleep(0.3)
        finally:
            stop(p)
    text = open(err_path).read()
    text = text.replace(root, "<ROOT>").replace(os.path.realpath(root), "<ROOT>")
    text = re.sub(r"Token\(\d+\)", "Token(N)", text)
    text = re.sub(r"127\.0\.0\.1:\d+", "127.0.0.1:P", text)
    text = re.sub(r" \d+(\.\d)?m?s\n", " <MS>\n", text)
    return text.splitlines()


def check_trace(port_bin):
    r = fresh(trace_once, ORACLE)
    b = fresh(trace_once, port_bin)
    same = r == b
    kinds = sum(1 for line in r if "event source" in line or "accepted" in line or "failed to serve" in line)
    print(f"trace: {len(r)} lines, {kinds} mio/axum lines, {'same' if same else 'differ'}")
    if not same:
        import difflib
        for line in difflib.unified_diff(r, b, "rust", "blood", lineterm="", n=1):
            print(line)
    return same and kinds >= 8


CHECKS = ["abort", "hol", "emfile", "trace"]


def main(argv):
    if len(argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    port_bin = os.path.abspath(argv[1])
    names = argv[2:] or CHECKS
    for n in names:
        if n not in CHECKS:
            print(f"unknown check {n}", file=sys.stderr)
            return 2
    failed = []
    local = None
    try:
        for name in names:
            if name in ("abort", "hol") and local is None:
                local = tempfile.mkdtemp(prefix="gsp", dir="/tmp")
                make_local(local)
            ok = {"abort": lambda: check_abort(port_bin, local), "hol": lambda: check_hol(port_bin, local),
                  "emfile": lambda: check_emfile(port_bin), "trace": lambda: check_trace(port_bin)}[name]()
            if not ok:
                failed.append(name)
    finally:
        if local:
            shutil.rmtree(local, ignore_errors=True)
    print(f"web_serve_load: {len(names)} checks, {len(failed)} failed {' '.join(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
