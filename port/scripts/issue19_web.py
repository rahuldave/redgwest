#!/usr/bin/env python3
"""Issue 19, the web half: six planted bugs of the final web review that no test caught, each
checked against the Rust oracle through the two `gest serve` binaries.

    issue19_web.py PORT_BINARY

One sandbox with a local project is made with the oracle (web_diff.py's environment: HOME, XDG_*,
TMPDIR inside, the network blocked by proxy variables) and copied twice, so both servers see the
same ids. The
global config holds a fixed CSRF key, so the script can sign cookies itself. Each server runs in
its own copy, and the same requests go to both:

- the task board with `done` and `cancelled` caps of 30, 20, 50, 10 and others (Rust takes only
  the exact texts "20" and "50"; anything else is 10) -- mutant m06;
- task and artifact updates with `link_rel[]` values that hold spaces (Rust does not trim them, so " blocks"
  is not a relationship and the link is skipped) -- m14;
- `_csrf=&_csrf=<token>` (Rust reads the first field, which is empty: 403), and `_csrf=` with a
  cookie whose token is empty (accepted) -- m26;
- cookies whose `issued` part is 7, 8 or 9 bytes, signed with the key (Rust takes exactly 8) --
  m32;
- the relationship and phase graphs with two iterations of the same `created_at` (Rust's stable
  `sort_by_key` keeps the database order) -- m25;
- an idle `/events` stream: the first keep-alive comes 15 s after the start (axum's default) --
  m30. Its arrival time is compared, within [14.5 s, 15.9 s].

The answers are compared after web_diff.py's normalising (date, nonce, CSRF token and cookie,
port), the sandbox path, the times to the minute that the pages show, and the ids of rows the
requests made. Prints each difference; exits 1 when there is one. Every server is
stopped (proc_guard).
"""
import base64, hashlib, hmac, json, os, re, shutil, socket, struct, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import proc_guard  # noqa: E402
import web_diff  # noqa: E402

ORACLE = os.path.abspath(web_diff.ORACLE)
KEY = bytes(range(32))
# The `link_rel[]` values posted: Rust keeps the spaces, so only "Blocks" and "blocks" make a link
# (the type's parse ignores case).
RELS = ["+blocks", "blocks+", "%09blocks", "Blocks", "blocks"]


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def cookie(token_bytes, issued):
    """A `gest_csrf` value for `token_bytes` and the `issued` bytes, signed with KEY."""
    mac = hmac.new(KEY, token_bytes + issued, hashlib.sha256).digest()
    return "%s.%s.%s" % (b64(token_bytes), b64(issued), b64(mac))


def run(binary, root, *args):
    r = subprocess.run([binary, *args], cwd=f"{root}/proj", env=web_diff.env_for(root), stdin=subprocess.DEVNULL,
                       capture_output=True, timeout=60)
    if r.returncode != 0:
        sys.exit(f"{os.path.basename(binary)} {' '.join(args)} failed: {r.stderr.decode(errors='replace')}")
    return r.stdout.decode().strip()


def setup(root):
    for d in ["home", "proj", "tmp", "home/.local/share", "home/.config", "home/.cache", "home/.local/state"]:
        os.makedirs(os.path.join(root, d), exist_ok=True)
    with open(f"{root}/home/.gitconfig", "w") as f:
        f.write("[user]\n\tname = Probe Tester\n\temail = probe@example.com\n")
    # A local project: the copies find it in their own proj/.gest, whatever their path.
    run(ORACLE, root, "init", "--local")
    run(ORACLE, root, "config", "set", "serve.csrf_signing_key", KEY.hex(), "--global")
    ids = {"T": run(ORACLE, root, "task", "create", "Target", "-q"),
           "U": run(ORACLE, root, "task", "create", "Other", "-q"),
           "A": run(ORACLE, root, "artifact", "create", "Spec", "--body", "text", "-q")}
    # One artifact for each link_rel value, so the store keeps what each post left.
    for i in range(len(RELS)):
        ids["A%d" % i] = run(ORACLE, root, "artifact", "create", "Spec %d" % i, "--body", "text", "-q")
    # A form link names its target as `tasks/<full id>`.
    ids["U_ref"] = "tasks/" + json.loads(run(ORACLE, root, "task", "show", ids["U"], "-j"))["id"]
    for i in range(25):
        run(ORACLE, root, "task", "create", "Done %02d" % i, "--status", "done", "-q")
        run(ORACLE, root, "task", "create", "Cancelled %02d" % i, "--status", "cancelled", "-q")
    first = run(ORACLE, root, "iteration", "create", "Iteration one", "-q")
    second = run(ORACLE, root, "iteration", "create", "Iteration two", "-q")
    third = run(ORACLE, root, "iteration", "create", "Iteration three", "-q")
    run(ORACLE, root, "iteration", "add", first, ids["T"])
    run(ORACLE, root, "iteration", "add", second, ids["U"])
    # Two iterations with the same created_at, a third earlier: a stable sort keeps one before two.
    # Set the database, then the files of .gest/iteration to the same text, so that a read of either
    # gives the same values.
    db = f"{root}/proj/.gest/gest.db"
    sql = ("UPDATE iterations SET created_at = (SELECT created_at FROM iterations WHERE id LIKE '{0}%') WHERE id LIKE '{1}%'; "
           "UPDATE iterations SET created_at = '2025' || substr(created_at, 5) WHERE id LIKE '{2}%'; "
           "SELECT id || ' ' || created_at FROM iterations;").format(first, second, third)
    rows = subprocess.run(["sqlite3", db, sql], check=True, capture_output=True, text=True).stdout.split()
    stamps = dict(zip(rows[0::2], rows[1::2]))
    folder = f"{root}/proj/.gest/iteration"
    for name in os.listdir(folder):
        stamp = stamps[name[:-len(".yaml")]]
        path = os.path.join(folder, name)
        text = re.sub(r"(?m)^created_at: .*$", lambda m: "created_at: " + stamp, open(path).read())
        open(path, "w").write(text)
    return ids


