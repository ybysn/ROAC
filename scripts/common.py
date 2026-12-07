"""Shared controller primitives. These files are never mounted into agent workspaces."""
import hashlib
import json
import os
import signal
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON = "/usr/bin/python3"
BWRAP = "/usr/bin/bwrap"
STATUSES = {"PASS", "FAIL", "BLOCKED", "NOT_EXECUTED", "NOT_VERIFIED"}


def utc():
    return datetime.now(timezone.utc).isoformat()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save(path, data, mode="w"):
    with Path(path).open(mode, encoding="utf-8") as output:
        json.dump(data, output, ensure_ascii=False, indent=2)
        output.write("\n")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sha(path):
    return digest(Path(path).read_bytes())


def wait_process(command, *, cwd=None, env=None, data=None, stdout, stderr, timeout, pass_fds=()):
    with subprocess.Popen(
        command, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=stdout,
        stderr=stderr, start_new_session=True, pass_fds=pass_fds,
    ) as child:
        reason = "EXITED"
        try:
            child.communicate(data, timeout=max(0.001, timeout))
        except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
            reason = "TIMEOUT" if isinstance(exc, subprocess.TimeoutExpired) else "INTERRUPTED"
        finally:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.wait()
        return child.returncode, reason
