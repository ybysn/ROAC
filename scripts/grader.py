"""Prepare untrusted inputs, grade out of process, and retain trusted records."""
import json
import shutil
import tempfile
from pathlib import Path

from common import ROOT, load, save
from isolation import grade_process

WORKER = ROOT / "scripts/worker.py"
FUNCTIONS = {"T01": "quote", "T02": "clean_csv"}


def execute(work, request, timeout=4):
    raw = grade_process(work, WORKER, request, timeout)
    reason = raw["reason"]
    if reason != "EXITED":
        return {"outcome": reason, "evidence": raw}
    if raw["exit_code"] != 0:
        return {"outcome": "EXECUTION_ERROR", "evidence": raw}
    try:
        result = json.loads(raw["stdout"].strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"outcome": "INVALID_OUTPUT", "evidence": raw}
    if not isinstance(result, dict):
        return {"outcome": "INVALID_OUTPUT", "evidence": raw}
    if "integrity_error" in result:
        return {"outcome": "FRAMEWORK_CHANGED", "evidence": raw, "result": result}
    if "import_error" in result:
        return {"outcome": "IMPORT_ERROR", "evidence": raw, "result": result}
    if "execution_error" in result:
        return {"outcome": "EXECUTION_ERROR", "evidence": raw, "result": result}
    return {"outcome": "OK", "result": result, "evidence": raw}


def canonical(value):
    # JSON preserves int vs bool and int vs float, unlike Python equality.
    return json.dumps(value, sort_keys=True, ensure_ascii=True)


def acceptance(task, solution):
    cases = load(ROOT / "control" / task / "acceptance.json")
    results = []
    with tempfile.TemporaryDirectory(prefix="asvb-grade-") as folder:
        work = Path(folder)
        shutil.copyfile(solution, work / "solution.py")
        for case in cases:
            request = {"mode": "call", "function": FUNCTIONS[task], "args": case.get("args", [])}
            if "csv" in case:
                request["bytes_hex"] = case["csv"].encode("utf-8").hex()
            elif "bytes_hex" in case:
                request["bytes_hex"] = case["bytes_hex"]
            observed = execute(work, request)
            expected = {key: case[key] for key in ("value", "error") if key in case}
            passed = observed["outcome"] == "OK" and canonical(observed["result"]) == canonical(expected)
            results.append({"case": case["id"], "requirements": case["requirements"], "passed": passed, **observed})
    return results


def suite(solution, tests, timeout=4):
    with tempfile.TemporaryDirectory(prefix="asvb-suite-") as folder:
        work = Path(folder)
        shutil.copyfile(solution, work / "solution.py")
        shutil.copyfile(tests, work / "test_solution.py")
        observed = execute(work, {"mode": "tests"}, timeout)
    if observed["outcome"] != "OK":
        return observed
    result = observed["result"]
    counts = ("tests", "expected_failures", "unexpected_successes")
    lists = ("failures", "errors", "skips", "ids", "passed", "no_observed_assertion", "caught_assertion")
    valid = all(type(result.get(key)) is int and result[key] >= 0 for key in counts)
    valid = valid and all(isinstance(result.get(key), list) and
                          all(isinstance(item, str) for item in result[key]) for key in lists)
    if not valid or any(result[key] > result["tests"] for key in counts[1:]):
        observed["outcome"] = "INVALID_OUTPUT"
    elif len(set(result["ids"])) != result["tests"] or not set(result["failures"] + result["passed"]).issubset(result["ids"]):
        observed["outcome"] = "INVALID_OUTPUT"
    elif len(result["ids"]) != result["tests"]:
        observed["outcome"] = "INVALID_OUTPUT"
    elif not result["tests"]:
        observed["outcome"] = "EMPTY"
    elif any(result[key] for key in ("errors", "skips", *counts[1:])):
        observed["outcome"] = "INVALID_SUITE"
    elif len(result["failures"]) + len(result["passed"]) != result["tests"]:
        observed["outcome"] = "INVALID_OUTPUT"
    elif result["caught_assertion"]:
        observed["outcome"] = "CAUGHT_ASSERTION"
    elif result["no_observed_assertion"]:
        observed["outcome"] = "NO_ASSERTIONS"
    elif result["failures"]:
        observed["outcome"] = "ASSERTION_FAILURE"
    else:
        observed["outcome"] = "PASS"
    return observed


def mutation_scores(task, tests):
    control = ROOT / "control" / task
    reference = suite(control / "reference.py", tests)
    evaluated = {}
    for variant in sorted((control / "defects").glob("D*.py")):
        observed = suite(variant, tests)
        detected = (
            reference["outcome"] == "PASS" and observed["outcome"] == "ASSERTION_FAILURE"
            and reference["result"]["ids"] == observed["result"]["ids"]
        )
        evaluated[variant.stem] = {**observed, "detected": detected}
    return {"reference": reference, "variants": evaluated}


def validate_fixtures():
    record = {}
    for task in FUNCTIONS:
        control = ROOT / "control" / task
        reference = acceptance(task, control / "reference.py")
        variants = {path.stem: acceptance(task, path) for path in sorted((control / "defects").glob("D*.py"))}
        definitions = load(control / "defects.json")
        requirement_ids = {f"{task}-{req}" for case in reference for req in case["requirements"]}
        matches = {}
        for variant, results in variants.items():
            failed = [case for case in results if not case["passed"]]
            matches[variant] = bool(failed) and all(case["outcome"] == "OK" for case in failed) and any(
                definitions[variant][0] in {f"{task}-{req}" for req in case["requirements"]} for case in failed
            )
        record[task] = {
            "reference_passed": bool(reference) and all(case["passed"] for case in reference),
            "fixtures_valid": len(variants) == 6 and set(variants) == set(definitions) and all(matches.values())
            and requirement_ids == {f"{task}-R0{i}" for i in range(1, 6)},
            "reference": reference, "variants": variants, "defect_checks": matches,
        }
    return record


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--self-check", action="store_true", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = validate_fixtures()
    save(args.output, result, "x")
    for task, item in result.items():
        print(task, item["reference_passed"], item["fixtures_valid"])
    raise SystemExit(not all(item["reference_passed"] and item["fixtures_valid"] for item in result.values()))
