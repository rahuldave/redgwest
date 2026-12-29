#!/usr/bin/env python3
"""`gest serve` under a wall clock outside 1970 to 9999, the oracle against the port.

    clock_web.py PORT_BINARY [--sweep | --only CASE[,CASE...]]

A small preload shim (built here with clang) answers the wall clock from a file that this script
rewrites while the servers run. The file holds `fixed S` (seconds S), `real`, or `after K G`: the
real clock for the first K reads after the file names generation G, then 5 s before 1970. On
macOS the shim loads through DYLD_INSERT_LIBRARIES, on Linux through LD_PRELOAD. It removes that
variable as it loads, so the programs gest runs (the port's curl) keep the real clock.

The cases, each run with both binaries in its own sandbox (web_diff.py's environment, the network
blocked by proxy variables; on Linux also by a new network namespace that the script enters at its
start; on macOS also by sandbox-exec, for `serve` only: the CLI runs, `init`, `task create` and
the CLI writes, rely on the proxy variables alone):

- `post_before_1970`: a form token at the real clock, then POST /tasks with the clock before 1970.
  Rust panics in the request task at chrono's `utc.rs:97:58`; the connection closes with no
  answer, nothing is written, and the server goes on (a later GET at the real clock answers).
- `start_before_1970`: the server starts before 1970. Every connection panics in httpdate's
  `date.rs:51:14` (hyper renders its cached `date` value at the first poll) and is reset.
- `jump_to_10000`: two GETs at the real clock, then two in the year 10000 (`date.rs:56:13`).
- `back_before_1970`: two GETs at the real clock, then two before 1970. hyper keeps the date it
  rendered (the clock is not past its next update), so both answer, with the CSRF cookie issued
  at 0 (`unix_secs` saturates).
- `year_2264`: the `date` header and the cookie's issue time after 2262, where i64 nanoseconds end.
- `avatar_cache`: cached avatars read with the clock before 1970 (fresh: Rust's `duration_since`
  fails and counts 0), in 2255 at and past the 7 days (an older one is deleted and fetched,
  which fails), and in 2264 for a file stamped at the end of 2262.
- with `--sweep`, `sweep_<route>`: for K = 0, 1, 2, ... the clock fails after K reads within one
  POST, until a run ends normally. Rust and the port read the clock a different number of times, so
  the sets of end states are compared, not each K. Rust's own set varies from run to run (its
  tasks race the panic), so the oracle sweeps three times; each port state must be among them.

One date cache per worker: hyper keeps its cached `date` value per thread (`CachedDate` is
thread-local), the cache is made at its first use, and the oracle's tokio runtime has one worker
thread per core. A connection that a worker serves before that worker has made its cache makes it
at the faked clock; before 1970 that panics in httpdate's `date.rs:51:14`. Which worker serves a
connection depends on tokio's scheduler and on the load, so the oracle's answers can change from
run to run. The exact comparisons therefore run both binaries with one worker
(`TOKIO_WORKER_THREADS=1`; the port reads it too); the oracle against itself then gives the same
record every run. The multi-worker behaviour is compared by outcome classes, with 16 workers
(`concurrent_before_1970`).

The cases that `--only` names (not run by default), each for one review finding of round 10:

- `avatar_wait`: an avatar fetch that a local proxy holds 2.5 s; the proxy moves the clock 3 s on
  before it closes. hyper polls the request again when the fetch ends, so its `date` is the time
  the answer leaves.
- `concurrent_before_1970`: 16 workers (`CONCURRENT_WORKERS`); 20 GETs at the real clock, then 8
  threads send 20 requests each with the clock before 1970. Most connections are reset, as workers
  without a cache panic; the record is that class, not the counts. The pool is set, not the
  default one worker per core: with 2 workers the oracle's warm-up GETs reach both workers in
  every run, so only the 80 POSTs are reset, while the port resets most (an open deviation, see
  PORTING.md); with 4 workers this happened in 1 run of 6, and the CI runners have 3 and 4 cores.
  With 16 workers the oracle resets most connections on 1 to 16 cores, and the port's one-cache
  variant does not.
- `sse_year_10000`: an open `/events` stream, the clock in the year 10000, then a CLI write: the
  stream's task is polled, panics at `date.rs:56:13`, and the stream closes.
- `date_edges`: GETs at clocks on each side of the `next_update` edge and of the year 10000, to
  the nanosecond.
- `panic_logs_<level>`: the log lines around a request whose handler panics (POST of a note before
  1970), at warn, info, debug and trace.

Each case's record holds each answer (status line, location, date, cookie issue time, or how the
connection ended), stderr (thread ids, the cargo home before `registry/src/` and ids masked),
the files in `.gest/` and the rows of each table. Prints each difference and exits 1 when there
is one. On a system with neither DYLD nor LD_PRELOAD, it says so and exits 2. Every server is
stopped (proc_guard).
"""
import base64, os, platform, re, shutil, socket, sqlite3, struct, subprocess, sys, tempfile, threading, time


