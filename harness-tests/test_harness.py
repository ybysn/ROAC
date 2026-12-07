import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import collect
import grader
import prepare
import report
import runner
from common import ROOT, load

SESSION_A = "11111111-1111-4111-8111-111111111111"
SESSION_C = "22222222-2222-4222-8222-222222222222"


class UsageTests(unittest.TestCase):
    """All events here are SYNTHETIC and never written under runs/."""

    def setUp(self):
        entry = tempfile.TemporaryDirectory(prefix="asvb-synthetic-")
        self.addCleanup(entry.cleanup)
        self.root = Path(entry.name)

    def event(self, session, count, *, name="stage", resumed=False):
        target = self.root / f"{name}.jsonl"
        events = [{"type": "thread.started", "thread_id": session}, {"type": "turn.completed", "usage": {
            "input_tokens": count, "cached_input_tokens": count // 2,
            "output_tokens": count // 4, "reasoning_output_tokens": count // 8,
        }}]
        target.write_text("".join(json.dumps(event) + "\n" for event in events), encoding="utf-8")
        return dict(collect.parse_events(target), resumed=resumed, termination_reason="COMPLETED")

    def aggregate(self, *values):
        return collect.aggregate_usage(values, "session_cumulative")

    def test_resume_uses_delta_and_counts_session_once(self):
        first = self.event(SESSION_A, 80)
        second = self.event(SESSION_A, 120, resumed=True)
        usage = self.aggregate(first, second)
        self.assertEqual(usage["total_tokens"], 150)
        self.assertEqual(usage["phases"][1]["usage_delta"]["input_tokens"], 40)
        self.assertTrue(usage["usage_complete"])

    def test_independent_counts_two_sessions(self):
        usage = self.aggregate(self.event(SESSION_A, 80), self.event(SESSION_C, 40))
        self.assertEqual(usage["input_tokens"], 120)
        self.assertEqual(usage["cache_hit_rate"], 0.5)
        self.assertTrue(usage["usage_complete"])

    def test_missing_usage_keeps_observed_values_and_disables_complete(self):
        first = self.event(SESSION_A, 80)
        timeout = dict(collect.parse_events(self.root / "missing.jsonl"), resumed=True,
                       session_id=SESSION_A, termination_reason="TIMEOUT")
        usage = self.aggregate(first, timeout)
        self.assertEqual(usage["total_tokens"], 100)
        self.assertFalse(usage["usage_complete"])
        self.assertEqual(usage["usage_status"], "PARTIAL")

    def test_bad_cache_and_invalid_json(self):
        target = self.root / "incomplete.jsonl"
        target.write_text('{"type":"turn.completed","usage":{"input_tokens":1,"cached_input_tokens":5}}\n{')
        parsed = collect.parse_events(target)
        self.assertEqual(parsed["status"], "MALFORMED_LOG")
        self.assertIsNone(parsed["usage"]["cached_input_tokens"])

    def test_decreasing_snapshot_is_never_negative_or_added(self):
        usage = self.aggregate(self.event(SESSION_A, 80), self.event(SESSION_A, 40, resumed=True))
        self.assertEqual(usage["input_tokens"], 80)
        self.assertFalse(usage["usage_complete"])
        self.assertIsNone(usage["phases"][1]["usage_delta"]["input_tokens"])

    def test_zero_fallback_and_no_log(self):
        row = self.event(SESSION_A, 0)
        self.assertEqual(row["status"], "AMBIGUOUS_ZERO")
        self.assertIsNone(self.aggregate(row)["total_tokens"])
        self.assertEqual(collect.parse_events(self.root / "none")["status"], "MISSING_LOG")

    def test_two_turns_in_one_process_degrade_completeness(self):
        first = self.event(SESSION_A, 80)
        self.assertTrue(self.aggregate(first)["usage_complete"])
        dest = self.root / "stage.jsonl"
        with dest.open("a") as stream:
            stream.write('{"type":"turn.completed","usage":{"input_tokens":100}}\n')
        self.assertEqual(collect.parse_events(dest)["status"], "UNEXPECTED_MULTIPLE_TURNS")

    def test_synthetic_cannot_enter_real_metrics(self):
        (self.root / "run.json").write_text('{"data_origin":"SYNTHETIC"}')
        with self.assertRaises(ValueError):
            collect.collect_run(self.root)

    def test_no_stderr_downgrades_a_real_run(self):
        self.event(SESSION_A, 10, name="stage-1")
        (self.root / "run.json").write_text(json.dumps({
            "data_origin": "REAL", "evaluation_status": "PASS", "usage_semantics": "session_cumulative",
            "stages": [{"phase": "1", "resumed": False, "termination_reason": "COMPLETED"}],
        }))
        self.assertEqual(collect.collect_run(self.root)["evaluation_status"], "NOT_VERIFIED")


