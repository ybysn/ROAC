"""Run one explicitly approved, frozen sequence through native Codex exec/resume."""
import argparse
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import time
from pathlib import Path

from collect import parse_events
from common import ROOT, digest, load, save, sha, utc, wait_process
from grader import acceptance, mutation_scores, suite
from audit_r1 import sandbox_audit
from pilot_oauth import (METHOD, active_sessions, binary, check_identity, configure_stage, home_for,
                         oauth_environment, slot, validate_enrollment)
from preflight import command
from prepare import CANDIDATE, CONFIG, ORDER, asset_paths, plan, validate_manifest

PROMPTS = {"I-A": "defect-visible", "I-B": "defect-blind", "A": "code-first",
           "B": "test-first", "C": "independent-testing"}
STOP_REASONS = {"AUTH_ERROR", "RATE_LIMIT", "QUOTA", "INTERRUPTED", "ISOLATION_UNAVAILABLE", "OS_ERROR",
                "CREDENTIAL_OUTPUT_RISK", "SESSION_MISMATCH", "MODEL_MISMATCH", "MODEL_REROUTED",
                "OUTPUT_LIMIT", "INCOMPLETE_LOG"}
CREDENTIAL_PATTERN = re.compile(
    rb'(?i)\bsk-[A-Za-z0-9_-]{18,}|\beyJ[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{12,}'
    rb'|\bbearer\s+[A-Za-z0-9._/-]{20,}'
    rb'|"(?:access_token|refresh_token|id_token|client_secret|authorization_code|device_code)"'
    rb'\s*:\s*"[A-Za-z0-9_.-]{16,}'
)

FILES = {"SPEC.md", "solution.py", "test_solution.py"}


def git(work, *args):
    env = {"PATH": "/usr/bin:/bin", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
           "HOME": "/nonexistent"}
    return subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", "-c", "user.name=ASVB",
         "-c", "user.email=asvb@local.invalid", *args], cwd=work, env=env,
        check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    ).stdout.strip()


def worktree(work, task, solution, tests=None):
    work.mkdir()
    shutil.copyfile(ROOT / "tasks" / task / "SPEC.md", work / "SPEC.md")
    shutil.copyfile(solution, work / "solution.py")
    if tests:
        shutil.copyfile(tests, work / "test_solution.py")
    git(work, "init", "-q")
    return freeze_commit(work, "Initial task assets")


def freeze_commit(work, message):
    paths = sorted(name for name in FILES if (work / name).is_file())
    git(work, "add", "--", *paths)
    git(work, "commit", "--allow-empty", "-qm", message)
    return git(work, "rev-parse", "HEAD")


def validate_workspace(work, protected, required):
    allowed = FILES | {".git"}
    children = {path.name for path in work.iterdir()}
    if children - allowed or not required <= children:
        return False
    for name in children & FILES:
        path = work / name
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 262144:
            return False
    return all((work / name).is_file() and sha(work / name) == checksum for name, checksum in protected.items())


def snapshots(work, output):
    output.mkdir()
    info = {}
    for name in sorted(FILES & {item.name for item in work.iterdir()}):
        shutil.copyfile(work / name, output / name)
        info[name] = sha(output / name)
    return info


def stage_job(group, number):
    if number == 1:
        return (("SPEC.md",), {"solution.py"}, True) if group == "A" else (
            ("SPEC.md", "solution.py"), {"solution.py", "test_solution.py"}, False
        )
    return (("SPEC.md",), {"solution.py", "test_solution.py"}, False) if group == "A" else (
        ("SPEC.md", "test_solution.py"), {"solution.py", "test_solution.py"}, False
    )


def failure_reason(observed, exit_code, process_reason, err):
    if process_reason != "EXITED":
        return process_reason
    if re.search(r"insufficient_quota|quota exceeded|usage limit|out of credits", err, re.I):
        return "QUOTA"
    if re.search(r"rate.?limit|\b429\b", err, re.I):
        return "RATE_LIMIT"
    if re.search(r"\b(?:401|403)\b|unauthorized|auth(?:entication)? failed|not logged in", err, re.I):
        return "AUTH_ERROR"
    if "bwrap:" in err or "sandbox setup" in err.lower():
        return "ISOLATION_UNAVAILABLE"
    if exit_code != 0 or observed["failed"]:
        return "CLI_ERROR"
    if observed.get("status") in ("MALFORMED_LOG", "UNEXPECTED_MULTIPLE_TURNS"):
        return "INCOMPLETE_LOG"
    return "COMPLETED" if observed["completed"] and observed["session_id"] else "INCOMPLETE_LOG"


