#!/usr/bin/env python3
"""Differential test of the web server: the Rust oracle against the Blood port, byte for byte.

    web_diff.py setup ROOT
        Make a sandbox in ROOT (an empty directory), run the oracle's `init` there and add a few
        tasks, an artifact and an iteration. The database is ROOT/home/.local/share/gest/gest.db.
    web_diff.py compare ROOT PORT SOCKET
        Start `oracle serve --no-open` in the sandbox, send the same raw requests to it and to the
        port's server on 127.0.0.1:PORT (whose reload socket is SOCKET), normalise the date, the
        CSP nonce, the CSRF token and cookie and the port, and print every difference. Exits 1 on
        a difference, 0 when all match. The oracle is always stopped. Besides the request cases
        it runs the wire cases (`wire_cases`): raw bytes, sent at once or in pieces, maybe with
        a half-close, compared with how the connection ended (FIN, RST or still open).

The run never uses the network: the proxy variables point at a closed port. The oracle runs with
HOME, XDG_*, TMPDIR in the sandbox. Requests that reach `push_html` (POST /api/render-markdown
with a body field) are left out until the pulldown_cmark port has it (WP04-html).

    web_diff.py setup-entities ROOT MODE
    web_diff.py entities ROOT PORT SOCKET MODE
        The entity routes (tasks, artifacts, iterations, graphs) in a local-mode project
        (`init --local`): MODE `empty` (no entities) or `full` (seeded). See web_entities.py.
"""
import os, random, re, socket, subprocess, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proc_guard  # noqa: E402
import port_norm  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ORACLE = os.path.join(HERE, "..", "..", "oracle", "gest-rust")


def env_for(root):
    return {
        "PATH": "/usr/bin:/bin", "HOME": f"{root}/home", "USER": "probe", "LANG": "C.UTF-8", "TZ": "UTC",
        "TERM": "dumb", "NO_COLOR": "1",
        "GIT_CONFIG_GLOBAL": f"{root}/home/.gitconfig", "GIT_CONFIG_NOSYSTEM": "1",
        "XDG_CONFIG_HOME": f"{root}/home/.config", "XDG_DATA_HOME": f"{root}/home/.local/share",
        "XDG_STATE_HOME": f"{root}/home/.local/state", "XDG_CACHE_HOME": f"{root}/home/.cache",
        "TMPDIR": f"{root}/tmp",
        "HTTPS_PROXY": "http://127.0.0.1:9", "HTTP_PROXY": "http://127.0.0.1:9", "ALL_PROXY": "http://127.0.0.1:9",
        "https_proxy": "http://127.0.0.1:9", "http_proxy": "http://127.0.0.1:9", "all_proxy": "http://127.0.0.1:9",
    }


