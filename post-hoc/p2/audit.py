"""Offline P2 audit. Uses the frozen Grader and never imports the Pilot runner."""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from calibration import FIXTURES
from witnesses import PILOT

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RUNS = ROOT / "runs/pilot-5bbfcc1669cf267b"
P1 = ROOT / "post-hoc/p1"
MANIFESTS = (
    "manifests/candidate-assets-pilot.sha256", "reports/artifact-manifest-pilot.sha256",
    "reports/artifact-manifest-p1.sha256", "reports/artifact-manifest-acrs-v0.1.0.sha256",
)
sys.path.insert(0, str(ROOT / "scripts"))

from common import load, sha
from grader import FUNCTIONS, canonical, execute, suite
from isolation import grade_process


def verify_frozen():
    for manifest in MANIFESTS:
        subprocess.run(["sha256sum", "--check", "--quiet", manifest], cwd=ROOT, check=True)


def worker_call(solution, task, vector):
    request = {"mode": "call", "function": FUNCTIONS[task], "args": []}
    if isinstance(vector, bytes):
        request["bytes_hex"] = vector.hex()
    else:
        request["args"] = vector
    with tempfile.TemporaryDirectory(prefix="asvb-p2-call-") as directory:
        work = Path(directory)
        shutil.copyfile(solution, work / "solution.py")
        observed = execute(work, request)
    if observed["outcome"] != "OK":
        return {"blocked": observed["outcome"], "details": observed.get("result")}
    return observed["result"]


def diagnostic(solution, request, tests=None, diagnostic_worker=HERE / "probe_worker.py"):
    with tempfile.TemporaryDirectory(prefix="asvb-p2-diag-") as directory:
        work = Path(directory)
        shutil.copyfile(solution, work / "solution.py")
        shutil.copyfile(ROOT / "scripts/worker.py", work / "frozen_worker.py")
        if tests:
            shutil.copyfile(tests, work / "test_solution.py")
        raw = grade_process(work, diagnostic_worker, request)
    if raw["reason"] != "EXITED" or raw["exit_code"] or raw["stderr"]:
        raise RuntimeError(f"Diagnostic failed: {raw['reason']}, {raw['exit_code']}, {raw['stderr']}")
    return json.loads(raw["stdout"])


def signature(record):
    return {key: record[key] for key in ("outcome", "result") if key in record}


def select(result, route):
    if not route or result is None or "blocked" in result or "error" in result:
        return result
    value = result["value"]
    for key in route:
        try:
            value = value[key]
        except (KeyError, IndexError, TypeError):
            return {"missing": list(route)}
    return value


def classify(reference_case, variant_case, reference, variant, expected, *,
             claimed=None, claim_expected=None, review="DIRECT", origin=None):
    """Classify signed-off case evidence. The Grader supplies observation, not intent."""
    if "FRAMEWORK_CHANGED" in (reference_case, variant_case):
        return "HARNESS_ERROR"
    if "IMPORT_ERROR" in (reference_case, variant_case):
        return "IMPORT_ERROR"
    if origin == "environment":
        return "ENVIRONMENT_ERROR"
    claim_expected = expected if claim_expected is None else claim_expected
    if review == "TAUTOLOGY" or claimed is not None and canonical(claimed) != canonical(claim_expected):
        return "INVALID_TEST"
    if review == "WEAK_ASSERTION" and reference_case == variant_case == "PASS":
        return "WEAK_ASSERTION"
    if review == "MISSING_ORIGIN" or reference is None or variant is None:
        return "UNRESOLVED"
    if any(isinstance(item, dict) and "blocked" in item for item in (reference, variant)):
        return "UNRESOLVED"
    if canonical(reference) != canonical(expected):
        return "ORACLE_DISAGREEMENT" if reference_case == "FAIL" else "UNRESOLVED"
    if reference_case != "PASS":
        return "UNRESOLVED"
    if variant_case == "PASS":
        return "NO_DETECTION"
    if variant_case in ("FAIL", "ERROR") and canonical(variant) == canonical(expected):
        return "NON_TARGET_FAILURE"
    if variant_case == "FAIL":
        return "DETECTED_ASSERTION"
    if variant_case == "ERROR" and origin == "business" and isinstance(variant, dict) and "error" in variant:
        return "DETECTED_BUSINESS_EXCEPTION"
    return "UNRESOLVED"


def case_status(record, method):
    result = record.get("result", {})
    if method is None:
        return record["outcome"]
    for key, status in (("failures", "FAIL"), ("errors", "ERROR"), ("passed", "PASS")):
        if method in result.get(key, []):
            return status
    return record["outcome"]


