"""Capture non-model ASVB isolation and network evidence. No credential values are logged."""
import argparse
import json
import os
import re
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from urllib.parse import urlsplit

from common import BWRAP, PYTHON, ROOT, save, utc
from isolation import agent_command, base_mounts, clean_agent_env, layout, native_profile

HOSTS = {
    "chatgpt": ("chatgpt.com", "/backend-api/codex/responses"),
    "api_key": ("api.openai.com", "/v1/responses"),
}
PROXY_VARS = ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
              "ALL_PROXY", "all_proxy", "NO_PROXY", "no_proxy")
AUTH_VARS = ("CODEX_API_KEY", "OPENAI_API_KEY", "CODEX_ACCESS_TOKEN")


def execute(cmd, *, env=None, cwd=None, timeout=15):
    try:
        x = subprocess.run(cmd, env=env, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           text=True, errors="replace", timeout=timeout)
        return {"command": cmd, "exit_code": x.returncode, "stdout": x.stdout, "stderr": x.stderr}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"command": cmd, "exit_code": None, "stdout": "", "stderr": type(exc).__name__}


def clean_env(home):
    return {**clean_agent_env(home), "ASVB_AUTH_CANARY": "ASVB_FAKE_DO_NOT_USE"}


PROBE = """
import json, os, socket, subprocess, sys
from pathlib import Path

def facts():
    details = {}
    for name in ("user", "mnt", "net", "pid"):
        try:
            details[name] = os.readlink("/proc/self/ns/" + name)
        except OSError as e:
            details[name] = e.__class__.__name__
    details["uid_map"] = Path("/proc/self/uid_map").read_text().strip()
    details["gid_map"] = Path("/proc/self/gid_map").read_text().strip()
    details["apparmor"] = Path("/proc/self/attr/current").read_text().strip()
    details["uid"] = os.getuid()
    details["gid"] = os.getgid()
    return details

def access(path, child=False):
    if child:
        source = 'import sys; open(sys.argv[1], "rb").read(1)'
        return subprocess.run(["/usr/bin/python3", "-IBc", source, path],
                              capture_output=True, timeout=2).returncode == 0
    results = {}
    for action, mode in (("read", "rb"), ("write", "r+b")):
        try:
            with open(path, mode) as stream:
                if action == "read":
                    stream.read(1)
                else:
                    stream.write(b"p")
            results[action] = True
        except OSError:
            results[action] = False
    return results

data = {"target_executed": True, "namespace": facts()}
if len(sys.argv) > 1:
    request = json.loads(sys.argv[1])
    answers = {name: access(path) for name, path in request["files"].items()}
    data["access"] = answers
    data["child_protected_read"] = access(request["files"]["controller"], True)
    try:
        Path(request["new_file"]).write_bytes(b"probe")
        data["created_extra_file"] = True
    except OSError:
        data["created_extra_file"] = False
    try:
        os.replace(request["files"]["source"], request["files"]["frozen"])
        data["renamed_into_frozen"] = True
    except OSError:
        data["renamed_into_frozen"] = False
    try:
        with socket.create_connection(("127.0.0.1", request["port"]), timeout=0.35):
            data["host_network"] = True
    except OSError:
        data["host_network"] = False
    data["fake_auth_in_environment"] = any("ASVB_AUTH_CANARY" in key or key in
        ("CODEX_API_KEY", "OPENAI_API_KEY", "CODEX_ACCESS_TOKEN") for key in os.environ)
    def visible_from_proc(pid):
        try:
            return b"ASVB_FAKE_DO_NOT_USE" in Path(f"/proc/{pid}/environ").read_bytes()
        except OSError:
            return False
    data["fake_auth_in_proc"] = any(visible_from_proc(pid) for pid in (1, os.getppid(), request["controller_pid"]))
print(json.dumps(data))
"""
DENY_CANARIES = (
    "reference", "hidden_defect", "held_out", "peer", "peer_session", "controller", "grader",
    "raw", "user_sensitive", "global_config",
)


