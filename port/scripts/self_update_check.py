#!/usr/bin/env python3
"""Black-box checks of `grest self-update` and of the update check of `grest version` against a fake
GitHub release server.

Usage: self_update_check.py GEST_BINARY [--revision-binary BINARY] [SCENARIO ...]
       self_update_check.py --list [SCENARIO ...]

Each SCENARIO is a name or a shell pattern (`revision_*`); with none, every scenario runs. --list
prints the names that the patterns select, and runs nothing.

The scenarios named `revision_*` check port revisions (PORTING.md, "Port revisions"): release
tags `v<semver>.<N>`, their order and the version texts. Those of a revision-0 binary run with
GEST_BINARY. Those of a revision-1 binary need --revision-binary, a binary built with
GREST_PORT_REVISION=1 (port/scripts/revision_check.sh builds one); without it they print a SKIP
line.

The Rust oracle cannot be pointed at a fake server (rustls refuses it), so the expected output
here is self_update 1.3.3 and self-replace 1.5.1 read from their source (see PORTING.md Addenda,
WP10 review fixes, round 2). Each scenario copies GEST_BINARY into a fresh sandbox, serves a
release on 127.0.0.1, and puts a `curl` shim first on PATH that sends https://api.github.com/ to
that server. HOME, the XDG directories and TMPDIR are inside the sandbox. No request may leave
127.0.0.1: the shim refuses any other URL or proxy, and on macOS gest runs under sandbox-exec with
a profile that denies outbound network but to localhost. The script checks that block before the
first scenario and stops if it does not hold. Scenarios that need a full disk use a small HFS+
disk image (hdiutil, macOS only).

The port's binary is `grest` and its releases are those of rahuldave/redgwest (PORTING.md, "The binary
is grest"). The expected texts are Rust's, with the port's repository rahuldave/redgwest and bin name
`grest` written out in place of rahuldave/gest and `gest`; they are not taken from port/rename.tsv, so
an edit of that table cannot change what this script expects. The server answers only the paths of rahuldave/redgwest; a request
for any other repository, upstream rahuldave/gest above all, fails the scenario. Each sandbox holds its
own copy of the binary, and only that copy is ever replaced.

Every server, disk image and child is stopped before the script exits. It prints one line per
scenario and exits 0 when every one passed.
"""

import http.server
import fnmatch
import io
import json
import os
import platform
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proc_guard  # noqa: E402

# Rust's repository; the port asks its own instead. The port's texts here are written out, not
# derived from port/rename.tsv, so that a change to the table cannot change what is expected.
UPSTREAM = "https://api.github.com/repos/rahuldave/gest"
API = "https://api.github.com/repos/rahuldave/redgwest"
REPO = "/repos/rahuldave/redgwest"
# The bin name self_update installs from the archive (Rust: `gest`).
BIN = "grest"
# self_update's target triple, as gest's build embeds it: Rust's arch name, then the platform.
ARCH = {"arm64": "aarch64", "amd64": "x86_64"}.get(platform.machine(), platform.machine())
TARGET = ARCH + ("-apple-darwin" if sys.platform == "darwin" else "-unknown-linux-gnu")
# The release asset, named as upstream names its own (`gest-<target>.tar.gz`), with the port's name.
ASSET = "%s-%s.tar.gz" % (BIN, TARGET)
CONFIG = {}


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, status, body, headers=()):
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = self.path
        CONFIG.setdefault("seen", []).append(p)
        if p.startswith("/api/repos/") and not p.startswith("/api" + REPO + "/"):
            # Upstream rahuldave/gest, or any repository but the port's own.
            CONFIG.setdefault("foreign", []).append(p)
            return self.send(500, b"not the port's repository")
        if p.startswith("/api" + REPO + "/releases?"):
            if CONFIG.get("list404"):
                return self.send(404, b'{"message":"Not Found"}')
            return self.send(200, json.dumps(CONFIG.get("list", [])).encode())
        if p == "/api" + REPO + "/releases/latest":
            if CONFIG.get("latest404"):
                return self.send(404, b'{"message":"Not Found"}')
            return self.send(200, json.dumps(CONFIG["latest"]).encode())
        if p.startswith("/api" + REPO + "/releases/tags/"):
            if CONFIG.get("tag404"):
                return self.send(404, b"{}")
            return self.send(200, json.dumps(CONFIG["tag"]).encode())
        if p.startswith("/api/dl/r"):
            # A chain of redirects: r<k> moves to r<k+1>, up to r<CONFIG["hops"]>.
            k = int(p[len("/api/dl/r"):].split(".")[0])
            if k < CONFIG["hops"]:
                return self.send(302, b"", [("Location", "/dl/r%d.tar.gz" % (k + 1))])
            return self.send(200, CONFIG["archive"])
        if p.startswith("/api/dl/slow"):
            # A download that sends its first bytes and then stalls until the client goes away.
            self.send_response(200)
            self.send_header("Content-Length", str(64 * 1024 * 1024))
            self.end_headers()
            try:
                self.wfile.write(b"\x1f\x8b" + b"\0" * 4094)
                self.wfile.flush()
                CONFIG["slow_started"] = True
                for _ in range(600):
                    time.sleep(0.1)
                    self.wfile.write(b"\0")
                    self.wfile.flush()
            except OSError:
                # Keyed by path: a handler of an earlier scenario may still end now.
                CONFIG.setdefault("slow_ended", []).append(p)
            return
        if p.startswith("/api/dl/"):
            if CONFIG.get("dl404"):
                return self.send(404, b"not found")
            return self.send(200, CONFIG["archive"])
        self.send(500, b"unexpected")


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def release(version, name=ASSET, file="a.tar.gz"):
    return {
        "tag_name": "v" + version,
        "created_at": "2026-01-01T00:00:00Z",
        "assets": [{"name": name, "url": "https://api.github.com/dl/" + file}],
    }


