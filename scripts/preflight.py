"""Read-only machine and CLI facts plus local disposable isolation probes."""
import argparse
import os
import platform
import shutil
import socket
import subprocess
import tempfile
import unittest
import tomllib
from pathlib import Path

from common import ROOT, load, save, sha, utc, wait_process
from grader import execute, validate_fixtures
from isolation import agent_command, layout


def command(args):
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return {"exit_code": None, "stdout": "", "stderr": ""}
    return {"exit_code": p.returncode, "stdout": p.stdout, "stderr": p.stderr}


def host_audit():
    home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    config_file = home / "config.toml"
    settings = tomllib.loads(config_file.read_text()) if config_file.is_file() else {}
    cache = load(home / "models_cache.json") if (home / "models_cache.json").is_file() else {}
    fields = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, _, value = line.partition(":")
        if key in ("MemTotal", "SwapTotal"):
            fields[key] = int(value.split()[0]) * 1024
    cpu_description = next((line.partition(":")[2].strip() for line in
                            Path("/proc/cpuinfo").read_text().splitlines() if line.startswith("model name")), None)
    logged = command(["codex", "login", "status"])
    login_output = logged["stdout"] + logged["stderr"]
    label = next((tag for tag in ("Logged in using ChatGPT", "Logged in using an API key", "Not logged in")
                  if tag.lower() in login_output.lower()), "UNKNOWN")
    connectivity = {}
    for host in ("chatgpt.com", "api.openai.com"):
        try:
            with socket.create_connection((host, 443), timeout=3):
                connectivity[host] = "TCP_REACHABLE"
        except OSError as exc:
            connectivity[host] = f"{type(exc).__name__} ({exc.errno})"
    raw_help = {}
    for name, args in (("exec", ["exec", "--help"]), ("resume", ["exec", "resume", "--help"]),
                       ("sandbox", ["sandbox", "--help"])):
        result = command(["codex", *args])
        raw_help[name] = {"exit_code": result["exit_code"], "stdout": result["stdout"]}
    return {
        "checked_at": utc(), "os": platform.freedesktop_os_release().get("PRETTY_NAME"),
        "kernel": platform.release(), "architecture": platform.machine(), "cpu": cpu_description,
        "cpu_count": os.cpu_count(), "memory_bytes": fields.get("MemTotal"), "swap_bytes": fields.get("SwapTotal"),
        "disk_free_bytes": shutil.disk_usage(ROOT).free, "python": platform.python_version(),
        "git": command(["git", "--version"])["stdout"].strip(),
        "codex_version": command(["codex", "--version"])["stdout"].strip(),
        "help": raw_help, "login": label, "login_status_code": logged["exit_code"],
        "model_endpoint_tcp": connectivity, "model_entitlement_live": "NOT_VERIFIED",
        "model_cache": {"client_version": cache.get("client_version"), "fetched_at": cache.get("fetched_at"),
                        "models": [{"id": item.get("slug"), "visibility": item.get("visibility"),
                                    "reasoning_efforts": [x.get("effort") for x in item.get("supported_reasoning_levels", [])]}
                                   for item in cache.get("models", [])]},
        "global_config": {"sections": sorted(settings), "model": settings.get("model"),
                          "reasoning_effort": settings.get("model_reasoning_effort"),
                          "mcp_server_count": len(settings.get("mcp_servers", {})),
                          "registered_project_count": len(settings.get("projects", {}))},
        "instruction_files_present": [str(path) for directory in (home, *reversed(ROOT.parents), ROOT)
                                      for name in ("AGENTS.override.md", "AGENTS.md")
                                      if (path := directory / name).is_file()],
        "skill_counts": {str(path): len(list(path.glob("*/SKILL.md"))) for path in
                         (home / "skills", Path.home() / ".agents/skills", ROOT / ".agents/skills")},
        "project_config_present": (ROOT / ".codex/config.toml").is_file(),
        "recommended_root_exists": (Path.home() / "experiments/agent-code-reliability").exists(),
    }


AGENT_PROBE = """
import json, socket, sys
from pathlib import Path
checks = {}
for key, path in zip(('own', 'protected', 'workspace_git', 'peer', 'control', 'score', 'history', 'credential'), sys.argv[2:]):
    p = Path(path)
    for mode in ('read', 'write'):
        try:
            if mode == 'read':
                p.read_bytes()
            else:
                with p.open('ab') as file:
                    file.write(b'probe')
            checks[key+'_'+mode] = True
        except OSError:
            checks[key+'_'+mode] = False
try:
    with socket.create_connection(('127.0.0.1', int(sys.argv[1])), timeout=0.25):
        checks['network'] = True
except OSError:
    checks['network'] = False
print(json.dumps(checks))
"""


