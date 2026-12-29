#!/usr/bin/env python3
"""Load test of `gest serve`: the Rust oracle against the Blood port at 20,000 tasks.

    web_perf.py PORT_BINARY [TASKS]

Makes a sandbox in a new temporary directory (web_diff.setup), adds TASKS tasks (20,000 by
default) straight into its database, then starts each server in turn and times two loads, best
of three runs each: one `GET` at a time, and 50 clients at once. It prints one line per load and
path with both times and the ratio port/oracle, and last `max_parallel_ratio R`. Both servers
must answer every request with 200 and the same body length. Exits 1 when one does not.
"""
import os, random, socket, sqlite3, subprocess, sys, tempfile, threading, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import web_diff

PATHS = ["/_dashboard", "/api/search?q=alpha"]
CLIENTS = 50


def seed(root, n):
    db = sqlite3.connect(f"{root}/home/.local/share/gest/gest.db")
    pid = db.execute("SELECT id FROM projects").fetchone()[0]
    rnd = random.Random(7)
    letters = "klmnopqrstuvwxyz"
    rows = []
    for i in range(n):
        tid = "".join(rnd.choice(letters) for _ in range(32))
        status = ["open", "in-progress", "done", "cancelled"][i % 4]
        stamp = f"2026-01-01T00:00:{i % 60:02d}.{i:06d}+00:00"
        rows.append((tid, pid, f"task {i} alpha" if i % 3 == 0 else f"task {i}", status, "", "{}", stamp, stamp))
    db.executemany("INSERT INTO tasks (id, project_id, title, status, description, metadata, created_at, updated_at) "
                   "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
    db.commit()
    db.close()


def start(binary, root):
    port = web_diff.free_port()
    log = open(f"{root}/{os.path.basename(binary)}.err", "wb")
    p = web_diff.proc_guard.popen([binary, "serve", "--no-open", "--port", str(port)], cwd=f"{root}/proj",
                         env=web_diff.env_for(root), stdin=subprocess.DEVNULL, stdout=log, stderr=log)
    for _ in range(800):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            return p, port
        except OSError:
            if p.poll() is not None:
                sys.exit(f"{binary} exited {p.returncode}")
            time.sleep(0.025)
    p.kill()
    sys.exit(f"{binary} did not start")


def stop(p):
    p.terminate()
    try:
        p.wait(timeout=10)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()


def get(port, path):
    raw = web_diff.exchange(port, f"GET {path} HTTP/1.1\r\nhost: x\r\nconnection: close\r\n\r\n".encode(), wait=120)
    ok = raw.startswith(b"HTTP/1.1 200 ")
    return ok, len(raw)


def timed(port, path, clients):
    best, seen = 1e9, set()
    for _ in range(3):
        results = []
        threads = [threading.Thread(target=lambda: results.append(get(port, path))) for _ in range(clients)]
        t = time.time()
        for th in threads:
            th.start()
        for th in threads:
            th.join()
        best = min(best, time.time() - t)
        seen.update(results)
    return best, seen


def main():
    binary = os.path.abspath(sys.argv[1])
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 20000
    with tempfile.TemporaryDirectory(prefix="gwperf", dir="/tmp") as root:
        web_diff.setup(root)
        seed(root, n)
        times = {}
        for name, b in [("oracle", os.path.abspath(web_diff.ORACLE)), ("port", binary)]:
            p, port = start(b, root)
            try:
                for path in PATHS:
                    for clients in (1, CLIENTS):
                        times[(name, path, clients)] = timed(port, path, clients)
            finally:
                stop(p)
        bad, worst = False, 0.0
        for path in PATHS:
            for clients in (1, CLIENTS):
                (o, os_), (q, qs) = times[("oracle", path, clients)], times[("port", path, clients)]
                if len(os_) != 1 or os_ != qs or not next(iter(os_))[0]:
                    bad = True
                ratio = q / o
                if clients > 1:
                    worst = max(worst, ratio)
                print(f"{path} clients={clients}: oracle {o:.2f}s port {q:.2f}s ratio {ratio:.1f}x answers {sorted(os_)} / {sorted(qs)}")
        print(f"max_parallel_ratio {worst:.2f}")
        sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