def targz(entries):
    """A .tar.gz of (name, data, mode, type) entries."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for name, data, mode, typ in entries:
            ti = tarfile.TarInfo(name)
            ti.size = len(data) if typ == tarfile.REGTYPE else 0
            ti.mode = mode
            ti.type = typ
            t.addfile(ti, io.BytesIO(data) if typ == tarfile.REGTYPE else None)
    return buf.getvalue()


NEW = b"#!/bin/sh\necho new gest\n"

# The sandbox-exec profile: no outbound network but to localhost.
PROFILE = """(version 1)
(allow default)
(deny network-outbound)
(allow network-outbound (remote ip "localhost:*"))
(allow network-outbound (remote unix-socket))
(deny network-outbound (remote unix-socket (path-literal "/private/var/run/mDNSResponder")))
"""
SANDBOX_EXEC = "/usr/bin/sandbox-exec"


def contained(root, argv):
    """`argv` under the network sandbox, where there is one."""
    if sys.platform == "darwin":
        return [SANDBOX_EXEC, "-f", os.path.join(root, "net.sb")] + argv
    return argv


def tar_header(name, size, kind, mode=0o755, gnu=False, extra=None):
    """A raw tar header block; `extra` sets (offset, bytes) fields before the checksum."""
    h = bytearray(512)
    h[0:len(name)] = name
    h[100:108] = b"%07o\0" % mode
    h[108:116] = b"0000000\0"
    h[116:124] = b"0000000\0"
    h[124:136] = b"%011o\0" % size
    h[136:148] = b"00000000000\0"
    h[156:157] = kind
    h[257:265] = b"ustar  \0" if gnu else b"ustar\x0000"
    for off, val in extra or []:
        h[off:off + len(val)] = val
    h[148:156] = b" " * 8
    h[148:156] = b"%06o\0 " % sum(h)
    return bytes(h)


def pad(data):
    return data + b"\0" * (-len(data) % 512)


def gz(data):
    c = zlib.compressobj(9, zlib.DEFLATED, -15)
    body = c.compress(data) + c.flush()
    return (b"\x1f\x8b\x08\x00\0\0\0\0\0\xff" + body + zlib.crc32(data).to_bytes(4, "little")
            + (len(data) & 0xFFFFFFFF).to_bytes(4, "little"))


def pgrep_f(marker):
    """The pids of the processes whose command line holds `marker`. pgrep runs in the C locale:
    Python sets LC_CTYPE=UTF-8 for its children, and under it macOS pgrep fails with "illegal
    byte sequence" and lists nothing when any process on the machine has an argument that is not
    UTF-8, as other tests that run in parallel have."""
    env = dict(os.environ, LC_ALL="C")
    r = subprocess.run(["pgrep", "-f", marker], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    if r.returncode not in (0, 1):
        sys.exit("pgrep failed (%d): %s" % (r.returncode, r.stderr.decode(errors="replace")))
    return r.stdout.split()


def default_signals():
    """In the child before exec: the signals that the scenarios send get their default action.
    A shell starts a background job (`cmd &`) with SIGINT and SIGQUIT ignored, and gest inherits
    that, so an ignored SIGQUIT would not end gest, and the scenario would fail."""
    for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT, signal.SIGUSR1, signal.SIGINT):
        signal.signal(s, signal.SIG_DFL)


class Sandbox:
    def __init__(self, root, binary, port, exe_dir=None):
        self.root = root
        for d in ["home", "xdg/config", "xdg/data", "xdg/state", "xdg/cache", "tmp", "cwd", "shim", "bin"]:
            os.makedirs(os.path.join(root, d), exist_ok=True)
        self.exe_dir = exe_dir or os.path.join(root, "bin")
        # A throwaway copy of the binary under test: the only file self-update may replace.
        self.exe = os.path.join(self.exe_dir, BIN)
        shutil.copyfile(binary, self.exe)
        os.chmod(self.exe, 0o755)
        self.log = os.path.join(root, "curl.log")
        self.extra_env = {}
        shim = os.path.join(root, "shim", "curl")
        local = "http://127.0.0.1:%d/" % port
        with open(shim, "w") as f:
            f.write("#!/bin/bash\n")
            f.write('printf "%%s\\n" "$*" >> "%s"\n' % self.log)
            # Send api.github.com to the local server, and refuse every other host.
            f.write('a=()\nfor x in "$@"; do\n'
                    '  y="${x//https:\\/\\/api.github.com\\//%sapi/}"\n'
                    '  y="${y//http:\\/\\/api.github.com\\//%sapi/}"\n'
                    '  case "$y" in http://127.0.0.1:%d/*) ;; http:*|https:*|*://*) echo "shim: refused $y" >> "%s"; exit 7;; esac\n'
                    '  a+=("$y")\ndone\n' % (local, local, port, self.log))
            # A proxy gest chose must be local too. The URL is now http, so curl reads
            # http_proxy: carry an https_proxy over to it.
            f.write('for v in "$http_proxy" "$https_proxy"; do\n'
                    '  case "$v" in ""|http://127.0.0.1:*) ;; *) echo "shim: refused proxy $v" >> "%s"; exit 7;; esac\n'
                    'done\n'
                    '[ -n "$https_proxy" ] && export http_proxy="$https_proxy"\n'
                    'unset https_proxy HTTPS_PROXY HTTP_PROXY ALL_PROXY all_proxy NO_PROXY no_proxy\n' % self.log)
            f.write('exec /usr/bin/curl "${a[@]}"\n')
        os.chmod(shim, 0o755)

    def env(self):
        r = self.root
        e = {
            "HOME": r + "/home",
            "XDG_CONFIG_HOME": r + "/xdg/config",
            "XDG_DATA_HOME": r + "/xdg/data",
            "XDG_STATE_HOME": r + "/xdg/state",
            "XDG_CACHE_HOME": r + "/xdg/cache",
            "TMPDIR": r + "/tmp",
            "PATH": r + "/shim:/usr/bin:/bin",
            "NO_COLOR": "1",
        }
        e.update(self.extra_env)
        return e

    def popen(self, args, stdout=subprocess.PIPE, preexec=default_signals):
        return proc_guard.popen(contained(os.path.dirname(self.root), [self.exe] + args), cwd=self.root + "/cwd",
                                env=self.env(), stdin=subprocess.DEVNULL, stdout=stdout, stderr=subprocess.PIPE,
                                preexec_fn=preexec)

    def run(self, args, timeout=120):
        p = self.popen(args)
        try:
            out, err = p.communicate(timeout=timeout)
        finally:
            proc_guard.stop(p, signal.SIGKILL, 5)
        return p.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")

    def leftovers(self):
        temps = [n for n in os.listdir(self.exe_dir) if ".__temp__" in n]
        tmp = os.listdir(self.root + "/tmp")
        return temps, tmp


def status_block(exe, url="https://api.github.com/dl/a.tar.gz", name=ASSET):
    return ("\ngrest release status:\n"
                          "  * Current exe: %s\n"
                          "  * New exe release: %s\n"
                          "  * New exe download url: %s\n"
                          "\nThe new release will be downloaded/extracted and the existing binary will be replaced.\n"
                          % (exe, json.dumps(name), json.dumps(url)))


HEADER_TAG = ("review the changelog: https://rahuldave.com/gest/changelog.html#v0.6.1\n"
              "Checking target-arch... " + TARGET + "\n"
              "Checking current version... v0.6.0\n"
              "Looking for tag: v0.6.1\n")


class Failure(Exception):
    pass


def expect(cond, what):
    if not cond:
        raise Failure(what)


def outcome_lines(action, fields):
    """success_message's text, without colour: the action, then the fields as `key  value`
    lines, each key padded to the longest."""
    w = max(len(k) for k, _ in fields)
    return "  \u2713  %s\n\n%s\n" % (action, "\n".join("  %s  %s" % (k.ljust(w), v) for k, v in fields))


def same_file(path, data):
    with open(path, "rb") as f:
        return f.read() == data


# ---- scenarios ---------------------------------------------------------------------------------

def sc_success_keeps_mode(ctx):
    sb = ctx.sandbox()
    CONFIG.update(tag=release("0.6.1"), archive=targz([(BIN, NEW, 0o644, tarfile.REGTYPE)]))
    code, out, err = sb.run(["self-update", "--target", "0.6.1"])
    expect(code == 0, "exit %d, stderr %r" % (code, err))
    want = HEADER_TAG + status_block(sb.exe) + "Downloading...\nExtracting archive... Done\nReplacing binary file... Done\n"
    expect(out.startswith(want), "stdout %r, wanted it to start %r" % (out, want))
    expect("updated grest" in out, "no success message: %r" % out)
    expect(same_file(sb.exe, NEW), "the new binary was not installed")
    mode = stat.S_IMODE(os.stat(sb.exe).st_mode)
    expect(mode == 0o755, "the installed binary has mode %o, not the old 755" % mode)
    temps, tmp = sb.leftovers()
    expect(temps == [] and tmp == [], "left behind: %r %r" % (temps, tmp))


def sc_dot_slash_entry_first_match(ctx):
    sb = ctx.sandbox()
    CONFIG.update(tag=release("0.6.1"), archive=targz([
        ("other", b"x", 0o755, tarfile.REGTYPE),
        (".//" + BIN, NEW, 0o755, tarfile.REGTYPE),
        (BIN, b"second", 0o755, tarfile.REGTYPE),
    ]))
    code, out, err = sb.run(["self-update", "--target", "0.6.1"])
    expect(code == 0, "exit %d, stderr %r" % (code, err))
    expect(same_file(sb.exe, NEW), "not the first entry that is gest")


def sc_nested_entry_is_not_found(ctx):
    sb = ctx.sandbox()
    old = open(sb.exe, "rb").read()
    CONFIG.update(tag=release("0.6.1"), archive=targz([("dir/" + BIN, NEW, 0o755, tarfile.REGTYPE)]))
    code, out, err = sb.run(["self-update", "--target", "0.6.1"])
    expect(code == 74, "exit %d" % code)
    expect(err.endswith('InternalError: Could not find the required path in the archive: "grest"\n'), "stderr %r" % err)
    expect(out.endswith("Downloading...\nExtracting archive... "), "stdout %r" % out)
    expect(same_file(sb.exe, old), "the binary changed")
    expect(sb.leftovers()[1] == [], "temp dir left: %r" % (sb.leftovers(),))


def sc_not_gzip_is_not_found(ctx):
    sb = ctx.sandbox()
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w") as t:
        ti = tarfile.TarInfo(BIN)
        ti.size = len(NEW)
        t.addfile(ti, io.BytesIO(NEW))
    CONFIG.update(tag=release("0.6.1"), archive=raw.getvalue())
    code, out, err = sb.run(["self-update", "--target", "0.6.1"])
    expect(code == 74 and err.endswith('InternalError: Could not find the required path in the archive: "grest"\n'), "exit %d stderr %r" % (code, err))


def sc_unsafe_asset_name(ctx):
    sb = ctx.sandbox()
    name = "../../esc/x-%s.tar.gz" % TARGET
    CONFIG.update(tag=release("0.6.1", name=name), archive=targz([(BIN, NEW, 0o755, tarfile.REGTYPE)]))
    code, out, err = sb.run(["self-update", "--target", "0.6.1"])
    expect(code == 74, "exit %d" % code)
    expect(err.endswith("InvalidAssetNameError: unsafe asset name: %s\n" % json.dumps(name)), "stderr %r" % err)
    expect(out == HEADER_TAG, "stdout %r" % out)
    expect(not os.path.exists(os.path.join(sb.root, "esc")), "wrote outside the temp dir")


def sc_no_release_yet(ctx):
    # rahuldave/redgwest has no release yet and is private: GitHub answers 404 to /releases/latest
    # and to the listing. self-update fails as self_update fails on a 404, and names the port's
    # repository; `version` shows no notice, as Rust's update check drops every error (`.ok()?`).
    sb = ctx.sandbox()
    old = open(sb.exe, "rb").read()
    CONFIG.update(latest404=True, list404=True)
    code, out, err = sb.run(["self-update"])
    expect(code == 74, "exit %d stderr %r" % (code, err))
    want = "NotFoundError: no resource found at %s/releases/latest (HTTP 404)\n" % API
    expect(want.startswith("NotFoundError: no resource found at " + API + "/releases/latest"), want)
    expect(err.endswith(want), "stderr %r, wanted it to end %r" % (err, want))
    expect(out == "", "stdout %r" % out)
    expect(same_file(sb.exe, old), "the binary changed")
    expect(CONFIG.get("seen") == ["/api" + REPO + "/releases/latest"], "requests %r" % CONFIG.get("seen"))
    CONFIG["seen"] = []
    code, out, err = sb.run(["version"])
    expect(code == 0, "exit %d stderr %r" % (code, err))
    expect("a newer version is available" not in out, "stdout %r" % out)
    expect(CONFIG.get("seen") == ["/api" + REPO + "/releases?per_page=100"], "requests %r" % CONFIG.get("seen"))


def sc_empty_listing(ctx):
    # A public repository with no release: the listing is `[]`. `version` shows no notice;
    # `self-update --target` asks for the tag, which GitHub answers 404.
    sb = ctx.sandbox()
    CONFIG.update(list=[], tag404=True)
    code, out, err = sb.run(["version"])
    expect(code == 0 and "a newer version is available" not in out, "exit %d stdout %r" % (code, out))
    code, out, err = sb.run(["self-update", "--target", "0.6.1"])
    want = "NotFoundError: no resource found at %s/releases/tags/v0.6.1 (HTTP 404)\n" % API
    expect(code == 74 and err.endswith(want), "exit %d stderr %r, wanted %r" % (code, err, want))
    expect(CONFIG.get("seen") == ["/api" + REPO + "/releases?per_page=100", "/api" + REPO + "/releases/tags/v0.6.1"],
           "requests %r" % CONFIG.get("seen"))


def sc_version_notice(ctx):
    # A newer release in the port's repository: `version` prints the notice, which names the
    # port's command (Rust: `run gest self-update to upgrade`).
    sb = ctx.sandbox()
    CONFIG.update(list=[release("0.7.0"), release("0.6.0")])
    code, out, err = sb.run(["version"])
    want = "\n\n" + "a newer version is available 0.7.0\nrun grest self-update to upgrade\n"
    expect(code == 0 and out.endswith(want), "exit %d stdout %r, wanted it to end %r" % (code, out, want))
    expect("grest self-update" in want, want)
    expect(CONFIG.get("seen") == ["/api" + REPO + "/releases?per_page=100"], "requests %r" % CONFIG.get("seen"))


def sc_upstream_asset_name_is_not_needed(ctx):
    # The asset is chosen as self_update chooses it, by the target in its name; the release of the
    # port names it grest-<target>.tar.gz, and the archive's entry must be `grest`: an archive that
    # holds only Rust's `gest` is refused, and the binary stays.
    sb = ctx.sandbox()
    old = open(sb.exe, "rb").read()
    CONFIG.update(tag=release("0.6.1"), archive=targz([("gest", NEW, 0o755, tarfile.REGTYPE)]))
    code, out, err = sb.run(["self-update", "--target", "0.6.1"])
    expect(code == 74, "exit %d" % code)
    expect(err.endswith('InternalError: Could not find the required path in the archive: "grest"\n'), "stderr %r" % err)
    expect(json.dumps(ASSET) in out and ASSET.startswith("grest-"), "stdout %r" % out)
    expect(same_file(sb.exe, old), "the binary changed")
    expect(any(p.startswith("/api/dl/") for p in CONFIG.get("seen", [])), "no download: %r" % CONFIG.get("seen"))


def sc_tag_is_url_encoded(ctx):
    sb = ctx.sandbox()
    CONFIG.update(tag404=True)
    code, out, err = sb.run(["self-update", "--target", "../x y"])
    url = API + "/releases/tags/v..%2Fx%20y"
    expect(code == 74, "exit %d" % code)
    expect(err.endswith("NotFoundError: no resource found at %s (HTTP 404)\n" % url), "stderr %r" % err)
    expect("Looking for tag: v../x y\n" in out, "stdout %r" % out)


def sc_download_404(ctx):
    sb = ctx.sandbox()
    old = open(sb.exe, "rb").read()
    CONFIG.update(tag=release("0.6.1"), dl404=True, archive=b"")
    code, out, err = sb.run(["self-update", "--target", "0.6.1"])
    expect(code == 74, "exit %d" % code)
    expect(err.endswith("NotFoundError: no resource found at https://api.github.com/dl/a.tar.gz (HTTP 404)\n"), "stderr %r" % err)
    expect(same_file(sb.exe, old), "the binary changed")
    expect(sb.leftovers()[1] == [], "temp dir left: %r" % (sb.leftovers(),))


def sc_listing_lines(ctx):
    sb = ctx.sandbox()
    CONFIG.update(
        latest=release("0.7.0"),
        list=[release("0.7.0"), release("0.6.2-rc.1"), release("0.6.1"), {"tag_name": "nightly", "created_at": "x", "assets": []}, release("0.5.0")],
        archive=targz([(BIN, NEW, 0o755, tarfile.REGTYPE)]))
    code, out, err = sb.run(["self-update"])
    expect(code == 0, "exit %d stderr %r" % (code, err))
    want = ("review the changelog: https://rahuldave.com/gest/changelog.html#v0.7.0\n"
            "Checking target-arch... " + TARGET + "\n"
            "Checking current version... v0.6.0\n"
            "Checking latest released version... v0.6.1 (1 versions compatible)\n"
            "New release found! v0.6.0 --> v0.6.1\n"
            "New release is compatible\n")
    expect(out.startswith(want), "stdout %r" % out)


def sc_listing_up_to_date(ctx):
    sb = ctx.sandbox()
    CONFIG.update(latest=release("0.6.0"), list=[release("0.6.0"), release("0.5.0")])
    code, out, err = sb.run(["self-update"])
    expect(code == 0, "exit %d stderr %r" % (code, err))
    expect(out.startswith("Checking target-arch... " + TARGET + "\nChecking current version... v0.6.0\n"
                          "Checking latest released version... up-to-date.\n"), "stdout %r" % out)
    expect("grest is already up to date" in out, "stdout %r" % out)


def sc_not_writable_dir(ctx):
    sb = ctx.sandbox()
    old = open(sb.exe, "rb").read()
    CONFIG.update(tag=release("0.6.1"), archive=targz([(BIN, NEW, 0o755, tarfile.REGTYPE)]))
    os.chmod(sb.exe_dir, 0o555)
    try:
        code, out, err = sb.run(["self-update", "--target", "0.6.1"])
    finally:
        os.chmod(sb.exe_dir, 0o755)
    expect(code == 74, "exit %d" % code)
    want = ("InstallPathNotWritableError: cannot write to install path %s: run with elevated privileges"
            " or configure a user-writable install path\n" % sb.exe)
    expect(err.endswith(want), "stderr %r" % err)
    expect(out.endswith("Extracting archive... Done\nReplacing binary file... "), "stdout %r" % out)
    expect(same_file(sb.exe, old), "the binary changed")


def sc_full_disk(ctx):
    if sys.platform != "darwin":
        return "skipped (no hdiutil)"
    mnt = ctx.disk_image(40)
    sb = ctx.sandbox(exe_dir=mnt)
    old = open(sb.exe, "rb").read()
    # Leave less room on the image than the new binary needs.
    free = shutil.disk_usage(mnt).free
    with open(os.path.join(mnt, "fill"), "wb") as f:
        f.write(b"\0" * max(0, free - 8 * 1024 * 1024))
    big = os.urandom(20 * 1024 * 1024)
    CONFIG.update(tag=release("0.6.1"), archive=targz([(BIN, big, 0o755, tarfile.REGTYPE)]))
    code, out, err = sb.run(["self-update", "--target", "0.6.1"])
    expect(code == 74, "exit %d stderr %r" % (code, err))
    expect(err.endswith("IoError: installing to %s: No space left on device (os error 28)\n" % sb.exe), "stderr %r" % err)
    expect(os.path.exists(sb.exe), "the installed binary is gone")
    expect(same_file(sb.exe, old), "the installed binary changed")
    temps, tmp = sb.leftovers()
    expect(temps == [] and tmp == [], "left behind: %r %r" % (temps, tmp))


def sc_sigint_mid_copy(ctx):
    if sys.platform != "darwin":
        return "skipped (no hdiutil)"
    mnt = ctx.disk_image(600)
    sb = ctx.sandbox(exe_dir=mnt)
    old = open(sb.exe, "rb").read()
    big = b"\x7fELF" + b"z" * (400 * 1024 * 1024)
    CONFIG.update(tag=release("0.6.1"), archive=targz([(BIN, big, 0o755, tarfile.REGTYPE)]))
    p = sb.popen(["self-update", "--target", "0.6.1"])
    # Interrupt as soon as the copy is seen in progress: a temp file on the image that holds
    # some of the new binary but not all of it.
    deadline = time.time() + 300
    hit = False
    while time.time() < deadline and p.poll() is None and not hit:
        for n in os.listdir(mnt):
            if ".__temp__" not in n:
                continue
            try:
                size = os.path.getsize(os.path.join(mnt, n))
            except OSError:
                continue
            if 0 < size < len(big):
                p.send_signal(signal.SIGINT)
                hit = True
                break
        time.sleep(0.001)
    try:
        out, err = p.communicate(timeout=60)
    finally:
        proc_guard.stop(p, signal.SIGKILL, 5)
    expect(hit, "the copy was not seen in progress: exit %r, stdout %r" % (p.returncode, out[-200:]))
    expect(p.returncode == -signal.SIGINT, "exit %r, stderr %r" % (p.returncode, err[-300:]))
    expect(os.path.exists(sb.exe), "the installed binary is gone")
    data = open(sb.exe, "rb").read()
    expect(data == old or data == big, "the installed binary is partial (%d bytes)" % len(data))


# ---- WP10 review round 2 ------------------------------------------------------------------------

def sc_closed_stdout(ctx):
    # tokio runs `call` on a worker thread: the println! panic is reported from there, and the
    # JoinError becomes the IoError of exit 74 (the oracle shows the same, offline).
    sb = ctx.sandbox()
    r, w = os.pipe()
    os.close(r)
    p = sb.popen(["self-update", "--target", "0.6.1"], stdout=w)
    os.close(w)
    try:
        _, err = p.communicate(timeout=60)
    finally:
        proc_guard.stop(p, signal.SIGKILL, 5)
    err = err.decode("utf-8", "replace")
    expect(p.returncode == 74, "exit %r, stderr %r" % (p.returncode, err))
    expect("\nthread 'tokio-rt-worker' (" in "\n" + err and "failed printing to stdout: Broken pipe (os error 32)" in err,
           "stderr %r" % err)
    expect(err.endswith('\nERROR task 9 panicked with message "failed printing to stdout: Broken pipe (os error 32)"\n'),
           "stderr %r" % err)


def sc_redirects(ctx):
    # reqwest follows 10 redirects; the 11th fails, named by the URL first asked for.
    sb = ctx.sandbox()
    CONFIG.update(tag=release("0.6.1", file="r0.tar.gz"), hops=10, archive=targz([(BIN, NEW, 0o755, tarfile.REGTYPE)]))
    code, out, err = sb.run(["self-update", "--target", "0.6.1"])
    expect(code == 0 and same_file(sb.exe, NEW), "10 redirects: exit %d stderr %r" % (code, err))
    sb = ctx.sandbox()
    CONFIG.update(hops=11)
    code, out, err = sb.run(["self-update", "--target", "0.6.1"])
    expect(code == 74, "exit %d" % code)
    expect(err.endswith("TransportError: error following redirect for url (https://api.github.com/dl/r0.tar.gz)\n"), "stderr %r" % err)
    expect(sb.leftovers()[1] == [], "temp dir left: %r" % (sb.leftovers(),))


def sc_proxy_env(ctx):
    # reqwest picks the download's proxy from the environment by the asset URL's scheme, and
    # NO_PROXY turns it off for the host. The release lookup is https, so HTTP_PROXY leaves it.
    url = "http://api.github.com/dl/a.tar.gz"
    rel = release("0.6.1")
    rel["assets"][0]["url"] = url
    CONFIG.update(tag=rel, archive=targz([(BIN, NEW, 0o755, tarfile.REGTYPE)]))
    sb = ctx.sandbox()
    sb.extra_env = {"HTTP_PROXY": "http://127.0.0.1:9"}
    old = open(sb.exe, "rb").read()
    code, out, err = sb.run(["self-update", "--target", "0.6.1"])
    expect(code == 74, "exit %d stderr %r" % (code, err))
    expect(err.endswith("TransportError: error sending request for url (%s)\n" % url), "stderr %r" % err)
    expect(same_file(sb.exe, old), "the binary changed")
    sb = ctx.sandbox()
    sb.extra_env = {"HTTP_PROXY": "http://127.0.0.1:9", "NO_PROXY": "api.github.com"}
    code, out, err = sb.run(["self-update", "--target", "0.6.1"])
    expect(code == 0 and same_file(sb.exe, NEW), "NO_PROXY: exit %d stderr %r" % (code, err))


def sc_full_tmpdir(ctx):
    if sys.platform != "darwin":
        return "skipped (no hdiutil)"
    mnt = ctx.disk_image(8)
    sb = ctx.sandbox()
    sb.extra_env = {"TMPDIR": mnt}
    old = open(sb.exe, "rb").read()
    CONFIG.update(tag=release("0.6.1"), archive=targz([(BIN, os.urandom(20 * 1024 * 1024), 0o755, tarfile.REGTYPE)]))
    code, out, err = sb.run(["self-update", "--target", "0.6.1"])
    expect(code == 74, "exit %d stderr %r" % (code, err))
    expect(err.endswith("IoError: No space left on device (os error 28)\n"), "stderr %r" % err)
    expect(same_file(sb.exe, old), "the binary changed")


def sc_signals_leave_no_child(ctx):
    # A signal that kills gest mid-download leaves no curl behind, and the temp dir holds only
    # the archive while the download runs.
    # The download's file name holds this run's temp dir name, so that `pgrep -f` below finds
    # only this run's curl, never the curl of another run of the script at the same time.
    for n, sig in enumerate([signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT, signal.SIGUSR1, signal.SIGINT]):
        sb = ctx.sandbox()
        CONFIG.clear()
        slow = "slow-%s-%d.tar.gz" % (os.path.basename(ctx.root), n)
        CONFIG.update(tag=release("0.6.1", file=slow))
        p = sb.popen(["self-update", "--target", "0.6.1"])
        try:
            deadline = time.time() + 60
            while not CONFIG.get("slow_started") and time.time() < deadline and p.poll() is None:
                time.sleep(0.01)
            expect(CONFIG.get("slow_started"), "the download did not start: exit %r" % p.poll())
            tmp = sb.root + "/tmp"
            dirs = os.listdir(tmp)
            expect(len(dirs) == 1 and os.listdir(os.path.join(tmp, dirs[0])) == [ASSET],
                   "temp dir mid-download: %r" % [(d, os.listdir(os.path.join(tmp, d))) for d in dirs])
            p.send_signal(sig)
            p.communicate(timeout=30)
        finally:
            proc_guard.stop(p, signal.SIGKILL, 5)
        expect(p.returncode == -sig, "%s: exit %r" % (sig.name, p.returncode))
        marker = "dl/" + slow
        deadline = time.time() + 5
        while time.time() < deadline:
            left = pgrep_f(marker)
            if not left:
                break
            time.sleep(0.05)
        for pid in left:
            os.kill(int(pid), signal.SIGKILL)
        expect(not left, "%s: a child outlived gest: %r" % (sig.name, left))


IGNORED = (signal.SIGINT, signal.SIGQUIT, signal.SIGHUP, signal.SIGTERM, signal.SIGUSR1, signal.SIGUSR2)


def ignored_signals():
    """In the child before exec: the signals of `IGNORED` start ignored, as a background job of a
    script starts with SIGINT and SIGQUIT ignored, and a `nohup` child with SIGHUP ignored."""
    for s in IGNORED:
        signal.signal(s, signal.SIG_IGN)


def sc_ignored_signals_do_not_stop_the_download(ctx):
    # Issue 17: Rust gest installs no handler, so a signal it inherited as ignored does nothing,
    # also mid-download. The port must not watch it: gest and its curl go on, and the download
    # connection stays open.
    sb = ctx.sandbox()
    CONFIG.clear()
    slow = "slow-%s-ign.tar.gz" % os.path.basename(ctx.root)
    CONFIG.update(tag=release("0.6.1", file=slow))
    p = sb.popen(["self-update", "--target", "0.6.1"], preexec=ignored_signals)
    marker = "dl/" + slow
    try:
        deadline = time.time() + 60
        while not CONFIG.get("slow_started") and time.time() < deadline and p.poll() is None:
            time.sleep(0.01)
        expect(CONFIG.get("slow_started"), "the download did not start: exit %r" % p.poll())
        for sig in IGNORED:
            p.send_signal(sig)
        time.sleep(7)
        expect(p.poll() is None, "gest stopped on an ignored signal: exit %r" % p.returncode)
        expect(not [e for e in CONFIG.get("slow_ended", []) if slow in e], "the download connection was closed")
        curls = pgrep_f(marker)
        expect(len(curls) == 1, "curl is not running: %r" % curls)
    finally:
        proc_guard.stop(p, signal.SIGKILL, 5)
        deadline = time.time() + 5
        while time.time() < deadline:
            left = pgrep_f(marker)
            if not left:
                break
            for pid in left:
                os.kill(int(pid), signal.SIGKILL)
            time.sleep(0.05)


def sc_hostile_archives(ctx):
    # tar 0.4.46 as self_update drives it: a FIFO entry unpacks as an empty regular file, a GNU
    # long name names the next entry, a sparse entry keeps its hole, and a short entry fails.
    cases = [
        ("fifo", pad(tar_header(BIN.encode(), 0, b"6", 0o750)) + b"\0" * 1024, 0, b"", 0o750),
        ("longname", pad(tar_header(b"././@LongLink", 5, b"L", gnu=True)) + pad(BIN.encode() + b"\0")
         + tar_header(b"zzz", len(NEW), b"0", gnu=True) + pad(NEW) + b"\0" * 1024, 0, NEW, 0o755),
        ("sparse", tar_header(BIN.encode(), 1024, b"S", gnu=True, extra=[
            (386, b"%011o\0" % 0), (398, b"%011o\0" % 512), (410, b"%011o\0" % (1 << 20)), (422, b"%011o\0" % 512),
            (483, b"%011o\0" % ((1 << 20) + 512))]) + b"A" * 512 + b"B" * 512 + b"\0" * 1024,
         0, b"A" * 512 + b"\0" * ((1 << 20) - 512) + b"B" * 512, 0o755),
        ("short", tar_header(BIN.encode(), 1000, b"0") + b"a" * 100, 74, None, None),
    ]
    for name, tar, want_code, want, mode in cases:
        sb = ctx.sandbox()
        old = open(sb.exe, "rb").read()
        CONFIG.clear()
        CONFIG.update(tag=release("0.6.1"), archive=gz(tar))
        code, out, err = sb.run(["self-update", "--target", "0.6.1"])
        expect(code == want_code, "%s: exit %d stderr %r" % (name, code, err))
        if want is None:
            expect(err.endswith("`\n") and "IoError: failed to unpack `" in err, "%s: stderr %r" % (name, err))
            expect(same_file(sb.exe, old), "%s: the binary changed" % name)
        else:
            expect(same_file(sb.exe, want), "%s: installed %d bytes" % (name, os.path.getsize(sb.exe)))
            got = stat.S_IMODE(os.stat(sb.exe).st_mode)
            expect(got == 0o755, "%s: mode %o" % (name, got))


# ---- Port revisions (PORTING.md, "Port revisions") ---------------------------------------------

def listing_header(current, latest):
    """The lines self-update prints before the listing's choice: the changelog line when the
    latest release is not the running version, the target and the running version."""
    head = "" if latest == current else "review the changelog: https://rahuldave.com/gest/changelog.html#v%s\n" % latest
    return (head + "Checking target-arch... " + TARGET + "\n"
            "Checking current version... v%s\n"
            "Checking latest released version... " % current)


def update_by_listing(ctx, binary, current, listing, latest, chosen, count):
    """self-update with no target: it installs `chosen`, the newest of `count` compatible ones."""
    sb = ctx.sandbox(binary)
    CONFIG.update(latest=release(latest), list=[release(v) for v in listing],
                  archive=targz([(BIN, NEW, 0o755, tarfile.REGTYPE)]))
    code, out, err = sb.run(["self-update"])
    expect(code == 0, "exit %d stderr %r stdout %r" % (code, err, out))
    want = (listing_header(current, latest) + "v%s (%d versions compatible)\n" % (chosen, count)
            + "New release found! v%s --> v%s\n" % (current, chosen) + "New release is compatible\n"
            + status_block(sb.exe) + "Downloading...\nExtracting archive... Done\nReplacing binary file... Done\n")
    expect(out.startswith(want), "stdout %r, wanted it to start %r" % (out, want))
    tail = outcome_lines("updated grest", [("previous version", current), ("new version", chosen)])
    expect(out.endswith(tail), "stdout %r, wanted it to end %r" % (out, tail))
    expect(same_file(sb.exe, NEW), "the new binary was not installed")


def up_to_date(ctx, binary, current, listing, latest):
    sb = ctx.sandbox(binary)
    old = open(sb.exe, "rb").read()
    CONFIG.update(latest=release(latest), list=[release(v) for v in listing])
    code, out, err = sb.run(["self-update"])
    expect(code == 0, "exit %d stderr %r" % (code, err))
    want = listing_header(current, latest) + "up-to-date.\n" + outcome_lines("grest is already up to date", [("version", current)])
    expect(out == want, "stdout %r, wanted %r" % (out, want))
    expect(same_file(sb.exe, old), "the binary changed")


def notice(ctx, binary, listing):
    """The update notice of `version` for a listing, or None when it shows none."""
    sb = ctx.sandbox(binary)
    CONFIG.update(list=[release(v) for v in listing])
    code, out, err = sb.run(["version"])
    expect(code == 0, "exit %d stderr %r" % (code, err))
    mark = "\n\na newer version is available "
    if mark not in out:
        return None
    rest = out[out.index(mark) + len(mark):]
    expect(rest.endswith("\nrun grest self-update to upgrade\n"), "stdout %r" % out)
    return rest.split("\n")[0]


def sc_revision_0_updates_to_a_port_revision(ctx):
    update_by_listing(ctx, ctx.binary, "0.6.0", ["0.6.0.1", "0.6.0"], "0.6.0.1", "0.6.0.1", 1)


def sc_revision_0_prefers_a_new_patch_over_a_revision(ctx):
    update_by_listing(ctx, ctx.binary, "0.6.0", ["0.6.0.9", "0.6.1", "0.6.0.1"], "0.6.0.9", "0.6.1", 3)


def sc_revision_0_looks_up_a_four_part_tag(ctx):
    sb = ctx.sandbox()
    CONFIG.update(tag=release("0.6.0.2"), archive=targz([(BIN, NEW, 0o755, tarfile.REGTYPE)]))
    code, out, err = sb.run(["self-update", "--target", "0.6.0.2"])
    expect(code == 0, "exit %d stderr %r" % (code, err))
    want = ("review the changelog: https://rahuldave.com/gest/changelog.html#v0.6.0.2\n"
            "Checking target-arch... " + TARGET + "\n"
            "Checking current version... v0.6.0\n"
            "Looking for tag: v0.6.0.2\n")
    expect(out.startswith(want), "stdout %r, wanted it to start %r" % (out, want))
    expect(out.endswith(outcome_lines("updated grest", [("previous version", "0.6.0"), ("new version", "0.6.0.2")])), "stdout %r" % out)
    expect(CONFIG.get("seen", [])[:1] == ["/api" + REPO + "/releases/tags/v0.6.0.2"], "requests %r" % CONFIG.get("seen"))
    expect(same_file(sb.exe, NEW), "the new binary was not installed")


def sc_revision_0_notices_a_port_revision(ctx):
    got = notice(ctx, ctx.binary, ["0.6.0.1", "0.6.0"])
    expect(got == "0.6.0.1", "notice %r" % got)
    for listing in (["0.6.0"], ["0.6.0.0", "0.6.0"], ["0.6.0.01"], ["0.6.0.1.2"], ["0.6.0-rc.1.2"]):
        got = notice(ctx, ctx.binary, listing)
        expect(got is None, "%r: notice %r" % (listing, got))


def sc_revision_0_skips_tags_that_are_no_port_version(ctx):
    # A tag that is neither semver nor semver and a revision is skipped, as a tag that is not
    # semver always was: v0.6.0.0, a leading zero, two revisions.
    up_to_date(ctx, ctx.binary, "0.6.0", ["0.6.0.0", "0.6.0.01", "0.6.0.1.2", "0.6.0"], "0.6.0")


def sc_revision_1_reports_its_version(ctx):
    sb = ctx.sandbox(ctx.rev_binary)
    code, out, err = sb.run(["--version"])
    expect(code == 0 and out == "grest 0.6.0.1 (rahuldave)\n", "exit %d stdout %r" % (code, out))
    code, out, err = sb.run(["-V"])
    expect(code == 0 and out == "grest 0.6.0.1 (rahuldave)\n", "exit %d stdout %r" % (code, out))
    CONFIG.update(list=[])
    code, out, err = sb.run(["version"])
    expect(code == 0 and "\nv0.6.0.1 " in out and "v0.6.0 " not in out, "exit %d stdout %r" % (code, out))


def sc_revision_1_is_up_to_date_at_its_revision(ctx):
    up_to_date(ctx, ctx.rev_binary, "0.6.0.1", ["0.6.0.1", "0.6.0"], "0.6.0.1")
    up_to_date(ctx, ctx.rev_binary, "0.6.0.1", ["0.6.0", "0.5.0"], "0.6.0")


def sc_revision_1_updates_to_a_newer_revision(ctx):
    update_by_listing(ctx, ctx.rev_binary, "0.6.0.1", ["0.6.0.1", "0.6.0.2", "0.6.0"], "0.6.0.1", "0.6.0.2", 1)


def sc_revision_1_prefers_a_new_patch_over_a_revision(ctx):
    update_by_listing(ctx, ctx.rev_binary, "0.6.0.1", ["0.6.0.9", "0.6.1", "0.6.0.1"], "0.6.0.9", "0.6.1", 2)


def sc_revision_1_notices_only_a_newer_one(ctx):
    for listing, want in ((["0.6.0.2", "0.6.0.1"], "0.6.0.2"), (["0.6.1"], "0.6.1"), (["0.6.0.1"], None),
                          (["0.6.0"], None), (["0.6.0-rc.1.2"], None), (["0.6.0.0"], None)):
        got = notice(ctx, ctx.rev_binary, listing)
        expect(got == want, "%r: notice %r, wanted %r" % (listing, got, want))


def sc_revision_1_targets_its_own_version(ctx):
    # The changelog line is left out when the target is the running version, 0.6.0.1.
    sb = ctx.sandbox(ctx.rev_binary)
    CONFIG.update(tag=release("0.6.0.1"), archive=targz([(BIN, NEW, 0o755, tarfile.REGTYPE)]))
    code, out, err = sb.run(["self-update", "--target", "0.6.0.1"])
    expect(code == 0, "exit %d stderr %r" % (code, err))
    want = "Checking target-arch... " + TARGET + "\nChecking current version... v0.6.0.1\nLooking for tag: v0.6.0.1\n"
    expect(out.startswith(want), "stdout %r, wanted it to start %r" % (out, want))


# Scenarios of a binary built with GREST_PORT_REVISION=1 (--revision-binary).
REVISION_SCENARIOS = {
    "revision_1_reports_its_version",
    "revision_1_is_up_to_date_at_its_revision",
    "revision_1_updates_to_a_newer_revision",
    "revision_1_prefers_a_new_patch_over_a_revision",
    "revision_1_notices_only_a_newer_one",
    "revision_1_targets_its_own_version",
}


SCENARIOS = [
    ("success_keeps_the_old_mode", sc_success_keeps_mode),
    ("the_first_entry_named_gest_wins", sc_dot_slash_entry_first_match),
    ("a_nested_gest_is_not_found", sc_nested_entry_is_not_found),
    ("a_tar_that_is_not_gzip_is_not_found", sc_not_gzip_is_not_found),
    ("an_unsafe_asset_name_is_refused", sc_unsafe_asset_name),
    ("no_release_yet_fails_like_a_404_and_version_stays_quiet", sc_no_release_yet),
    ("an_empty_listing_shows_no_notice", sc_empty_listing),
    ("version_notices_a_newer_release_of_the_ports_repository", sc_version_notice),
    ("an_archive_with_only_gest_is_refused", sc_upstream_asset_name_is_not_needed),
    ("the_tag_is_url_encoded", sc_tag_is_url_encoded),
    ("a_404_download_is_not_found", sc_download_404),
    ("the_listing_prints_selfupdates_lines", sc_listing_lines),
    ("the_listing_says_up_to_date", sc_listing_up_to_date),
    ("an_unwritable_directory_is_not_writable", sc_not_writable_dir),
    ("a_full_disk_keeps_the_binary", sc_full_disk),
    ("sigint_mid_copy_keeps_a_whole_binary", sc_sigint_mid_copy),
    ("a_closed_stdout_panics_on_the_worker", sc_closed_stdout),
    ("ten_redirects_are_followed_the_eleventh_fails", sc_redirects),
    ("the_download_takes_the_proxy_from_the_env", sc_proxy_env),
    ("a_full_tmpdir_fails_the_download", sc_full_tmpdir),
    ("signals_leave_no_child_and_no_extra_temp_file", sc_signals_leave_no_child),
    ("hostile_archives_unpack_as_tar_does", sc_hostile_archives),
    ("ignored_signals_do_not_stop_the_download", sc_ignored_signals_do_not_stop_the_download),
    ("revision_0_updates_to_a_port_revision", sc_revision_0_updates_to_a_port_revision),
    ("revision_0_prefers_a_new_patch_over_a_revision", sc_revision_0_prefers_a_new_patch_over_a_revision),
    ("revision_0_looks_up_a_four_part_tag", sc_revision_0_looks_up_a_four_part_tag),
    ("revision_0_notices_a_port_revision", sc_revision_0_notices_a_port_revision),
    ("revision_0_skips_tags_that_are_no_port_version", sc_revision_0_skips_tags_that_are_no_port_version),
    ("revision_1_reports_its_version", sc_revision_1_reports_its_version),
    ("revision_1_is_up_to_date_at_its_revision", sc_revision_1_is_up_to_date_at_its_revision),
    ("revision_1_updates_to_a_newer_revision", sc_revision_1_updates_to_a_newer_revision),
    ("revision_1_prefers_a_new_patch_over_a_revision", sc_revision_1_prefers_a_new_patch_over_a_revision),
    ("revision_1_notices_only_a_newer_one", sc_revision_1_notices_only_a_newer_one),
    ("revision_1_targets_its_own_version", sc_revision_1_targets_its_own_version),
]


class Context:
    def __init__(self, binary, root, port, rev_binary=None):
        self.binary = binary
        self.rev_binary = rev_binary
        self.root = root
        self.port = port
        self.images = []
        self.n = 0

    def sandbox(self, binary=None, exe_dir=None):
        self.n += 1
        return Sandbox(os.path.join(self.root, "sb%d" % self.n), binary or self.binary, self.port, exe_dir)

    def disk_image(self, mb):
        self.n += 1
        img = os.path.join(self.root, "img%d.dmg" % self.n)
        mnt = os.path.join(self.root, "mnt%d" % self.n)
        os.makedirs(mnt)
        subprocess.run(["hdiutil", "create", "-size", "%dm" % mb, "-fs", "HFS+", "-volname", "gx%d" % self.n, img],
                       check=True, stdout=subprocess.DEVNULL)
        subprocess.run(["hdiutil", "attach", "-nobrowse", "-mountpoint", mnt, img], check=True, stdout=subprocess.DEVNULL)
        self.images.append(mnt)
        return mnt

    def close(self):
        for mnt in self.images:
            subprocess.run(["hdiutil", "detach", "-force", mnt], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def network_is_blocked(root):
    """Under the sandbox, a connection to a host that is not local fails at once."""
    if sys.platform != "darwin":
        return True
    t0 = time.time()
    r = subprocess.run(contained(root, ["/usr/bin/curl", "-s", "-o", "/dev/null", "--max-time", "5",
                                        "--noproxy", "*", "http://192.0.2.1/"]),
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env={"PATH": "/usr/bin:/bin"})
    return r.returncode == 7 and time.time() - t0 < 3


def selected(patterns):
    return [(name, fn) for name, fn in SCENARIOS
            if not patterns or any(fnmatch.fnmatchcase(name, p) for p in patterns)]


def main():
    args = sys.argv[1:]
    if args[:1] == ["--list"]:
        for name, _ in selected(args[1:]):
            print(name)
        return
    if not args or args[0].startswith("-"):
        sys.exit(__doc__)
    binary = os.path.abspath(args.pop(0))
    rev_binary = None
    if args[:1] == ["--revision-binary"]:
        if len(args) < 2:
            sys.exit(__doc__)
        rev_binary = os.path.abspath(args[1])
        args = args[2:]
    chosen = selected(args)
    if not chosen:
        sys.exit("no scenario matches %r" % args)
    root = tempfile.mkdtemp(prefix="gest-su-")
    with open(os.path.join(root, "net.sb"), "w") as f:
        f.write(PROFILE)
    if not network_is_blocked(root):
        shutil.rmtree(root, ignore_errors=True)
        print("FAIL the network sandbox does not block outbound connections; no scenario was run")
        sys.exit(1)
    port = free_port()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.handle_error = lambda *a: None  # a client gest killed mid-response
    threading.Thread(target=server.serve_forever, daemon=True).start()
    ctx = Context(binary, root, port, rev_binary)
    failed = 0
    try:
        for name, fn in chosen:
            if name in REVISION_SCENARIOS and rev_binary is None:
                print("SKIP %s (needs --revision-binary)" % name)
                continue
            CONFIG.clear()
            try:
                note = fn(ctx)
                expect(not CONFIG.get("foreign"), "asked another repository than %s: %r" % (REPO, CONFIG.get("foreign")))
                print("PASS %s%s" % (name, " " + note if note else ""))
            except Failure as e:
                failed += 1
                print("FAIL %s: %s" % (name, e))
            except Exception as e:  # noqa: BLE001
                failed += 1
                print("FAIL %s: %r" % (name, e))
    finally:
        server.shutdown()
        ctx.close()
        subprocess.run(["chmod", "-R", "u+w", root], stderr=subprocess.DEVNULL)
        shutil.rmtree(root, ignore_errors=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
