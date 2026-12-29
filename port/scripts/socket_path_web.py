#!/usr/bin/env python3
"""`gest serve` with a reload socket path near the length a Unix socket address holds, the oracle
against the port.

    socket_path_web.py PORT_BINARY

The reload socket is `<project>/.gest/web.sock`. Rust's std refuses a path of `sun_path` bytes or
more (104 on macOS, 108 on Linux) before it binds, with "path must be shorter than SUN_LEN"; gest
then warns and serves without the socket. For socket paths of `sun_path` - 1, `sun_path` and
`sun_path` + 20 bytes, each binary runs `serve` at log level info in its own sandbox (as
clock_web.py does: temporary home, proxy variables, sandbox-exec on macOS). Each record holds the
log lines (the socket path masked), whether the socket file exists while it serves, the answer
to a GET, the outcome of a CLI write, and the log after it. Prints each difference and exits 1
when there is one.
"""
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import clock_web as cw  # noqa: E402
import proc_guard  # noqa: E402
import web_diff  # noqa: E402

SUN = 108 if platform.system() == "Linux" else 104
TAIL = "/proj/.gest/web.sock"


def record(label, binary, top, shim, length):
    # root = top/<name>; the socket path is root + TAIL.
    name_len = length - len(top) - 1 - len(TAIL)
    if name_len < 4:
        sys.exit(f"the temporary directory {top} is too long for a socket path of {length} bytes")
    name = (label + "-" + "x" * name_len)[:name_len]
    _env = web_diff.env_for

    def env_for(root):
        e = _env(root)
        e["GEST_LOG__LEVEL"] = "info"
        return e

    web_diff.env_for = env_for
    try:
        sv = cw.Server(binary, top, name, shim, "real")
    finally:
        web_diff.env_for = _env
    sock = os.path.join(sv.root, "proj", ".gest", "web.sock")
    assert len(sock.encode()) == length, (sock, length)
    time.sleep(0.5)
    out = [f"socket file while serving: {os.path.exists(sock)}",
           "GET /: " + cw.ask(sv.port, cw.get("/"))]
    r = subprocess.run(["/usr/bin/env", f"{shim[0]}={shim[1]}", f"FAKE_FILE={sv.clock_file}", binary, "task", "create", "Late", "-q"],
                       cwd=os.path.join(sv.root, "proj"), env=sv.env, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    out.append(f"CLI write: exit {r.returncode}, stderr {r.stderr.decode(errors='replace').strip()!r}")
    time.sleep(0.5)
    rec = cw.finish(sv, out)
    rec = rec.replace(sock, "<SOCK>").replace(sv.root, "<ROOT>")
    rec = cw.mask_ids(re.sub(r"\b\d+ms\b", "Nms", rec))
    rec = re.sub(r"127\.0\.0\.1:\d+", "127.0.0.1:<PORT>", rec)
    rec = "\n".join(l for l in rec.split("\n") if not l.startswith(("files:", "integrity:")) and not re.match(r"^[a-z_]+: \d+$", l))
    shutil.rmtree(sv.root, ignore_errors=True)
    return rec


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    if not (cw.MAC or cw.LINUX):
        print("socket_path_web.py: NOT RUN: only macOS and Linux")
        return 2
    port_bin = os.path.abspath(argv[1])
    # gest names the socket by the project's real path (/tmp is /private/tmp on macOS).
    top = os.path.realpath(tempfile.mkdtemp(prefix="sock.", dir="/tmp"))
    diffs = 0
    try:
        with open(os.path.join(top, "nonet.sb"), "w") as f:
            f.write(cw.NONET)
        shim = cw.build_shim(top)
        for length in (SUN - 1, SUN, SUN + 20):
            got = {label: record(label, b, top, shim, length) for label, b in (("rust", cw.ORACLE), ("port", port_bin))}
            if os.environ.get("SOCKET_PATH_SHOW"):
                print(f"== {length}\n{got['rust']}\n")
            if got["rust"] != got["port"]:
                diffs += 1
                print(f"DIFF socket path of {length} bytes\n--- rust\n{got['rust']}\n--- port\n{got['port']}\n")
            else:
                print(f"same socket path of {length} bytes")
    finally:
        proc_guard.stop_all()
        shutil.rmtree(top, ignore_errors=True)
    return 1 if diffs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