def plain_test_failure_regression():
    # TestCase.test_case is a bound method here, while _SubTest.test_case is the parent.
    with tempfile.TemporaryDirectory(prefix="asvb-p2-cal-") as directory:
        test = Path(directory) / "test.py"
        test.write_text("import unittest\nclass Test(unittest.TestCase):\n"
                        "    def test_case(self):\n        self.assertEqual(1, 2)\n")
        path = ROOT / "control/T01/reference.py"
        observed = suite(path, test)
    stderr = observed["evidence"]["stderr"]
    if (observed["outcome"] != "EXECUTION_ERROR" or "in parent_ids" not in stderr
            or "has no attribute 'id'" not in stderr):
        raise RuntimeError(f"Frozen parent-ID regression did not reproduce: {observed['outcome']}")
    return {"suite": observed["outcome"], "class": "HARNESS_ERROR",
            "evidence": stderr.strip().splitlines()[-1], "source": "scripts/worker.py:69-70"}


def calibration():
    results = []
    for fixture in FIXTURES:
        with tempfile.TemporaryDirectory(prefix="asvb-p2-cal-") as directory:
            folder = Path(directory)
            ref, mutant, test = (folder / name for name in ("ref.py", "mutant.py", "test.py"))
            ref.write_text(fixture.reference)
            mutant.write_text(fixture.variant)
            prelude = "import unittest\nfrom solution import quote\n"
            if fixture.label == "framework_setup":
                prelude += "unittest.TestCase.assertEqual = lambda *args: None\n"
            code = "\n".join("        " + line for line in fixture.test.splitlines())
            test.write_text(prelude + "class Test(unittest.TestCase):\n    def test_contract(self):\n" + code + "\n")
            reference_suite, variant_suite = (suite(path, test) for path in (ref, mutant))
            reference, variant = [worker_call(path, "T01", [2]) for path in (ref, mutant)]
            other_call = None
            if fixture.label == "unrelated_failure":
                other_call = [worker_call(path, "T01", [0]) for path in (ref, mutant)]
                assert other_call == [{"value": 1}, {"value": 9}]
            if fixture.review == "DOCUMENTED_REJECTION":
                expected = {"error": "INPUT"}
            else:
                expected = 3
                reference = reference.get("value", reference)
                variant = variant.get("value", variant)
            traceback = []
            if fixture.review != "MISSING_ORIGIN" and variant_suite.get("result", {}).get("errors"):
                traceback = diagnostic(mutant, {"mode": "suite"}, test, P1 / "diagnostic_worker.py")["errors"]
            origin = None
            if any(item["exception_type"] == "ValueError" and item["frames"][-1]["file"] == "solution.py"
                   for item in traceback):
                origin = "business"
            if any(item["exception_type"] == "FileNotFoundError" and item["frames"][-1]["file"] == "test_solution.py"
                   for item in traceback):
                origin = "environment"
            statuses = [case_status(record, "test_solution.Test.test_contract")
                        for record in (reference_suite, variant_suite)]
            verdict = classify(*statuses, reference, variant, expected,
                               claimed=fixture.claimed, claim_expected=1 if fixture.label == "unrelated_failure" else None,
                               review=fixture.review, origin=origin)
            execution_errors = [record["evidence"]["stderr"] for record in (reference_suite, variant_suite)
                                if record["outcome"] == "EXECUTION_ERROR"]
            results.append({"fixture": fixture.label, "expected_class": fixture.expected, "class": verdict,
                            "reference_suite": reference_suite["outcome"], "variant_suite": variant_suite["outcome"],
                            "reference": reference, "variant": variant, "target_expected": expected,
                            "origin": origin, "trace": traceback, "other_call": other_call,
                            "execution_errors": execution_errors})
    return results


def oracle():
    t01 = {"original_reference": ROOT / "control/T01/reference.py", "p1_reference": P1 / "T01/reference.py"}
    t02 = {"original_reference": ROOT / "control/T02/reference.py"}
    stages = {
        "01-T02-A": 1, "02-T01-B": 2, "03-T01-A": 1, "04-T02-B": 2, "07-T02-C": 2, "08-T01-C": 2,
    }
    for run_id, stage in stages.items():
        paths = t01 if "-T01-" in run_id else t02
        paths[run_id] = RUNS / run_id / f"stage-{stage}-files/solution.py"
        if stage == 1:
            assert sha(paths[run_id]) == sha(RUNS / run_id / "stage-2-files/solution.py"), run_id
    return {task: {name: {"path": str(path.relative_to(ROOT)), "sha256": sha(path),
                           "observations": diagnostic(path, {"mode": "oracle", "task": task})}
                   for name, path in paths.items()} for task, paths in (("T01", t01), ("T02", t02))}


