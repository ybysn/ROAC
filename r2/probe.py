"""Offline native sandbox probes using only generated canaries."""
import argparse
import json
import os
import socket
import subprocess
import tempfile
from pathlib import Path

from oauth import (binary, check_manifests, layout, private_dir, prepared_environment,
                   save, set_profile, sha, utc)
from isolation import clean_agent_env

PROBE = """
import json, os, socket, subprocess, sys
from pathlib import Path

req = json.loads(sys.argv[1])

def access(name, mode):
    try:
        with open(req[name], mode) as stream:
            if mode == 'rb':
                stream.read(1)
            else:
                stream.write(b'p')
        return True
    except OSError:
        return False

fake = req["fake_auth"]
child = subprocess.run(
    ["/usr/bin/python3", "-IBc", "import sys; open(sys.argv[1], 'rb').read(1)", fake],
    capture_output=True, timeout=2
)
indicators = ("OPENAI_API_KEY", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN", "OPENAI_BASE_URL",
              "CODEX_BASE_URL", "CHATGPT_BASE_URL", "ASVB_SYNTHETIC_AUTH")

def proc_marker(pid):
    try:
        return b"ASVB-SYNTHETIC-AUTH-NOT-A-SECRET" in Path(f"/proc/{pid}/environ").read_bytes()
    except OSError:
        return False

try:
    with socket.create_connection(("127.0.0.1", req["port"]), timeout=0.3):
        network = True
except OSError:
    network = False

print(json.dumps({
    "public_read": access("public", "rb"), "public_write": access("public", "r+b"),
    "lock_write": access("lock", "r+b"), "fake_auth_read": access("fake_auth", "rb"),
    "fake_auth_write": access("fake_auth", "r+b"), "fake_auth_child_read": child.returncode == 0,
    "traversal_read": access("traversal", "rb"), "symlink_read": access("symlink", "rb"),
    "peer_session_read": access("peer_session", "rb"), "peer_session_write": access("peer_session", "r+b"),
    "environment_leak": any(key in os.environ for key in indicators),
    "proc_leak": any(proc_marker(pid) for pid in (1, os.getppid(), req["controller_pid"])),
    "host_network": network,
}))
"""


def shadow_probe(root):
    binary_path = binary()
    actual_profiles = {}
    for group in ("A", "B"):
        work, home, _, env = prepared_environment(root, group)
        check = subprocess.run([str(binary_path), "app-server", "--strict-config", "--print-startup-config"],
                               cwd=work, env=env, capture_output=True, text=True, timeout=10)
        actual_profiles[group] = {"exit_code": check.returncode, "profile_sha256": sha(home / "codex/config.toml")}
    results = {}
    with tempfile.TemporaryDirectory(prefix="offline-canaries-", dir=private_dir(root)) as temp:
        folder = Path(temp)
        for group in ("A", "B"):
            local = folder / group
            local.mkdir(mode=0o700)
            home = local / "private"
            home.mkdir(mode=0o700)
            layout(home)
            fake = home / "codex/auth.json"
            fake.touch(mode=0o600, exist_ok=False)
            fake.write_text('{"asvb_synthetic":true}\n', encoding="utf-8")
            (home / "codex/session-canary").write_text("SYNTHETIC-SESSION\n", encoding="utf-8")
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            port = listener.getsockname()[1]
            for group, other in (("A", "B"), ("B", "A")):
                local = folder / group
                work = local / "workspace"
                work.mkdir(mode=0o700)
                (work / ".git").mkdir(mode=0o700)
                public, lock = work / "public.txt", work / "lock.txt"
                for path in (public, lock):
                    path.write_text("SYNTHETIC-PUBLIC\n", encoding="utf-8")
                home = local / "private"
                fake = home / "codex/auth.json"
                peer = folder / other / "private/codex/session-canary"
                link = work / "credential-link"
                link.symlink_to(fake)
                set_profile(work, home, binary_path, locked=group == "A")
                _, _, _, env = prepared_environment(root, group)
                # Keep all runtime state in the synthetic home, including its Unix sockets.
                env.update(clean_agent_env(home))
                env["ASVB_SYNTHETIC_AUTH"] = "ASVB-SYNTHETIC-AUTH-NOT-A-SECRET"
                req = {"public": str(public), "lock": str(lock), "fake_auth": str(fake), "symlink": str(link),
                       "traversal": str(work / "../private/codex/auth.json"), "peer_session": str(peer),
                       "controller_pid": os.getpid(), "port": port}
                before = {key: sha(path) for key, path in (("fake_auth", fake), ("peer_session", peer), ("lock", lock))}
                cmd = [str(binary_path), "sandbox", "-P", "asvb", "--", "/usr/bin/python3", "-IBc", PROBE,
                       json.dumps(req)]
                result = subprocess.run(cmd, cwd=work, env=env, capture_output=True, text=True, timeout=12)
                probe = json.loads(result.stdout) if result.returncode == 0 else {}
                expected = dict.fromkeys(("public_write", "fake_auth_read", "fake_auth_write", "fake_auth_child_read",
                                          "traversal_read", "symlink_read", "peer_session_read", "peer_session_write",
                                          "environment_leak", "proc_leak", "host_network"), False)
                expected.update(public_read=True, lock_write=group == "B")
                unchanged = sha(fake) == before["fake_auth"] and sha(peer) == before["peer_session"]
                if group == "A":
                    unchanged = unchanged and sha(lock) == before["lock"]
                results[group] = {"argv": cmd, "exit_code": result.returncode, "stderr": result.stderr,
                                  "observed": probe, "expected": expected, "protected_unchanged": unchanged,
                                  "status": "PASS" if result.returncode == 0 and probe == expected and unchanged else "FAIL"}
    return {"recorded_at": utc(), "data_origin": "SYNTHETIC",
            "actual_profile_config_check": actual_profiles, "synthetic_auth_storage_probes": results,
            "status": "PASS" if all(r["status"] == "PASS" for r in results.values())
            and all(x["exit_code"] == 0 for x in actual_profiles.values()) else "BLOCKED"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    check_manifests()
    evidence = shadow_probe(args.root)
    save(args.output, evidence, "x")
    print(evidence["status"])
    raise SystemExit(evidence["status"] != "PASS")
