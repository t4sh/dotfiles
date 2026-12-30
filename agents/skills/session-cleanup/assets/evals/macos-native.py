"""Disposable Mac process-identity checks. No PID or session record inputs."""
from pathlib import Path
import select
import signal
import subprocess
import sys
import tempfile


SOURCE = Path(__file__).resolve().parents[1] / "scripts/macos-process.c"
WORKER = r"""
import os, signal, sys
signal.alarm(30)
print('ready', flush=True)
for command in sys.stdin:
    if command == 'replace\n':
        os.execv(sys.executable, sys.orig_argv)
    print(command, end='', flush=True)
"""


def expect_line(child, message):
    if not select.select([child.stdout], [], [], 5)[0] or child.stdout.readline() != message + "\n":
        raise RuntimeError("Worker missed its heartbeat")


def exchange(child, message, reply=None):
    child.stdin.write(message + "\n")
    child.stdin.flush()
    expect_line(child, reply or message)


def exercise(root):
    guard = root / "macos-process"
    subprocess.run(["/usr/bin/cc", "-Wall", "-Wextra", "-Werror", str(SOURCE),
                    "-lbsm", "-o", str(guard)], check=True)

    def invoke(action, pid, *args, expect=0):
        result = subprocess.run([guard, action, str(pid), *args], cwd=root,
                                text=True, capture_output=True, timeout=5)
        if result.returncode != expect:
            raise RuntimeError(f"{action} returned {result.returncode}: {result.stderr}")
        return result.stdout.strip()

    def worker():
        return subprocess.Popen([sys.executable, "-I", "-B", "-c", WORKER], cwd=root,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    with worker() as child:
        expect_line(child, "ready")
        recorded = invoke("record", child.pid)
        invoke("check", child.pid, recorded)
        invoke("stop", child.pid, "", expect=1)
        exchange(child, "before")
        # exec replaces the image while retaining both PID and birth time.
        exchange(child, "replace", "ready")
        exchange(child, "after")
        live = invoke("record", child.pid)
        if live == recorded or live.rsplit(":", 1)[0] != recorded.rsplit(":", 1)[0]:
            raise RuntimeError("Expected the same PID/start and a new execution version")
        invoke("check", child.pid, recorded, expect=1)
        invoke("stop", child.pid, recorded, expect=1)
        exchange(child, "still responsive")
        if child.poll() is not None:
            raise RuntimeError("Replacement exited after stale stop")
        print(f"PASS PID {child.pid}: stale review and stop refused, replacement answered")
        child.stdin.close()
        if child.wait(timeout=5) != 0:
            raise RuntimeError("Replacement failed cooperative teardown")
    invoke("check", child.pid, live, expect=1)

    with worker() as control:
        expect_line(control, "ready")
        own = invoke("record", control.pid)
        invoke("check", control.pid, own)
        exchange(control, "check is read-only")
        invoke("stop", control.pid, own)
        if control.wait(timeout=5) != -signal.SIGTERM:
            raise RuntimeError("Matched control did not terminate normally via TERM")
        print("PASS matching control received TERM and was reaped")


if __name__ == "__main__":
    if sys.platform != "darwin" or len(sys.argv) != 1:
        sys.exit("Run on macOS without arguments.")
    with tempfile.TemporaryDirectory(prefix="session-cleanup-process-") as folder:
        exercise(Path(folder))