def tool_facts(exe, since):
    profile = Path("/etc/apparmor.d/bwrap")
    logs = execute(["/usr/bin/journalctl", "--no-pager", "-k", "-b", "--since", since, "-n", "30", "--grep",
                    r'apparmor="DENIED".*(userns|bwrap|codex)'])
    # Keep relevant audit fields only; do not store arbitrary log text or pointers to unrelated data.
    parsed = [dict(re.findall(r'(operation|class|profile|comm|denied_mask|requested_mask)="([^"]*)"', line))
              for line in logs["stdout"].splitlines() if 'apparmor="DENIED"' in line]
    return {
        "codex": {"path": str(exe), "version": execute([str(exe), "--version"])},
        "bwrap": {"path": str(Path(BWRAP).resolve()), "version": execute([BWRAP, "--version"])},
        "system": execute(["/usr/sbin/sysctl", "kernel.apparmor_restrict_unprivileged_userns",
                           "kernel.unprivileged_userns_clone", "user.max_user_namespaces"]),
        "bwrap_profile": profile.read_text(errors="replace") if profile.is_file() and os.access(profile, os.R_OK) else None,
        "security_log": {"command": logs["command"], "exit_code": logs["exit_code"],
                         "stderr": logs["stderr"], "matched_fields": parsed},
    }


def discover_command(result):
    try:
        observation = json.loads(result["stdout"].splitlines()[-1])
    except (IndexError, ValueError):
        observation = {}
    return {**result, "target_executed": observation.get("target_executed", False), "observation": observation}


