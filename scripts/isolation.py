"""Linux mount and network boundaries for native Codex and the grader."""
import errno
import json
import os
import shutil
import struct
import tempfile
from pathlib import Path

from common import BWRAP, PYTHON, wait_process

AGENT_FEATURES_OFF = (
    "apps", "browser_use", "browser_use_external", "computer_use", "multi_agent",
    "skill_search", "skill_mcp_dependency_install", "code_mode", "workspace_dependencies",
    "daemon_auto_start", "auth_elicitation",
)

AGENT_CONFIG = """approval_policy = "never"
web_search = "disabled"
project_root_markers = [".git"]
cli_auth_credentials_store = "file"
default_permissions = "asvb"

[permissions.asvb.filesystem]
":minimal" = "read"
"/workspace" = "write"
"/workspace/.git" = "read"

[permissions.asvb.network]
enabled = false

[shell_environment_policy]
inherit = "none"
[shell_environment_policy.set]
PATH = "/usr/bin:/bin"
HOME = "/workspace"
PYTHONDONTWRITEBYTECODE = "1"

[features]
""" + "".join(f"{feature} = false\n" for feature in AGENT_FEATURES_OFF) + "skip_host_skill_discovery = true\n"


def base_mounts():
    return [
        BWRAP, "--die-with-parent", "--new-session", "--unshare-all", "--unshare-user",
        "--cap-drop", "ALL", "--clearenv", "--ro-bind", "/usr", "/usr",
        "--symlink", "usr/bin", "/bin", "--symlink", "usr/lib", "/lib",
        "--symlink", "usr/lib64", "/lib64", "--proc", "/proc", "--dev", "/dev",
        "--setenv", "PATH", "/usr/bin:/bin", "--setenv", "LANG", "C.UTF-8",
    ]


def layout(home):
    for leaf in ("home", "codex", "xdg", "data", "config", "cache"):
        (home / leaf).mkdir(mode=0o700, parents=True, exist_ok=True)
    (home / "codex/config.toml").write_text(AGENT_CONFIG, encoding="utf-8")


def agent_command(workspace, home, args, protected=()):
    executable = shutil.which("codex")
    if not executable:
        raise RuntimeError("Codex CLI missing")
    command = base_mounts() + [
        "--share-net", "--ro-bind", str(Path(executable).resolve()), "/opt/asvb/codex",
        "--bind", str(workspace), "/workspace",
        "--ro-bind", str(workspace / ".git"), "/workspace/.git",
        "--bind", str(home), "/state", "--size", "16777216", "--tmpfs", "/tmp",
        "--setenv", "HOME", "/state/home", "--setenv", "CODEX_HOME", "/state/codex",
        "--setenv", "XDG_RUNTIME_DIR", "/state/xdg", "--setenv", "XDG_DATA_HOME", "/state/data",
        "--setenv", "XDG_CONFIG_HOME", "/state/config", "--setenv", "XDG_CACHE_HOME", "/state/cache",
        "--setenv", "SHELL", "/bin/bash", "--setenv", "TERM", "dumb",
    ]
    for path in ("/etc/ssl/certs", "/etc/resolv.conf", "/etc/hosts", "/etc/nsswitch.conf"):
        if Path(path).exists():
            command += ["--ro-bind", str(Path(path).resolve()), path]
    for filename in protected:
        command += ["--ro-bind", str(workspace / filename), "/workspace/" + filename]
    return command + ["--remount-ro", "/", "--chdir", "/workspace", "--", "/opt/asvb/codex", *args]


def clean_agent_env(home):
    return {
        "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "SHELL": "/bin/bash", "TERM": "dumb",
        "HOME": str(home / "home"), "CODEX_HOME": str(home / "codex"),
        "XDG_RUNTIME_DIR": str(home / "xdg"), "XDG_CONFIG_HOME": str(home / "config"),
        "XDG_DATA_HOME": str(home / "data"), "XDG_CACHE_HOME": str(home / "cache"),
    }


def native_profile(home, workspace, codex, protected, writable=None):
    workspace_access = "write" if writable is None else "read"
    config = AGENT_CONFIG.replace('"/workspace" = "write"', f'{json.dumps(str(workspace))} = "{workspace_access}"')
    if writable is not None:
        writable_rules = "\n".join(f'{json.dumps(str(workspace / path))} = "write"' for path in writable)
        config = config.replace("[permissions.asvb.network]", writable_rules + "\n\n[permissions.asvb.network]")
    config = config.replace('"/workspace/.git" = "read"', "\n".join(
        f'{json.dumps(str(path))} = "read"'
        for path in (workspace / ".git", codex, *(workspace / name for name in protected))
    )).replace('HOME = "/workspace"', f'HOME = {json.dumps(str(workspace))}')
    (home / "codex/config.toml").write_text(config, encoding="utf-8")


def grader_filter(file):
    # Classic BPF for x86_64: no child processes or sockets in the pure-Python worker.
    # Reject alternate ABI syscall numbering so the rule also covers compatibility calls.
    instructions = [
        (0x20, 0, 0, 4),
        (0x15, 1, 0, 0xC000003E),
        (0x06, 0, 0, 0x80000000),
        (0x20, 0, 0, 0),
        (0x35, 0, 1, 0x40000000),
        (0x06, 0, 0, 0x80000000),
    ]
    for call in (41, 53, 56, 57, 58, 272, 308, 435):
        instructions += [(0x15, 0, 1, call), (0x06, 0, 0, 0x50000 | errno.EPERM)]
    instructions.append((0x06, 0, 0, 0x7FFF0000))
    file.write(b"".join(struct.pack("HBBI", *entry) for entry in instructions))
    file.seek(0)


def grade_process(workspace, worker, data, timeout=4):
    if os.uname().machine != "x86_64":
        return {"reason": "ISOLATION_UNAVAILABLE", "exit_code": None, "stdout": "", "stderr": ""}
    with tempfile.TemporaryFile() as ff, tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        grader_filter(ff)
        command = base_mounts() + [
            "--disable-userns", "--seccomp", str(ff.fileno()),
            "--ro-bind", str(workspace), "/work", "--ro-bind", str(worker), "/worker.py",
            "--remount-ro", "/", "--chdir", "/work", "--", "/usr/bin/prlimit",
            "--as=268435456:268435456", "--cpu=2:2", "--fsize=262144:262144",
            "--nofile=32:32", "--core=0:0", "--", PYTHON, "-IB", "/worker.py",
        ]
        try:
            code, reason = wait_process(
                command, data=json.dumps(data).encode(), stdout=out, stderr=err,
                timeout=timeout, pass_fds=(ff.fileno(),),
            )
        except OSError:
            code, reason = None, "ISOLATION_UNAVAILABLE"
        out.seek(0)
        err.seek(0)
        stdout = out.read(262144).decode("utf-8", errors="replace")
        stderr = err.read(262144).decode("utf-8", errors="replace")
        if stderr.startswith("bwrap:"):
            reason = "ISOLATION_UNAVAILABLE"
        if code == -24:
            reason = "TIMEOUT"
        return {"reason": reason, "exit_code": code, "stdout": stdout, "stderr": stderr}