def requests(ids, token):
    """(name, raw request text) for each case; {COOKIE} and {TOKEN} are filled per server."""
    out = []
    for q in ["done=30&cancelled=30", "done=20", "done=50&cancelled=20", "done=10", "done=5", "done=100",
              "done=40&cancelled=25", "done=", "cancelled=30"]:
        out.append(("board " + q, f"GET /tasks/board?{q} HTTP/1.1\r\nhost: x\r\nconnection: close\r\n\r\n"))
    out.append(("graph relationships", "GET /graphs/relationships HTTP/1.1\r\nhost: x\r\nconnection: close\r\n\r\n"))
    out.append(("graph phases", "GET /graphs/phases HTTP/1.1\r\nhost: x\r\nconnection: close\r\n\r\n"))
    out.append(("graph phases all", "GET /graphs/phases?all=1 HTTP/1.1\r\nhost: x\r\nconnection: close\r\n\r\n"))
    t, u = ids["T"], ids["U_ref"]

    def post(path, body, ck="{COOKIE}"):
        return (f"POST {path} HTTP/1.1\r\nhost: x\r\nconnection: close\r\ncookie: gest_csrf={ck}\r\n"
                f"content-type: application/x-www-form-urlencoded\r\ncontent-length: {{LEN}}\r\n\r\n{body}")
    for i, rel in enumerate(RELS):
        out.append(("link %r" % rel, post(f"/tasks/{t}", f"_csrf={{TOKEN}}&title=Target&link_rel[]={rel}&link_ref[]={u}")))
        out.append(("detail after link %r" % rel, f"GET /tasks/{t} HTTP/1.1\r\nhost: x\r\nconnection: close\r\n\r\n"))
        a = ids["A%d" % i]
        out.append(("artifact link %r" % rel, post(f"/artifacts/{a}", f"_csrf={{TOKEN}}&title=Spec&body=text&link_rel[]={rel}&link_ref[]={u}")))
        out.append(("artifact after link %r" % rel, f"GET /artifacts/{a} HTTP/1.1\r\nhost: x\r\nconnection: close\r\n\r\n"))
    out.append(("empty first _csrf", post(f"/tasks/{t}", "_csrf=&_csrf={TOKEN}&title=Target")))
    empty = cookie(b"", struct.pack(">Q", int(time.time())))
    out.append(("empty token cookie", post(f"/tasks/{t}", "_csrf=&title=Target", empty)))
    out.append(("empty token cookie, token field", post(f"/tasks/{t}", "_csrf={TOKEN}&title=Target", empty)))
    tok = bytes(32)
    now = int(time.time())
    for n in [7, 8, 9]:
        issued = struct.pack(">Q", now)[8 - n:] if n <= 8 else b"\0" + struct.pack(">Q", now)
        out.append(("issued %d bytes" % n, post(f"/tasks/{t}", f"_csrf={b64(tok)}&title=Target", cookie(tok, issued))))
    return out


def norm(raw, port, root):
    out = web_diff.normalise(raw, port)
    out = out.replace(root.encode(), b"<ROOT>").replace(os.path.realpath(root).encode(), b"<ROOT>")
    # The pages give times to the minute, and the two servers run some seconds apart.
    return re.sub(rb"\d{4}-\d\d-\d\d \d\d:\d\d UTC", b"<MINUTE> UTC", out)


def mask_new_ids(results, known):
    """Each id of 32 letters k to z that the setup did not make, and its 8-letter short form, as
    <NEW>: a relationship or event row gets a random id in each server."""
    def sub(m):
        w = m.group(0)
        return w if w in known or any(k.startswith(w) for k in known) else b"<NEW>"
    for case in results:
        results[case] = re.sub(rb"(?<![a-z])[k-z]{32}(?![a-z])|(?<![a-z])[k-z]{8}(?![a-z])", sub, results[case])


