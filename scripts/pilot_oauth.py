"""Prepare independent Pilot login slots using the R2 OAuth primitives."""
import argparse
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from common import ROOT, load, save, sha
from isolation import AGENT_CONFIG, layout, native_profile
from prepare import CANDIDATE, CONFIG, ORDER, asset_paths, plan, validate_manifest

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from r2.oauth import (auth_status, binary, credential_metadata, oauth_environment,
                      private_dir, proxy_health, selected_proxy)

METHOD = "chatgpt_plus_oauth"
LOGIN_ONLY = 'forced_login_method = "chatgpt"\n'
HOME_DIRS = ("home", "codex", "xdg", "data", "config", "cache")


def slot(item, phase=1):
    return item["run_id"] + ("-dev" if item["group_id"] == "C" and phase == 2 else "")


def slots(schedule):
    return [key for item in schedule for key in
            ([slot(item), slot(item, 2)] if item["group_id"] == "C" else [slot(item)])]


def checked_root(root):
    if root.parent != Path("/tmp") or not re.fullmatch(r"asvb-pilot-oauth-[a-z0-9_]+", root.name):
        raise ValueError("Use the controller-created Pilot OAuth root under /tmp.")
    return private_dir(root)


def private_file(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1 or stat.S_IMODE(info.st_mode) != 0o600:
        raise ValueError("Expected an owned, unlinked 0600 controller file.")
    return path


def checked_proxy(proxy):
    if (not isinstance(proxy, (list, tuple)) or len(proxy) != 2 or not isinstance(proxy[0], str)
            or type(proxy[1]) is not int or not 0 < proxy[1] <= 65535):
        raise ValueError("Invalid credential-free OAuth proxy.")
    host, port = proxy
    try:
        url = urlsplit(f"http://[{host}]:{port}" if ":" in host else f"http://{host}:{port}")
        valid = url.hostname == host and url.port == port and not any(
            (url.username, url.password, url.path, url.query, url.fragment, re.search(r"\s", host))
        )
    except ValueError:
        valid = False
    if not valid:
        raise ValueError("Invalid credential-free OAuth proxy.")
    return host, port


def enroll(proxy):
    proxy = checked_proxy(proxy)
    if not validate_manifest(CANDIDATE, asset_paths()) or load(ORDER) != plan(load(CONFIG)):
        raise ValueError("The Pilot inventory and execution order must verify before provisioning.")
    root = Path(tempfile.mkdtemp(prefix="asvb-pilot-oauth-", dir="/tmp"))
    for key in slots(load(ORDER)):
        home = root / key
        home.mkdir(mode=0o700)
        layout(home)
        conf = home / "codex/config.toml"
        conf.chmod(0o600)
        conf.write_text(LOGIN_ONLY + AGENT_CONFIG, encoding="utf-8")
    state = root / "transport.json"
    state.touch(mode=0o600, exist_ok=False)
    save(state, {"authentication": METHOD, "manifest_sha256": sha(CANDIDATE), "proxy": proxy})
    return root


def load_enrollment(root):
    stored = load(private_file(checked_root(root) / "transport.json"))
    if stored["authentication"] != METHOD or stored["manifest_sha256"] != sha(CANDIDATE):
        raise ValueError("OAuth enrollment is bound to a different Pilot candidate or login method.")
    return checked_proxy(stored["proxy"])


def home_for(root, key):
    checked_root(root)
    if key not in slots(load(ORDER)):
        raise ValueError("Unknown Pilot OAuth slot.")
    home = private_dir(root / key)
    for name in HOME_DIRS:
        private_dir(home / name)
    private_file(home / "codex/config.toml")
    return home


def active_sessions(home):
    return sorted((home / "codex/sessions").rglob("*.jsonl"))


def check_identity(home, proxy):
    if credential_metadata(home)["mode_0600"] is not True:
        raise PermissionError("An independent ChatGPT OAuth credential with mode 0600 is required.")
    mode = auth_status([str(binary()), "login", "status"], env=oauth_environment(home, proxy),
                       cwd=home / "home")
    if mode["exit_code"] != 0 or mode["local_mode"] != "Logged in using ChatGPT":
        raise PermissionError("The Pilot slot is not logged in with ChatGPT OAuth.")


def validate_enrollment(root, schedule):
    proxy = load_enrollment(root)
    for key in slots(schedule):
        home = home_for(root, key)
        if (home / "codex/config.toml").read_text(encoding="utf-8") != LOGIN_ONLY + AGENT_CONFIG:
            raise ValueError(f"Pilot OAuth slot {key} is not in initial enrollment state.")
        if any(active_sessions(home)) or any((home / "codex/archived_sessions").rglob("*.jsonl")):
            raise ValueError(f"Pilot OAuth slot {key} contains existing session history.")
        check_identity(home, proxy)
    if any(result.get("tls") != "PASS" for result in proxy_health(proxy).values()):
        raise ValueError("OAuth and ChatGPT TLS through the enrolled proxy must pass.")
    return proxy


def configure_stage(home, work, cli, protected):
    conf = private_file(home / "codex/config.toml")
    native_profile(home, work, cli, protected)
    conf.write_text(LOGIN_ONLY + conf.read_text(encoding="utf-8"), encoding="utf-8")


def login(root, key, device):
    if not all(stream.isatty() for stream in (sys.stdin, sys.stdout, sys.stderr)):
        raise ValueError("Complete the official OAuth flow in your own interactive terminal.")
    home = home_for(root, key)
    proxy = load_enrollment(root)
    conf = home / "codex/config.toml"
    if conf.read_text(encoding="utf-8") != LOGIN_ONLY + AGENT_CONFIG:
        raise ValueError("OAuth login is only available for an unused Pilot slot.")
    if credential_metadata(home)["present"]:
        check_identity(home, proxy)
        return
    if any(result.get("tls") != "PASS" for result in proxy_health(proxy).values()):
        raise ValueError("OAuth and ChatGPT TLS through the enrolled proxy must pass.")
    args = [str(binary()), "login"] + (["--device-auth"] if device else [])
    subprocess.run(args, cwd=home / "home", env=oauth_environment(home, proxy), check=True)
    check_identity(home, proxy)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init")
    for name in ("login", "status"):
        command = commands.add_parser(name)
        command.add_argument("root", type=Path)
        if name == "login":
            command.add_argument("slot")
            command.add_argument("--device", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        if args.command == "init":
            proxy = selected_proxy()
            if proxy is None:
                raise ValueError("Set the authorized credential-free HTTPS proxy before enrollment.")
            root = enroll(proxy)
            print(json.dumps({"root":str(root), "slots":slots(load(ORDER)), "authentication":METHOD}))
        elif args.command == "login":
            login(args.root, args.slot, args.device)
            print("ChatGPT OAuth is locally available in the selected slot.")
        else:
            validate_enrollment(args.root, load(ORDER))
            print("All 12 independently enrolled ChatGPT OAuth slots are locally available.")
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        print("BLOCKED — check the final manifest, OAuth slot permissions, login mode and proxy.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
