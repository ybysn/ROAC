"""Exercise the final controller with a SYNTHETIC transport and no model calls."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import collect
import pilot_oauth as oauth
import runner
from common import ROOT, load, save, sha
from prepare import CANDIDATE, CONFIG, ORDER

PROXY = ("proxy.invalid", 8080)
SIMPLE_TESTS = {
    "T01": 'from solution import quote\nargs=("0","0","pickup")\nvalue=quote',
    "T02": 'from solution import clean_csv\nargs=(b"id,name,amount\\n",)\nvalue=clean_csv',
}


class MockCodex:
    def __init__(self, failures=None):
        self.calls = []
        self.failures = failures or {}

    def __call__(self, argv, *, cwd, env, data, stdout, stderr, timeout):
        key = Path(env["CODEX_HOME"]).parent.name
        number = sum(call["slot"] == key for call in self.calls) + 1
        call = {"slot": key, "argv": argv, "cwd": cwd, "env": env, "timeout": timeout}
        self.calls.append(call)
        failure = self.failures.get((key, number))
        if failure == "TIMEOUT":
            return -9, "TIMEOUT"
        if failure in ("AUTH_ERROR", "RATE_LIMIT", "QUOTA"):
            stderr.write({"AUTH_ERROR": b"401 Unauthorized", "RATE_LIMIT": b"HTTP 429 rate_limit",
                          "QUOTA": b"insufficient_quota"}[failure])
            return 1, "EXITED"
        if failure == "CREDENTIAL_OUTPUT_RISK":
            stderr.write(b'{"access_token":"synthetic-do-not-publish-0123456789"}')
            return 1, "EXITED"

        resumed = argv[2] == "resume"
        session = argv[-2] if resumed else str(UUID(int=len(self.calls), version=4))
        call.update(resumed=resumed, session=session)
        home = Path(env["CODEX_HOME"])
        history = home / "sessions"
        if not resumed:
            if history.exists() or (home / "archived_sessions").exists():
                raise AssertionError("New sessions must have no predecessor history")
            history.mkdir()
        if failure != "STALE_RESUME":
            with (history / f"rollout-{session}.jsonl").open("a", encoding="utf-8") as log:
                label = "different-model" if failure == "MODEL_MISMATCH" else "gpt-6.2-sol"
                turn_id = str(UUID(int=100 + len(self.calls), version=4))
                log.write(json.dumps({"type": "turn_context", "payload": {
                    "turn_id": turn_id, "model": label, "effort": "medium",
                }}) + "\n")

        _, task, group, *extra = key.split("-")
        if group == "I":
            group = f"I-{extra[0]}"
        tests = cwd / "test_solution.py"
        if group == "A" and number == 1:
            shutil.copyfile(ROOT / "control" / task / "reference.py", cwd / "solution.py")
        elif (group in ("I-A", "I-B", "B", "C") and number == 1 and not (group == "C" and extra)) or group == "A":
            # Only the synthetic harness supplies the implementation and the assertion.
            tests.write_text("import unittest\n" + SIMPLE_TESTS[task] +
                             "\nclass Spec(unittest.TestCase):\n"
                             "    def test_contract(self):\n"
                             "        self.assertIsInstance(value(*args), dict)\n", encoding="utf-8")
        elif group in ("B", "C"):
            assert tests.is_file()
            shutil.copyfile(ROOT / "control" / task / "reference.py", cwd / "solution.py")
        if failure == "TAMPER":
            tests.write_text("# synthetic unauthorized edit\n", encoding="utf-8")
        events = [
            {"type": "thread.started", "thread_id": session},
            {"type": "turn.started"},
            {"type": "turn.completed", "usage": {"input_tokens": 100 * number, "cached_input_tokens": 20 * number,
                                               "output_tokens": 12 * number, "reasoning_output_tokens": 2 * number}},
        ]
        for event in events:
            stdout.write((json.dumps(event) + "\n").encode())
        return 0, "EXITED"


class PilotRunnerTests(unittest.TestCase):
    def setUp(self):
        self.config = load(CONFIG)
        self.order = load(ORDER)
        self.addCleanup(patch.stopall)
        # All OAuth identities here are synthetic files plus a mocked local status command.
        self.root = oauth.enroll(PROXY)
        self.addCleanup(shutil.rmtree, self.root)
        for key in oauth.slots(self.order):
            marker = oauth.home_for(self.root, key) / "codex/auth.json"
            marker.touch(mode=0o600, exist_ok=False)
            marker.write_text('{"synthetic_fixture":true}\n', encoding="utf-8")
        temporary = tempfile.TemporaryDirectory(prefix="asvb-synthetic-batch-")
        self.addCleanup(temporary.cleanup)
        self.batch = Path(temporary.name)
        self.status = patch.object(oauth, "auth_status", return_value={
            "exit_code": 0, "local_mode": "Logged in using ChatGPT",
        }).start()
        self.tls = patch.object(oauth, "proxy_health", return_value={"chatgpt.com": {"tls": "PASS"}}).start()

    def run_batch(self, double, *, grade=False):
        with patch.object(runner, "wait_process", double):
            if grade:
                return runner.run_batch(self.batch, self.config, self.order, self.root, PROXY, data_origin="SYNTHETIC")
            with patch.object(runner, "grade"):
                return runner.run_batch(self.batch, self.config, self.order, self.root, PROXY, data_origin="SYNTHETIC")

    def test_complete_synthetic_dispatch(self):
        self.assertEqual(oauth.validate_enrollment(self.root, self.order), PROXY)
        mock = MockCodex()
        self.assertEqual(self.run_batch(mock, grade=True)["status"], "PASS")
        self.assertEqual(len(mock.calls), 16)
        self.assertEqual(len({call["session"] for call in mock.calls}), 12)
        self.assertEqual(len({call["cwd"] for call in mock.calls}), 12)
        self.assertEqual([call["slot"] for call in mock.calls if not call["resumed"]], oauth.slots(self.order))
        self.assertEqual(sum(call["resumed"] for call in mock.calls), 4)
        for item in self.order:
            key, group = item["run_id"], item["group_id"]
            run = load(self.batch / key / "run.json")
            self.assertEqual(run["evaluation_status"], "PASS")
            self.assertEqual(run["data_origin"], "SYNTHETIC")
            self.assertEqual(run["runtime_model_label"], "gpt-6.2-sol")
            self.assertEqual(run["runtime_reasoning_effort"], "medium")
            self.assertEqual(run["backend_effective_model"], "NOT_VERIFIED")
            self.assertTrue((self.batch / key / "grading.json").is_file())
            stages = run["stages"]
            self.assertTrue(all(stage["raw_logs_published"] and stage["cli_started"] for stage in stages))
            if group in ("A", "B", "C"):
                self.assertLessEqual(stages[0]["timeout_seconds"], 450)
                self.assertNotEqual(stages[1]["runtime_turn_id"], stages[0]["runtime_turn_id"])
            if group in ("A", "B"):
                self.assertEqual(stages[1]["resume_session_id"], stages[0]["session_id"])
            if group == "C":
                self.assertNotEqual(stages[0]["session_id"], stages[1]["session_id"])
                self.assertIsNone(stages[1]["resume_session_id"])
            if group in ("B", "C"):
                self.assertEqual(run["frozen_test_sha256"], stages[1]["sha256"]["test_solution.py"])
            with self.assertRaisesRegex(ValueError, "Synthetic"):
                collect.collect_run(self.batch / key)
        for call in mock.calls:
            self.assertNotIn("--last", call["argv"])
            self.assertEqual(call["argv"].count("gpt-6.2-sol"), 1)
            self.assertIn('model_reasoning_effort="medium"', call["argv"])
            self.assertEqual(call["env"]["HOME"], str(oauth.home_for(self.root, call["slot"]) / "home"))
            for name in ("OPENAI_API_KEY", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN", "OPENAI_BASE_URL"):
                self.assertNotIn(name, call["env"])
            self.assertTrue(0 < call["timeout"] <= 900)
            self.assertFalse(call["cwd"].is_relative_to(self.root))
            self.assertFalse(Path(call["env"]["CODEX_HOME"]).is_relative_to(call["cwd"]))
        self.assertFalse(any(p.name == "auth.json" for p in self.batch.rglob("*")))

    def test_explicit_approval_required(self):
        with patch.object(runner, "validate_enrollment") as probe:
            with self.assertRaisesRegex(ValueError, "Explicit Pilot"):
                runner.guard(None, None, None, self.root, self.batch)
            probe.assert_not_called()

    def test_stale_r2_smoke_stops_at_gate(self):
        record = self.batch / "r2.json"
        save(record, {"status": "PASS", "data_origin": "SMOKE", "candidate_manifest_sha256": "r2"})
        approval = self.batch / "synthetic-approval.json"
        save(approval, {"pilot_authorization": "SYNTHETIC", "asset_review": "APPROVED",
                        "reviewed_manifest_sha256": sha(CANDIDATE), "model": self.config["model"],
                        "reasoning_effort": "medium", "authentication": oauth.METHOD,
                        "plus_account_confirmed": True, "accepted_backend_identity_limits": True,
                        "live_evidence_sha256": sha(record)})
        with self.assertRaisesRegex(ValueError, "separately authorized live"):
            runner.guard(approval, "SYNTHETIC", record, self.root, self.batch)

    def test_wrong_auth_mode_cannot_fall_back(self):
        self.status.return_value = {"exit_code": 0, "local_mode": "Logged in using an API key"}
        with self.assertRaises(PermissionError):
            oauth.validate_enrollment(self.root, self.order)

    def test_environment_strips_api_tokens_and_endpoints(self):
        poison = {"CODEX_API_KEY": "fake", "OPENAI_API_KEY": "fake", "CODEX_ACCESS_TOKEN": "fake",
                  "OPENAI_BASE_URL": "https://unused.invalid", "CHATGPT_BASE_URL": "https://unused.invalid"}
        with patch.dict(os.environ, poison):
            oauth.validate_enrollment(self.root, self.order)
        self.assertTrue(all(not set(call.kwargs["env"]) & poison.keys() for call in self.status.call_args_list))
        self.assertEqual(len(self.status.call_args_list), 12)

    def test_reused_session_home_is_refused_at_preflight(self):
        used = oauth.home_for(self.root, oauth.slots(self.order)[0]) / "codex/sessions"
        used.mkdir()
        (used / "rollout.jsonl").touch()
        with self.assertRaisesRegex(ValueError, "session history"):
            oauth.validate_enrollment(self.root, self.order)

    def assert_stops(self, reason):
        first = self.order[0]["run_id"]
        mock = MockCodex({(first, 1): reason})
        result = self.run_batch(mock)
        self.assertEqual(result["stop_reason"], reason)
        self.assertEqual(len(mock.calls), 1)
        self.assertEqual(result["outcomes"][self.order[1]["run_id"]], "NOT_EXECUTED")
        return load(self.batch / first / "run.json")

    def test_auth_failure_stops_batch(self):
        self.assert_stops("AUTH_ERROR")

    def test_rate_limit_stops_batch(self):
        self.assert_stops("RATE_LIMIT")

    def test_quota_failure_stops_batch(self):
        self.assert_stops("QUOTA")

    def test_runtime_model_mismatch_stops_batch(self):
        self.assert_stops("MODEL_MISMATCH")

    def test_resume_without_fresh_runtime_turn_is_rejected(self):
        item = self.order[0]
        mock = MockCodex({(item["run_id"], 2): "STALE_RESUME"})
        with patch.object(runner, "wait_process", mock), patch.object(runner, "grade") as grade:
            result = runner.run_pipeline(item, self.config, self.batch / "stale",
                                         self.root, PROXY, data_origin="SYNTHETIC")
        grade.assert_not_called()
        self.assertEqual(result["termination_reason"], "SESSION_MISMATCH")

    def test_credentials_never_publish_as_run_logs(self):
        first = self.order[0]["run_id"]
        result = self.assert_stops("CREDENTIAL_OUTPUT_RISK")
        self.assertFalse(result["stages"][0]["raw_logs_published"])
        self.assertFalse((self.batch / first / "stage-1.stderr").exists())
        self.assertFalse((self.batch / first / "stage-1.jsonl").exists())

    def test_timeout_retains_run_record_without_retry(self):
        first = self.order[0]["run_id"]
        mock = MockCodex({(first, 1): "TIMEOUT"})
        self.run_batch(mock)
        record = load(self.batch / first / "run.json")
        self.assertEqual(record["termination_reason"], "TIMEOUT")
        self.assertEqual(record["evaluation_status"], "FAIL")
        self.assertEqual(len([call for call in mock.calls if call["slot"] == first]), 1)
        self.assertEqual(len(mock.calls), 15)

    def test_native_oauth_slot_denies_fake_credential_and_peer_storage(self):
        work = self.batch / "work"
        work.mkdir()
        (work / ".git").mkdir()
        frozen = work / "test_solution.py"
        frozen.write_text("# frozen\n", encoding="utf-8")
        first, second = oauth.slots(self.order)[:2]
        home, peer = (oauth.home_for(self.root, key) for key in (first, second))
        cli = oauth.binary()
        oauth.configure_stage(home, work, cli, ("test_solution.py",))
        args = [str(frozen), str(home / "codex/auth.json"), str(peer / "codex/auth.json")]
        source = """import json, sys
from pathlib import Path
def probe(path, mode):
    try:
        with Path(path).open(mode):
            return True
    except OSError:
        return False
print(json.dumps([[probe(p, 'rb'), probe(p, 'ab')] for p in sys.argv[1:]]))
"""
        command = [str(cli), "sandbox", "-P", "asvb", "--", "/usr/bin/python3", "-IBc", source, *args]
        result = subprocess.run(command, cwd=work, env=oauth.oauth_environment(home, PROXY),
                                capture_output=True, text=True, timeout=12, check=True)
        self.assertEqual(json.loads(result.stdout.splitlines()[-1]), [[True, False], [False, False], [False, False]])

    def test_tampered_frozen_test_is_rejected(self):
        item = next(item for item in self.order if item["group_id"] == "B")
        mock = MockCodex({(item["run_id"], 2): "TAMPER"})
        with patch.object(runner, "wait_process", mock), patch.object(runner, "grade") as grade:
            result = runner.run_pipeline(item, self.config, self.batch / "tampered",
                                         self.root, PROXY, data_origin="SYNTHETIC")
        grade.assert_not_called()
        self.assertEqual(result["termination_reason"], "PROTOCOL_VIOLATION")
        self.assertFalse((self.batch / "tampered/stage-2-files").exists())
