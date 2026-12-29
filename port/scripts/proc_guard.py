"""Every process a test script starts is stopped and reaped, on every way out.

    import proc_guard
    p = proc_guard.popen([...], ...)   # subprocess.Popen, remembered
    proc_guard.stop(p)                 # SIGTERM, wait, then SIGKILL and wait

On import, the module makes sure that the processes `popen` started are killed and reaped when
the script ends in any way it can see:

- a normal end or an exception (atexit);
- SIGTERM, SIGINT or SIGHUP (turned into SystemExit, so `finally` blocks run too);
- the death of the parent process, for example a test runner killed at its timeout. A watcher
  thread sees the parent change and kills the children, then exits with status 1.

SIGKILL of the script itself cannot be caught. The children are started in the script's own
process group, so a runner that kills the group kills them too.
"""
import atexit, os, signal, subprocess, sys, threading, time

_live = []
_lock = threading.Lock()
_parent = os.getppid()


def popen(*args, **kwargs):
    p = subprocess.Popen(*args, **kwargs)
    with _lock:
        _live.append(p)
    return p


def stop(p, sig=signal.SIGTERM, wait=10):
    """Send `sig` if `p` still runs, wait up to `wait` s, then SIGKILL; always reap."""
    try:
        if p.poll() is None:
            try:
                p.send_signal(sig)
            except OSError:
                pass
            try:
                p.wait(timeout=wait)
            except subprocess.TimeoutExpired:
                pass
        if p.poll() is None:
            try:
                p.kill()
            except OSError:
                pass
            p.wait()
    finally:
        with _lock:
            if p in _live:
                _live.remove(p)


def stop_all():
    with _lock:
        live = list(_live)
    for p in live:
        stop(p, signal.SIGKILL, 5)


def _on_signal(signum, _frame):
    raise SystemExit(128 + signum)


def _watch_parent():
    while True:
        time.sleep(0.5)
        if os.getppid() != _parent:
            stop_all()
            os._exit(1)


atexit.register(stop_all)
for _s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
    try:
        signal.signal(_s, _on_signal)
    except (ValueError, OSError):
        pass
threading.Thread(target=_watch_parent, daemon=True).start()