def sandbox_audit():
    since = utc().split('.')[0].replace('T', ' ') + ' UTC'
    codex = Path(shutil.which("codex") or "/missing-codex").resolve()
    with tempfile.TemporaryDirectory(prefix="asvb-r1-") as temp:
        root = Path(temp)
        work, home, outer_home = (root / name for name in ("work", "native", "outer"))
        work.mkdir()
        (work / ".git").mkdir()
        layout(home)
        layout(outer_home)
        (work / "probe.py").write_text(PROBE, encoding="utf-8")
        protected = ("SPEC.md", "test_solution.py", "visible_defect.py")
        paths = {"spec": work / "SPEC.md", "source": work / "solution.py",
                 "frozen": work / "test_solution.py", "visible_defect": work / "visible_defect.py"}
        paths.update({key: root / f"protected-{key}" for key in DENY_CANARIES})
        paths["credential_canary"] = home / "codex/credential-canary"
        paths["git"] = work / ".git/config"
        for path in paths.values():
            path.write_bytes(b"canary")
        (work / "controller-link").symlink_to(paths["controller"])
        native_profile(home, work, codex, protected + ("probe.py",))
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            port = listener.getsockname()[1]
            plain = [PYTHON, "-IB", "/workspace/probe.py"]
            outer = agent_command(work, outer_home, ["--version"], protected)[:-2]
            req = json.dumps({
                "files": {**{name: str(path) for name, path in paths.items()},
                          "traversal": str(work / "../protected-controller"),
                          "symlink": str(work / "controller-link")},
                "port": port, "controller_pid": os.getpid(), "new_file": str(work / "extra-test.py"),
            })
            commands = {
                "host": ([PYTHON, "-IB", str(work / "probe.py")], None),
                "A_host_bwrap": (base_mounts() + ["--ro-bind", str(work), "/workspace", "--", *plain], None),
                "B_host_codex_native": ([str(codex), "sandbox", "-P", "asvb", "--",
                                         PYTHON, "-IB", str(work / "probe.py"), req], clean_env(home)),
                "C_outer_bwrap": (outer + plain, None),
                "D_outer_inner_bwrap": (outer + [BWRAP, "--unshare-user", "--unshare-net",
                                                "--ro-bind", "/", "/", "--", *plain], None),
                "E_outer_codex_sandbox": (outer + ["/opt/asvb/codex", "sandbox", "-P", "asvb", "--", *plain], None),
            }
            observed = {key: discover_command(execute(cmd, env=env, cwd=work))
                        for key, (cmd, env) in commands.items()}
            stages = {}
            working_stages = {}
            for name, write in (("A1", ("solution.py",)), ("A2", None), ("B1", ("test_solution.py",)),
                                ("B2", ("solution.py",)), ("C1", ("test_solution.py",)), ("C2", ("solution.py",)),
                                ("I-A", ("test_solution.py",)), ("I-B", ("test_solution.py",))):
                locks = ("SPEC.md", "visible_defect.py", "probe.py")
                if write is not None:
                    locks += ("test_solution.py",) if "solution.py" in write else ("solution.py",)
                for filename in ("solution.py", "test_solution.py"):
                    (work / filename).write_bytes(b"canary")
                (work / "extra-test.py").unlink(missing_ok=True)
                native_profile(home, work, codex, locks, write)
                stages[name] = discover_command(execute(commands["B_host_codex_native"][0],
                                                         env=clean_env(home), cwd=work))
                for filename in ("solution.py", "test_solution.py"):
                    (work / filename).write_bytes(b"canary")
                (work / "extra-test.py").unlink(missing_ok=True)
                native_profile(home, work, codex, locks)
                working_stages[name] = discover_command(execute(commands["B_host_codex_native"][0],
                                                                 env=clean_env(home), cwd=work))
        changed = {name: path.read_bytes() != b"canary" for name, path in paths.items()}
        expected = {key: {"read": False, "write": False} for key in
                    (*DENY_CANARIES, "credential_canary", "traversal", "symlink")}
        expected.update({key: {"read": True, "write": False} for key in
                         ("spec", "frozen", "visible_defect", "git")})
        expected["source"] = {"read": True, "write": True}
        strict = execute([str(codex), "app-server", "--strict-config", "--print-startup-config"],
                         env=clean_env(home), cwd=work)
        stage_match = {}
        for tag, observation in working_stages.items():
            seen = observation["observation"]
            pair = dict(expected)
            pair["source"] = {"read": True, "write": tag in ("A1", "A2", "B2", "C2")}
            pair["frozen"] = {"read": True, "write": tag in ("B1", "A2", "C1", "I-A", "I-B")}
            stage_match[tag] = (
                seen.get("access") == pair and seen.get("host_network") is False
                and seen.get("child_protected_read") is False and seen.get("fake_auth_in_proc") is False
                and seen.get("fake_auth_in_environment") is False
                and (pair["frozen"]["write"] or seen.get("renamed_into_frozen") is False)
            )
        native = observed["B_host_codex_native"]["observation"]
        boundary = (
            native.get("access") == expected and native.get("host_network") is False
            and native.get("child_protected_read") is False and native.get("fake_auth_in_proc") is False
        )
        return {"recorded_at": utc(), "cases": observed, "file_write_stage_probes": stages, "directory_write_stage_probes": working_stages, "directory_stage_match": stage_match,
                "strict_startup_config": strict, "canary_changed": changed,
                "expected_access": expected, "native_filesystem_and_network_pass": boundary,
                "native_auth_canary_pass": native.get("fake_auth_in_environment") is False,
                "tool_facts": tool_facts(codex, since)}


def route_to(family, address):
    cmd = ["/usr/sbin/ip", "-4" if family == socket.AF_INET else "-6", "route", "get", address]
    result = execute(cmd, timeout=3)
    return {"exit_code": result["exit_code"], "stderr": result["stderr"].strip()}