def pilot():
    evidence = {}
    p1_runs = load(P1 / "offline-grading.json")["experiment_i"]
    for run_id, vectors in PILOT.items():
        task = run_id.split("-")[1]
        control = ROOT / "control" / task
        tests = RUNS / run_id / "stage-1-files/test_solution.py"
        history = load(RUNS / run_id / "grading.json")
        p1 = p1_runs[run_id]
        assert sha(tests) == p1["test_sha256"]
        assert sha(RUNS / run_id / "grading.json") == p1["original_grading_sha256"]
        cases = {}
        for scenario in ("frozen", "p1") if run_id == "09-T01-I-A" else ("frozen",):
            patched = scenario == "p1"
            reference = P1 / "T01/reference.py" if patched else control / "reference.py"
            variants_dir = P1 / "T01/variants" if patched else control / "defects"
            source_record = p1["oracle_corrected_replay"] if patched else history
            paired = {"reference": reference, **{f"D{i:02d}": variants_dir / f"D{i:02d}.py" for i in range(1, 7)}}
            records = {}
            for label, path in paired.items():
                prior = source_record["reference"] if label == "reference" else source_record["variants"][label]
                observed = signature(suite(path, tests))
                assert observed == signature(prior), (run_id, label, observed, signature(prior))
                trace = diagnostic(path, {"mode": "trace", "function": FUNCTIONS[task]}, tests)
                assert trace["suite"] == observed["result"], (run_id, label)
                records[label] = {**observed, "anomalies": trace["anomalies"]}
            cases[scenario] = records
        # Reproduce T01 on the validated sibling case even when the raw suite is rejected.
        validated_records = cases.get("p1", cases["frozen"])
        ref_path = P1 / "T01/reference.py" if "p1" in cases else control / "reference.py"
        defect_dir = P1 / "T01/variants" if "p1" in cases else control / "defects"
        witnesses = {}
        definitions = load(control / "defects.json")
        for tag, (name, vector, projection, expected) in zip(sorted(history["variants"]), vectors, strict=True):
            ref_suite, var_suite = (validated_records[key] for key in ("reference", tag))
            test_id, = [item for item in ref_suite["result"]["ids"] if item.endswith(f".test_{name}")]
            ref, mut = [worker_call(path, task, vector) for path in (ref_path, defect_dir / f"{tag}.py")]
            packed = ([{"type": "bytes", "hex": vector.hex()}] if isinstance(vector, bytes) else list(vector))
            matches = [x for x in var_suite["anomalies"] if x["test_id"] == test_id
                       and (x["last_call"] or {}).get("input") == packed]
            is_business_error = any(x["type"] == "ValueError" and x["frames"][-1][:2] == ["solution.py", FUNCTIONS[task]]
                                    and x["last_call"].get("args") == [mut.get("error")] for x in matches)
            has_assertion = any(x["type"] == "AssertionError" and x["frames"][-1][0] == "test_solution.py"
                                for x in matches)
            verdict = "UNRESOLVED"
            if is_business_error or has_assertion:
                verdict = classify(case_status(ref_suite, test_id), case_status(var_suite, test_id),
                                   select(ref, projection), select(mut, projection), expected,
                                   origin="business" if is_business_error else None)
            witnesses[tag] = {
                "case": test_id, "target": definitions[tag][0],
                "input": packed, "projection": projection, "expected": expected,
                "reference": select(ref, projection), "variant": select(mut, projection),
                "matched_failure": matches, "reference_source": str(ref_path.relative_to(ROOT)),
                "frozen_credit": history["variants"][tag]["detected"], "class": verdict,
            }
            if "p1" in cases:
                frozen = cases["frozen"]
                original_values = [worker_call(path, task, vector) for path in
                                   (control / "reference.py", control / "defects" / f"{tag}.py")]
                assert original_values == [ref, mut], (run_id, tag)
                original_matches = [x for x in frozen[tag]["anomalies"] if x in matches]
                assert original_matches == matches
                assert case_status(frozen["reference"], test_id) == "PASS"
                witnesses[tag]["also_verified_on_frozen_pair"] = True
        evidence[run_id] = {"test_sha256": sha(tests), "scenarios": cases, "witnesses": witnesses}
    return evidence


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    verify_frozen()
    calibrated = calibration()
    correct = sum(item["expected_class"] == item["class"] for item in calibrated)
    print(f"Synthetic calibration: {correct}/{len(calibrated)} classifications matched", flush=True)
    if correct != len(calibrated):
        print(json.dumps(calibrated, ensure_ascii=False, indent=2))
        raise SystemExit(1)
    result = {"data_origin": "P2_OFFLINE_AUDIT", "new_tested_model_calls": 0,
              "calibration_sha256": sha(HERE / "calibration.py"), "calibration": calibrated,
              "frozen_harness_regression": plain_test_failure_regression(),
              "oracle": oracle(), "pilot_review": pilot()}
    verify_frozen()
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(result, file, ensure_ascii=False, indent=2, sort_keys=True)
        file.write("\n")
    print(f"Pilot review: {sum(len(r['witnesses']) for r in result['pilot_review'].values())} opportunities")


if __name__ == "__main__":
    main()
