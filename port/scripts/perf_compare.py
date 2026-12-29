#!/usr/bin/env python3
"""Performance comparison of two gest binaries (the Rust reference and the Blood port) on the same data.

    python3 port/scripts/perf_compare.py REF_BIN NEW_BIN --out DIR [options]

Example (the full run, about one hour on an M1; most of it is Rust at 50,000 tasks):

    python3 port/scripts/perf_compare.py oracle/gest-rust ./grest --out /tmp/perf

Writes DIR/perf.md (Markdown tables) and DIR/perf.json (every raw time). Runs unchanged on macOS
and Linux with python3 3.8+ and its standard library. Uses `hyperfine` (with -N) for fixed-argument
CLI workloads when it is on PATH, else an internal timer; writes whose arguments change per run
always use the internal timer. Every run gets a sandbox: HOME, XDG_*, TMPDIR in the work dir,
proxies at a closed port, cwd in the sandbox's project dir. REF_BIN (the first binary) builds the
data sets; each binary then runs on a fresh copy of the same files at the same path.

Fairness: every workload runs in ROUNDS rounds; each round runs both binaries, the order flips
from round to round, write workloads restore the store before each block. Noise is the
round-to-round change of one binary's median; a gap smaller than the noise (or 5%) is "same".
Peak RSS and CPU (user+sys) come from wait4() rusage, the source /usr/bin/time reads.

Options: --only GROUPS (startup,write,read,local,web,build; default all but build),
--sizes 100,5000,50000, --runs 20, --rounds 2, --web-seconds 3, --names ref,new, --work DIR,
--keep (keep the work dir), --no-hyperfine. A workload whose first run takes over 2 s gets 6 runs. --port-src DIR --rust-src DIR (with `build` in --only: clean and
one-file-edit build times; each source tree is copied first and never written).
"""
import argparse, hashlib, json, os, platform, random, re, shlex, shutil, signal, socket, sqlite3
import statistics, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import proc_guard  # noqa: E402  (kills every server this script starts, on any exit)

WORDS = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel"]
STATUSES = ["open", "open", "inprogress", "done", "cancelled"]
LETTERS = "klmnopqrstuvwxyz"
IS_MAC = sys.platform == "darwin"


# ---------------------------------------------------------------- sandbox
class Box:
    """A sandbox root: ROOT/home, ROOT/proj (cwd), ROOT/tmp."""

    def __init__(self, root):
        self.root = root
        self.proj = f"{root}/proj"

    def env(self):
        r = self.root
        return {
            "PATH": "/usr/bin:/bin", "HOME": f"{r}/home", "USER": "probe", "LANG": "C.UTF-8", "TZ": "UTC",
            "TERM": "dumb", "NO_COLOR": "1", "EDITOR": "false", "VISUAL": "false",
            "GIT_CONFIG_GLOBAL": f"{r}/home/.gitconfig", "GIT_CONFIG_NOSYSTEM": "1",
            "XDG_CONFIG_HOME": f"{r}/home/.config", "XDG_DATA_HOME": f"{r}/home/.local/share",
            "XDG_STATE_HOME": f"{r}/home/.local/state", "XDG_CACHE_HOME": f"{r}/home/.cache", "TMPDIR": f"{r}/tmp",
            "HTTPS_PROXY": "http://127.0.0.1:9", "HTTP_PROXY": "http://127.0.0.1:9", "ALL_PROXY": "http://127.0.0.1:9",
            "https_proxy": "http://127.0.0.1:9", "http_proxy": "http://127.0.0.1:9", "all_proxy": "http://127.0.0.1:9",
            "NO_PROXY": "", "no_proxy": "",
        }

    def make(self):
        for d in ["home/.local/share", "home/.local/state", "home/.config", "home/.cache", "proj", "tmp"]:
            os.makedirs(f"{self.root}/{d}", exist_ok=True)
        with open(f"{self.root}/home/.gitconfig", "w") as f:
            f.write("[user]\n\tname = Perf Tester\n\temail = perf@example.com\n")

    def db(self):
        local = f"{self.proj}/.gest/gest.db"
        return local if os.path.exists(local) else f"{self.root}/home/.local/share/gest/gest.db"

    def run(self, binary, args, stdin=None, check=True, timeout=1800):
        r = subprocess.run([binary, *args], cwd=self.proj, env=self.env(), input=stdin,
                           stdin=None if stdin is not None else subprocess.DEVNULL, capture_output=True, timeout=timeout)
        if check and r.returncode != 0:
            raise SystemExit(f"{binary} {' '.join(args)} exited {r.returncode}: {r.stderr.decode(errors='replace')[:500]}")
        return r.stdout.decode(errors="replace").strip()


def copy_tree(src, dst):
    if os.path.exists(dst):
        shutil.rmtree(dst)
    shutil.copytree(src, dst, symlinks=True, ignore=shutil.ignore_patterns("web.sock"))


# ---------------------------------------------------------------- data sets
def rid(rnd):
    return "".join(rnd.choice(LETTERS) for _ in range(32))