def oracle(root, *args):
    r = subprocess.run([os.path.abspath(ORACLE), *args], cwd=f"{root}/proj", env=env_for(root),
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    if r.returncode != 0:
        sys.exit(f"oracle {' '.join(args)} failed: {r.stderr.decode(errors='replace')}")
    return r.stdout.decode()


def setup(root):
    for d in ["home", "proj", "tmp", "home/.local/share", "home/.config", "home/.cache", "home/.local/state"]:
        os.makedirs(os.path.join(root, d), exist_ok=True)
    with open(f"{root}/home/.gitconfig", "w") as f:
        f.write("[user]\n\tname = Probe Tester\n\temail = probe@example.com\n")
    oracle(root, "init")
    oracle(root, "task", "create", "Alpha <b>&\"quoted\"</b>", "-q")
    oracle(root, "task", "create", "Beta task", "--status", "in-progress", "-q")
    oracle(root, "task", "create", "Gamma done", "--status", "done", "-q")
    oracle(root, "artifact", "create", "Alpha spec", "--body", "# Spec\n\nsome *text*", "-q")
    oracle(root, "iteration", "create", "Sprint alpha", "-q")


def wait_listening(p, port, secs=180):
    """True once `port` on 127.0.0.1 takes connections; False when `p` exits first or `secs`
    pass. A loaded machine has been seen to need more than 10 s for the oracle's start."""
    deadline = time.time() + secs
    while time.time() < deadline:
        if p.poll() is not None:
            return False
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            return True
        except OSError:
            time.sleep(0.05)
    return False


def free_port():
    """A free port for a server this script starts. It is taken at random from 20000 to 39999,
    below macOS's and Linux's ephemeral ranges (49152 and up, 32768 and up on Linux), so that a
    port that another process gets with `bind(0)` between this check and the server's own bind
    cannot be this one. With `bind(0)` here, a busy machine running several suites at once could
    give the oracle a port that another test's server then took."""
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
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def response_end(buf, head_only):
    """The length of the first complete response in buf, or None."""
    i = buf.find(b"\r\n\r\n")
    if i < 0:
        return None
    head = buf[:i].decode("latin-1").lower()
    start = i + 4
    status = int(head.split(" ", 2)[1]) if " " in head else 0
    if head_only or status in (204, 304) or 100 <= status < 200:
        return start
    m = re.search(r"\r\ncontent-length: *(\d+)", head)
    if m:
        n = start + int(m.group(1))
        return n if len(buf) >= n else None
    if "transfer-encoding: chunked" in head:
        j = buf.find(b"\r\n0\r\n\r\n", start - 2)
        return j + 7 if j >= 0 else None
    return None  # read to close


def exchange(port, data, head_only=False, responses=1, wait=3.0):
    """Send data, read `responses` complete responses (or to close, or to the timeout)."""
    s = socket.create_connection(("127.0.0.1", port), timeout=wait)
    s.sendall(data)
    buf = b""
    got = 0
    deadline = time.time() + wait
    try:
        while time.time() < deadline:
            c = s.recv(65536)
            if not c:
                break
            buf += c
            off, got = 0, 0
            while True:
                n = response_end(buf[off:], head_only)
                if n is None:
                    break
                off += n
                got += 1
            if got >= responses:
                break
    except (socket.timeout, ConnectionResetError):
        buf += b"<<RESET-OR-TIMEOUT>>"
    s.close()
    return buf


def sse(port, sock_path, pings):
    """Open /events, send `pings` reload signals, read what arrives within a second."""
    s = socket.create_connection(("127.0.0.1", port), timeout=3)
    s.sendall(b"GET /events HTTP/1.1\r\nhost: x\r\n\r\n")
    buf = b""
    while b"\r\n\r\n" not in buf:
        c = s.recv(65536)
        if not c:
            break
        buf += c
    for _ in range(pings):
        u = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        u.connect(sock_path)
        u.close()
        time.sleep(0.05)
    s.settimeout(0.2)
    deadline = time.time() + 1.0
    while time.time() < deadline:
        try:
            c = s.recv(65536)
            if not c:
                break
            buf += c
        except socket.timeout:
            pass
    s.close()
    return buf


def tokens(port):
    page = exchange(port, b"GET / HTTP/1.1\r\nhost: x\r\nconnection: close\r\n\r\n")
    m = re.search(rb"set-cookie: gest_csrf=([^;\r]*)", page)
    t = re.search(rb'<meta name="csrf-token" content="([^"]*)"', page)
    return (m.group(1) if m else b""), (t.group(1) if t else b"")


def normalise(raw, port):
    out = port_norm.sub_bytes(raw, port)
    out = re.sub(rb"\r\ndate: [^\r]*", b"\r\ndate: <DATE>", out)
    for nonce in set(re.findall(rb"'nonce-([A-Za-z0-9_\-+/=]+)'", out)):
        out = out.replace(nonce, b"<NONCE>")
    for cookie in set(re.findall(rb"gest_csrf=([^;\r\s]+)", out)):
        tok = cookie.split(b".")[0]
        out = out.replace(cookie, b"<COOKIE>")
        if tok:
            out = out.replace(tok, b"<TOKEN>")
    for tok in set(re.findall(rb'<meta name="csrf-token" content="([^"<]+)"', out)):
        out = out.replace(tok, b"<TOKEN>")
    return out


def cases():
    c = "connection: close\r\n"
    form = "content-type: application/x-www-form-urlencoded\r\n"
    big_header = "x-big: " + "a" * 420000 + "\r\n"
    return [
        ("dashboard", f"GET / HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("dashboard_fragment", f"GET /_dashboard HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("dashboard_head", f"HEAD / HTTP/1.1\r\nhost: x\r\n{c}\r\n", True),
        ("dashboard_with_cookie", f"GET /_dashboard HTTP/1.1\r\nhost: x\r\ncookie: gest_csrf={{COOKIE}}\r\n{c}\r\n"),
        ("search_page", f"GET /search?q=alpha HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("search_empty", f"GET /search HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("search_blank_q", f"GET /search?q= HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("search_escaped", f"GET /search?q=%3Cb%3E HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("api_search", f"GET /api/search?q=alp HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("api_search_blank", f"GET /api/search?q= HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("api_search_none", f"GET /api/search HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("api_search_dup", f"GET /api/search?q=a&q=b HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("api_search_plus", f"GET /api/search?q=beta+task HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("static_forms", f"GET /static/forms.js HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("static_live", f"GET /static/live.js HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("static_head", f"HEAD /static/live.js HTTP/1.1\r\nhost: x\r\n{c}\r\n", True),
        ("static_conditional", f"GET /static/live.js HTTP/1.1\r\nhost: x\r\nif-none-match: \"x\"\r\nif-modified-since: Wed, 21 Oct 2099 07:28:00 GMT\r\n{c}\r\n"),
        ("static_missing", f"GET /static/nope.js HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("static_template", f"GET /static/base.html HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("static_encoded", f"GET /static/%6Cive.js HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("static_dir", f"GET /static/ HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("avatar_bad", f"GET /avatars/..%2Fescape HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("avatar_utf8", f"GET /avatars/%ff HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("avatar_too_long", f"GET /avatars/{'a' * 65} HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("not_found", f"GET /nowhere HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("not_found_trailing", f"GET /tasks/ HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("not_found_double_slash", f"GET //api/search HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("not_found_head", f"HEAD /nowhere HTTP/1.1\r\nhost: x\r\n{c}\r\n", True),
        ("method_not_allowed", f"GET /api/render-markdown HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("method_not_allowed_head", f"HEAD /api/render-markdown HTTP/1.1\r\nhost: x\r\n{c}\r\n", True),
        ("method_put", f"PUT /_dashboard HTTP/1.1\r\nhost: x\r\ncontent-length: 0\r\n{c}\r\n"),
        ("method_lowercase", f"get / HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("post_no_csrf", f"POST / HTTP/1.1\r\nhost: x\r\ncontent-length: 0\r\n{c}\r\n"),
        ("post_unknown_no_csrf", f"POST /nowhere HTTP/1.1\r\nhost: x\r\ncontent-length: 0\r\n{c}\r\n"),
        ("post_bad_token", f"POST /api/render-markdown HTTP/1.1\r\nhost: x\r\ncookie: gest_csrf={{COOKIE}}\r\n{form}content-length: {{LEN}}\r\n{c}\r\n_csrf=wrong"),
        ("post_header_token_missing_body", f"POST /api/render-markdown HTTP/1.1\r\nhost: x\r\ncookie: gest_csrf={{COOKIE}}\r\nx-csrf-token: {{TOKEN}}\r\n{form}content-length: {{LEN}}\r\n{c}\r\nnobody=1"),
        ("post_missing_field", f"POST /api/render-markdown HTTP/1.1\r\nhost: x\r\ncookie: gest_csrf={{COOKIE}}\r\n{form}content-length: {{LEN}}\r\n{c}\r\n_csrf={{TOKEN}}"),
        ("post_duplicate_field", f"POST /api/render-markdown HTTP/1.1\r\nhost: x\r\ncookie: gest_csrf={{COOKIE}}\r\n{form}content-length: {{LEN}}\r\n{c}\r\n_csrf={{TOKEN}}&body=a&body=b"),
        ("post_wrong_type", f"POST /api/render-markdown HTTP/1.1\r\nhost: x\r\ncookie: gest_csrf={{COOKIE}}\r\ncontent-type: text/plain\r\ncontent-length: {{LEN}}\r\n{c}\r\n_csrf={{TOKEN}}"),
        ("post_unknown_with_csrf", f"POST /nowhere HTTP/1.1\r\nhost: x\r\ncookie: gest_csrf={{COOKIE}}\r\n{form}content-length: {{LEN}}\r\n{c}\r\n_csrf={{TOKEN}}"),
        ("post_chunked", f"POST /nowhere HTTP/1.1\r\nhost: x\r\ncookie: gest_csrf={{COOKIE}}\r\n{form}transfer-encoding: chunked\r\n{c}\r\n{{CHUNKED}}"),
        ("post_expect_continue", f"POST /api/render-markdown HTTP/1.1\r\nhost: x\r\ncookie: gest_csrf={{COOKIE}}\r\n{form}expect: 100-continue\r\ncontent-length: {{LEN}}\r\n{c}\r\n_csrf={{TOKEN}}"),
        ("post_expect_empty", f"POST /nowhere HTTP/1.1\r\nhost: x\r\ncookie: gest_csrf={{COOKIE}}\r\nexpect: 100-continue\r\ncontent-length: 0\r\n{c}\r\n"),
        ("get_expect_continue", f"GET /_dashboard HTTP/1.1\r\nhost: x\r\nexpect: 100-continue\r\ncontent-length: 5\r\n{c}\r\nhello"),
        ("post_render_markdown", f"POST /api/render-markdown HTTP/1.1\r\nhost: x\r\ncookie: gest_csrf={{COOKIE}}\r\n{form}content-length: {{LEN}}\r\n{c}\r\n_csrf={{TOKEN}}&body=%2A%2Ahi%2A%2A+%3Cscript+nonce%3D%22__CSP_NONCE__%22%3Ex%3C%2Fscript%3E%0A%0A~~s~~%0A%0A-+%5B+%5D+t%0A-+%5Bx%5D+u%0A%0A%7Ca%7Cb%7C%0A%7C-%7C-%7C%0A%7C1%7C2%7C%0A%0A%5Bfoot%5D%5E1+%22q%22+__CSRF_TOKEN__"),
        ("post_render_markdown_empty", f"POST /api/render-markdown HTTP/1.1\r\nhost: x\r\ncookie: gest_csrf={{COOKIE}}\r\n{form}content-length: {{LEN}}\r\n{c}\r\nbody=&_csrf={{TOKEN}}"),
        ("post_render_markdown_header_token", f"POST /api/render-markdown HTTP/1.1\r\nhost: x\r\ncookie: gest_csrf={{COOKIE}}\r\nx-csrf-token: {{TOKEN}}\r\n{form}content-length: {{LEN}}\r\n{c}\r\nbody=%23+h"),
        ("post_oversized", f"POST /api/render-markdown HTTP/1.1\r\nhost: x\r\ncookie: gest_csrf={{COOKIE}}\r\n{form}content-length: {{LEN}}\r\n{c}\r\n_csrf={{TOKEN}}&body={'a' * 2100000}"),
        ("http10", "GET /_dashboard HTTP/1.0\r\n\r\n"),
        ("http10_keep_alive", "GET /static/live.js HTTP/1.0\r\nconnection: keep-alive\r\n\r\n"),
        ("keep_alive_pipelined", "GET /static/live.js HTTP/1.1\r\nhost: x\r\n\r\nGET /api/search?q=beta HTTP/1.1\r\nhost: x\r\nconnection: close\r\n\r\n", False, 2),
        ("connection_close_is_sticky", "GET /static/live.js HTTP/1.1\r\nhost: x\r\nconnection: close\r\nconnection: keep-alive\r\n\r\nGET /api/search?q=beta HTTP/1.1\r\nhost: x\r\nconnection: close\r\n\r\n", False, 2),
        ("expect_mixed_case", f"POST /api/render-markdown HTTP/1.1\r\nhost: x\r\ncookie: gest_csrf={{COOKIE}}\r\n{form}expect: 100-CONTINUE\r\ncontent-length: {{LEN}}\r\n{c}\r\n_csrf={{TOKEN}}"),
        ("cl_then_te_closes", "POST /nowhere HTTP/1.1\r\nhost: x\r\ncontent-length: 5\r\ntransfer-encoding: chunked\r\n\r\n0\r\n\r\nGET /api/search?q=beta HTTP/1.1\r\nhost: x\r\nconnection: close\r\n\r\n", False, 2),
        ("upgrade_pipelined", "GET /static/live.js HTTP/1.1\r\nhost: x\r\nconnection: upgrade\r\nupgrade: websocket\r\n\r\nGET /api/search?q=beta HTTP/1.1\r\nhost: x\r\nconnection: close\r\n\r\n", False, 2),
        ("pipelined_three", "GET /api/search?q=a HTTP/1.1\r\nhost: x\r\n\r\nHEAD /static/live.js HTTP/1.1\r\nhost: x\r\n\r\nGET /nowhere HTTP/1.1\r\nhost: x\r\nconnection: close\r\n\r\n", False, 3),
        ("absolute_form", f"GET http://example.com/api/search?q=alp HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("lf_only", "GET /api/search?q=alp HTTP/1.1\nhost: x\nconnection: close\n\n"),
        ("bad_request_line", "GARBAGE\r\n\r\n"),
        ("bad_version", "GET / HTTP/2.0\r\n\r\n"),
        ("bad_header", "GET / HTTP/1.1\r\nbad header\r\n\r\n"),
        ("bad_content_length", f"POST /nowhere HTTP/1.1\r\nhost: x\r\ncontent-length: 1x\r\n{c}\r\n"),
        ("big_header_ok", f"GET /api/search?q=alp HTTP/1.1\r\nhost: x\r\n{big_header}{c}\r\n"),
        # Review finding 10: the boundaries and shapes no test held.
        ("uri_at_limit", f"GET /{'a' * 65533} HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("uri_over_limit", f"GET /{'a' * 65534} HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("path_quote", f"GET /\"x HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("body_at_limit", f"POST /api/render-markdown HTTP/1.1\r\nhost: x\r\ncookie: gest_csrf={{COOKIE}}\r\n{form}content-length: {{LEN}}\r\n{c}\r\n_csrf={{TOKEN}}&body={{PAD:2097152}}"),
        ("body_over_limit", f"POST /api/render-markdown HTTP/1.1\r\nhost: x\r\ncookie: gest_csrf={{COOKIE}}\r\n{form}content-length: {{LEN}}\r\n{c}\r\n_csrf={{TOKEN}}&body={{PAD:2097153}}"),
        ("form_type_charset", f"POST /api/render-markdown HTTP/1.1\r\nhost: x\r\ncookie: gest_csrf={{COOKIE}}\r\ncontent-type: application/x-www-form-urlencoded; charset=utf-8\r\ncontent-length: {{LEN}}\r\n{c}\r\n_csrf={{TOKEN}}&body="),
        ("content_length_list", f"POST /nowhere HTTP/1.1\r\nhost: x\r\ncookie: gest_csrf={{COOKIE}}\r\n{form}content-length: {{LEN}}, {{LEN}}\r\n{c}\r\n_csrf={{TOKEN}}"),
        ("events_list_cl", "GET /events HTTP/1.0\r\ncontent-length: 0, 0\r\n\r\n"),
        ("empty_task_segment", f"GET /tasks//edit HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("empty_iteration_segment", f"GET /iterations//board HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("empty_segment_options", f"OPTIONS /tasks//edit HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("bad_header_http10", "GET / HTTP/1.0\r\nbad header\r\n\r\n"),
        ("empty_segment_post", f"POST /tasks//edit HTTP/1.1\r\nhost: x\r\ncontent-length: 0\r\n{c}\r\n"),
        # http's Uri::from_shared: authority-form, other schemes, authorities it rejects, and
        # httparse's UTF-8 rule for the target (a lone surrogate stands for one raw byte).
        ("authority_form", f"GET iterations HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("authority_form_delete", f"DELETE u HTTP/1.1\r\nhost: x\r\n{form}{c}\r\n"),
        ("authority_two_colons", f"GET a:b:c HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("absolute_bad_authority", "POST http://`/x?y HTTP/1.0\r\nhost: x\r\n\r\n"),
        ("absolute_other_scheme", f"GET Foo+1://h:80/api/search?q=alp HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("absolute_empty_scheme", f"GET ://h/api/search?q=alp HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("absolute_query_only", f"GET HTTP://h?q=alp HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("absolute_userinfo_percent", f"GET http://u%41@h/api/search?q=alp HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("absolute_host_percent", f"GET http://h%41/api/search?q=alp HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
        ("target_not_utf8_partial", "GET /t\udc94ks/ HTTP/1.0\r\nconnetion: clos"),
        ("error_after_http10_keep_alive", "GET /static/live.js HTTP/1.0\r\nconnection: keep-alive\r\n\r\nGARBAGE\r\n\r\n", False, 2),
        ("target_not_utf8", f"GET /t\udcd0 HTTP/1.1\r\nhost: x\r\n{c}\r\n"),
    ]


def wire_cases():
    """Raw exchanges whose end matters: (name, pieces, half_close). Each piece is sent 200 ms
    after the last. Only shapes whose outcome does not hang on timing are here (a complete
    message followed at once by a half-close races in Rust too)."""
    cases = []
    for m in ["GET", "POST"]:
        h = f"{m} /nowhere HTTP/1.1\r\nhost: x\r\n"
        te = h + "transfer-encoding: chunked\r\n\r\n"
        cases += [
            (f"{m}_chunked_bad_size", [te + "zz\r\n"], False),
            (f"{m}_chunked_cr_cr", [te + "0\r\r\n"], False),
            (f"{m}_chunked_overflow", [te + "10000000000000000\r\n"], False),
            (f"{m}_chunked_lf_only", [te + "3\nabc\r\n0\r\n\r\n"], False),
            (f"{m}_chunked_lf_in_ext", [te + "3;a\nabc\r\n0\r\n\r\n"], False),
            (f"{m}_chunked_ext", [te + "3;a=b\r\nabc\r\n0\r\n\r\n"], False),
            (f"{m}_chunked_long_ext", [te + "3;" + "e" * 16400 + "\r\nabc\r\n0\r\n\r\n"], False),
            (f"{m}_chunked_lws", [te + "3 \t \r\nabc\r\n0\r\n\r\n"], False),
            (f"{m}_chunked_leading_zeros", [te + "000000000000000000003\r\nabc\r\n00\r\n\r\n"], False),
            (f"{m}_chunked_trailers", [te + "3\r\nabc\r\n0\r\nx-t: 1\r\n\r\n" + h + "connection: close\r\n\r\n"], False),
            (f"{m}_chunked_bad_trailer", [te + "3\r\nabc\r\n0\r\nx t: 1\r\n\r\n"], False),
            (f"{m}_chunked_long_trailers", [te + "3\r\nabc\r\n0\r\nx-t: " + "t" * 16400 + "\r\n\r\n"], False),
            (f"{m}_chunked_partial", [te + "5\r\nab"], False),
            (f"{m}_length_partial", [h + "content-length: 10\r\n\r\nabc"], False),
            (f"{m}_length_partial_half_close", [h + "content-length: 10\r\n\r\nabc"], True),
            (f"{m}_cl_then_te", [h + "content-length: 50\r\ntransfer-encoding: chunked\r\n\r\n3\r\nabc\r\n0\r\n\r\n"], False),
            (f"{m}_te_then_cl", [h + "transfer-encoding: chunked\r\ncontent-length: 50\r\n\r\n3\r\nabc\r\n0\r\n\r\n"], False),
            (f"{m}_expect_no_body", [h + "expect: 100-continue\r\ncontent-length: 3\r\n\r\n"], False),
            (f"{m}_expect_body", [h + "expect: 100-continue\r\ncontent-length: 3\r\n\r\nabc"], False),
            (f"{m}_http10_body", [f"{m} /nowhere HTTP/1.0\r\nhost: x\r\ncontent-length: 3\r\n\r\nabc"], False),
            (f"{m}_body_then_pipelined", [h + "content-length: 10\r\n\r\nhelloworld" + h + "\r\n"], False),
        ]
    cases += [
        ("partial_head_waits", ["GET / HTTP/1.1\r\nhost: x\r\n!\r\n"], False),
        ("partial_head_half_close", ["GET / HTTP/1.1\r\nhost: x\r\n!\r\n"], True),
        ("garbage_then_newline", ["GARBAGE", "\r\n"], False),
        ("garbage_newline_at_once", ["GARBAGE\r\n"], False),
        ("bad_method_byte", ["G@T / HTTP/1.1\r\n"], False),
        ("h2_preface_partial", ["PRI * HTTP/2.0\r\n\r\nSM"], False),
        ("h2_preface_partial_half_close", ["PRI * HTTP/2.0\r\n\r\nSM"], True),
        ("content_length_plus", ["POST /nowhere HTTP/1.1\r\nhost: x\r\ncontent-length: +3\r\n\r\nabc"], False),
        ("content_length_same_twice", ["POST /nowhere HTTP/1.1\r\nhost: x\r\ncontent-length: 3\r\ncontent-length: 3\r\n\r\nabc"], False),
        ("content_length_differ", ["POST /nowhere HTTP/1.1\r\nhost: x\r\ncontent-length: 3\r\ncontent-length: 4\r\n\r\nabc"], False),
        ("content_length_max", ["POST /nowhere HTTP/1.1\r\nhost: x\r\ncontent-length: 18446744073709551615\r\n\r\nabc"], False),
        ("content_length_max_less_1", ["POST /nowhere HTTP/1.1\r\nhost: x\r\ncontent-length: 18446744073709551614\r\n\r\nabc"], False),
        ("content_length_max_less_2", ["POST /nowhere HTTP/1.1\r\nhost: x\r\ncontent-length: 18446744073709551613\r\n\r\nabc"], False),
        ("bad_header_unread_bytes", ["GET / HTTP/1.1\r\nbad header\r\n\r\n" + "x" * 100000], False),
        ("leading_newlines", ["\r\n\r\nGET /nowhere HTTP/1.1\r\nhost: x\r\n\r\n"], False),
        ("only_newlines_half_close", ["\r\n\r\n"], True),
        ("nothing_half_close", [""], True),
        # 1,000,000 bytes, so the blank line never fits in the buffer: with 440,000 the answer
        # hung on how much one read took (hyper reads the spare capacity, which can pass the
        # limit), 404 or 431, on both sides.
        ("head_over_buffer_limit", ["GET /nowhere HTTP/1.1\r\nx-a: " + "a" * 1000000 + "\r\n\r\n"], False),
        ("pipelined_close_in_middle", ["GET /nowhere HTTP/1.1\r\nhost: x\r\n\r\nGET /nowhere HTTP/1.1\r\nhost: x\r\nconnection: close\r\n\r\nGET /nowhere HTTP/1.1\r\nhost: x\r\n\r\n"], False),
        ("head_split_in_blank_line", ["GET /nowhere HTTP/1.1\r\nhost: x\r\n\r", "\n"], False),
    ]
    return cases


def wire(port, pieces, half_close, wait=1.5):
    """Send the pieces, maybe half-close, read to the end; the bytes and how it ended."""
    s = socket.create_connection(("127.0.0.1", port), timeout=wait)
    for i, piece in enumerate(pieces):
        if i:
            time.sleep(0.2)
        try:
            s.sendall(piece.encode())
        except OSError:
            break
    if half_close:
        try:
            s.shutdown(socket.SHUT_WR)
        except OSError:
            pass
    buf, end = b"", "OPEN"
    deadline = time.time() + wait
    try:
        while time.time() < deadline:
            s.settimeout(max(0.01, deadline - time.time()))
            c = s.recv(65536)
            if not c:
                end = "FIN"
                break
            buf += c
    except socket.timeout:
        pass
    except ConnectionResetError:
        end = "RST"
    s.close()
    return buf + f"<<{end}>>".encode()


# Cases whose answer comes before the server has read all the client sent. hyper (and the port)
# writes the answer, shuts the write side (FIN), then closes with unread bytes, which sends RST.
# Whether the client reads the FIN before the RST arrives is the client's own timing, so these
# compare with FIN and RST taken as the same end.
RACY_CLOSE = {"wire_bad_header_unread_bytes", "wire_head_over_buffer_limit"}


def same_end(name, a, b):
    if name in RACY_CLOSE:
        return a.replace(b"<<RST>>", b"<<FIN>>") == b.replace(b"<<RST>>", b"<<FIN>>")
    return a == b


def run_wire(port):
    return {f"wire_{name}": normalise(wire(port, pieces, half), port) for name, pieces, half in wire_cases()}


def sse10(port, sock_path):
    """/events over HTTP/1.0 (a close-delimited stream): the head and one ping."""
    s = socket.create_connection(("127.0.0.1", port), timeout=3)
    s.sendall(b"GET /events HTTP/1.0\r\n\r\n")
    buf = b""
    while b"\r\n\r\n" not in buf:
        c = s.recv(65536)
        if not c:
            break
        buf += c
    u = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    u.connect(sock_path)
    u.close()
    s.settimeout(0.2)
    deadline = time.time() + 1.0
    while time.time() < deadline and b"reload" not in buf:
        try:
            c = s.recv(65536)
            if not c:
                break
            buf += c
        except socket.timeout:
            pass
    s.close()
    return buf


def build(text, cookie, token):
    text = text.replace("{COOKIE}", cookie.decode()).replace("{TOKEN}", token.decode())
    if "{CHUNKED}" in text:
        body = f"_csrf={token.decode()}"
        text = text.replace("{CHUNKED}", f"{len(body):x}\r\n{body}\r\n0\r\n\r\n")
    m = re.search(r"\{PAD:(\d+)\}", text)
    if m:
        head, _, body = text.partition("\r\n\r\n")
        fill = int(m.group(1)) - (len(body.encode()) - len(m.group(0)))
        text = head + "\r\n\r\n" + body.replace(m.group(0), "a" * fill)
    if "{LEN}" in text:
        head, _, body = text.partition("\r\n\r\n")
        text = head.replace("{LEN}", str(len(body.encode()))) + "\r\n\r\n" + body
    return text.encode("utf-8", "surrogateescape")


def run_cases(port):
    cookie, token = tokens(port)
    out = {}
    for case in cases():
        name, text = case[0], case[1]
        head_only = case[2] if len(case) > 2 else False
        responses = case[3] if len(case) > 3 else 1
        out[name] = normalise(exchange(port, build(text, cookie, token), head_only, responses), port)
    return out


def compare(root, port, sock):
    oport = free_port()
    out = open(f"{root}/serve.out", "wb")
    err = open(f"{root}/serve.err", "wb")
    p = proc_guard.popen([os.path.abspath(ORACLE), "serve", "--no-open", "--port", str(oport)], cwd=f"{root}/proj",
                         env=env_for(root), stdin=subprocess.DEVNULL, stdout=out, stderr=err)
    try:
        if not wait_listening(p, oport):
            print(f"web_diff: the oracle's serve did not take connections (exit {p.poll()})")
            return 1
        rust = run_cases(oport)
        blood = run_cases(port)
        osock = f"{root}/home/.local/share/gest/web.sock"
        rust["sse_three_pings"] = normalise(sse(oport, osock, 3), oport)
        blood["sse_three_pings"] = normalise(sse(port, sock, 3), port)
        rust["sse_http10"] = normalise(sse10(oport, osock), oport)
        blood["sse_http10"] = normalise(sse10(port, sock), port)
        rust.update(run_wire(oport))
        blood.update(run_wire(port))
        if p.poll() is not None:
            # A server that exits at once (its port taken) never answered: the answers came from
            # whatever holds that port.
            print(f"web_diff: the oracle's serve exited ({p.returncode}) before the cases ended")
            return 1
    finally:
        proc_guard.stop(p)
    bad = 0
    for name in rust:
        if not same_end(name, rust[name], blood[name]):
            bad += 1
            print(f"--- {name}: differs")
            print("rust : " + repr(rust[name][:1500]))
            print("blood: " + repr(blood[name][:1500]))
    print(f"web_diff: {len(rust)} cases, {bad} differ")
    return 1 if bad else 0


def main(argv):
    if len(argv) >= 3 and argv[1] == "setup":
        setup(argv[2])
        return 0
    if len(argv) >= 5 and argv[1] == "compare":
        return compare(argv[2], int(argv[3]), argv[4])
    if len(argv) >= 4 and argv[1] == "setup-entities":
        import web_entities
        web_entities.setup(argv[2], argv[3])
        return 0
    if len(argv) >= 6 and argv[1] == "entities":
        import web_entities
        return web_entities.compare(argv[2], int(argv[3]), argv[4], argv[5])
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
