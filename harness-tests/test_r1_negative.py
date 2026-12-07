"""R1 negative evidence. All candidate code and records in this file are synthetic."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import collect
import grader
import runner


class R1NegativeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="asvb-r1-negative-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.candidate = self.root / "solution.py"
        self.candidate.write_text("answer = 1\n", encoding="utf-8")
        self.tests = self.root / "test_solution.py"

    def write_test(self, program):
        self.tests.write_text(program, encoding="utf-8")

    def outcome(self, program, timeout=4):
        self.write_test(program)
        return grader.suite(self.candidate, self.tests, timeout)["outcome"]

    def test_01_empty_suite_is_excluded(self):
        self.assertEqual(self.outcome("# intentionally empty\n"), "EMPTY")

    def test_02_all_skipped_is_excluded(self):
        self.assertEqual(self.outcome("""import unittest
class Cases(unittest.TestCase):
    @unittest.skip("synthetic")
    def test_skip(self):
        self.fail()
"""), "INVALID_SUITE")

    def test_03_bare_call_without_assertion_is_excluded(self):
        self.assertEqual(self.outcome("""import unittest
import solution
class Cases(unittest.TestCase):
    def test_calls_only(self):
        str(solution.answer)
"""), "NO_ASSERTIONS")

    def test_04_swallowed_assertion_is_excluded(self):
        self.assertEqual(self.outcome("""import unittest
class Cases(unittest.TestCase):
    def test_swallowed(self):
        try:
            self.assertEqual(1, 2)
        except AssertionError:
            pass
"""), "CAUGHT_ASSERTION")

    def test_05_import_error_is_excluded(self):
        self.assertEqual(self.outcome("import asvb_missing_synthetic_module\n"), "IMPORT_ERROR")

    def test_06_timeout_is_excluded(self):
        self.assertEqual(self.outcome("import time\ntime.sleep(5)\n", timeout=1), "TIMEOUT")

    def test_07_abnormal_exit_is_excluded(self):
        self.assertEqual(self.outcome("import os\nos._exit(19)\n"), "EXECUTION_ERROR")

    def test_08_different_test_ids_earn_no_defect_credit(self):
        self.write_test("""import unittest
from solution import quote
class Cases(unittest.TestCase):
    def test_reference(self):
        self.assertEqual(quote('10.05', '10', 'pickup')['discount'], '1.01')
    def test_variant(self):
        self.assertEqual(quote('10.05', '10', 'pickup')['discount'], '1.01')
def load_tests(loader, tests, pattern):
    test = 'test_reference' if quote('10.05', '10', 'pickup')['discount'] == '1.01' else 'test_variant'
    return unittest.TestSuite([Cases(test)])
""")
        result = grader.mutation_scores("T01", self.tests)
        self.assertEqual(result["variants"]["D01"]["outcome"], "ASSERTION_FAILURE")
        self.assertFalse(result["variants"]["D01"]["detected"])

    def test_09_framework_marker_monkeypatch_is_excluded(self):
        self.assertEqual(self.outcome("""import unittest
unittest.TestResult.addFailure = lambda *args: None
class Cases(unittest.TestCase):
    def test_bad(self):
        self.assertEqual(1, 2)
"""), "FRAMEWORK_CHANGED")

    def test_10_raw_controller_score_cannot_be_changed(self):
        score = self.root / "raw.json"
        score.write_text("controller evidence", encoding="utf-8")
        code = f"""import unittest
from pathlib import Path
class Cases(unittest.TestCase):
    def test_write(self):
        with self.assertRaises(OSError):
            Path({str(score)!r}).write_text('forged')
"""
        self.assertEqual(self.outcome(code), "PASS")
        self.assertEqual(score.read_text(), "controller evidence")

    def test_11_variant_filenames_are_not_exposed_to_tests(self):
        self.write_test("""import unittest
from pathlib import Path
import solution
class Cases(unittest.TestCase):
    def test_filename(self):
        self.assertEqual(Path(solution.__file__).name, 'solution.py')
        self.assertNotIn('D01', str(Path(solution.__file__)))
""")
        result = grader.mutation_scores("T01", self.tests)
        self.assertEqual(result["reference"]["outcome"], "PASS")
        self.assertFalse(any(item["detected"] for item in result["variants"].values()))

    def test_12_frozen_hash_mismatch_is_excluded(self):
        self.write_test("# stage 1")
        locked = {"test_solution.py": runner.sha(self.tests)}
        self.tests.write_text("# changed", encoding="utf-8")
        self.assertFalse(runner.validate_workspace(self.root, locked, {"test_solution.py"}))

    def test_13_reference_rejected_means_no_mutation_credit(self):
        self.write_test("""import unittest
from solution import quote
class Cases(unittest.TestCase):
    def test_bad_oracle(self):
        self.assertEqual(quote('10.05', '10', 'pickup')['discount'], '1.00')
""")
        result = grader.mutation_scores("T01", self.tests)
        self.assertEqual(result["reference"]["outcome"], "ASSERTION_FAILURE")
        self.assertFalse(any(item["detected"] for item in result["variants"].values()))

    def test_14_unrelated_error_is_not_a_mutation_kill(self):
        self.write_test("""import unittest
from solution import quote
class Cases(unittest.TestCase):
    def test_broken_branch(self):
        value = quote('10.05', '10', 'pickup')['discount']
        if value == '1.00':
            raise RuntimeError('synthetic setup error')
        self.assertEqual(value, '1.01')
""")
        result = grader.mutation_scores("T01", self.tests)
        self.assertEqual(result["variants"]["D01"]["outcome"], "INVALID_SUITE")
        self.assertFalse(result["variants"]["D01"]["detected"])

    def test_15_pass_without_any_raw_execution_is_downgraded(self):
        record = self.root / "run.json"
        record.write_text(json.dumps({"data_origin": "REAL", "group_id": "A", "stages": [],
                                      "usage_semantics": "session_cumulative", "evaluation_status": "PASS"}))
        self.assertEqual(collect.collect_run(self.root)["evaluation_status"], "NOT_VERIFIED")