def confine_linux():
    """On Linux, move this script into a new user and network namespace before it starts a
    thread or a process, with only the loopback interface, up. Every server, CLI run and proxy
    then lives there, so no request can leave the machine even if a binary ignored the proxy
    variables (macOS has sandbox-exec for that). The user namespace maps this user to itself.
    Returns an error text, or None once confined and an outside address is unreachable."""
    try:
        uid, gid = os.getuid(), os.getgid()
        os.unshare(os.CLONE_NEWUSER | os.CLONE_NEWNET)
        with open("/proc/self/uid_map", "w") as f:
            f.write(f"{uid} {uid} 1\n")
        with open("/proc/self/setgroups", "w") as f:
            f.write("deny\n")
        with open("/proc/self/gid_map", "w") as f:
            f.write(f"{gid} {gid} 1\n")
        import fcntl
        SIOCGIFFLAGS, SIOCSIFFLAGS, IFF_UP = 0x8913, 0x8914, 0x1
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        req = struct.pack("16sh14x", b"lo", 0)
        flags = struct.unpack("16sh14x", fcntl.ioctl(s, SIOCGIFFLAGS, req))[1]
        fcntl.ioctl(s, SIOCSIFFLAGS, struct.pack("16sh14x", b"lo", flags | IFF_UP))
        s.close()
    except (OSError, AttributeError) as e:
        return f"no new network namespace ({e})"
    # A check that sends nothing: with no route out, connect fails at once.
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 9))
        return "an outside address is reachable in the new network namespace"
    except OSError:
        return None
    finally:
        probe.close()


# confine_linux must run before any thread starts (unshare fails then): keep it above the
# proc_guard import, which starts one.
if __name__ == "__main__" and platform.system() == "Linux":
    _why = confine_linux()
    if _why:
        print(f"clock_web.py: NOT RUN: {_why}; the cases never run unconfined")
        sys.exit(2)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import proc_guard  # noqa: E402
import web_diff  # noqa: E402

ORACLE = os.path.abspath(web_diff.ORACLE)
LINUX = platform.system() == "Linux"
MAC = platform.system() == "Darwin"

SHIM_COMMON = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <pthread.h>
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static long long seen_gen = -1, reads = 0;
/* 1 and the time to answer, or 0 for the real clock. */
static int fake(long long *s, long *ns) {
  const char *p = getenv("FAKE_FILE");
  if (!p) return 0;
  FILE *f = fopen(p, "r");
  if (!f) return 0;
  char kind[16] = {0};
  long long a = 0, b = 0;
  int got = fscanf(f, "%15s %lld %lld", kind, &a, &b);
  fclose(f);
  if (got < 1) return 0;
  if (strcmp(kind, "fixed") == 0 && got >= 2) { *s = a; *ns = got >= 3 ? (long)b : 0; return 1; }
  if (strcmp(kind, "after") == 0 && got == 3) {
    pthread_mutex_lock(&lock);
    if (b != seen_gen) { seen_gen = b; reads = 0; }
    long long n = reads++;
    pthread_mutex_unlock(&lock);
    if (n < a) return 0;
    *s = -5; *ns = 0; return 1;
  }
  return 0;
}
/* The shim is for gest only: it takes its own loader variable out of the environment as it
   loads, so a program gest runs (the port's curl) runs without it. Without this, on a Mac
   without System Integrity Protection, dyld loads this arm64 library into the arm64e
   /usr/bin/curl too; the oracle runs no curl. */
