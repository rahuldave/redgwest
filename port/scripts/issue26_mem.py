#!/usr/bin/env python3
"""Issue 26: the memory of `grest serve` on Linux, and who sets glibc's malloc thresholds.

    issue26_mem.py BINARY rss       [--tasks N] [--clients N] [--secs S] [--bound MB]
    issue26_mem.py BINARY mallopt

Each run has its own sandbox under /tmp (HOME, XDG_*, TMPDIR inside it, the network blocked by
proxy variables, the project directory as cwd). The server binds 127.0.0.1. Every server started
is stopped and reaped (proc_guard). Prints what it saw and exits 1 when a check fails.

- `rss`: a store of N tasks (default 10,000) and a 100 KB artifact, made by BINARY. The server
  runs 4 workers (`BLOOD_THREADS=4`; fewer on a machine with fewer cores). It gets a load of
  heavy pages (`/tasks`, `/search?q=alpha`, `/tasks/board`, the artifact) from 4 clients, then
  none. On Linux the RSS of the server (`VmRSS` in /proc/PID/status) must fall below the bound
  (default 80 MB) within 15 s of the end of the load. With the runtime's thresholds (32 MiB
  mmap, 64 MiB trim) each arena keeps its free memory, and the RSS stays near its peak: 281 MB
  on revenant on 4 cores, where the fixed binary fell to 18 MB. The check also asks that the
  peak (`VmHWM`) passed the bound, so a load too light to show the old behaviour fails too.
  Every answer must be 200. On macOS the mallopt call does nothing and RSS counts pages that
  the process gave back, so only the answers are checked.
- `mallopt`: a preload shim, built with clang, logs every `mallopt` call of the process with
  the number of its threads, and every heap trim (`malloc_trim` on Linux,
  `malloc_zone_pressure_relief` on macOS). On Linux `serve` must set both thresholds to 1 MiB
  while it has one thread. With `GLIBC_TUNABLES`, `MALLOC_MMAP_THRESHOLD_` or
  `MALLOC_TRIM_THRESHOLD_` set it must make no call (the Blood runtime skips under the same
  condition). After one answer and 2.5 s idle, `serve` must have trimmed its heap once, with
  or without those variables. The other commands must keep the runtime's 32 MiB and 64 MiB,
  and must not trim. On macOS the binary must not import `mallopt`, and the trim is checked.
"""
import os, shutil, signal, socket, subprocess, sys, tempfile, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import proc_guard  # noqa: E402

LINUX = sys.platform.startswith("linux")
MIB = 1 << 20
M_TRIM_THRESHOLD, M_MMAP_THRESHOLD = -1, -3
RUNTIME = {M_MMAP_THRESHOLD: 32 * MIB + 64 * 1024, M_TRIM_THRESHOLD: 64 * MIB + 128 * 1024}
SERVE = {M_MMAP_THRESHOLD: MIB, M_TRIM_THRESHOLD: MIB}
WORDS = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel"]