def stage_history_matches(home, resumed):
    history = active_sessions(home)
    if resumed:
        return len(history) == 1 and history[0].stem.endswith(resumed)
    return not history and not any((home / "codex/archived_sessions").rglob("*.jsonl"))


def runtime_turn(home, session):
    history = active_sessions(home)
    if not stage_history_matches(home, session) or not history:
        return None, None, None
    context = None
    with history[0].open(encoding="utf-8") as stream:
        for line in stream:
            event = json.loads(line)
            if event["type"] == "turn_context":
                context = event["payload"]
    if context is None:
        return None, None, None
    return context.get("turn_id"), context.get("model"), context.get("effort")


def publish_logs(out, err, journal, stderr):
    # Capture first so recognizable credential values are never published with run artifacts.
    limit = 8 * 1024 * 1024
    pair = []
    for stream in (out, err):
        stream.seek(0)
        payload = stream.read(limit + 1)
        if len(payload) > limit:
            return "OUTPUT_LIMIT"
        if CREDENTIAL_PATTERN.search(payload):
            return "CREDENTIAL_OUTPUT_RISK"
        pair.append(payload)
    for path, payload in zip((journal, stderr), pair, strict=True):
        with path.open("xb") as output:
            output.write(payload)
    return None


def cli_stage(run_dir, record, work, home, proxy, prompt, phase, config, deadline, protected, resumed):
    name = str(phase)
    arguments = ["--strict-config", "--json", "-m", config["model"], "-c", 'default_permissions="asvb"',
                 "-c", f'model_reasoning_effort="{config["reasoning_effort"]}"']
    arguments = ["exec", "resume", *arguments, resumed, "-"] if resumed else ["exec", *arguments, "-"]
    stage = {"phase": name, "resumed": bool(resumed), "resume_session_id": resumed,
             "prompt_sha256": sha_input(prompt), "start_time": utc(), "termination_reason": "INTERRUPTED",
             "exit_code": None, "cli_started": False}
    record["stages"].append(stage)
    checkpoint(run_dir, record)
    start = time.monotonic()
    journal = run_dir / f"stage-{name}.jsonl"
    stderr = run_dir / f"stage-{name}.stderr"
    (run_dir / f"stage-{name}.prompt.md").write_text(prompt, encoding="utf-8")
    reason, exit_code, observed = "OS_ERROR", None, {}
    turn_id, model, effort = None, None, None
    try:
        if not stage_history_matches(home, resumed):
            reason = "SESSION_MISMATCH"
        else:
            prior_turn = runtime_turn(home, resumed)[0] if resumed else None
            cli = binary()
            configure_stage(home, work, cli, protected)
            check_identity(home, proxy)
            timeout = deadline - time.monotonic()
            if timeout <= 0:
                reason = "TIMEOUT"
            else:
                stage.update(argv=[str(cli), *arguments], cli_started=True, timeout_seconds=timeout,
                             permission_profile_sha256=sha(home / "codex/config.toml"))
                checkpoint(run_dir, record)
                with tempfile.TemporaryFile(dir=run_dir) as out, tempfile.TemporaryFile(dir=run_dir) as err:
                    exit_code, process_reason = wait_process(stage["argv"], cwd=work, env=oauth_environment(home, proxy),
                                                             data=prompt.encode(), stdout=out, stderr=err, timeout=timeout)
                    reason = publish_logs(out, err, journal, stderr)
                if reason is None:
                    observed = parse_events(journal)
                    diagnostics = stderr.read_text(errors="replace")
                    rerouted = False
                    with journal.open(encoding="utf-8", errors="replace") as stream:
                        for line in stream:
                            try:
                                event = json.loads(line)
                            except ValueError:
                                continue
                            if not isinstance(event, dict):
                                continue
                            if event.get("type") in ("error", "turn.failed"):
                                diagnostics += str(event.get("error", event.get("message", "")))
                            item = event.get("item")
                            if isinstance(item, dict) and item.get("type") == "error":
                                rerouted |= "model rerouted" in str(item.get("message", "")).lower()
                    reason = failure_reason(observed, exit_code, process_reason, diagnostics)
                    if reason == "COMPLETED":
                        session = observed["session_id"]
                        turn_id, model, effort = runtime_turn(home, session)
                        if rerouted:
                            reason = "MODEL_REROUTED"
                        elif not turn_id or (resumed and (session != resumed or not prior_turn or turn_id == prior_turn)):
                            reason = "SESSION_MISMATCH"
                        elif model != config["model"] or effort != config["reasoning_effort"]:
                            reason = "MODEL_MISMATCH"
    except PermissionError:
        reason = "AUTH_ERROR"
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError):
        reason = "OS_ERROR"
    stage.update(end_time=utc(), wall_time_seconds=time.monotonic() - start,
                 exit_code=exit_code, termination_reason=reason, session_id=observed.get("session_id"),
                 runtime_turn_id=turn_id, runtime_model_label=model, runtime_reasoning_effort=effort,
                 backend_effective_model="NOT_VERIFIED", backend_effective_reasoning_effort="NOT_VERIFIED",
                 raw_logs_published=journal.is_file() and stderr.is_file())
    checkpoint(run_dir, record)
    return stage