__attribute__((constructor)) static void shim_for_gest_only(void) {
  unsetenv("DYLD_INSERT_LIBRARIES");
  unsetenv("LD_PRELOAD");
}
"""

SHIM_MAC = SHIM_COMMON + r"""
#include <time.h>
#include <sys/time.h>
#define DYLD_INTERPOSE(_r, _e) __attribute__((used)) static struct { const void *r; const void *e; } _i_##_e __attribute__((section("__DATA,__interpose"))) = { (const void *)(unsigned long)&_r, (const void *)(unsigned long)&_e };
int my_clock_gettime(clockid_t c, struct timespec *ts) { long long s; long n; if (c == CLOCK_REALTIME && fake(&s, &n)) { ts->tv_sec = s; ts->tv_nsec = n; return 0; } return clock_gettime(c, ts); }
int my_gettimeofday(struct timeval *tv, void *tz) { long long s; long n; if (fake(&s, &n)) { if (tv) { tv->tv_sec = s; tv->tv_usec = (int)(n / 1000); } return 0; } return gettimeofday(tv, tz); }
time_t my_time(time_t *t) { long long s; long n; if (fake(&s, &n)) { if (t) *t = s; return s; } return time(t); }
uint64_t my_cgns(clockid_t c) { long long s; long n; if (c == CLOCK_REALTIME && fake(&s, &n)) return (uint64_t)(s * 1000000000ll + n); return clock_gettime_nsec_np(c); }
DYLD_INTERPOSE(my_clock_gettime, clock_gettime)
DYLD_INTERPOSE(my_gettimeofday, gettimeofday)
DYLD_INTERPOSE(my_time, time)
DYLD_INTERPOSE(my_cgns, clock_gettime_nsec_np)
"""

SHIM_LINUX = "#define _GNU_SOURCE\n#include <dlfcn.h>\n#include <time.h>\n#include <sys/time.h>\n" + SHIM_COMMON + r"""
int clock_gettime(clockid_t c, struct timespec *ts) { long long s; long n; if (c == CLOCK_REALTIME && fake(&s, &n)) { ts->tv_sec = s; ts->tv_nsec = n; return 0; } int (*r)(clockid_t, struct timespec *) = (int (*)(clockid_t, struct timespec *))dlsym(RTLD_NEXT, "clock_gettime"); return r(c, ts); }
int gettimeofday(struct timeval *tv, void *tz) { long long s; long n; if (fake(&s, &n)) { if (tv) { tv->tv_sec = s; tv->tv_usec = (int)(n / 1000); } return 0; } int (*r)(struct timeval *, void *) = (int (*)(struct timeval *, void *))dlsym(RTLD_NEXT, "gettimeofday"); return r(tv, tz); }
time_t time(time_t *t) { long long s; long n; if (fake(&s, &n)) { if (t) *t = s; return s; } time_t (*r)(time_t *) = (time_t (*)(time_t *))dlsym(RTLD_NEXT, "time"); return r(t); }
"""

NONET = """(version 1)
(allow default)
(deny network-outbound (remote ip "*:*"))
(allow network-outbound (remote ip "localhost:*"))
(allow network-outbound (remote unix-socket))
"""


def build_shim(top):
    src = os.path.join(top, "ft.c")
    with open(src, "w") as f:
        f.write(SHIM_LINUX if LINUX else SHIM_MAC)
    if LINUX:
        out, args, var = os.path.join(top, "ft.so"), ["-shared", "-fPIC"], "LD_PRELOAD"
    else:
        out, args, var = os.path.join(top, "ft.dylib"), ["-dynamiclib"], "DYLD_INSERT_LIBRARIES"
    r = subprocess.run(["clang", *args, "-o", out, src] + (["-ldl", "-lpthread"] if LINUX else []),
                       capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit("the clock shim did not build:\n" + r.stderr)
    return var, out


class Server:
    """One binary's `gest serve` in its own sandbox under the clock file."""

    def __init__(self, binary, top, name, shim, clock, seed=True, must_start=True, workers="1", level=None, proxy=None, local=True):
        self.binary, self.root = binary, os.path.join(top, name)
        self.clock_file = os.path.join(self.root, "clock")
        self.shim = shim
        self.env = web_diff.env_for(self.root)
        if workers:
            # The size of tokio's worker pool: see "One date cache per worker" above.
            self.env["TOKIO_WORKER_THREADS"] = workers
        if level:
            self.env["GEST_LOG__LEVEL"] = level
        if proxy:
            for k in ("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY", "https_proxy", "http_proxy", "all_proxy"):
                self.env[k] = f"http://127.0.0.1:{proxy}"
        # The avatar cache, under the sandbox (case_avatar_cache seeds it).
        self.env["GEST_STORAGE__CACHE_DIR"] = os.path.join(self.root, "cache")
        if not seed:
            del self.env["USER"]
        for d in ["home", "proj", "tmp", "home/.local/share", "home/.config", "home/.cache", "home/.local/state"]:
            os.makedirs(os.path.join(self.root, d), exist_ok=True)
        if seed:
            # Without a git user or $USER, `serve` makes no author at its start, and reads no
            # clock there.
            with open(f"{self.root}/home/.gitconfig", "w") as f:
                f.write("[user]\n\tname = Probe Tester\n\temail = probe@example.com\n")
        self.set_clock("real")
        # A project without a local `.gest` directory has no file watcher (and so no lines of
        # notify's at trace).
        self.cli("init", "--local") if local else self.cli("init")
        self.task = self.cli("task", "create", "Seed", "-q") if seed else ""
        self.set_clock(clock)
        self.port = web_diff.free_port()
        self.stderr = open(os.path.join(self.root, "err"), "wb")
        cmd = ["/usr/bin/env", f"{shim[0]}={shim[1]}", f"FAKE_FILE={self.clock_file}", binary,
               "serve", "--no-open", "--port", str(self.port)]
        if MAC:
            profile = os.path.join(top, "nonet.sb")
            cmd = ["sandbox-exec", "-f", profile] + cmd
        self.proc = proc_guard.popen(cmd, cwd=f"{self.root}/proj", env=self.env,
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=self.stderr)
        self.started = wait_up(self.proc, self.port)
        if must_start and not self.started:
            sys.exit(f"{os.path.basename(binary)} serve did not start: {self.err()}")

    def set_clock(self, text):
        with open(self.clock_file + ".tmp", "w") as f:
            f.write(text + "\n")
        os.replace(self.clock_file + ".tmp", self.clock_file)

    def cli(self, *args):
        cmd = ["/usr/bin/env", f"{self.shim[0]}={self.shim[1]}", f"FAKE_FILE={self.clock_file}", self.binary, *args]
        r = subprocess.run(cmd, cwd=f"{self.root}/proj", env=self.env,
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
        if r.returncode != 0:
            sys.exit(f"{os.path.basename(self.binary)} {' '.join(args)} failed: {r.stderr.decode(errors='replace')}")
        return r.stdout.decode().strip()

    def up(self):
        return self.proc.poll() is None

    def err(self):
        if not self.stderr.closed:
            self.stderr.flush()
        with open(os.path.join(self.root, "err"), "rb") as f:
            return f.read().decode(errors="replace")

    def stop(self):
        proc_guard.stop(self.proc)
        self.stderr.close()


def wait_up(p, port):
    # The probe connection is one more connection that may panic; both binaries see it.
    return web_diff.wait_listening(p, port, 60)


def ask(port, text):
    """Send one request; the answer's status line, location, date and cookie issue time, or how
    the connection ended without an answer."""
    try:
        s = socket.create_connection(("127.0.0.1", port), timeout=5)
    except OSError as e:
        return f"no connection ({type(e).__name__})"
    try:
        s.sendall(text.encode())
    except OSError:
        pass
    buf, end = b"", "FIN"
    try:
        while True:
            c = s.recv(65536)
            if not c:
                break
            buf += c
    except ConnectionResetError:
        end = "RST"
    except socket.timeout:
        end = "TIMEOUT"
    s.close()
    if not buf:
        # A reset and a close of a socket with unread bytes reach the client in either order.
        return "no answer (closed)" if end in ("RST", "FIN") else "no answer (" + end + ")"
    head = buf.split(b"\r\n\r\n", 1)[0].decode("latin-1")
    lines = head.split("\r\n")
    out = [lines[0]]
    for l in lines[1:]:
        k = l.split(":", 1)[0].lower()
        if k == "location":
            out.append(mask_ids(l))
        elif k == "date":
            out.append(l if CLOCKED["date"] else "date: <DATE>")
        elif k == "set-cookie" and "gest_csrf=" in l:
            parts = l.split("gest_csrf=", 1)[1].split(";", 1)[0].split(".")
            issued = struct.unpack(">Q", base64.urlsafe_b64decode(parts[1] + "=="))[0] if len(parts) == 3 else None
            out.append("cookie issued %s" % (issued if CLOCKED["cookie"] else "<NOW>"))
    return " | ".join(out)


# Whether the date header and cookie time are compared as they are (set per case: a case at the
# real clock compares them as placeholders, since the two servers run seconds apart).
CLOCKED = {"date": False, "cookie": False}


def get(path):
    return f"GET {path} HTTP/1.1\r\nhost: x\r\nconnection: close\r\n\r\n"


def post(path, body, cookie, token):
    body = f"_csrf={token}&{body}" if body else f"_csrf={token}"
    return (f"POST {path} HTTP/1.1\r\nhost: x\r\nconnection: close\r\ncookie: gest_csrf={cookie}\r\n"
            f"content-type: application/x-www-form-urlencoded\r\ncontent-length: {len(body)}\r\n\r\n{body}")


def tokens(port):
    ck, tok = web_diff.tokens(port)
    return ck.decode(), tok.decode()


def mask_ids(text):
    return re.sub(r"(?<![a-z])[k-z]{32}(?![a-z])|(?<![a-z])[k-z]{8}(?![a-z])", "ID", text)


def mask_err(text):
    text = re.sub(r"thread '([^']*)' \(\d+\)", r"thread '\1' (TID)", text)
    text = re.sub(r"panicked at \S*/registry/src/", "panicked at CARGO/registry/src/", text)
    return mask_ids(text)


def state(server):
    """The files in .gest/ and the rows of each table, ids masked."""
    g = os.path.join(server.root, "proj", ".gest")
    files = []
    for d, _, names in os.walk(g):
        for n in names:
            files.append(mask_ids(os.path.relpath(os.path.join(d, n), g)))
    out = ["files: " + ", ".join(sorted(files))]
    db = os.path.join(g, "gest.db")
    try:
        c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
            out.append(f"{t}: {c.execute(f'SELECT count(*) FROM {t}').fetchone()[0]}")
        out.append("integrity: " + c.execute("PRAGMA integrity_check").fetchone()[0])
        c.close()
    except sqlite3.Error as e:
        out.append(f"database: {e}")
    return out


def finish(server, answers):
    alive = server.up()
    code = None if alive else server.proc.returncode
    server.stop()
    err = mask_err(server.err()).strip("\n")
    return "\n".join(answers + [f"server up: {alive}" + ("" if alive else f", exit {code}"), "[stderr]", err, "[state]"] + state(server))


def case_post_before_1970(server):
    ck, tok = tokens(server.port)
    server.set_clock("fixed -5")
    a = [ask(server.port, post("/tasks", "title=late&description=&priority=", ck, tok))]
    time.sleep(0.3)
    server.set_clock("real")
    a.append(ask(server.port, get("/tasks")))
    return finish(server, a)


def case_start_before_1970(server):
    a = [ask(server.port, get(p)) for p in ["/", "/tasks", "/"]]
    time.sleep(0.2)
    return finish(server, a)


def case_jump_to_10000(server):
    a = [ask(server.port, get(p)) for p in ["/", "/tasks"]]
    server.set_clock("fixed 253402300800")
    a += [ask(server.port, get(p)) for p in ["/", "/tasks"]]
    time.sleep(0.2)
    return finish(server, a)


def case_back_before_1970(server):
    a = [ask(server.port, get(p)) for p in ["/", "/tasks"]]
    server.set_clock("fixed -5")
    CLOCKED["cookie"] = True
    a += [ask(server.port, get(p)) for p in ["/", "/tasks"]]
    CLOCKED["cookie"] = False
    time.sleep(0.2)
    return finish(server, a)


def case_year_2264(server):
    CLOCKED["date"] = CLOCKED["cookie"] = True
    a = [ask(server.port, get(p)) for p in ["/", "/tasks"]]
    CLOCKED["date"] = CLOCKED["cookie"] = False
    return finish(server, a)


def case_avatar_cache(server):
    # hyper's date is rendered at the real clock first, so later answers keep it. Each avatar is
    # served from the cache while younger than 7 days; an older one is deleted and fetched
    # (which fails: no network). `duration_since` before the file's mtime is 0: fresh.
    a = [ask(server.port, get("/"))]
    d = os.path.join(server.root, "cache", "avatars")
    os.makedirs(d, exist_ok=True)
    now = int(time.time())
    # File times stop at the end of 2262 (i64 nanoseconds), so the later checks run in 2255.
    t = 9000000100
    for name, mtime in (("aa", now), ("bb", 0), ("cc", t - 100), ("dd", t - 7 * 86400 - 1),
                        ("ee", t - 7 * 86400), ("ff", 9223372036)):
        with open(os.path.join(d, name), "wb") as f:
            f.write(b"img-" + name.encode())
        os.utime(os.path.join(d, name), (mtime, mtime))
    server.set_clock("fixed -5")
    a += [ask(server.port, get("/avatars/" + h)) for h in ("aa", "bb")]
    server.set_clock(f"fixed {t}")
    a += [ask(server.port, get("/avatars/" + h)) for h in ("cc", "dd", "ee", "aa")]
    server.set_clock("fixed 9300000000")
    a.append(ask(server.port, get("/avatars/ff")))
    a.append("avatars left: " + ", ".join(sorted(os.listdir(d))))
    return finish(server, a)


def case_start_before_1970_with_data(server):
    # The start-up import stamps its digests with `Utc::now()`: the main thread panics.
    return finish(server, [])


class HoldProxy:
    """A local proxy that reads a request, waits `hold` seconds, sets the clock of the server it
    serves to `then`, and closes the connection unanswered."""

    def __init__(self):
        self.sock = socket.socket()
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(16)
        self.port = self.sock.getsockname()[1]
        self.hold, self.then, self.seen = 0.0, None, []
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                c, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self.one, args=(c,), daemon=True).start()

    def one(self, c):
        try:
            c.settimeout(10)
            first = c.recv(4096).split(b"\r\n")[0]
            self.seen.append(first.decode("latin-1").split(" ")[0])
            time.sleep(self.hold)
            if self.then:
                self.then()
        except OSError:
            pass
        finally:
            c.close()

    def close(self):
        self.sock.close()


