#!/usr/bin/env python3
"""Check that port/scripts/build.sh puts the placeholder back when a signal stops it.

    build_signal_check.py

build.sh, build_info.py and the placeholder ui/components/molecules/build_info.blood are copied
into a temporary tree, with a stand-in `blood` first in PATH that records its process id and
sleeps. For each shell (dash, bash and /bin/sh) and each signal (SIGINT to the process group, as
Ctrl-C sends it; SIGTERM to the shell alone; SIGHUP to the group) it starts build.sh, waits until
the stand-in runs, sends the signal, and checks that:

- the shell ends by that signal within 10 s;
- the stand-in `blood` is no longer running;
- build_info.blood is the placeholder again, and build.sh's saved copy is gone.

It also checks that a build that ends normally restores the placeholder and keeps the exit status.

Prints each problem and exits 1 when there is one. A shell that is missing is a problem too: dash
is /bin/sh on Debian and Ubuntu, and macOS has /bin/dash. Only BUILD_SIGNAL_WITHOUT_DASH=1 lets a
run without dash pass, and the run then prints "NOT CHECKED: dash".
"""
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
TARGET = os.path.join("ui", "components", "molecules", "build_info.blood")

FAKE_BLOOD = """#!/bin/sh
echo $$ > "$BUILD_SIGNAL_MARK"
if [ -n "${BUILD_SIGNAL_EXIT:-}" ]; then exit "$BUILD_SIGNAL_EXIT"; fi
exec sleep 30
"""


def shells():
    out = []
    for name, cands in (("dash", ["/bin/dash", "/usr/bin/dash"]), ("bash", ["/bin/bash", "/usr/bin/bash"]),
                        ("sh", ["/bin/sh"])):
        found = next((c for c in cands if os.access(c, os.X_OK)), None)
        out.append((name, found))
    return out


def tree(top):
    root = os.path.join(top, "tree")
    os.makedirs(os.path.join(root, "port", "scripts"))
    os.makedirs(os.path.join(root, os.path.dirname(TARGET)))
    for f in ("build.sh", "build_info.py"):
        shutil.copy(os.path.join(HERE, f), os.path.join(root, "port", "scripts", f))
    shutil.copy(os.path.join(ROOT, TARGET), os.path.join(root, TARGET))
    bindir = os.path.join(top, "bin")
    os.makedirs(bindir)
    with open(os.path.join(bindir, "blood"), "w") as f:
        f.write(FAKE_BLOOD)
    os.chmod(os.path.join(bindir, "blood"), 0o755)
    return root, bindir


def default_signals():
    """In the child before exec: the signals sent here at their default action and unblocked. A
    shell cannot trap a signal it was started with ignored, and a gate run as a `&` job starts
    every test with SIGINT ignored."""
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.SIG_DFL)
    signal.pthread_sigmask(signal.SIG_SETMASK, [])


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    # A zombie of an exited child is not running; `ps` tells them apart.
    r = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True)
    return bool(r.stdout.strip()) and not r.stdout.strip().startswith("Z")


def run_case(shell, sig, to_group, top, exit_code=None):
    """One run; the list of problems."""
    root, bindir = tree(top)
    placeholder = open(os.path.join(root, TARGET), "rb").read()
    mark = os.path.join(top, "mark")
    tmpdir = os.path.join(top, "tmp")
    os.makedirs(tmpdir)
    env = {"PATH": bindir + ":/usr/bin:/bin", "BUILD_SIGNAL_MARK": mark, "TMPDIR": tmpdir,
           "GEST_CARGO_REGISTRY_SRC": "/home/somebody/.cargo/registry/src/index.crates.io-0a",
           "GEST_ORACLE": os.path.join(top, "no-oracle")}
    if exit_code is not None:
        env["BUILD_SIGNAL_EXIT"] = str(exit_code)
    p = subprocess.Popen([shell, os.path.join(root, "port", "scripts", "build.sh")], env=env,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                         start_new_session=True, preexec_fn=default_signals)
    problems = []
    try:
        deadline = time.time() + 20
        while not os.path.exists(mark) and time.time() < deadline and p.poll() is None:
            time.sleep(0.05)
        pid = None
        try:
            pid = int(open(mark).read().strip())
        except (OSError, ValueError):
            pass
        if exit_code is None:
            if pid is None:
                return ["the stand-in blood did not start: " + p.stderr.read().decode(errors="replace")]
            generated = open(os.path.join(root, TARGET), "rb").read()
            if generated == placeholder or b"/home/somebody/" not in generated:
                problems.append("build_info.py did not write the file before the build")
            if to_group:
                os.killpg(p.pid, sig)
            else:
                os.kill(p.pid, sig)
        try:
            rc = p.wait(10)
        except subprocess.TimeoutExpired:
            problems.append("the shell did not end within 10 s")
            os.killpg(p.pid, signal.SIGKILL)
            rc = p.wait()
        want = exit_code if exit_code is not None else -sig
        if rc != want:
            problems.append(f"exit status {rc}, want {want}")
        time.sleep(0.2)
        if pid is not None and alive(pid):
            problems.append(f"the stand-in blood ({pid}) still runs")
            os.kill(pid, signal.SIGKILL)
        if open(os.path.join(root, TARGET), "rb").read() != placeholder:
            problems.append("build_info.blood is not the placeholder")
        left = [n for n in os.listdir(tmpdir) if n.startswith("build_info.")]
        if left:
            problems.append(f"the saved copy is left: {left}")
    finally:
        if p.poll() is None:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait()
    return problems


def main():
    bad = 0
    cases = [("SIGINT to the group", signal.SIGINT, True), ("SIGTERM to the shell", signal.SIGTERM, False),
             ("SIGHUP to the group", signal.SIGHUP, True)]
    for name, shell in shells():
        if shell is None:
            if name == "dash" and os.environ.get("BUILD_SIGNAL_WITHOUT_DASH") == "1":
                # Only by an explicit choice of the caller, and said out loud.
                print("NOT CHECKED: dash: not installed here (BUILD_SIGNAL_WITHOUT_DASH=1)")
                continue
            bad += 1
            print(f"missing: {name}: no such shell here")
            continue
        runs = [(label, sig, group, None) for label, sig, group in cases] + [("a build that fails with 3", None, False, 3),
                                                                              ("a build that succeeds", None, False, 0)]
        for label, sig, group, code in runs:
            top = tempfile.mkdtemp(prefix="bsig.")
            try:
                problems = run_case(shell, sig, group, top, code)
            finally:
                shutil.rmtree(top, ignore_errors=True)
            if problems:
                bad += 1
                print(f"FAIL {name} ({shell}), {label}: " + "; ".join(problems))
            else:
                print(f"ok {name} ({shell}), {label}")
    print(f"build_signal_check.py: {bad} problems")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