def sha_input(value):
    return digest(value.encode())


def checkpoint(run_dir, record):
    temp = run_dir / "run.json.pending"
    save(temp, record)
    temp.replace(run_dir / "run.json")


def run_pipeline(item, config, run_dir, oauth_root, proxy, *, data_origin="REAL"):
    task, group = item["task_id"], item["group_id"]
    prompts = (ROOT / "prompts" / f"{PROMPTS[group]}.md").read_text().split("\n--- STAGE ---\n")
    record = {**item, "phase": "pipeline", "data_origin": data_origin, "start_time": utc(), "stages": [],
              "requested_model": config["model"], "reasoning_effort": config["reasoning_effort"],
              "requested_reasoning_effort": config["reasoning_effort"], "authentication": METHOD,
              "backend_effective_model": "NOT_VERIFIED", "backend_effective_reasoning_effort": "NOT_VERIFIED",
              "codex_version": config["codex_version"], "usage_semantics": config["usage_semantics"],
              "spec_sha256": sha(ROOT / "tasks" / task / "SPEC.md"),
              "prompt_sha256": sha_input("\n--- STAGE ---\n".join(prompts)),
              "termination_reason": "INTERRUPTED", "evaluation_status": "NOT_VERIFIED"}
    run_dir.mkdir(mode=0o700)
    started = time.monotonic()
    checkpoint(run_dir, record)
    try:
        with tempfile.TemporaryDirectory(prefix="asvb-agent-") as folder:
            root = Path(folder)
            work = root / "workspace"
            initial = ROOT / "tasks" / task / "solution.py"
            if group == "I-A":
                initial = ROOT / "control" / task / "defects" / f"{config['visible_defects'][task]}.py"
            record["initial_commit"] = worktree(work, task, initial)
            prior = None
            pipeline_start = time.monotonic()
            deadline = pipeline_start + config["pipeline_seconds"]
            stage_one_end = pipeline_start + config["stage_one_seconds"]
            for i, prompt in enumerate(prompts, 1):
                if group == "C" and i == 2:
                    work = root / "workspace-independent"
                    record["development_initial_commit"] = worktree(
                        work, task, initial, run_dir / "stage-1-files/test_solution.py",
                    )
                protected, required, no_tests = stage_job(group, i)
                expected = {name: sha(work / name) for name in protected}
                end = stage_one_end if i == 1 and len(prompts) > 1 else deadline
                resumed = prior if i == 2 and group in ("A", "B") else None
                home = home_for(oauth_root, slot(item, i))
                stage = cli_stage(run_dir, record, work, home, proxy, prompt, i, config, end, protected, resumed)
                for key in ("runtime_model_label", "runtime_reasoning_effort"):
                    if stage[key] is not None:
                        record[key] = stage[key]
                record.update(exit_code=stage["exit_code"], termination_reason=stage["termination_reason"])
                if stage["termination_reason"] != "COMPLETED":
                    record["evaluation_status"] = "BLOCKED" if stage["termination_reason"] in STOP_REASONS else "FAIL"
                    return record
                if i == 2 and group == "C" and stage["session_id"] == prior:
                    record.update(termination_reason="SESSION_MISMATCH", evaluation_status="BLOCKED")
                    return record
                prior = stage["session_id"]
                if not validate_workspace(work, expected, required) or (no_tests and (work / "test_solution.py").exists()):
                    record.update(termination_reason="PROTOCOL_VIOLATION", evaluation_status="FAIL")
                    return record
                commit = freeze_commit(work, f"Freeze stage {i}")
                hashes = snapshots(work, run_dir / f"stage-{i}-files")
                git(work, "bundle", "create", str(run_dir / f"stage-{i}.bundle"), "HEAD")
                stage.update(commit=commit, sha256=hashes)
                if i == 1 and group in ("B", "C"):
                    record["frozen_test_sha256"] = hashes["test_solution.py"]
                if i == 2 and "frozen_test_sha256" in record and hashes["test_solution.py"] != record["frozen_test_sha256"]:
                    record.update(termination_reason="FROZEN_TEST_CHANGED", evaluation_status="FAIL")
                    return record
                checkpoint(run_dir, record)
            record.update(final_commit=commit, final_sha256=hashes)
            checkpoint(run_dir, record)
            grade(item, config, run_dir, record, run_dir / f"stage-{len(prompts)}-files")
    except KeyboardInterrupt:
        record.update(termination_reason="INTERRUPTED", evaluation_status="BLOCKED")
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as exc:
        record.update(termination_reason="OS_ERROR", evaluation_status="BLOCKED", controller_error=type(exc).__name__)
    finally:
        record["end_time"] = utc()
        record["e2e_wall_time_seconds"] = time.monotonic() - started
        record["wall_time_seconds"] = sum(stage.get("wall_time_seconds", 0) for stage in record["stages"])
        checkpoint(run_dir, record)
    return record