PROXY = {}


def case_avatar_wait(server):
    proxy = PROXY["proxy"]
    proxy.seen.clear()
    proxy.hold, proxy.then = 2.5, lambda: server.set_clock("fixed 2000000003 0")
    a = [ask(server.port, get("/"))]
    server.set_clock("fixed 2000000000 0")
    CLOCKED["date"] = True
    s = socket.create_connection(("127.0.0.1", server.port), timeout=20)
    s.sendall(b"GET /avatars/00ff00ff00ff HTTP/1.1\r\nhost: x\r\nconnection: close\r\n\r\n")
    a.append(ask_on(s))
    CLOCKED["date"] = False
    proxy.then = None
    a.append("proxy saw: " + ", ".join(proxy.seen))
    server.set_clock("real")
    return finish(server, a)


def ask_on(s):
    """`ask` on a connection the request was already sent on."""
    buf = b""
    try:
        while True:
            c = s.recv(65536)
            if not c:
                break
            buf += c
    except OSError:
        pass
    s.close()
    if not buf:
        return "no answer"
    lines = buf.split(b"\r\n\r\n", 1)[0].decode("latin-1").split("\r\n")
    out = [lines[0]] + [l for l in lines[1:] if l.lower().startswith("date:")]
    return " | ".join(out if CLOCKED["date"] else [lines[0]])