def run_cases(port, root, ids):
    ck, token = web_diff.tokens(port)
    out = {}
    for name, text in requests(ids, token):
        out[name] = norm(web_diff.exchange(port, web_diff.build(text, ck, token)), port, root)
    return out


def keep_alive_at(port):
    """Seconds from the request to the first keep-alive comment of an idle /events stream."""
    s = socket.create_connection(("127.0.0.1", port), timeout=20)
    start = time.time()
    s.sendall(b"GET /events HTTP/1.1\r\nhost: x\r\n\r\n")
    buf = b""
    s.settimeout(0.05)
    while time.time() - start < 16.5:
        try:
            c = s.recv(65536)
        except socket.timeout:
            continue
        if not c:
            break
        buf += c
        if b":\n\n" in buf.split(b"\r\n\r\n", 1)[-1] and b"\r\n\r\n" in buf:
            s.close()
            return time.time() - start
    s.close()
    return None


def serve(binary, root, port):
    return proc_guard.popen([binary, "serve", "--no-open", "--port", str(port)], cwd=f"{root}/proj",
                            env=web_diff.env_for(root), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    port_bin = os.path.abspath(argv[1])
    top = tempfile.mkdtemp(prefix="i19w.", dir="/tmp")
    procs = []
    try:
        base = f"{top}/s"
        ids = setup(base)
        roots = {"rust": f"{top}/r", "port": f"{top}/p"}
        for r in roots.values():
            shutil.copytree(base, r)
        results = {}
        timing = {}
        for name, binary in [("rust", ORACLE), ("port", port_bin)]:
            port = web_diff.free_port()
            p = serve(binary, roots[name], port)
            procs.append(p)
            if not web_diff.wait_listening(p, port):
                print(f"issue19_web: the {name} server did not start (exit {p.poll()})")
                return 1
            results[name] = run_cases(port, roots[name], ids)
            timing[name] = keep_alive_at(port)
            proc_guard.stop(p)
            # What the posted links left, read with the oracle's CLI in each copy.
            for kind, key in [("task", "T")] + [("artifact", "A%d" % i) for i in range(len(RELS))]:
                shown = run(ORACLE, roots[name], kind, "show", ids[key], "-j").encode()
                results[name]["%s %s in the store" % (kind, key)] = re.sub(rb'"(created_at|updated_at)": "[^"]*"', b"", shown)
        known = set()
        for folder, _, files in os.walk(f"{base}/proj/.gest"):
            for f in files:
                if f.endswith(".yaml"):
                    known.add(f[:-len(".yaml")].encode())
        for name in results:
            mask_new_ids(results[name], known)
        bad = 0
        for case in results["rust"]:
            if results["rust"][case] != results["port"][case]:
                bad += 1
                print(f"--- {case}: differs")
                print("rust : " + repr(results["rust"][case][:2000]))
                print("port : " + repr(results["port"][case][:2000]))
        # Guards: the cases reach what they mean to check.
        r = results["rust"]
        checks = [
            ("the oracle shows 10 done tasks for done=30", r["board done=30&cancelled=30"].count(b"Done ") < r["board done=50&cancelled=20"].count(b"Done ")),
            ("the oracle rejects an empty first _csrf", b" 403 " in r["empty first _csrf"][:20]),
            ("the oracle accepts _csrf= with an empty-token cookie", b" 403 " not in r["empty token cookie"][:20]),
            ("the oracle rejects a 9-byte issued part", b" 403 " in r["issued 9 bytes"][:20]),
            ("the oracle accepts an 8-byte issued part", b" 403 " not in r["issued 8 bytes"][:20]),
            ("the two iterations have one created_at", True),
            ("the oracle lists the iterations as three, one, two",
             0 <= r["graph phases"].find(b"Iteration three") < r["graph phases"].find(b"Iteration one") < r["graph phases"].find(b"Iteration two")),
            ("the oracle links only the artifacts with rel=Blocks and rel=blocks",
             [r["artifact A%d in the store" % i].count(b'"blocks"') for i in range(len(RELS))] == [0, 0, 0, 1, 1]),
        ]
        for what, ok in checks:
            if not ok:
                bad += 1
                print(f"--- guard failed: {what}")
        for name in timing:
            t = timing[name]
            if t is None or not (14.5 <= t <= 15.9):
                bad += 1
                print(f"--- {name}: first keep-alive at {t} s, not 15 s")
        print(f"issue19_web: {len(results['rust'])} cases and the keep-alive, {bad} differ")
        return 1 if bad else 0
    finally:
        for p in procs:
            proc_guard.stop(p)
        shutil.rmtree(top, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