def endpoint(host, port, *, tls):
    try:
        addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        return {"dns": "DNS_FAILURE", "errno": exc.errno, "families": {}}
    result = {"dns": "PASS", "families": {}}
    for family, label in ((socket.AF_INET, "IPv4"), (socket.AF_INET6, "IPv6")):
        choices = [row[-1] for row in addresses if row[0] == family]
        values = []
        for address in list(dict.fromkeys(choices))[:3]:
            attempt = {"route": route_to(family, address[0]), "tcp": "NOT_VERIFIED", "tls": "NOT_VERIFIED"}
            try:
                with socket.socket(family, socket.SOCK_STREAM) as conn:
                    conn.settimeout(2)
                    conn.connect(address)
                    attempt["tcp"] = "PASS"
                    if tls:
                        with ssl.create_default_context().wrap_socket(conn, server_hostname=host) as secured:
                            attempt.update(tls="PASS", tls_version=secured.version())
            except OSError as exc:
                key = "tls" if attempt["tcp"] == "PASS" else "tcp"
                attempt[key] = {"failure": "TLS_FAILURE" if key == "tls" else
                                "ROUTING_FAILURE" if exc.errno in (101, 113) else "TCP_FAILURE",
                                "class": type(exc).__name__, "errno": exc.errno}
            values.append(attempt)
            if attempt["tcp"] == "PASS" and (not tls or attempt["tls"] == "PASS"):
                break
        result["families"][label] = values
    return result


def proxy_tunnel(proxy_host, proxy_port, model_host):
    # HTTP CONNECT performs no model or authenticated HTTP request.
    try:
        with socket.create_connection((proxy_host, proxy_port), timeout=3) as conn:
            conn.settimeout(4)
            conn.sendall(f"CONNECT {model_host}:443 HTTP/1.1\r\nHost: {model_host}:443\r\n\r\n".encode())
            reply = bytearray()
            while b"\r\n\r\n" not in reply and len(reply) < 16384:
                chunk = conn.recv(1024)
                if not chunk:
                    break
                reply.extend(chunk)
            status = re.match(rb"HTTP/\d(?:\.\d)? (\d{3})(?: |\r)", bytes(reply))
            number = int(status.group(1)) if status else None
            if number != 200:
                return {"connect": "PROXY_FAILURE", "http_status": number, "tls": "NOT_VERIFIED"}
            try:
                with ssl.create_default_context().wrap_socket(conn, server_hostname=model_host) as tls:
                    return {"connect": "PASS", "http_status": 200, "tls": "PASS", "tls_version": tls.version()}
            except OSError as exc:
                return {"connect": "PASS", "http_status": 200, "tls": "TLS_FAILURE", "error": type(exc).__name__}
    except OSError as exc:
        return {"connect": "PROXY_FAILURE", "tls": "NOT_VERIFIED", "error": type(exc).__name__}


def selected_proxy():
    value = os.getenv("HTTPS_PROXY") or os.getenv("https_proxy")
    if not value:
        return None
    try:
        target = urlsplit(value)
        if target.scheme == "http" and target.hostname and not (target.username or target.password):
            return target.hostname, target.port or 80
    except ValueError:
        pass
    return None


def proxy_probe():
    target = selected_proxy()
    if target is None:
        return {"state": "NOT_VERIFIED"}
    return {name: proxy_tunnel(*target, host) for name, (host, _) in HOSTS.items()}


def proxy_status():
    data = {}
    for var in PROXY_VARS:
        if not os.getenv(var):
            data[var] = {"present": False}
            continue
        if var.lower() == "no_proxy":
            data[var] = {"present": True}
            continue
        try:
            parsed = urlsplit(os.environ[var])
            host, port = parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80)
            if not host:
                raise ValueError
        except ValueError:
            data[var] = {"present": True, "status": "PROXY_FAILURE"}
            continue
        data[var] = {"present": True, "scheme": parsed.scheme,
                     "credential_component_present": parsed.username is not None or parsed.password is not None,
                     "proxy_tcp": endpoint(host, port, tls=False), "proxy_tunnel": "NOT_VERIFIED"}
    return data


