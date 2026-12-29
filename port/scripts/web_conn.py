#!/usr/bin/env python3
"""Connection-lifetime checks for a running gest web server (finding 1 of the WP11 review).

    web_conn.py leaks PORT [PID]
    web_conn.py backpressure PORT

Opens and ends connections the ways that leaked before (keep-alive then close, half-close,
EOF inside a head or body, bad chunked bodies, resets), then reports what is left:

- sockets on PORT that are not LISTEN (CLOSE_WAIT and the like), from `lsof`;
- the CPU time the server process (PID, else the one listening on PORT) uses over a 2 s idle
  window (best of 3), from `ps`.

Prints one JSON line. Exits 0 when no socket is left and the idle CPU is under 0.3 s, else 1.
Exits 0 with "skipped" when lsof or ps is missing.

`backpressure` pipelines `GET /static/forms.js` for 3 s without reading any answer (finding 8)
and reports how many bytes the server let in. hyper reads no new request while an answer is
unwritten, so this stops at the socket buffers (Rust: under 1 MB). Exits 0 under 8 MB, else 1.
"""
import json
import shutil
import socket
import struct
import subprocess
import sys
import time
import os

LSOF = shutil.which("lsof") or ("/usr/sbin/lsof" if os.path.exists("/usr/sbin/lsof") else None)
PS = shutil.which("ps") or ("/bin/ps" if os.path.exists("/bin/ps") else None)


def send(port, data, shut=False, read=True, reset=False):
    s = socket.create_connection(("127.0.0.1", port), timeout=3)
    try:
        if data:
            s.sendall(data)
        if shut:
            s.shutdown(socket.SHUT_WR)
        if read:
            try:
                s.settimeout(0.3)
                while s.recv(65536):
                    pass
            except OSError:
                pass
        if reset:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    finally:
        s.close()


def keep_alive_then_close(port):
    s = socket.create_connection(("127.0.0.1", port), timeout=3)
    s.sendall(b"GET /nowhere HTTP/1.1\r\nhost: x\r\n\r\n")
    got = b""
    while b"</html>" not in got:
        c = s.recv(65536)
        if not c:
            break
        got += c
    s.close()


def open_sockets(port):
    out = subprocess.run([LSOF, "-nP", f"-iTCP:{port}"], capture_output=True, text=True).stdout
    rows = [l for l in out.splitlines()[1:] if "LISTEN" not in l and f":{port}->" in l]
    return rows


def cpu_seconds(pid):
    out = subprocess.run([PS, "-o", "time=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    if not out:
        return 0.0
    parts = out.replace("-", ":").split(":")
    total = 0.0
    for p in parts:
        total = total * 60 + float(p)
    return total


def listener_pid(port):
    out = subprocess.run([LSOF, "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-t"], capture_output=True, text=True).stdout
    pids = out.split()
    return int(pids[0]) if pids else None


def leaks(port, pid):
    if not LSOF or not PS:
        print(json.dumps({"skipped": "lsof or ps is missing"}))
        return 0
    if pid is None:
        pid = listener_pid(port)
    for _ in range(100):
        keep_alive_then_close(port)
    for _ in range(30):
        send(port, b"GET /nowhere HTTP/1.1\r\nhost: x\r\n\r\n", shut=True)
        send(port, b"GET /nowhere HTTP/1.1\r\nhost: x\r\n", shut=True)
        send(port, b"POST /nowhere HTTP/1.1\r\nhost: x\r\ncontent-length: 10\r\n\r\nabc", shut=True)
        send(port, b"POST /nowhere HTTP/1.1\r\nhost: x\r\ntransfer-encoding: chunked\r\n\r\nzz\r\n")
        send(port, b"GET /nowhere HTTP/1.1\r\nhost: x\r\ntransfer-encoding: chunked\r\n\r\n5\r\nab", read=False)
        send(port, b"GET /nowhere HTTP/1.1\r\nhost: x\r\n\r\n", read=False, reset=True)
        send(port, b"", read=False)
    time.sleep(0.5)
    left = open_sockets(port)
    idle = []
    for _ in range(3):
        a = cpu_seconds(pid)
        time.sleep(2)
        idle.append(cpu_seconds(pid) - a)
    best = min(idle)
    report = {"sockets_left": len(left), "idle_cpu_s": round(best, 3), "rows": left[:5]}
    print(json.dumps(report))
    return 0 if not left and best < 0.3 else 1


def backpressure(port):
    req = b"GET /static/forms.js HTTP/1.1\r\nhost: x\r\n\r\n" * 64
    s = socket.create_connection(("127.0.0.1", port), timeout=3)
    s.setblocking(False)
    sent = 0
    deadline = time.time() + 3
    while time.time() < deadline:
        try:
            sent += s.send(req)
        except BlockingIOError:
            time.sleep(0.01)
        except OSError:
            break
    s.close()
    print(json.dumps({"bytes_sent": sent}))
    return 0 if sent < 8_000_000 else 1


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "backpressure":
        sys.exit(backpressure(int(sys.argv[2])))
    if len(sys.argv) in (3, 4) and sys.argv[1] == "leaks":
        sys.exit(leaks(int(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) == 4 else None))
    print(__doc__, file=sys.stderr)
    sys.exit(2)


if __name__ == "__main__":
    main()