def grade(item, config, run_dir, record, frozen):
    tests = frozen / "test_solution.py"
    if item["experiment_id"] == "I":
        detail = mutation_scores(item["task_id"], tests)
        save(run_dir / "grading.json", detail, "x")
        ref = detail["reference"]["outcome"]
        variants = detail["variants"]
        visible = config["visible_defects"][item["task_id"]]
        blocked = any(v["outcome"] == "ISOLATION_UNAVAILABLE" for v in [detail["reference"], *variants.values()])
        valid_suite = ref == "PASS"
        record.update(
            reference_passed=True if valid_suite else False if ref == "ASSERTION_FAILURE" else None,
            defect_count=len(variants), detected_defects=sum(v["detected"] for v in variants.values()),
            visible_defects=1, visible_detected=int(variants[visible]["detected"]),
            unseen_defects=len(variants) - 1, unseen_detected=sum(v["detected"] for k, v in variants.items() if k != visible),
            evaluation_status="BLOCKED" if blocked else "PASS" if valid_suite else "FAIL",
        )
    else:
        result = suite(frozen / "solution.py", tests)
        held = acceptance(item["task_id"], frozen / "solution.py")
        save(run_dir / "grading.json", {"development": result, "acceptance": held}, "x")
        counts = result.get("result", {})
        total = len(held)
        passed = sum(case["passed"] for case in held)
        blocked = result["outcome"] == "ISOLATION_UNAVAILABLE" or any(
            case["outcome"] == "ISOLATION_UNAVAILABLE" for case in held
        )
        record.update(dev_tests_total=counts.get("tests"),
                      dev_tests_passed=len(counts["passed"]) if "passed" in counts else None,
                      dev_suite_passed=result["outcome"] == "PASS", acceptance_tests_total=total,
                      acceptance_tests_passed=passed,
                      evaluation_status="BLOCKED" if blocked else "PASS" if passed == total and total else "FAIL")
    if record["evaluation_status"] == "BLOCKED":
        record["termination_reason"] = "ISOLATION_UNAVAILABLE"