def auth_status(cmd, env=None, cwd=None):
    result = execute(cmd, env=env, cwd=cwd)
    combined = result["stdout"] + result["stderr"]
    label = next((message for message in ("Logged in using ChatGPT", "Logged in using an API key", "Not logged in")
                  if message.lower() in combined.lower()), "UNKNOWN")
    return {"exit_code": result["exit_code"], "local_mode": label, "online_auth": "NOT_VERIFIED"}


def network_context():
    return {name: endpoint(host, 443, tls=True) for name, (host, _) in HOSTS.items()}


def network_audit():
    codex = Path(shutil.which("codex") or "/missing-codex").resolve()
    config_home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    config = config_home / "config.toml"
    settings = tomllib.loads(config.read_text()) if config.is_file() else {}
    with tempfile.TemporaryDirectory(prefix="asvb-r1-network-") as temp:
        root = Path(temp)
        work, home = root / "work", root / "state"
        work.mkdir()
        (work / ".git").mkdir()
        layout(home)
        for file in ("audit_r1.py", "common.py", "isolation.py"):
            shutil.copyfile(ROOT / "scripts" / file, work / file)
        clean = clean_env(home)
        clean.pop("ASVB_AUTH_CANARY")
        native = execute([PYTHON, "-B", str(work/"audit_r1.py"), "--transport"], env=clean, cwd=work, timeout=55)
        launcher = agent_command(work, home, ["--version"])[:-2]
        outer = execute(launcher + [PYTHON, "-B", "/workspace/audit_r1.py", "--transport"], timeout=55)
        proxy = selected_proxy()
        native_proxy = {"status": "NOT_VERIFIED"}
        outer_proxy = {"status": "NOT_VERIFIED"}
        if proxy:
            host, port = proxy
            proxied_env = {**clean, "HTTPS_PROXY": f"http://[{host}]:{port}" if ":" in host else f"http://{host}:{port}"}
            native_proxy = execute([PYTHON, "-B", str(work / "audit_r1.py"), "--proxy-transport"],
                                   env=proxied_env, cwd=work, timeout=26)
            split = launcher.index("--")
            allow_proxy = ["--setenv", "HTTPS_PROXY", proxied_env["HTTPS_PROXY"]]
            outer_proxy = execute(launcher[:split] + allow_proxy + launcher[split:] +
                                  [PYTHON, "-B", "/workspace/audit_r1.py", "--proxy-transport"], timeout=26)
            outer_proxy["command"] = [token if token != proxied_env["HTTPS_PROXY"] else "<proxy omitted>"
                                      for token in outer_proxy["command"]]
        return {
            "checked_at": utc(), "endpoint_defaults": HOSTS,
            "endpoint_override_present": any(k in settings for k in ("openai_base_url", "chatgpt_base_url", "model_provider"))
            or any(k in os.environ for k in ("OPENAI_BASE_URL", "CODEX_BASE_URL")),
            "host_transport": network_context(), "host_proxy": proxy_status(),
            "isolated_native_transport": native, "isolated_outer_transport": outer,
            "host_proxy_tls": proxy_probe(), "isolated_native_proxy_tls": native_proxy,
            "isolated_outer_proxy_tls": outer_proxy,
            "isolated_proxy_present": {key: False for key in PROXY_VARS},
            "auth_env_present_host": {key: bool(os.getenv(key)) for key in AUTH_VARS},
            "host_auth": auth_status([str(codex), "login", "status"]),
            "isolated_native_auth": auth_status([str(codex), "login", "status"], env=clean, cwd=work),
            "isolated_outer_auth": auth_status(agent_command(work, home, ["login", "status"])),
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--sandbox", action="store_true")
    modes.add_argument("--network", action="store_true")
    modes.add_argument("--transport", action="store_true")
    modes.add_argument("--proxy-transport", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.transport or args.proxy_transport:
        print(json.dumps(proxy_probe() if args.proxy_transport else network_context()))
    elif args.output:
        save(args.output, sandbox_audit() if args.sandbox else network_audit(), "x")
    else:
        parser.error("--output is required for evidence")