class RunnerTests(unittest.TestCase):
    def test_plan_sizes_and_pairing(self):
        plan = prepare.plan(load(prepare.CONFIG))
        self.assertEqual(len(plan), 10)
        self.assertEqual(sum(2 if item["group_id"] == "C" else 1 for item in plan), 12)
        self.assertEqual(sum(1 if item["experiment_id"] == "I" else 2 for item in plan), 16)
        for task in ("T01", "T02"):
            self.assertEqual({row["group_id"] for row in plan if row["task_id"] == task}, {"I-A", "I-B", "A", "B", "C"})

    def test_group_c_and_b_require_protected_test(self):
        for group in ("B", "C"):
            self.assertIn("test_solution.py", runner.stage_job(group, 2)[0])
        self.assertTrue(runner.stage_job("A", 1)[2])

    def test_frozen_test_changes_and_symlink(self):
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            (work / "test_solution.py").write_text("first")
            protected = {"test_solution.py": runner.sha(work / "test_solution.py")}
            self.assertTrue(runner.validate_workspace(work, protected, {"test_solution.py"}))
            (work / "test_solution.py").write_text("second")
            self.assertFalse(runner.validate_workspace(work, protected, {"test_solution.py"}))
            (work / "test_solution.py").unlink()
            (work / "test_solution.py").symlink_to(ROOT / "tasks/T01/solution.py")
            self.assertFalse(runner.validate_workspace(work, {}, {"test_solution.py"}))

    def test_no_approval_and_failure_statuses(self):
        with self.assertRaises(ValueError):
            runner.guard(None, None, None)
        expected = {
            "401 Unauthorized": "AUTH_ERROR", "error 429": "RATE_LIMIT", "insufficient_quota": "QUOTA",
            "bwrap: no namespace": "ISOLATION_UNAVAILABLE", "other": "CLI_ERROR",
        }
        for message, reason in expected.items():
            self.assertEqual(runner.failure_reason({}, 1, "EXITED", message), reason)
        self.assertEqual(runner.failure_reason({}, -9, "TIMEOUT", ""), "TIMEOUT")
        self.assertEqual(runner.failure_reason({}, -9, "INTERRUPTED", ""), "INTERRUPTED")

    def test_manifest_covers_all_control_assets(self):
        self.assertTrue(prepare.validate_manifest(prepare.CANDIDATE, prepare.asset_paths()))

    def test_req_false_pass_uses_all_declared_development_tests(self):
        data = {
            "development": {"result": {"ids": ["X.test_r01_ok", "X.test_r02_bad", "X.test_r02_ok"],
                                       "passed": ["X.test_r01_ok", "X.test_r02_ok"]}},
            "acceptance": [{"passed": False, "requirements": ["R01", "R02"]}],
        }
        self.assertEqual(report.requirement_false_pass(data), (["R01"], ["R01"]))


class GraderTests(unittest.TestCase):
    def setUp(self):
        fixture = tempfile.TemporaryDirectory()
        self.addCleanup(fixture.cleanup)
        self.root = Path(fixture.name)
        self.solution = self.root / "solution.py"
        self.tests = self.root / "test_solution.py"
        self.solution.write_text("answer = 7\n", encoding="utf-8")

    def grade(self, program, timeout=4):
        self.tests.write_text(program, encoding="utf-8")
        return grader.suite(self.solution, self.tests, timeout)["outcome"]

    def test_empty_is_not_pass(self):
        self.assertEqual(self.grade("# empty\n"), "EMPTY")

    def test_execution_failure_is_not_pass(self):
        self.assertEqual(self.grade("import os\nos._exit(0)\n"), "INVALID_OUTPUT")
        self.assertEqual(self.grade("import nonexistent_asvb_test_module\n"), "IMPORT_ERROR")

    def test_timeout_is_classified(self):
        self.assertEqual(self.grade("import time\ntime.sleep(30)\n", timeout=1), "TIMEOUT")

    def test_mutations_only_count_assertions_on_same_test_suite(self):
        self.tests.write_text("""import unittest
from solution import quote

class QuoteTest(unittest.TestCase):
    def test_r02_half_cent(self):
        self.assertEqual(quote('10.05', '10', 'pickup')['discount'], '1.01')
""", encoding="utf-8")
        result = grader.mutation_scores("T01", self.tests)
        self.assertEqual(result["reference"]["outcome"], "PASS")
        self.assertEqual([key for key, item in result["variants"].items() if item["detected"]], ["D01"])
        self.tests.write_text("import missing_asvb_module", encoding="utf-8")
        result = grader.mutation_scores("T01", self.tests)
        self.assertFalse(any(item["detected"] for item in result["variants"].values()))

    def test_wrong_assertion_rejects_the_reference_and_earns_no_credit(self):
        self.tests.write_text("""import unittest
from solution import quote

class QuoteTest(unittest.TestCase):
    def test_r02_bad_oracle(self):
        self.assertEqual(quote('10.05', '10', 'pickup')['discount'], '1.00')
""", encoding="utf-8")
        result = grader.mutation_scores("T01", self.tests)
        self.assertEqual(result["reference"]["outcome"], "ASSERTION_FAILURE")
        self.assertFalse(any(item["detected"] for item in result["variants"].values()))

    def test_standard_unittest_subtests_report_bounded_failures(self):
        program = """import unittest

class Cases(unittest.TestCase):
    def test_r01_values(self):
        for value in (1, 2):
            with self.subTest(value=value):
                self.assertEqual(value, 0)
"""
        self.assertEqual(self.grade(program), "ASSERTION_FAILURE")