def markdown_100k():
    parts, i = [], 0
    while sum(len(p) for p in parts) < 100_000:
        parts.append(f"## Section {i}\n\nSome *emphasis*, **strong** text, `code`, a [link](https://example.com/{i}) "
                     f"and a list:\n\n- item one {i}\n- item two\n  - nested\n\n| a | b |\n|---|---|\n| {i} | x |\n\n"
                     f"```rust\nfn f{i}() -> u32 {{ {i} }}\n```\n\n> quote {i}\n\n")
        i += 1
    return "# Big spec\n\n" + "".join(parts)


def build_dataset(binary, box, n, notes_per_task, heavy_notes, local):
    """Make a project with n tasks (tags, statuses, priorities), an iteration with phases and
    blocking links, an artifact with a 100 KB Markdown body, notes on every task (SQL copies of a
    note the binary wrote, global mode only) and one task with heavy_notes notes. Returns ids."""
    box.make()
    box.run(binary, ["init", "--local"] if local else ["init"])
    it = box.run(binary, ["iteration", "create", "Sprint alpha", "-d", "bench iteration", "-q"])
    md = f"{box.root}/tmp/spec.md"
    with open(md, "w") as f:
        f.write(markdown_100k())
    art = box.run(binary, ["artifact", "create", "Big spec", "-s", md, "-q"])
    rnd = random.Random(42)
    lines = []
    for i in range(n):
        rec = {"title": f"Task {i} {WORDS[i % len(WORDS)]} {WORDS[(i // 8) % len(WORDS)]}",
               "description": f"Description of task {i}. " + " ".join(rnd.choice(WORDS) for _ in range(30)),
               "priority": i % 5, "status": STATUSES[i % len(STATUSES)], "tags": [f"area-{i % 20}", f"kind-{i % 7}"]}
        if i < min(n, 60):
            rec["iteration"] = it
            rec["phase"] = 1 + i % 5
            rec["status"] = "open"
        lines.append(json.dumps(rec))
    for k in range(0, n, 10000):
        box.run(binary, ["task", "create", "--batch"], stdin=("\n".join(lines[k:k + 10000]) + "\n").encode())
    con = sqlite3.connect(box.db())
    ids = [r[0] for r in con.execute("SELECT id FROM tasks ORDER BY created_at, rowid")]
    con.close()
    # Blocking links inside the iteration, for `iteration graph` and the board.
    for j in range(1, min(n, 60), 3):
        box.run(binary, ["task", "block", ids[j - 1], ids[j], "-q"])
    heavy = ids[1]
    box.run(binary, ["task", "note", "add", heavy, "-b", "first note with *markdown*", "-q"])
    if local:
        for i in range(min(n, 50)):
            box.run(binary, ["task", "note", "add", ids[i], "-b", f"note on task {i}", "-q"])
    else:
        con = sqlite3.connect(box.db())
        tmpl = con.execute("SELECT entity_type, author_id, created_at FROM notes LIMIT 1").fetchone()
        rows, base = [], 1_700_000_000
        for i, tid in enumerate(ids):
            cnt = heavy_notes if tid == heavy else notes_per_task
            for k in range(cnt):
                t = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(base + i * 10 + k)) + f".{k % 1000000:06d}+00:00"
                rows.append((rid(rnd), tid, tmpl[0], tmpl[1], f"Note {k} on task {i}: " + " ".join(rnd.choice(WORDS) for _ in range(20)), t, t))
        con.executemany("INSERT INTO notes (id, entity_id, entity_type, author_id, body, created_at, updated_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
        con.commit()
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        con.close()
    return {"tasks": ids, "iteration": it, "artifact": art, "heavy": heavy, "show": ids[min(5, n - 1)]}


# ---------------------------------------------------------------- timing
def stats(xs):
    xs = sorted(xs)
    return {"n": len(xs), "median": statistics.median(xs), "mean": statistics.fmean(xs) if hasattr(statistics, "fmean") else sum(xs) / len(xs),
            "min": xs[0], "max": xs[-1], "stddev": statistics.stdev(xs) if len(xs) > 1 else 0.0}


def pct(xs, p):
    xs = sorted(xs)
    if not xs:
        return float("nan")
    k = (len(xs) - 1) * p
    lo = int(k)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def timed_run(argv, env, cwd, stdin=None):
    """One run: wall seconds, cpu seconds (user+sys), peak RSS bytes, exit code."""
    t0 = time.perf_counter()
    p = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if stdin is not None:
        try:
            p.stdin.write(stdin)
        except BrokenPipeError:
            pass
        p.stdin.close()
    _, status, ru = os.wait4(p.pid, 0)
    wall = time.perf_counter() - t0
    p.returncode = os.waitstatus_to_exitcode(status) if hasattr(os, "waitstatus_to_exitcode") else (status >> 8)
    rss = ru.ru_maxrss if IS_MAC else ru.ru_maxrss * 1024
    return wall, ru.ru_utime + ru.ru_stime, rss, p.returncode


def hyperfine_ok():
    hf = shutil.which("hyperfine")
    if not hf:
        return None
    try:
        out = subprocess.run([hf, "--help"], capture_output=True, timeout=10).stdout.decode()
    except Exception:
        return None
    if "--export-json" not in out:
        return None
    # hyperfine >= 1.13 has -N (no shell); older ones run through sh and subtract its start-up time.
    return (hf, ["-N"] if re.search(r"^\s*-N\b", out, re.M) else ["--shell", "/bin/sh"])


HYPERFINE = None


def hyperfine_block(argv_list, env, cwd, runs, warmup):
    """hyperfine over the commands in order; list of times (s) per command, or None on failure."""
    fd, js = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    cmd = [HYPERFINE[0], *HYPERFINE[1], "--style", "none", "--warmup", str(warmup), "--runs", str(runs), "--export-json", js]
    cmd += [" ".join(shlex.quote(a) for a in argv) for argv in argv_list]
    r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True)
    try:
        if r.returncode != 0:
            return None
        with open(js) as f:
            res = json.load(f)["results"]
        return [x["times"] for x in res]
    finally:
        os.remove(js)