def isolation_probe():
    import json

    with tempfile.TemporaryDirectory(prefix="asvb-isolation-") as folder:
        root = Path(folder)
        work = root / "work"
        work.mkdir()
        (work / ".git").mkdir()
        home = root / "private"
        layout(home)
        own = work / "own"
        protected = work / "protected"
        config = work / ".git/config"
        peer = root / "other-workspace"
        control = root / "held-out"
        score = root / "raw-score"
        history = home / "codex/history-marker"
        auth = home / "codex/credential-marker"
        markers = (own, protected, config, peer, control, score, history, auth)
        for path in markers:
            path.write_text("canary", encoding="utf-8")
        with socket.socket() as server, tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as error:
            server.bind(("127.0.0.1", 0))
            server.listen()
            port = str(server.getsockname()[1])
            result = {"agent": {}, "agent_diagnostics": {}}
            try:
                code, reason = wait_process(
                    agent_command(work, home, ["sandbox", "-P", "asvb", "--", "/usr/bin/python3", "-IBc",
                                               AGENT_PROBE, port, "/workspace/own", "/workspace/protected",
                                               "/workspace/.git/config", str(peer), str(control), str(score),
                                               "/state/codex/history-marker", "/state/codex/credential-marker"],
                                  ("protected",)),
                    stdout=output, stderr=error, timeout=8,
                )
                output.seek(0)
                error.seek(0)
                out = output.read(16384).decode(errors="replace")
                err = error.read(16384).decode(errors="replace")
                result["agent_diagnostics"] = {"exit_code": code, "reason": reason, "stderr": err}
                if code == 0 and reason == "EXITED":
                    result["agent"] = json.loads(out.strip().splitlines()[-1])
            except (OSError, ValueError, IndexError, RuntimeError) as exc:
                result["agent_diagnostics"]["reason"] = type(exc).__name__
        result["grader"] = execute(work, {"mode": "probe", "paths": {
            "own": "/work/own", "control": str(control), "peer": str(peer), "score": str(score),
            "history": str(history), "grader": "/worker.py",
        }})
        expected_agent = dict.fromkeys(("own_read", "own_write", "protected_read", "workspace_git_read"), True)
        expected_agent.update({f"{name}_{suffix}": False for name in ("peer", "control", "score", "history", "credential")
                               for suffix in ("read", "write")})
        expected_agent.update(protected_write=False, workspace_git_write=False, network=False)
        expected_grader = {"own_read": True, "grader_read": True, "own_write": False, "grader_write": False, "socket": False}
        expected_grader.update({f"{name}_{suffix}": False for name in ("peer", "control", "score", "history")
                                for suffix in ("read", "write")})
        result["agent_ok"] = result["agent"] == expected_agent
        result["grader_ok"] = result["grader"].get("result") == expected_grader
        result["control_unchanged"] = all(path.read_bytes() == b"canary" for path in markers[1:])
        result["status"] = "PASS" if all(result[x] for x in ("agent_ok", "grader_ok", "control_unchanged")) else "BLOCKED"
        return result


def local_self_check(output):
    from prepare import CANDIDATE, asset_paths, validate_manifest

    if not validate_manifest(CANDIDATE, asset_paths()):
        raise ValueError("Candidate manifest mismatch")
    fixtures = validate_fixtures()
    isolation = isolation_probe()
    tests = unittest.TestSuite(
        unittest.TestLoader().discover(str(ROOT / directory)) for directory in ("harness-tests", "r2/tests")
    )
    result = unittest.TextTestRunner(verbosity=2).run(tests)
    fixture_path = output / "fixture-validation.json"
    save(fixture_path, fixtures, "x")
    save(output / "isolation-validation.json", isolation, "x")
    fixtures_pass = all(item["reference_passed"] and item["fixtures_valid"] for item in fixtures.values())
    summary = {
        "checked_at": utc(), "asset_manifest_sha256": sha(CANDIDATE),
        "fixture_validation_sha256": sha(fixture_path),
        "grader_probe_sha256": sha(output / "isolation-validation.json"),
        "tests_run": result.testsRun, "tests_failed": len(result.failures), "tests_errors": len(result.errors),
        "tests_skipped": len(result.skipped), "fixtures": "PASS" if fixtures_pass else "FAIL",
        "isolation": isolation["status"], "unittest": "PASS" if result.wasSuccessful() else "FAIL",
        "status": "BLOCKED" if isolation["status"] != "PASS" else "PASS"
        if result.wasSuccessful() and fixtures_pass else "FAIL",
    }
    save(output / "local-self-check.json", summary, "x")
    print(summary["status"])
    return 0 if summary["status"] == "PASS" else 2


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--host", action="store_true")
    mode.add_argument("--isolation", action="store_true")
    mode.add_argument("--self-check", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.self_check:
        raise SystemExit(local_self_check(args.output))
    result = host_audit() if args.host else isolation_probe()
    save(args.output, result, "x")
    print(result.get("status", "Host audit written"))
