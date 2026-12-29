#!/usr/bin/env python3
"""Differential test of the `gest serve` command: the Rust oracle against the port's binary.

    web_serve_diff.py PORT_BINARY [SCENARIO ...]

Each scenario runs once per binary, each in its own fresh sandbox made by web_diff.py's `setup`
(HOME, XDG_*, TMPDIR in the sandbox, the network blocked by proxy variables). A server that
starts is sent a request or two and then a signal. What is compared, after normalising the
sandbox path, the port, request times, thread ids and CSRF keys:

- the exit status (a signal shows as its negative number), stdout and stderr;
- whether the reload socket file is left behind;
- the global config file (the CSRF key the command saves on first start);
- the requests' answers.

Every server started is stopped and reaped (proc_guard), also when the script fails or is
killed. Prints the differences and exits 1 when there are any.
"""
import base64, hashlib, hmac, os, re, shutil, signal, socket, struct, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import proc_guard  # noqa: E402
import rename  # noqa: E402
import web_diff  # noqa: E402
import port_norm  # noqa: E402

ORACLE = os.path.abspath(web_diff.ORACLE)


def free_port():
    return web_diff.free_port()


def norm(text, root, port):
    t = text.replace(root, "<ROOT>").replace(os.path.realpath(root), "<ROOT>")
    if port:
        t = port_norm.sub_text(t, port)
    t = re.sub(r" \d+(\.\d)?m?s\n", " <MS>\n", t)
    t = re.sub(r"\(\d+\) panicked", "(<TID>) panicked", t)
    t = re.sub(r"[0-9a-f]{64}", "<KEY>", t)
    t = re.sub(r"\r\ndate: [^\r]*", "\r\ndate: <DATE>", t)
    t = re.sub(r"'nonce-[^']*'", "'nonce-<N>'", t)
    t = re.sub(r"gest_csrf=[^;\r]*", "gest_csrf=<C>", t)
    return t


# How long a server may take to start taking connections. A loaded machine has been seen to need
# more than 10 s for the oracle's `serve`; a server that is still not up by then fails the
# scenario (and is still stopped).
START_SECS = 180


def wait_up(p, port, host="127.0.0.1", secs=START_SECS):
    """True once `port` takes connections; False when `p` exits first or `secs` pass."""
    deadline = time.time() + secs
    while time.time() < deadline:
        if p.poll() is not None:
            return False
        try:
            socket.create_connection((host, port), timeout=0.2).close()
            return True
        except OSError:
            time.sleep(0.03)
    return False


def request(port, data, host="127.0.0.1"):
    s = socket.create_connection((host, port), timeout=3)
    s.sendall(data)
    buf = b""
    try:
        while True:
            c = s.recv(65536)
            if not c:
                buf += b"<<FIN>>"
                break
            buf += c
    except socket.timeout:
        buf += b"<<OPEN>>"
    except ConnectionResetError:
        buf += b"<<RST>>"
    s.close()
    return buf.decode("latin-1")


GET = b"GET /nowhere HTTP/1.1\r\nhost: x\r\nconnection: close\r\n\r\n"


def local_project(binary, root):
    """A local-mode project (`init --local`) with one task; returns its sidecar file."""
    env = web_diff.env_for(root)
    run = lambda *a: subprocess.run([binary, *a], cwd=f"{root}/proj", env=env, capture_output=True, timeout=60)
    run("init", "--local")
    run("task", "create", "Alpha", "-d", "", "-q")
    d = f"{root}/proj/.gest/task"
    return os.path.join(d, sorted(os.listdir(d))[0])


GOOD_KEY = "00112233445566778899aabbccddeeff00112233445566778899aabbccddeeff"


def mint_cookie(key_hex):
    """A CSRF cookie and its form token, signed with `key_hex` as gest signs them:
    `<token>.<issued_at, 8 bytes big-endian>.<HMAC-SHA256(key, token bytes + issued bytes)>`,
    each part base64url without padding."""
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=")
    raw = bytes(range(32))
    issued = struct.pack(">Q", int(time.time()))
    tag = hmac.new(bytes.fromhex(key_hex), raw + issued, hashlib.sha256).digest()
    token = b64(raw)
    return token + b"." + b64(issued) + b"." + b64(tag), token