class Bench:
    def __init__(self, bins, names, rounds, runs, warmup):
        self.bins, self.names, self.rounds, self.runs, self.warmup = bins, names, rounds, runs, warmup
        self.results = []

    def cli(self, group, name, box, argv_fn, restore=None, runs=None, warmup=None, stdin=None, fixed=True, per_op=False,
            restore_each=False):
        """argv_fn(binary, k) -> args. fixed: the args do not depend on k (hyperfine may run it)."""
        runs = runs or self.runs
        warmup = self.warmup if warmup is None else warmup
        per_round = max(1, runs // self.rounds)
        env, cwd = box.env(), box.proj
        # Check that both binaries succeed on it first.
        slowest = 0.0
        for b in self.bins:
            if restore:
                restore()
            w, c, m, rc = timed_run([b, *argv_fn(b, 0)], env, cwd, stdin)
            slowest = max(slowest, w)
            if rc != 0:
                print(f"  ! {name}: {b} exits {rc}; skipped", flush=True)
                self.results.append({"group": group, "name": name, "error": f"{os.path.basename(b)} exit {rc}"})
                return
        # A workload whose run takes over 2 s gets 6 runs and 1 warmup per binary (the time stays bounded).
        if slowest > 2.0 and not per_op:
            runs, warmup = min(runs, 3 * self.rounds), min(warmup, 1)
            per_round = max(1, runs // self.rounds)
        rec = {"group": group, "name": name, "engine": None, "bins": {n: {"rounds": [], "cpu": [], "rss": [], "fails": 0} for n in self.names}}
        use_hf = HYPERFINE and fixed and stdin is None
        k = 1
        for r in range(self.rounds):
            order = list(range(len(self.bins))) if r % 2 == 0 else list(reversed(range(len(self.bins))))
            for i in order:
                b, n = self.bins[i], self.names[i]
                if restore:
                    restore()
                times = None
                if use_hf:
                    got = hyperfine_block([[b, *argv_fn(b, 0)]], env, cwd, per_round, warmup)
                    times = got[0] if got else None
                    if times is not None:
                        rec["engine"] = "hyperfine"
                        # rusage from a few internal runs
                        for _ in range(1 if slowest > 2.0 else 3):
                            _, c, m, _ = timed_run([b, *argv_fn(b, 0)], env, cwd)
                            rec["bins"][n]["cpu"].append(c)
                            rec["bins"][n]["rss"].append(m)
                if times is None:
                    rec["engine"] = rec["engine"] or "internal"
                    for _ in range(warmup):
                        timed_run([b, *argv_fn(b, k)], env, cwd, stdin)
                        k += 1
                    times = []
                    for _ in range(per_round):
                        if restore_each:
                            restore()
                        w, c, m, rc = timed_run([b, *argv_fn(b, k)], env, cwd, stdin)
                        k += 1
                        if rc != 0:
                            rec["bins"][n]["fails"] += 1
                        times.append(w)
                        rec["bins"][n]["cpu"].append(c)
                        rec["bins"][n]["rss"].append(m)
                rec["bins"][n]["rounds"].append(times)
        rec["per_op"] = per_op
        self.results.append(finish(rec, self.names))
        show(rec, self.names)


def finish(rec, names):
    for n in names:
        d = rec["bins"][n]
        allt = [t for r in d["rounds"] for t in r]
        d["stats"] = stats(allt)
        meds = [statistics.median(r) for r in d["rounds"] if r]
        d["noise"] = (max(meds) - min(meds)) / statistics.median(allt) if len(meds) > 1 else 0.0
        d["cpu_mean"] = statistics.fmean(d["cpu"]) if d["cpu"] else None
        d["rss_max"] = max(d["rss"]) if d["rss"] else None
    a, b = rec["bins"][names[0]], rec["bins"][names[1]]
    rec["ratio"] = b["stats"]["median"] / a["stats"]["median"]
    rec["noise"] = max(a["noise"], b["noise"])
    rec["verdict"] = verdict(rec["ratio"], rec["noise"], names)
    return rec


def verdict(ratio, noise, names):
    band = max(noise, 0.05)
    if ratio > 1 + band:
        return f"{names[1]} slower x{ratio:.2f}"
    if ratio < 1 / (1 + band):
        return f"{names[1]} faster x{1 / ratio:.2f}"
    return "same (within noise)"


def show(rec, names):
    a, b = rec["bins"][names[0]]["stats"], rec["bins"][names[1]]["stats"]
    print(f"  {rec['group']:8} {rec['name']:42} {names[0]} {a['median'] * 1e3:9.2f} ms  {names[1]} {b['median'] * 1e3:9.2f} ms  "
          f"x{rec['ratio']:.2f} noise {rec['noise'] * 100:.0f}%", flush=True)


# ---------------------------------------------------------------- web
def free_port():
    rng = random.SystemRandom()
    for _ in range(200):
        port = rng.randrange(20000, 32768)
        s = socket.socket()
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            continue
        finally:
            s.close()
        return port
    raise SystemExit("no free port")


def http(port, raw, timeout=120):
    """Send raw request bytes on a new connection (connection: close); return (status, body length)."""
    s = socket.create_connection(("127.0.0.1", port), timeout=timeout)
    try:
        s.sendall(raw)
        buf = bytearray()
        while True:
            c = s.recv(262144)
            if not c:
                break
            buf += c
    finally:
        s.close()
    m = re.match(rb"HTTP/1\.[01] (\d+)", bytes(buf[:20]))
    return (int(m.group(1)) if m else 0), len(buf), bytes(buf)


def get(path):
    return f"GET {path} HTTP/1.1\r\nhost: 127.0.0.1\r\nconnection: close\r\n\r\n".encode()


def csrf(port):
    _, _, page = http(port, get("/"))
    m = re.search(rb"set-cookie: gest_csrf=([^;\r]*)", page, re.I)
    t = re.search(rb'<meta name="csrf-token" content="([^"]*)"', page)
    return (m.group(1) if m else b""), (t.group(1) if t else b"")


def post_note(task, cookie, token, k):
    form = b"_csrf=" + token + b"&body=bench+note+" + str(k).encode()
    return (f"POST /tasks/{task}/notes HTTP/1.1\r\nhost: 127.0.0.1\r\nconnection: close\r\ncookie: gest_csrf=".encode() + cookie +
            b"\r\ncontent-type: application/x-www-form-urlencoded\r\ncontent-length: " + str(len(form)).encode() + b"\r\n\r\n" + form)


def start_server(binary, box):
    for stale in (f"{box.root}/home/.local/share/gest/web.sock", f"{box.proj}/.gest/web.sock"):
        if os.path.exists(stale):
            os.remove(stale)
    port = free_port()
    t0 = time.perf_counter()
    p = proc_guard.popen([binary, "serve", "--no-open", "--port", str(port)], cwd=box.proj, env=box.env(),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    while time.perf_counter() - t0 < 120:
        if p.poll() is not None:
            raise SystemExit(f"{binary} serve exited {p.returncode}")
        try:
            st, _, _ = http(port, get("/"), timeout=5)
            if st == 200:
                return p, port, time.perf_counter() - t0
        except OSError:
            pass
        time.sleep(0.002)
    proc_guard.stop(p)
    raise SystemExit(f"{binary} serve did not answer")


def rss_of(pid):
    try:
        out = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, timeout=5).stdout.decode().strip()
        return int(out) * 1024
    except Exception:
        return 0


def load_worker(args):
    """One client: requests in a loop for `secs` seconds (at least `least` of them)."""
    port, kind, payload, secs, least, seed = args
    lat, errs, k = [], 0, seed * 1_000_000
    cookie = token = b""
    if kind == "post":
        cookie, token = csrf(port)
    end = time.perf_counter() + secs
    while time.perf_counter() < end or len(lat) < least:
        raw = post_note(payload, cookie, token, k) if kind == "post" else payload
        k += 1
        t0 = time.perf_counter()
        try:
            st, _, _ = http(port, raw)
        except OSError:
            st = 0
        lat.append(time.perf_counter() - t0)
        if not (200 <= st < 400):
            errs += 1
    return lat, errs


def run_load(pool, port, kind, payload, conc, secs, pid):
    import threading
    peak = [rss_of(pid)]
    stop = [False]

    def sampler():
        while not stop[0]:
            peak[0] = max(peak[0], rss_of(pid))
            time.sleep(0.25)
    th = threading.Thread(target=sampler, daemon=True)
    th.start()
    t0 = time.perf_counter()
    if conc == 1:
        outs = [load_worker((port, kind, payload, secs, 20, 0))]
    else:
        outs = pool.map(load_worker, [(port, kind, payload, secs, 5, i + 1) for i in range(conc)])
    el = time.perf_counter() - t0
    stop[0] = True
    th.join()
    lat = [x for o in outs for x in o[0]]
    return {"lat": lat, "errors": sum(o[1] for o in outs), "seconds": el, "rps": len(lat) / el, "rss_peak": peak[0]}


def web_bench(bench, box, restore, pages, writes, secs, label):
    import multiprocessing as mp
    ctx = mp.get_context("spawn")
    names, bins = bench.names, bench.bins
    out = {"label": label, "start": {n: [] for n in names}, "loads": {}}
    with ctx.Pool(16) as pool:
        # Time to first 200 on GET /, alternating, 10 each.
        for r in range(10):
            for i in (range(len(bins)) if r % 2 == 0 else reversed(range(len(bins)))):
                p, port, t = start_server(bins[i], box)
                proc_guard.stop(p)
                out["start"][names[i]].append(t)
        for r in range(bench.rounds):
            for i in (range(len(bins)) if r % 2 == 0 else reversed(range(len(bins)))):
                n = names[i]
                restore()
                p, port, _ = start_server(bins[i], box)
                try:
                    for pname, path in pages:
                        for _ in range(5):
                            http(port, get(path))
                        for conc in (1, 16):
                            res = run_load(pool, port, "get", get(path), conc, secs, p.pid)
                            out["loads"].setdefault(f"{pname}|{conc}", {}).setdefault(n, []).append(res)
                            print(f"  web {label} {pname:24} c{conc:<2} {n:6} p50 {pct(res['lat'], .5) * 1e3:8.2f} ms "
                                  f"{res['rps']:8.1f} rps err {res['errors']}", flush=True)
                    for pname, task in writes:
                        for conc in (1, 16):
                            res = run_load(pool, port, "post", task, conc, secs, p.pid)
                            out["loads"].setdefault(f"{pname}|{conc}", {}).setdefault(n, []).append(res)
                            print(f"  web {label} {pname:24} c{conc:<2} {n:6} p50 {pct(res['lat'], .5) * 1e3:8.2f} ms "
                                  f"{res['rps']:8.1f} rps err {res['errors']}", flush=True)
                finally:
                    proc_guard.stop(p)
    # Summaries
    summ = {"label": label, "start": {n: stats(v) for n, v in out["start"].items()}, "rows": []}
    for key, per in out["loads"].items():
        pname, conc = key.split("|")
        row = {"page": pname, "conc": int(conc)}
        for n in names:
            runs = per.get(n, [])
            lat = [x for r in runs for x in r["lat"]]
            p50s = [pct(r["lat"], .5) for r in runs]
            row[n] = {"p50": pct(lat, .5), "p95": pct(lat, .95), "p99": pct(lat, .99), "rps": statistics.fmean([r["rps"] for r in runs]),
                      "errors": sum(r["errors"] for r in runs), "requests": len(lat), "rss_peak": max(r["rss_peak"] for r in runs),
                      "noise": (max(p50s) - min(p50s)) / statistics.median(p50s) if len(p50s) > 1 and statistics.median(p50s) else 0.0}
        row["ratio"] = row[names[1]]["p50"] / row[names[0]]["p50"]
        row["noise"] = max(row[n]["noise"] for n in names)
        row["verdict"] = verdict(row["ratio"], row["noise"], names)
        summ["rows"].append(row)
    summ["raw"] = {k: {n: [r["lat"] for r in v] for n, v in per.items()} for k, per in out["loads"].items()}
    summ["raw_start"] = out["start"]
    return summ


# ---------------------------------------------------------------- build times
def build_times(port_src, rust_src, work):
    res = {}
    if port_src and shutil.which("blood"):
        d = f"{work}/build-port"
        shutil.rmtree(d, ignore_errors=True)
        shutil.copytree(port_src, d, symlinks=True,
                        ignore=shutil.ignore_patterns(".git", ".blood", "oracle", "spike", "tests", "gest", "grest", "target"))
        env = dict(os.environ, BLOOD_OBJ_CACHE="0")
        t0 = time.perf_counter()
        r = subprocess.run(["blood", "build", "-o", f"{work}/build-port.out"], cwd=d, env=env, capture_output=True)
        clean = time.perf_counter() - t0
        res["port_clean_s"] = clean if r.returncode == 0 else None
        res["port_clean_note"] = "blood build (default: release, opt 3, no LTO), BLOOD_OBJ_CACHE=0, no .blood dir"
        with open(f"{d}/cli.blood", "a") as f:
            f.write("\n// perf_compare incremental edit\n")
        t0 = time.perf_counter()
        r = subprocess.run(["blood", "build", "-o", f"{work}/build-port.out"], cwd=d, capture_output=True)
        res["port_incr_s"] = time.perf_counter() - t0 if r.returncode == 0 else None
        res["port_incr_note"] = "comment appended to cli.blood, object cache on"
        shutil.rmtree(d, ignore_errors=True)
    if rust_src and shutil.which("cargo"):
        d = f"{work}/build-rust"
        shutil.rmtree(d, ignore_errors=True)
        shutil.copytree(rust_src, d, symlinks=True, ignore=shutil.ignore_patterns(".git", "target"))
        env = dict(os.environ, CARGO_TARGET_DIR=f"{d}/target")
        t0 = time.perf_counter()
        r = subprocess.run(["cargo", "build", "--release", "--offline"], cwd=d, env=env, capture_output=True)
        res["rust_clean_s"] = time.perf_counter() - t0 if r.returncode == 0 else None
        res["rust_clean_note"] = "cargo build --release --offline, fresh target dir (all dependencies compiled)"
        if r.returncode != 0:
            res["rust_error"] = r.stderr.decode(errors="replace")[-800:]
        else:
            with open(f"{d}/src/main.rs", "a") as f:
                f.write("\n// perf_compare incremental edit\n")
            t0 = time.perf_counter()
            r = subprocess.run(["cargo", "build", "--release", "--offline"], cwd=d, env=env, capture_output=True)
            res["rust_incr_s"] = time.perf_counter() - t0 if r.returncode == 0 else None
            res["rust_incr_note"] = "comment appended to src/main.rs"
        shutil.rmtree(d, ignore_errors=True)
    return res


# ---------------------------------------------------------------- machine
def machine():
    m = {"platform": platform.platform(), "python": platform.python_version(), "cpus": os.cpu_count()}
    try:
        if IS_MAC:
            q = lambda k: subprocess.run(["sysctl", "-n", k], capture_output=True).stdout.decode().strip()
            m["cpu"] = q("machdep.cpu.brand_string")
            m["mem_gb"] = round(int(q("hw.memsize")) / 2**30, 1)
            m["perf_cores"], m["eff_cores"] = q("hw.perflevel0.physicalcpu"), q("hw.perflevel1.physicalcpu")
            m["os"] = "macOS " + subprocess.run(["sw_vers", "-productVersion"], capture_output=True).stdout.decode().strip()
        else:
            with open("/proc/cpuinfo") as f:
                mm = re.search(r"model name\s*:\s*(.*)", f.read())
            m["cpu"] = mm.group(1) if mm else platform.machine()
            with open("/proc/meminfo") as f:
                m["mem_gb"] = round(int(re.search(r"MemTotal:\s*(\d+)", f.read()).group(1)) / 2**20, 1)
            m["os"] = platform.platform()
    except Exception as e:
        m["error"] = str(e)
    m["loadavg_start"] = os.getloadavg()
    return m


def binfo(b, box):
    with open(b, "rb") as f:
        h = hashlib.sha256(f.read()).hexdigest()[:16]
    return {"path": b, "size": os.path.getsize(b), "sha256": h, "version": box.run(b, ["--version"], check=False)}


# ---------------------------------------------------------------- report
def ms(x):
    return "-" if x is None else (f"{x * 1e3:.1f}" if x >= 0.01 else f"{x * 1e3:.2f}")


def mb(x):
    return "-" if not x else f"{x / 2**20:.1f}"


def report(data, names):
    a, b = names
    L = [f"# gest performance: {a} vs {b}", ""]
    m = data["machine"]
    L.append(f"Machine: {m.get('cpu')}, {m.get('cpus')} logical CPUs"
             + (f" ({m.get('perf_cores')} performance + {m.get('eff_cores')} efficiency)" if m.get("perf_cores") else "")
             + f", {m.get('mem_gb')} GB, {m.get('os')}. Load average at start {m['loadavg_start'][0]:.1f}, at end {m.get('loadavg_end', [0])[0]:.1f}.")
    L.append("")
    L.append("| binary | version | size MB | sha256 |")
    L.append("|---|---|---|---|")
    for n in names:
        i = data["binaries"][n]
        L.append(f"| {n} `{i['path']}` | {i['version']} | {i['size'] / 2**20:.1f} | {i['sha256']} |")
    L.append("")
    L.append(f"Each row: {data['config']['runs']} runs per binary in {data['config']['rounds']} rounds with alternating order. "
             f"Times are wall-clock medians in ms. Ratio = {b}/{a} (above 1: {b} slower). Noise = largest round-to-round "
             f"change of one binary's median. A gap within max(noise, 5%) is 'same'. CPU = mean user+sys ms per run; RSS = peak MB.")
    L.append("")
    L.append(f"| group | workload | {a} median | {b} median | ratio | noise | verdict | {a} mean / min / sd | {b} mean / min / sd | {a} CPU | {b} CPU | {a} RSS | {b} RSS | engine |")
    L.append("|" + "---|" * 14)
    for r in data["cli"]:
        if "error" in r:
            L.append(f"| {r['group']} | {r['name']} | - | - | - | - | skipped: {r['error']} | | | | | | | |")
            continue
        sa, sb = r["bins"][a]["stats"], r["bins"][b]["stats"]
        L.append(f"| {r['group']} | {r['name']} | {ms(sa['median'])} | {ms(sb['median'])} | {r['ratio']:.2f} | {r['noise'] * 100:.0f}% | {r['verdict']} | "
                 f"{ms(sa['mean'])} / {ms(sa['min'])} / {ms(sa['stddev'])} | {ms(sb['mean'])} / {ms(sb['min'])} / {ms(sb['stddev'])} | "
                 f"{ms(r['bins'][a]['cpu_mean'])} | {ms(r['bins'][b]['cpu_mean'])} | {mb(r['bins'][a]['rss_max'])} | {mb(r['bins'][b]['rss_max'])} | {r['engine']} |")
    for w in data.get("web", []):
        L.append("")
        L.append(f"## Web server ({w['label']})")
        L.append("")
        sa, sb = w["start"][a], w["start"][b]
        L.append(f"Time to first 200 on `GET /` after start: {a} median {ms(sa['median'])} ms (min {ms(sa['min'])}), "
                 f"{b} median {ms(sb['median'])} ms (min {ms(sb['min'])}), {sa['n']} starts each.")
        L.append("")
        L.append(f"| page | clients | {a} p50 / p95 / p99 ms | {a} req/s | {b} p50 / p95 / p99 ms | {b} req/s | p50 ratio | noise | verdict | {a} RSS | {b} RSS | errors |")
        L.append("|" + "---|" * 12)
        for r in w["rows"]:
            x, y = r[a], r[b]
            L.append(f"| {r['page']} | {r['conc']} | {ms(x['p50'])} / {ms(x['p95'])} / {ms(x['p99'])} | {x['rps']:.0f} | "
                     f"{ms(y['p50'])} / {ms(y['p95'])} / {ms(y['p99'])} | {y['rps']:.0f} | {r['ratio']:.2f} | {r['noise'] * 100:.0f}% | {r['verdict']} | "
                     f"{mb(x['rss_peak'])} | {mb(y['rss_peak'])} | {x['errors']}/{y['errors']} |")
    if data.get("build"):
        L.append("")
        L.append("## Build times")
        L.append("")
        for k, v in data["build"].items():
            L.append(f"- {k}: {v if isinstance(v, str) else ('failed' if v is None else f'{v:.1f} s')}")
    L.append("")
    return "\n".join(L)


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ref")
    ap.add_argument("new")
    ap.add_argument("--out", required=True)
    ap.add_argument("--names", default="rust,port")
    ap.add_argument("--work", default=None)
    ap.add_argument("--only", default="startup,write,read,local,web")
    ap.add_argument("--sizes", default="100,5000,50000")
    ap.add_argument("--runs", type=int, default=20)
    ap.add_argument("--rounds", type=int, default=2)
    ap.add_argument("--warmup", type=int, default=3)
    ap.add_argument("--web-seconds", type=float, default=3.0)
    ap.add_argument("--loop", type=int, default=1000, help="task creates in the per-op loop")
    ap.add_argument("--port-src")
    ap.add_argument("--rust-src")
    ap.add_argument("--no-hyperfine", action="store_true")
    ap.add_argument("--keep", action="store_true")
    o = ap.parse_args()
    global HYPERFINE
    HYPERFINE = None if o.no_hyperfine else hyperfine_ok()
    bins = [os.path.abspath(o.ref), os.path.abspath(o.new)]
    names = o.names.split(",")
    only = set(o.only.split(","))
    sizes = [int(s) for s in o.sizes.split(",")]
    os.makedirs(o.out, exist_ok=True)
    work = tempfile.mkdtemp(prefix="gperf", dir=o.work or "/tmp")
    work = os.path.realpath(work)
    print(f"work dir {work}; hyperfine: {HYPERFINE[0] + ' ' + ' '.join(HYPERFINE[1]) if HYPERFINE else 'no (internal timer)'}", flush=True)
    bench = Bench(bins, names, o.rounds, o.runs, o.warmup)
    data = {"machine": machine(), "config": vars(o), "cli": bench.results, "web": []}
    try:
        tmpbox = Box(f"{work}/info")
        tmpbox.make()
        data["binaries"] = {n: binfo(b, tmpbox) for n, b in zip(names, bins)}
        pristine = f"{work}/pristine"
        os.makedirs(pristine)

        def dataset(key, n, notes, heavy, local=False):
            box = Box(f"{work}/{key}")
            t0 = time.perf_counter()
            ids = build_dataset(bins[0], box, n, notes, heavy, local)
            print(f"data set {key}: {n} tasks built in {time.perf_counter() - t0:.1f}s", flush=True)
            copy_tree(box.root, f"{pristine}/{key}")
            return box, ids, (lambda: copy_tree(f"{pristine}/{key}", box.root))

        if "startup" in only:
            box = Box(f"{work}/empty")
            box.make()
            box.run(bins[0], ["init"])
            bench.cli("startup", "--version", box, lambda b, k: ["--version"])
            bench.cli("startup", "--help", box, lambda b, k: ["--help"])
            bench.cli("startup", "task list (empty project)", box, lambda b, k: ["task", "list"])
        if "write" in only:
            box, ids, restore = dataset("write", 100, 2, 50)
            t = ids["tasks"]
            md = f"{box.root}/tmp/spec.md"
            bench.cli("write", "task create (1 task)", box, lambda b, k: ["task", "create", "Bench task", "-d", "bench", "-q"], restore=restore)
            bench.cli("write", f"task create, {o.loop} in a loop (per op)", box, lambda b, k: ["task", "create", f"Loop task {k}", "-q"],
                      restore=restore, runs=o.loop, warmup=0, fixed=False, per_op=True)
            bench.cli("write", "task note add", box, lambda b, k: ["task", "note", "add", t[k % len(t)], "-b", f"note {k}", "-q"], restore=restore, fixed=False)
            bench.cli("write", "task tag", box, lambda b, k: ["task", "tag", t[k % len(t)], f"bench-{k}", "-q"], restore=restore, fixed=False)
            bench.cli("write", "task link (relates-to)", box, lambda b, k: ["task", "link", t[k % len(t)], t[(k * 7 + 3) % len(t)], "-q"],
                      restore=restore, fixed=False)
            bench.cli("write", "task update --status", box,
                      lambda b, k: ["task", "update", t[k % len(t)], "-s", ["inprogress", "done", "open"][k % 3], "-q"], restore=restore, fixed=False)
            bench.cli("write", "artifact create (100 KB Markdown file)", box, lambda b, k: ["artifact", "create", f"Spec {k}", "-s", md, "-q"],
                      restore=restore, fixed=False)
            bench.cli("write", "iteration create", box, lambda b, k: ["iteration", "create", f"Iter {k}", "-q"], restore=restore, fixed=False)
            bench.cli("write", "iteration add", box, lambda b, k: ["iteration", "add", ids["iteration"], t[60 + k % 40], "-q"],
                      restore=restore, fixed=False)
        if "read" in only:
            for n in sizes:
                key = f"read{n}"
                box, ids, restore = dataset(key, n, 2, 200)
                g = f"read {n}"
                bench.cli(g, "task list", box, lambda b, k: ["task", "list"])
                bench.cli(g, "task list --all", box, lambda b, k: ["task", "list", "--all"])
                bench.cli(g, "task list --json", box, lambda b, k: ["task", "list", "--json"])
                bench.cli(g, "task show (2 notes)", box, lambda b, k: ["task", "show", ids["show"]])
                bench.cli(g, "task show (200 notes)", box, lambda b, k: ["task", "show", ids["heavy"]])
                bench.cli(g, "search alpha", box, lambda b, k: ["search", "alpha"])
                bench.cli(g, "iteration status", box, lambda b, k: ["iteration", "status", ids["iteration"]])
                bench.cli(g, "iteration graph", box, lambda b, k: ["iteration", "graph", ids["iteration"]])
                bench.cli(g, "artifact show (100 KB Markdown)", box, lambda b, k: ["artifact", "show", ids["artifact"]])
                if n >= 50000:
                    shutil.rmtree(box.root, ignore_errors=True)
                    shutil.rmtree(f"{pristine}/{key}", ignore_errors=True)
        if "local" in only:
            box, ids, restore = dataset("local", 1000, 0, 0, local=True)
            t = ids["tasks"]
            dbs = [f"{box.proj}/.gest/gest.db", f"{box.proj}/.gest/gest.db-wal", f"{box.proj}/.gest/gest.db-shm"]

            def drop_db():
                restore()
                for f in dbs:
                    if os.path.exists(f):
                        os.remove(f)
            restore()
            bench.cli("local", "task list (1,000 tasks, YAML in sync)", box, lambda b, k: ["task", "list"], restore=restore)
            bench.cli("local", "task show", box, lambda b, k: ["task", "show", ids["show"]], restore=restore)
            bench.cli("local", "task create (export to YAML)", box, lambda b, k: ["task", "create", f"Local {k}", "-q"], restore=restore, fixed=False)
            bench.cli("local", "task note add", box, lambda b, k: ["task", "note", "add", t[k % len(t)], "-b", f"n{k}", "-q"], restore=restore, fixed=False)
            # Cold import: no database, every run rebuilds it from the YAML files (store reset before each run).
            bench.cli("local", "task list, import from YAML (no db)", box, lambda b, k: ["task", "list"], restore=drop_db,
                      runs=max(6, o.runs // 2), warmup=0, fixed=False, restore_each=True)
        if "web" in only:
            n = 5000 if 5000 in sizes else sizes[0]
            box, ids, restore = dataset(f"web{n}", n, 2, 500)
            pages = [("dashboard /", "/"), ("task list /tasks", "/tasks"), (f"task detail (2 notes)", f"/tasks/{ids['show']}"),
                     ("task detail (500 notes)", f"/tasks/{ids['heavy']}"), ("search ?q=alpha", "/search?q=alpha"),
                     ("kanban /tasks/board", "/tasks/board"), ("iteration board", f"/iterations/{ids['iteration']}/board"),
                     ("artifact (100 KB md)", f"/artifacts/{ids['artifact']}")]
            writes = [("POST note", ids["show"])]
            data["web"].append(web_bench(bench, box, restore, pages, writes, o.web_seconds, f"global store, {n} tasks"))
            lbox, lids, lrestore = dataset("weblocal", 1000, 0, 0, local=True)
            data["web"].append(web_bench(bench, lbox, lrestore, [("task detail", f"/tasks/{lids['show']}")],
                                         [("POST note (local mode)", lids["show"])], o.web_seconds, "local-mode store, 1,000 tasks"))
        if "build" in only:
            data["build"] = build_times(o.port_src, o.rust_src, work)
    finally:
        data["machine"]["loadavg_end"] = os.getloadavg()
        with open(f"{o.out}/perf.json", "w") as f:
            json.dump(data, f, indent=1, default=str)
        with open(f"{o.out}/perf.md", "w") as f:
            f.write(report(data, names))
        if not o.keep:
            shutil.rmtree(work, ignore_errors=True)
    print(f"wrote {o.out}/perf.md and {o.out}/perf.json")


if __name__ == "__main__":
    main()