def case_concurrent_before_1970(server):
    ck, tok = tokens(server.port)
    for _ in range(20):
        ask(server.port, get("/tasks"))
    server.set_clock("fixed -5")
    got = {"answered": 0, "reset": 0}
    lock = threading.Lock()

    def work(k):
        for i in range(20):
            if (i + k) % 2:
                r = ask(server.port, post(f"/tasks/{server.task}/notes", "body=x", ck, tok))
            else:
                r = ask(server.port, get(f"/tasks/{server.task}"))
            with lock:
                got["reset" if r.startswith("no answer") else "answered"] += 1

    ts = [threading.Thread(target=work, args=(k,)) for k in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    server.set_clock("real")
    total = got["answered"] + got["reset"]
    # The 80 POSTs panic in their handler (`utc.rs:97:58`) on any worker, so "most reset" means
    # some GETs met a worker without a date cache. With 16 workers the oracle answers 3 to 25 of
    # the 160 (measured on 1, 2, 4 and 16 cores); with every worker cached it answers 80.
    a = [f"requests: {total}", f"most reset: {got['reset'] * 2 > total}",
         "after, at the real clock: " + re.sub(r" \|.*", "", ask(server.port, post(f"/tasks/{server.task}/notes", "body=y", ck, tok))),
         "then: " + re.sub(r" \|.*", "", ask(server.port, get("/tasks")))]
    alive = server.up()
    server.stop()
    places = set(re.findall(r"panicked at \S*/(\S+?\.rs:\d+:\d+)", server.err()))
    known = {"date.rs:51:14", "utc.rs:97:58"}
    a += [f"server up: {alive}", f"panics only at date.rs:51:14 and utc.rs:97:58: {places <= known}",
          f"panics at date.rs:51:14: {'date.rs:51:14' in places}"]
    return "\n".join(a)


def case_sse_year_10000(server):
    s = socket.create_connection(("127.0.0.1", server.port), timeout=3)
    s.sendall(b"GET /events HTTP/1.1\r\nhost: x\r\n\r\n")
    head, _ = sse_read(s, 0.5)
    a = ["stream: " + head.split(b"\r\n")[0].decode("latin-1")]
    server.set_clock("fixed 253402300800 0")
    # The CLI runs at the real clock (no shim): only the server is in the year 10000.
    r = subprocess.run([server.binary, "task", "create", "viaCLI", "-q"], cwd=f"{server.root}/proj", env=server.env,
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    a.append(f"CLI write: exit {r.returncode}")
    more, end = sse_read(s, 3.0)
    a.append(f"stream after the write: {len(more)} bytes, {end}")
    s.close()
    a.append("GET in the year 10000: " + ask(server.port, get("/tasks")))
    server.set_clock("real")
    time.sleep(0.3)
    return finish(server, a)


def sse_read(s, secs):
    buf, end = b"", "open"
    s.settimeout(secs)
    try:
        while True:
            c = s.recv(65536)
            if not c:
                end = "closed"
                break
            buf += c
    except socket.timeout:
        pass
    except ConnectionResetError:
        end = "closed"
    return buf, end


def case_date_edges(server):
    a = [ask(server.port, get("/"))]
    CLOCKED["date"] = True
    for clock in ("fixed 2000000000 0", "fixed 2000000001 0", "fixed 2000000001 1",
                  "fixed 253402300799 999999999", "fixed 253402300800 0", "fixed 253402300800 1", "real"):
        server.set_clock(clock)
        a.append(f"{clock}: " + ask(server.port, get("/tasks")))
    CLOCKED["date"] = False
    time.sleep(0.2)
    return finish(server, a)


def case_panic_logs(server, route):
    ck, tok = tokens(server.port)
    time.sleep(0.3)
    mark = len(server.err())
    server.set_clock("fixed -5")
    _, path, body = route
    a = [ask(server.port, post(path.replace("{T}", server.task), body, ck, tok))]
    time.sleep(0.5)
    server.set_clock("real")
    a.append(ask(server.port, get("/tasks")))
    time.sleep(0.3)
    alive = server.up()
    server.stop()
    err = re.sub(r"\d+(\.\d+)?(ms|µs|s)\b", "N", mask_err(server.err()[mark:]))
    err = re.sub(r"\d{4}-\d\d-\d\dT[\d:.]+Z?", "TS", err)
    err = re.sub(r"127\.0\.0\.1:\d+", "127.0.0.1:PORT", err)
    err = re.sub(r"Token\(\d+\)", "Token(N)", err)
    # notify's own trace lines for each file event: the port does not log them (PORTING.md), and
    # their number changes from run to run in Rust.
    err = "\n".join(l for l in err.split("\n") if not re.match(r"TRACE (FSEvent|inotify|event: )", l))
    return "\n".join(a + [f"server up: {alive}", "[stderr after the form token]", err.strip("\n")])


# (name, clock at the start, the case, a seed task, the server must start)
CASES = [
    ("post_before_1970", "real", case_post_before_1970, True, True),
    ("start_before_1970", "fixed -5", case_start_before_1970, False, True),
    ("start_before_1970_with_data", "fixed -5", case_start_before_1970_with_data, True, False),
    ("jump_to_10000", "real", case_jump_to_10000, True, True),
    ("back_before_1970", "real", case_back_before_1970, True, True),
    ("year_2264", "fixed 9300000000", case_year_2264, True, True),
    ("avatar_cache", "real", case_avatar_cache, True, True),
]

# The sweep's requests: (name, path, form body); `{T}` is the seed task's id.
ROUTES = [
    ("task_create", "/tasks", "title=late&description=d&priority=high"),
    ("task_update", "/tasks/{T}", "title=Seed2&description=x&status=done&priority=1&tags=a,b"),
    ("note_add", "/tasks/{T}/notes", "body=hello"),
    ("artifact_create", "/artifacts", "title=Doc&body=text&tags=t1"),
]


# The worker pool of `concurrent_before_1970`: enough workers that some have no date cache when
# the clock goes back, whatever the core count (measured with both binaries on 1 to 16 cores).
CONCURRENT_WORKERS = "16"

# The cases --only runs: (name, clock at the start, the case, workers (None: the default pool),
# log level, a hold proxy, a local `.gest` directory). The log cases use a project without one:
# notify's trace lines are written in pieces from its own thread, and on Linux they cut into the
# lines of the panic.
EXTRA = [
    ("avatar_wait", "real", case_avatar_wait, "1", None, True, True),
    ("concurrent_before_1970", "real", case_concurrent_before_1970, CONCURRENT_WORKERS, None, False, True),
    ("sse_year_10000", "real", case_sse_year_10000, "1", None, False, True),
    ("date_edges", "real", case_date_edges, "1", None, False, True),
] + [(f"panic_logs_{r[0]}_{lv}", "real", (lambda s, r=r: case_panic_logs(s, r)), "1", lv, False, False)
      for r in ROUTES if r[0] in ("task_create", "note_add") for lv in ("warn", "info", "debug", "trace")]



def sweep(binary, top, shim, route, limit):
    """The end states of `route` with the clock failing after K reads, K = 0, 1, ... until a run
    ends with an answer (at most `limit` runs)."""
    name, path, body = route
    states = set()
    for k in range(limit):
        s = Server(binary, top, f"{os.path.basename(binary)}-{name}-{k}", shim, "real", workers=None)
        ck, tok = tokens(s.port)
        s.set_clock(f"after {k} {k + 1}")
        a = ask(s.port, post(path.replace("{T}", s.task), body, ck, tok))
        time.sleep(0.2)
        s.set_clock("real")
        after = ask(s.port, get("/tasks"))
        rec = finish(s, [a, after])
        shutil.rmtree(s.root, ignore_errors=True)
        states.add(rec)
        if not a.startswith("no answer"):
            return states, k
    return states, limit


def main(argv):
    only = None
    if len(argv) == 4 and argv[2] == "--only":
        only = argv[3].split(",")
        names = [e[0] for e in EXTRA]
        if any(n not in names for n in only):
            print("clock_web.py: unknown case; the cases: " + ", ".join(names))
            return 2
        argv = argv[:2]
    if len(argv) not in (2, 3) or (len(argv) == 3 and argv[2] != "--sweep"):
        print(__doc__)
        return 2
    if not (MAC or LINUX):
        print("clock_web.py: NOT RUN: no clock shim for this system (only macOS and Linux have one)")
        return 2
    port_bin = os.path.abspath(argv[1])
    top = tempfile.mkdtemp(prefix="clkweb.", dir="/tmp")
    diffs = 0
    try:
        with open(os.path.join(top, "nonet.sb"), "w") as f:
            f.write(NONET)
        shim = build_shim(top)
        if only:
            PROXY["proxy"] = HoldProxy()
            for name, clock, fn, workers, level, proxy, local in EXTRA:
                if name not in only:
                    continue
                got = {}
                for label, binary in (("rust", ORACLE), ("port", port_bin)):
                    s = Server(binary, top, f"{label}-{name}", shim, clock, workers=workers, level=level,
                               proxy=PROXY["proxy"].port if proxy else None, local=local)
                    got[label] = fn(s)
                    shutil.rmtree(s.root, ignore_errors=True)
                if os.environ.get("CLOCK_WEB_SHOW"):
                    print(f"== {name}\n{got['rust']}\n")
                if got["rust"] != got["port"]:
                    diffs += 1
                    print(f"DIFF {name}\n--- rust\n{got['rust']}\n--- port\n{got['port']}\n")
                else:
                    print(f"same {name}")
            return 1 if diffs else 0
        for name, clock, fn, seed, must_start in CASES:
            got = {}
            for label, binary in (("rust", ORACLE), ("port", port_bin)):
                s = Server(binary, top, f"{label}-{name}", shim, clock, seed, must_start)
                got[label] = fn(s)
            if os.environ.get("CLOCK_WEB_SHOW"):
                print(f"== {name}\n{got['rust']}\n")
            if got["rust"] != got["port"]:
                diffs += 1
                print(f"DIFF {name}\n--- rust\n{got['rust']}\n--- port\n{got['port']}\n")
            else:
                print(f"same {name}")
        if len(argv) == 3:
            for route in ROUTES:
                # Rust's own end states vary from run to run (its tasks race the panic), so the
                # oracle runs three times and the port's states must be among theirs.
                r, kr = set(), 0
                for _ in range(3):
                    got, k = sweep(ORACLE, top, shim, route, 150)
                    r |= got
                    kr = max(kr, k)
                p, kp = sweep(port_bin, top, shim, route, 150)
                if p - r:
                    diffs += 1
                    print(f"DIFF sweep_{route[0]} (rust up to {kr + 1} runs, port {kp + 1} runs)")
                    for st in sorted(p - r):
                        print("--- only port\n" + st)
                else:
                    print(f"same sweep_{route[0]}: port {len(p)} of rust's {len(r)} end states (rust up to {kr + 1} runs, port {kp + 1} runs)")
    finally:
        proc_guard.stop_all()
        if "proxy" in PROXY:
            PROXY.pop("proxy").close()
        shutil.rmtree(top, ignore_errors=True)
    return 1 if diffs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