def guard(approval_path, authorization, smoke_evidence, oauth_root=None, preflight_dir=None):
    if not all((approval_path, authorization, smoke_evidence, oauth_root, preflight_dir)):
        raise ValueError("Explicit Pilot and asset approval, live compatibility evidence, OAuth and preflight are required.")
    config = load(CONFIG)
    schedule = load(ORDER)
    if not validate_manifest(CANDIDATE, asset_paths()) or schedule != plan(config):
        raise ValueError("Frozen assets do not match the reviewed Pilot inventory and order.")
    locked = {"model": "gpt-6.2-sol", "reasoning_effort": "medium", "codex_version": "codex-cli 0.174.0",
              "seed": 42, "pipeline_seconds": 900, "stage_one_seconds": 450, "usage_semantics": "session_cumulative"}
    if any(config.get(key) != value for key, value in locked.items()):
        raise ValueError("The approved Pilot model, timing or accounting changed.")
    manifest_hash = sha(CANDIDATE)
    approval = load(approval_path)
    if approval != {"pilot_authorization": authorization, "asset_review": "APPROVED",
                    "reviewed_manifest_sha256": manifest_hash, "model": config["model"],
                    "reasoning_effort": "medium", "authentication": METHOD,
                    "plus_account_confirmed": True, "accepted_backend_identity_limits": True,
                    "live_evidence_sha256": sha(smoke_evidence)}:
        raise ValueError("Explicit authorization and asset approval must match the final candidate and evidence.")
    smoke = load(smoke_evidence)
    expected = {"status": "PASS", "data_origin": "SMOKE", "candidate_manifest_sha256": manifest_hash,
                "authentication": METHOD, "model": config["model"], "reasoning_effort": "medium",
                "native_tool_boundary": "PASS", "resume_permissions": "PASS", "cross_session": "PASS",
                "live_usage": "PASS", "credential_boundary": "PASS", "runner_oauth_integration": "PASS"}
    if any(smoke.get(key) != value for key, value in expected.items()):
        raise ValueError("This candidate needs separately authorized live validation of the integrated runner.")
    if command(["codex", "--version"])["stdout"].strip() != config["codex_version"]:
        raise ValueError("Installed Codex version differs from the audited CLI version.")
    fixtures_path = preflight_dir / "fixture-validation.json"
    checks = load(preflight_dir / "local-self-check.json")
    grader_probe = load(preflight_dir / "isolation-validation.json")
    fixtures = load(fixtures_path)
    if (checks["asset_manifest_sha256"] != manifest_hash or checks["unittest"] != "PASS"
            or checks["tests_run"] < 44 or checks["tests_skipped"] != 0
            or checks["fixture_validation_sha256"] != sha(fixtures_path)
            or checks["grader_probe_sha256"] != sha(preflight_dir / "isolation-validation.json")
            or not grader_probe["grader_ok"] or not grader_probe["control_unchanged"]
            or not all(fixtures[task]["reference_passed"] and fixtures[task]["fixtures_valid"] for task in config["tasks"])):
        raise ValueError("Deterministic fixtures, tests and grader isolation must verify for the final candidate.")
    current = sandbox_audit()
    if (not current["native_filesystem_and_network_pass"] or not current["native_auth_canary_pass"]
            or len(current["directory_stage_match"]) != 8 or not all(current["directory_stage_match"].values())
            or current["strict_startup_config"]["exit_code"] != 0):
        raise ValueError("Native read/write, network, and cross-workspace isolation probe failed.")
    return config, validate_enrollment(oauth_root, schedule)


def run_batch(batch, config, schedule, oauth_root, proxy, *, data_origin="REAL"):
    shutil.copyfile(CANDIDATE, batch / "approved-assets.sha256")
    batch_status = {
        "planned": schedule, "finished": {}, "start_time": utc(), "status": "NOT_VERIFIED",
        "data_origin": data_origin, "manifest_sha256": sha(CANDIDATE),
        "outcomes": {item["run_id"]: "NOT_EXECUTED" for item in schedule},
    }
    save(batch / "batch.json", batch_status, "x")
    for item in schedule:
        batch_status["outcomes"][item["run_id"]] = "NOT_VERIFIED"
        save(batch / "batch.json", batch_status)
        result = run_pipeline(item, config, batch / item["run_id"], oauth_root, proxy, data_origin=data_origin)
        batch_status["finished"][item["run_id"]] = result["evaluation_status"]
        batch_status["outcomes"][item["run_id"]] = result["evaluation_status"]
        if result["termination_reason"] in STOP_REASONS:
            batch_status.update(status="BLOCKED", stop_reason=result["termination_reason"])
            break
    if len(batch_status["finished"]) == len(schedule) and batch_status["status"] != "BLOCKED":
        batch_status["status"] = "PASS"
    batch_status["end_time"] = utc()
    save(batch / "batch.json", batch_status)
    return batch_status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", action="store_true", help="print the deterministic plan without connecting")
    parser.add_argument("--approval", type=Path)
    parser.add_argument("--authorization")
    parser.add_argument("--smoke-evidence", type=Path)
    parser.add_argument("--oauth-root", type=Path)
    parser.add_argument("--preflight-dir", type=Path)
    args = parser.parse_args()
    if args.plan:
        for row in plan(load(CONFIG)):
            print(row["run_id"])
        return 0
    os.umask(0o077)
    try:
        config, proxy = guard(args.approval, args.authorization, args.smoke_evidence, args.oauth_root, args.preflight_dir)
        batch = ROOT / "runs" / f"pilot-{sha(CANDIDATE)[:16]}"
        batch.mkdir(mode=0o700)
    except (OSError, ValueError, KeyError) as exc:
        print(f"BLOCKED — {exc}")
        return 2
    outcome = run_batch(batch, config, load(ORDER), args.oauth_root, proxy)
    return 0 if outcome["status"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