def events_pings(port, gest_dir, gap):
    """Open `/events`, change two files in `gest_dir` `gap` seconds apart, and count the pings
    the stream sends in the next 2.5 s. The stream opens 1 s after the start: the reload socket
    made in `.gest/` at startup is a change too, and a stream opened in the first 0.05 s or so
    gets its ping, from either binary."""
    time.sleep(1.0)
    s = socket.create_connection(("127.0.0.1", port), timeout=3)
    s.sendall(b"GET /events HTTP/1.1\r\nhost: x\r\n\r\n")
    buf = b""
    while b"\r\n\r\n" not in buf:
        c = s.recv(65536)
        if not c:
            break
        buf += c
    time.sleep(0.5)
    for k in range(2):
        with open(os.path.join(gest_dir, f"touch{k}.yaml"), "w") as f:
            f.write("x\n")
        time.sleep(gap)
    s.settimeout(0.2)
    deadline = time.time() + 2.5
    while time.time() < deadline:
        try:
            c = s.recv(65536)
            if not c:
                break
            buf += c
        except socket.timeout:
            pass
    s.close()
    return f"pings={buf.count(b'data: reload')}"


def corrupt(path):
    text = open(path).read()
    open(path, "w").write(re.sub(r"^id: .*$", "id: NOT-AN-ID", text, flags=re.M))