# The preload shim. It logs each call of glibc's `mallopt` ("opt PARAM VALUE THREADS") and of
# the heap trim (`malloc_trim` on Linux, `malloc_zone_pressure_relief` on macOS: "trim"), then
# calls the real function. The Blood runtime finds both through dlsym(RTLD_DEFAULT), which finds
# the preloaded library first.
SHIM = r"""
#define _GNU_SOURCE
#include <dirent.h>
#include <dlfcn.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
static void put(const char *line, int n) {
  const char *path = getenv("ISSUE26_MALLOC_LOG");
  if (!path) return;
  int fd = open(path, O_WRONLY | O_CREAT | O_APPEND, 0600);
  if (fd >= 0) { if (write(fd, line, n) != n) {} close(fd); }
}
#if defined(__linux__)
static int threads(void) {
  int n = 0;
  DIR *d = opendir("/proc/self/task");
  if (!d) return -1;
  struct dirent *e;
  while ((e = readdir(d)) != NULL) if (e->d_name[0] != '.') n++;
  closedir(d);
  return n;
}
int mallopt(int param, int value) {
  static int (*real)(int, int);
  if (!real) real = (int (*)(int, int))dlsym(RTLD_NEXT, "mallopt");
  char line[96];
  put(line, snprintf(line, sizeof line, "opt %d %d %d\n", param, value, threads()));
  return real ? real(param, value) : 0;
}
int malloc_trim(size_t pad) {
  static int (*real)(size_t);
  if (!real) real = (int (*)(size_t))dlsym(RTLD_NEXT, "malloc_trim");
  put("trim\n", 5);
  return real ? real(pad) : 0;
}
#else
size_t malloc_zone_pressure_relief(void *zone, size_t goal) {
  static size_t (*real)(void *, size_t);
  if (!real) real = (size_t (*)(void *, size_t))dlsym(RTLD_NEXT, "malloc_zone_pressure_relief");
  put("trim\n", 5);
  return real ? real(zone, goal) : 0;
}
#endif
"""


def env_for(root, extra=None):
    e = {
        "PATH": "/usr/bin:/bin", "HOME": f"{root}/home", "USER": "probe", "LANG": "C.UTF-8", "TZ": "UTC",
        "TERM": "dumb", "NO_COLOR": "1",
        "GIT_CONFIG_GLOBAL": f"{root}/home/.gitconfig", "GIT_CONFIG_NOSYSTEM": "1",
        "XDG_CONFIG_HOME": f"{root}/home/.config", "XDG_DATA_HOME": f"{root}/home/.local/share",
        "XDG_STATE_HOME": f"{root}/home/.local/state", "XDG_CACHE_HOME": f"{root}/home/.cache",
        "TMPDIR": f"{root}/tmp",
        "HTTPS_PROXY": "http://127.0.0.1:9", "HTTP_PROXY": "http://127.0.0.1:9", "ALL_PROXY": "http://127.0.0.1:9",
        "https_proxy": "http://127.0.0.1:9", "http_proxy": "http://127.0.0.1:9", "all_proxy": "http://127.0.0.1:9",
    }
    e.update(extra or {})
    return e


def run(binary, root, args, stdin=None, extra=None):
    r = subprocess.run([binary, *args], cwd=f"{root}/proj", env=env_for(root, extra), input=stdin,
                       stdin=None if stdin is not None else subprocess.DEVNULL, capture_output=True, timeout=300)
    if r.returncode != 0:
        sys.exit(f"{os.path.basename(binary)} {' '.join(args[:3])} exited {r.returncode}: "
                 f"{r.stderr.decode(errors='replace')[:400]}")
    return r.stdout.decode(errors="replace").strip()


def make_dirs(root):
    """The sandbox's directories and its git identity."""
    for d in ["home/.local/share", "home/.local/state", "home/.config", "home/.cache", "proj", "tmp"]:
        os.makedirs(f"{root}/{d}", exist_ok=True)
    with open(f"{root}/home/.gitconfig", "w") as f:
        f.write("[user]\n\tname = Probe Tester\n\temail = probe@example.com\n")