def scenario(name, binary, root):
    """Run one scenario; a dict of what to compare."""
    env = web_diff.env_for(root)
    port = free_port()
    cwd = f"{root}/proj"
    args = ["serve", "--no-open", "--port", str(port)]
    sig = signal.SIGTERM
    host = "127.0.0.1"
    out = {}
    held = None
    actions = [GET]
    config = f"{root}/home/.config/gest/config.toml"
    sidecar = None
    if name == "sigint_verbose":
        args = ["-vv", *args]
        sig = signal.SIGINT
    elif name == "sigterm":
        pass
    elif name == "port_taken":
        held = socket.socket()
        held.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        held.bind(("127.0.0.1", port))
        held.listen(1)
    elif name == "bind_ipv6":
        args = ["serve", "--no-open", "--bind", "::1", "--port", str(port)]
        host = "::1"
    elif name == "host_alias":
        args = ["serve", "--no-open", "--host", "127.0.0.1", "-p", str(port)]
    elif name == "bad_bind":
        args = ["serve", "--no-open", "--bind", "nope"]
    elif name == "outside_project":
        cwd = f"{root}/tmp"
    elif name == "bad_key_in_config":
        os.makedirs(os.path.dirname(config), exist_ok=True)
        open(config, "w").write('[serve]\ncsrf_signing_key = "zz"\nport = 1\n\n[other]\nx = 1\n')
    elif name == "serve_not_a_table":
        os.makedirs(os.path.dirname(config), exist_ok=True)
        open(config, "w").write('serve = 3\n')
        args = ["-v", *args]
    elif name == "config_unwritable":
        env = dict(env, GEST_CONFIG=f"{root}/home/.gitconfig/nested/config.toml")
        args = ["-v", *args]
    elif name == "config_port_and_level":
        os.makedirs(os.path.dirname(config), exist_ok=True)
        open(config, "w").write(f'[serve]\nport = {port}\nlog_level = "debug"\nopen = false\n')
        args = ["serve"]
    elif name == "store_panic":
        sidecar = local_project(binary, root)
        args = ["-v", *args]
    elif name == "good_key_in_config":
        # A configured key that parses is used: a cookie signed with it passes the CSRF layer
        # (no new cookie, and the POST reaches the 404 fallback), and the config is left as it is.
        os.makedirs(os.path.dirname(config), exist_ok=True)
        open(config, "w").write(f'[serve]\ncsrf_signing_key = "{GOOD_KEY}"\n')
        args = ["-v", *args]
        cookie, token = mint_cookie(GOOD_KEY)
        body = b"_csrf=" + token
        actions = [b"GET / HTTP/1.1\r\nhost: x\r\nconnection: close\r\ncookie: gest_csrf=" + cookie + b"\r\n\r\n",
                   b"POST /nowhere HTTP/1.1\r\nhost: x\r\nconnection: close\r\ncookie: gest_csrf=" + cookie +
                   b"\r\ncontent-type: application/x-www-form-urlencoded\r\ncontent-length: " + str(len(body)).encode() +
                   b"\r\n\r\n" + body]
    elif name in ("debounce_flag", "debounce_default"):
        # Two file changes in .gest/ 1.2 s apart: two pings with `--debounce-ms 400`, one with
        # the default 2000 ms.
        local_project(binary, root)
        gest_dir = f"{root}/proj/.gest"
        if name == "debounce_flag":
            args = [*args, "--debounce-ms", "400"]
        actions = [lambda port: events_pings(port, gest_dir, 1.2)]
    else:
        raise SystemExit(f"unknown scenario {name}")
    p = proc_guard.popen([binary, *args], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    o, e = b"", b""
    try:
        up = False if held else wait_up(p, port, host)
        if not held and not up and p.poll() is None:
            # Still running but never took a connection: a failure, not a hang.
            out["start"] = "did not take connections"
            p.send_signal(sig)
        if up:
            replies = []
            if sidecar:
                cookie, token = web_diff.tokens(port)
                corrupt(sidecar)
                body = b"_csrf=" + token
                post = (b"POST /nowhere HTTP/1.1\r\nhost: x\r\ncookie: gest_csrf=" + cookie +
                        b"\r\ncontent-type: application/x-www-form-urlencoded\r\ncontent-length: " +
                        str(len(body)).encode() + b"\r\n\r\n" + body)
                actions = [post, post]
            for a in actions:
                replies.append(a(port) if callable(a) else request(port, a, host))
            replies.append(request(port, GET, host))
            out["replies"] = "\n".join(norm(web_diff.normalise(r.encode("latin-1"), port).decode("latin-1"), root, port) for r in replies)
            time.sleep(0.2)
            p.send_signal(sig)
        try:
            o, e = p.communicate(timeout=60)
        except subprocess.TimeoutExpired:
            out["stop"] = "still running 60 s after the signal"
            p.kill()
            o, e = p.communicate()
    finally:
        proc_guard.stop(p, signal.SIGKILL, 5)
        if held:
            held.close()
    out["status"] = str(p.returncode)
    if binary == ORACLE:
        # The oracle's output as the port names itself (port/rename.tsv).
        o, e = rename.forward(o, args), rename.forward(e, args)
    out["stdout"] = norm(o.decode(errors="replace"), root, port)
    out["stderr"] = norm(e.decode(errors="replace"), root, port)
    sock = f"{root}/proj/.gest/web.sock" if sidecar else f"{root}/home/.local/share/gest/web.sock"
    out["socket_left"] = str(os.path.exists(sock))
    out["config"] = norm(open(config).read(), root, port) if os.path.exists(config) else "<none>"
    return out


SCENARIOS = ["sigint_verbose", "sigterm", "port_taken", "bind_ipv6", "host_alias", "bad_bind", "outside_project",
             "bad_key_in_config", "serve_not_a_table", "config_unwritable", "config_port_and_level", "store_panic",
             "good_key_in_config", "debounce_flag", "debounce_default"]


def main(argv):
    if len(argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    port_bin = os.path.abspath(argv[1])
    names = argv[2:] or SCENARIOS
    bad = 0
    for name in names:
        got = {}
        for who, binary in [("rust", ORACLE), ("blood", port_bin)]:
            root = tempfile.mkdtemp(prefix="gsd", dir="/tmp")
            try:
                web_diff.setup(root)
                # web_diff's setup leaves the oracle's config behind; start each side without one.
                shutil.rmtree(f"{root}/home/.config/gest", ignore_errors=True)
                got[who] = scenario(name, binary, root)
            finally:
                shutil.rmtree(root, ignore_errors=True)
        r, b = got["rust"], got["blood"]
        # Every key of either side; a server that never took connections or would not stop is a
        # difference even when both sides agree.
        diffs = [k for k in sorted(set(r) | set(b)) if r.get(k) != b.get(k) or k in ("start", "stop")]
        if diffs:
            bad += 1
            print(f"--- {name}: {', '.join(diffs)}")
            for k in diffs:
                print(f"rust  {k}: {r.get(k)!r}"[:3000])
                print(f"blood {k}: {b.get(k)!r}"[:3000])
        else:
            print(f"ok {name} (exit {r['status']})")
    print(f"web_serve_diff: {len(names)} scenarios, {bad} differ")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