def make_store(binary, root, tasks):
    """A global-mode project with `tasks` tasks and a 100 KB Markdown artifact. Returns its id."""
    make_dirs(root)
    run(binary, root, ["init"])
    md = f"{root}/tmp/spec.md"
    with open(md, "w") as f:
        f.write("# Spec\n\n" + "".join(f"## Part {i}\n\nSome *text*, `code` and a [link](https://example.com/{i}).\n\n"
                                       f"- one {i}\n- two\n\n| a | b |\n|---|---|\n| {i} | x |\n\n" for i in range(1100)))
    art = run(binary, root, ["artifact", "create", "Big spec", "-s", md, "-q"])
    lines = []
    for i in range(tasks):
        lines.append('{"title": "Task %d %s", "description": "Description of task %d. %s", "priority": %d, '
                     '"tags": ["area-%d", "kind-%d"]}' % (i, WORDS[i % 8], i, " ".join(WORDS[(i + k) % 8] for k in range(30)),
                                                         i % 5, i % 20, i % 7))
    if lines:
        run(binary, root, ["task", "create", "--batch"], stdin=("\n".join(lines) + "\n").encode())
    return art


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def start(binary, root, extra=None):
    """Start `serve` on a free port of 127.0.0.1; returns the process and the port once it takes
    connections."""
    port = free_port()
    p = proc_guard.popen([binary, "serve", "--no-open", "--port", str(port)], cwd=f"{root}/proj",
                         env=env_for(root, extra), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    deadline = time.time() + 180
    while time.time() < deadline:
        if p.poll() is not None:
            sys.exit(f"serve exited {p.returncode} before it took connections")
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
            return p, port
        except OSError:
            time.sleep(0.05)
    proc_guard.stop(p)
    sys.exit("serve did not take connections within 180 s")


def get(port, path):
    """GET `path` with `connection: close`; the status code (0 on a socket error) and body size."""
    try:
        s = socket.create_connection(("127.0.0.1", port), timeout=120)
        s.sendall(f"GET {path} HTTP/1.1\r\nhost: 127.0.0.1:{port}\r\nconnection: close\r\n\r\n".encode())
        chunks = []
        while True:
            b = s.recv(1 << 18)
            if not b:
                break
            chunks.append(b)
        s.close()
    except OSError:
        return 0, 0
    data = b"".join(chunks)
    head, _, body = data.partition(b"\r\n\r\n")
    try:
        return int(head.split(b" ", 2)[1]), len(body)
    except (IndexError, ValueError):
        return 0, len(data)


def status(pid):
    d = {}
    try:
        for line in open(f"/proc/{pid}/status"):
            k, _, v = line.partition(":")
            if k in ("VmRSS", "VmHWM"):
                d[k] = int(v.split()[0]) * 1024
            elif k == "Threads":
                d[k] = int(v)
    except OSError:
        pass
    return d


def load(port, paths, clients, secs):
    """`clients` threads GET `paths` in turn for `secs` s. Returns {path: count} and the bad answers."""
    counts, bad, lock = {p: 0 for p in paths}, [], threading.Lock()
    end = time.time() + secs

    def client(k):
        while time.time() < end:
            path = paths[k % len(paths)]
            k += 1
            st, _ = get(port, path)
            with lock:
                counts[path] += 1
                if st != 200:
                    bad.append((path, st))
    ts = [threading.Thread(target=client, args=(k,)) for k in range(clients)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    return counts, bad


def check_rss(binary, args):
    root = tempfile.mkdtemp(prefix="gi26", dir="/tmp")
    failures = []
    try:
        t0 = time.time()
        art = make_store(binary, root, args.tasks)
        print(f"store: {args.tasks} tasks in {time.time() - t0:.1f} s")
        p, port = start(binary, root, {"BLOOD_THREADS": "4"})
        try:
            idle = status(p.pid)
            paths = ["/tasks", f"/artifacts/{art}", "/search?q=alpha", "/tasks/board"]
            for path in paths:
                st, size = get(port, path)
                print(f"GET {path}: {st}, {size} bytes")
                if st != 200:
                    failures.append(f"GET {path} answered {st}")
            counts, bad = load(port, paths, args.clients, args.secs)
            print(f"load: {args.clients} clients for {args.secs} s, {counts}")
            if bad:
                failures.append(f"{len(bad)} answers were not 200, first {bad[:3]}")
            if min(counts.values()) < 2:
                failures.append(f"each page must be served twice or more under the load, got {counts}")
            if LINUX:
                bound = args.bound * MIB
                peak = status(p.pid).get("VmHWM", 0)
                after, waited = None, 0.0
                end = time.time() + 15
                while True:
                    after = status(p.pid).get("VmRSS", 0)
                    waited = 15 - (end - time.time())
                    if after < bound or time.time() >= end:
                        break
                    time.sleep(0.25)
                print(f"rss: idle {idle.get('VmRSS', 0) / MIB:.0f} MB, peak {peak / MIB:.0f} MB, "
                      f"after the load {after / MIB:.0f} MB ({waited:.1f} s after it), bound {args.bound} MB, "
                      f"threads {status(p.pid).get('Threads')}")
                if peak <= bound:
                    failures.append(f"the load was too light: peak {peak / MIB:.0f} MB is not above the bound")
                if after >= bound:
                    failures.append(f"RSS stayed at {after / MIB:.0f} MB 15 s after the load, bound {args.bound} MB")
            else:
                print("memory: not checked on macOS (mallopt is Linux-only; RSS counts pages given back)")
        finally:
            proc_guard.stop(p)
        if p.returncode not in (0, -signal.SIGTERM):
            failures.append(f"serve exited {p.returncode} on SIGTERM")
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return failures


def build_shim(top):
    """Build the shim in `top`, a sandbox made by make_store (clang runs with its environment)."""
    src = f"{top}/shim.c"
    out = f"{top}/malloc_log.so" if LINUX else f"{top}/malloc_log.dylib"
    with open(src, "w") as f:
        f.write(SHIM)
    cc = shutil.which("clang") or shutil.which("cc")
    if not cc:
        sys.exit("clang or cc is needed to build the preload shim")
    flags = ["-shared", "-fPIC"] if LINUX else ["-dynamiclib"]
    r = subprocess.run([cc, *flags, "-O1", "-o", out, src] + (["-ldl"] if LINUX else []), capture_output=True,
                       env=env_for(top), cwd=top)
    if r.returncode != 0:
        sys.exit(f"shim build failed: {r.stderr.decode(errors='replace')}")
    return out


def read_log(path):
    """The calls the shim logged since the last read: ("opt", param, value, threads) or ("trim",)."""
    calls = []
    if os.path.exists(path):
        for line in open(path):
            w = line.split()
            calls.append(("opt", int(w[1]), int(w[2]), int(w[3])) if w[0] == "opt" else ("trim",))
        os.remove(path)
    return calls


def opts(calls):
    return [c[1:] for c in calls if c[0] == "opt"]


def trims(calls):
    return sum(1 for c in calls if c[0] == "trim")


def check_mallopt(binary):
    """See the module text. The serve runs answer one request, then stay idle 2.5 s, so the idle
    trim (at most once a second, only after an answer) runs exactly once."""
    failures = []
    root = tempfile.mkdtemp(prefix="gi26", dir="/tmp")
    try:
        art = make_store(binary, root, 300)
        shim = build_shim(root)
        if not LINUX:
            r = subprocess.run(["nm", "-u", binary], capture_output=True, env=env_for(root), cwd=root)
            syms = r.stdout.decode(errors="replace").split()
            print(f"nm -u: {len(syms)} undefined symbols, mallopt among them: {'_mallopt' in syms}")
            if r.returncode != 0 or len(syms) < 10:
                failures.append(f"nm -u failed or listed too little: {r.returncode} {r.stderr.decode(errors='replace')[:200]}")
            if "_mallopt" in syms or "mallopt" in syms:
                failures.append("the macOS binary imports mallopt")
        log = f"{root}/malloc.log"
        pre = {"LD_PRELOAD" if LINUX else "DYLD_INSERT_LIBRARIES": shim, "ISSUE26_MALLOC_LOG": log}
        read_log(log)

        def serve(extra):
            p, port = start(binary, root, {**pre, **extra})
            try:
                st, _ = get(port, "/tasks")
                if st != 200:
                    failures.append(f"GET /tasks answered {st} with {extra}")
                time.sleep(2.5)
            finally:
                proc_guard.stop(p)
            return read_log(log)

        calls = serve({})
        print(f"serve: {calls}")
        if trims(calls) != 1:
            failures.append(f"serve trimmed its heap {trims(calls)} times after one request, not once: {calls}")
        if LINUX:
            for param, value in SERVE.items():
                hits = [c for c in opts(calls) if c[0] == param and c[1] == value]
                if not hits:
                    failures.append(f"serve did not call mallopt({param}, {value}): {calls}")
                elif any(c[2] != 1 for c in hits):
                    failures.append(f"serve called mallopt({param}, {value}) with more than one thread: {hits}")
            if not opts(calls) or opts(calls)[-1][1] != MIB:
                failures.append(f"serve's last mallopt call is not its own 1 MiB: {calls}")
            for extra in [{"GLIBC_TUNABLES": "glibc.malloc.tcache_count=7"}, {"MALLOC_MMAP_THRESHOLD_": "262144"},
                          {"MALLOC_TRIM_THRESHOLD_": "262144"}, {"GLIBC_TUNABLES": ""}]:
                calls = serve(extra)
                print(f"serve with {extra}: {calls}")
                if opts(calls):
                    failures.append(f"serve with {extra} called mallopt: {calls}")
                if trims(calls) != 1:
                    failures.append(f"serve with {extra} trimmed its heap {trims(calls)} times, not once: {calls}")
        # A local-mode project: serve watches its .gest/ directory, which must not start a thread
        # before the call.
        local = f"{root}/local"
        make_dirs(local)
        run(binary, local, ["init", "--local"])
        run(binary, local, ["task", "create", "Local task", "-q"])
        read_log(log)
        p, port = start(binary, local, pre)
        try:
            st, _ = get(port, "/tasks")
            time.sleep(2.5)
        finally:
            proc_guard.stop(p)
        calls = read_log(log)
        print(f"serve, local mode: {calls}")
        if st != 200 or trims(calls) != 1:
            failures.append(f"local-mode serve: GET /tasks {st}, {trims(calls)} trims: {calls}")
        if LINUX and (len(opts(calls)) < 2 or opts(calls)[-2:] != [(M_MMAP_THRESHOLD, MIB, 1), (M_TRIM_THRESHOLD, MIB, 1)]):
            failures.append(f"local-mode serve did not end with its own 1 MiB calls on one thread: {calls}")
        runtime_seen = False
        for args in [["task", "list", "--all"], ["task", "list", "--json"], ["search", "alpha"],
                     ["artifact", "show", art], ["task", "create", "One more", "-q"], ["--help"]]:
            run(binary, root, args, extra=pre)
            calls = read_log(log)
            print(f"{' '.join(args[:2])}: {calls}")
            if trims(calls):
                failures.append(f"`{' '.join(args)}` trimmed its heap: {calls}")
            if any(c[1] in SERVE.values() for c in opts(calls)):
                failures.append(f"`{' '.join(args)}` set serve's thresholds: {calls}")
            if any(c[0] in RUNTIME and c[1] != RUNTIME[c[0]] for c in opts(calls)):
                failures.append(f"`{' '.join(args)}` set thresholds other than the runtime's: {calls}")
            runtime_seen = runtime_seen or sorted(opts(calls)) == sorted((k, v, 1) for k, v in RUNTIME.items())
        if LINUX and not runtime_seen:
            failures.append("no other command showed the runtime's own mallopt calls, so the shim saw nothing")
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return failures


def main(argv):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("binary")
    ap.add_argument("check", choices=["rss", "mallopt"])
    ap.add_argument("--tasks", type=int, default=10000)
    ap.add_argument("--clients", type=int, default=4)
    ap.add_argument("--secs", type=float, default=6)
    ap.add_argument("--bound", type=int, default=80)
    args = ap.parse_args(argv[1:])
    binary = os.path.abspath(args.binary)
    failures = check_rss(binary, args) if args.check == "rss" else check_mallopt(binary)
    for f in failures:
        print(f"FAIL: {f}")
    print("ok" if not failures else f"{len(failures)} failures")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
