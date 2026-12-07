"""Replay the frozen Pilot evidence under four predeclared scoring scenarios."""

import ast
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from common import load, save, sha
from grader import acceptance, canonical, execute, suite
from isolation import grade_process

ORIGIN = "POST_HOC_REPLAY"
RUNS = ROOT / "runs/pilot-5bbfcc1669cf267b"
T01 = ROOT / "control/T01"
T02 = ROOT / "control/T02"
BOUNDARY = HERE / "T01/test_delivery_boundary.py"
POLICY = HERE / "scoring-policy.json"
POLICY_SHA = "d593981a69335d4fbc47049d410f1546fc82f000895546c4954f50c9662fde2e"
IDS = ("05-T02-I-A", "06-T02-I-B", "09-T01-I-A", "10-T01-I-B")
OLD = '    if delivery not in ("pickup", "ship"):\n'
NEW = '    if not isinstance(delivery, str) or delivery not in ("pickup", "ship"):\n'
BOM = bytes.fromhex("efbbbf")
CSV_VECTORS = {
    IDS[0]: (BOM + '"id","name","amount"\nA,张三,3'.encode(), {
        "rows": [{"id": "A", "name": "张三", "amount": 3}], "errors": []}),
    IDS[1]: (BOM + b'"id",name,"amount"\n' + "a,雪,001\nb,\ufeff雪,2".encode(), {
        "rows": [{"id": "A", "name": "雪", "amount": 1},
                 {"id": "B", "name": "\ufeff雪", "amount": 2}], "errors": []}),
}


def verify_frozen():
    for manifest in ("manifests/candidate-assets-pilot.sha256", "reports/artifact-manifest-pilot.sha256"):
        subprocess.run(["sha256sum", "--check", "--quiet", manifest], cwd=ROOT, check=True)


def source_of(path, name):
    text = path.read_text(encoding="utf-8")
    target, = [x for x in ast.walk(ast.parse(text)) if isinstance(x, ast.FunctionDef) and x.name == name]
    return {"path": str(path.relative_to(ROOT)), "sha256": sha(path), "first_line": target.lineno,
            "source": ast.get_source_segment(text, target)}


def diagnostic(solution, tests, mode):
    with tempfile.TemporaryDirectory(prefix="asvb-p1-diag-") as directory:
        work = Path(directory)
        shutil.copyfile(solution, work / "solution.py")
        shutil.copyfile(tests, work / "test_solution.py")
        shutil.copyfile(ROOT / "scripts/worker.py", work / "frozen_worker.py")
        raw = grade_process(work, HERE / "diagnostic_worker.py", {"mode": mode})
    assert raw["reason"] == "EXITED" and raw["exit_code"] == 0 and not raw["stderr"], raw["reason"]
    return {"observed": json.loads(raw["stdout"]), "evidence": raw}


def csv_call(solution, data):
    with tempfile.TemporaryDirectory(prefix="asvb-p1-csv-") as directory:
        work = Path(directory)
        shutil.copyfile(solution, work / "solution.py")
        return execute(work, {"mode": "call", "function": "clean_csv", "args": [], "bytes_hex": data.hex()})


def grading_signature(result):
    return result["outcome"], result.get("result")


def case_signature(results):
    return [(r["case"], r["passed"], *grading_signature(r)) for r in results]


def oracle_checks():
    source = source_of(RUNS / IDS[2] / "stage-1-files/test_solution.py", "test_r01_invalid_delivery")
    for token in ('class EqualToPickup:', 'return other == "pickup"', 'EqualToPickup()', 'quote("10", "0", delivery)'):
        assert token in source["source"]
    original_reference = T01 / "reference.py"
    corrected = HERE / "T01/reference.py"
    fixed = corrected.read_text()
    assert original_reference.read_text().count(OLD) == 1 and original_reference.read_text().replace(OLD, NEW, 1) == fixed
    reproduction = [diagnostic(path, BOUNDARY, "delivery") for path in (original_reference, corrected)]
    assert reproduction[0]["observed"] == {"value": {
        "subtotal": "10.00", "discount": "0.00", "net": "10.00", "shipping": "0.00",
        "service_fee": "0.25", "total": "10.25"}}
    assert reproduction[1]["observed"] == {"exception_type": "ValueError", "exception_args": ["delivery"]}
    definitions = load(T01 / "defects.json")
    compatibility = {}
    for tag in ("reference", *sorted(definitions)):
        original = original_reference if tag == "reference" else T01 / "defects" / f"{tag}.py"
        revised = corrected if tag == "reference" else HERE / "T01/variants" / f"{tag}.py"
        raw = original.read_text()
        assert raw.count(OLD) == 1 and raw.replace(OLD, NEW, 1) == revised.read_text()
        if tag != "reference":
            requirement, _, before, after = definitions[tag]
            assert fixed.count(before) == 1 and fixed.replace(before, after, 1) == revised.read_text()
        old_cases, new_cases = acceptance("T01", original), acceptance("T01", revised)
        assert len(old_cases) == 10 and case_signature(old_cases) == case_signature(new_cases)
        failed = [case for case in new_cases if not case["passed"]]
        if tag == "reference":
            assert not failed
        else:
            assert failed and any(requirement.removeprefix("T01-") in case["requirements"] for case in failed)
        boundary = suite(revised, BOUNDARY)
        assert boundary["outcome"] == "PASS" and boundary["result"]["tests"] == 1
        compatibility[tag] = {"original_sha256": sha(original), "corrected_sha256": sha(revised),
                              "original_vectors": old_cases, "corrected_vectors": new_cases,
                              "target_failed_case_ids": [case["case"] for case in failed], "new_boundary": boundary}
    return {"original_generated_test": source, "supplemental_case": {"id": "P1-T01-R01-01",
            "subtotal": "10", "discount_percent": "0", "delivery_python_type": "EqualToPickup",
            "expected_exception": "ValueError", "expected_args": ["delivery"], "source_sha256": sha(BOUNDARY)},
            "original_reference": reproduction[0], "corrected_reference": reproduction[1], "compatibility": compatibility}


def verify_bom_exception(run_id, tests, history, replay, rule):
    assert IDS.index(run_id) in (0, 1)
    test_id = rule["cases"][run_id]
    raw_bytes, expected = CSV_VECTORS[run_id]
    original = history["variants"]["D01"]
    reference, mutant = T02 / "reference.py", T02 / "defects/D01.py"
    assert history["reference"]["outcome"] == replay["reference"]["outcome"] == "PASS"
    assert grading_signature(original) == grading_signature(replay["variants"]["D01"])
    result = original["result"]
    assert original["outcome"] == "INVALID_SUITE" and result["errors"] == [test_id]
    assert not any(result[key] for key in ("failures", "skips", "expected_failures", "unexpected_successes", "caught_assertion"))
    assert result["ids"] == history["reference"]["result"]["ids"]
    assert len(result["passed"]) + 1 == result["tests"]
    assert original["evidence"]["reason"] == "EXITED" and original["evidence"]["exit_code"] == 0
    assert not original["evidence"]["stderr"]
    trace_reference = diagnostic(reference, tests, "suite")
    trace_mutant = diagnostic(mutant, tests, "suite")
    traced = trace_mutant["observed"]
    assert trace_reference["observed"] == {"suite": history["reference"]["result"], "errors": []}
    assert traced["suite"] == result
    error, = traced["errors"]
    assert error["test_id"] == test_id and error["exception_type"] == rule["required_exception_type"]
    assert error["exception_args"] == rule["required_exception_args"]
    frame = error["frames"][-1]
    assert frame["file"] == "solution.py" and frame["function"] == rule["required_origin_function"]
    assert frame["input_hex"] == raw_bytes.hex()
    assert source_of(tests, test_id.rsplit(".", 1)[1])["source"]
    calls = [csv_call(path, raw_bytes) for path in (reference, mutant)]
    assert all(call["outcome"] == "OK" and not call["evidence"]["stderr"] for call in calls)
    assert canonical(calls[0]["result"]) == canonical({"value": expected})
    assert calls[1]["result"] == {"error": "HEADER"}
    return {"source": source_of(tests, test_id.rsplit(".", 1)[1]), "input_hex": raw_bytes.hex(),
            "expected_reference": expected, "original_worker_exit": original["evidence"]["exit_code"],
            "original_outcome": original["outcome"], "original_errors": result["errors"],
            "reference_diagnostic": trace_reference, "defect_diagnostic": trace_mutant,
            "reference_call": calls[0], "defect_call": calls[1],
            "classification": "BUSINESS_REJECTS_VALID_INPUT", "exception_type": error["exception_type"],
            "exception_args": error["exception_args"]}


def score(record, designated, bom=None):
    ref = record["reference"]
    ref_pass = ref["outcome"] == "PASS"
    cases = {}
    for defect, raw in record["variants"].items():
        same_ids = raw.get("result", {}).get("ids") == ref.get("result", {}).get("ids")
        original_detection = ref_pass and same_ids and raw["outcome"] == "ASSERTION_FAILURE"
        exception_applies = ref_pass and same_ids and defect == "D01" and bom and raw["outcome"] == "INVALID_SUITE"
        detected = bool(original_detection or exception_applies)
        reason = ("same_suite_assertion_failure" if original_detection else
                  "confirmed_business_exception_on_valid_bom" if exception_applies else
                  "reference_rejected" if not ref_pass else raw["outcome"])
        cases[defect] = {"detected": detected, "outcome": raw["outcome"], "reason": reason,
                         "same_test_ids": same_ids, "failures": raw.get("result", {}).get("failures", []),
                         "errors": raw.get("result", {}).get("errors", []),
                         "actual_exception_type": bom["exception_type"] if defect == "D01" and bom else
                         "AssertionError" if raw["outcome"] == "ASSERTION_FAILURE" else None}
    return {"reference_outcome": ref["outcome"], "reference_failures": ref.get("result", {}).get("failures", []),
            "reference_errors": ref.get("result", {}).get("errors", []),
            "reference_exception_type": "AssertionError" if ref["outcome"] == "ASSERTION_FAILURE" else None,
            "detected": sum(case["detected"] for case in cases.values()), "denominator": len(cases),
            "reference_passing_denominator": len(cases) if ref_pass else 0, "designated_defect": designated,
            "defects": cases}


def experiment_one():
    grades, results = {}, {}
    rule = load(POLICY)["exception_rule"]
    visible = load(ROOT / "config/experiment.json")["visible_defects"]
    for run_id in IDS:
        _, task, group = run_id.split("-", 2)
        run_dir = RUNS / run_id
        tests, history_path = run_dir / "stage-1-files/test_solution.py", run_dir / "grading.json"
        history = load(history_path)
        control = ROOT / "control" / task

        def replay(reference, variants):
            return {"reference": suite(reference, tests),
                    "variants": {path.stem: suite(path, tests) for path in sorted(variants.glob("D*.py"))}}

        frozen_replay = replay(control / "reference.py", control / "defects")
        assert grading_signature(history["reference"]) == grading_signature(frozen_replay["reference"])
        assert len(history["variants"]) == 6 and history["variants"].keys() == frozen_replay["variants"].keys()
        for variant, graded in history["variants"].items():
            assert grading_signature(graded) == grading_signature(frozen_replay["variants"][variant])
        corrected = (replay(HERE / "T01/reference.py", HERE / "T01/variants")
                     if task == "T01" else frozen_replay)
        bom = verify_bom_exception(run_id, tests, history, frozen_replay, rule) if task == "T02" else None
        records = {"A": score(history, visible[task]), "B": score(corrected, visible[task]),
                   "C": score(frozen_replay, visible[task], bom), "D": score(corrected, visible[task], bom)}
        for defect, original in history["variants"].items():
            assert records["A"]["defects"][defect]["detected"] == original["detected"]
        if bom:
            for item in records.values():
                item["defects"]["D01"]["actual_exception_type"] = bom["exception_type"]
                item["defects"]["D01"]["actual_exception_args"] = bom["exception_args"]
        grades[run_id] = {"test_sha256": sha(tests), "original_grading_sha256": sha(history_path),
                          "frozen_replay": frozen_replay, "oracle_corrected_replay": corrected if task == "T01" else None,
                          "exception_evidence": bom}
        results[run_id] = {"task": task, "group": group, "scenarios": records}
    return grades, results


def aggregated(results):
    data = {}
    for scenario in "ABCD":
        rows = [(result["group"], result["scenarios"][scenario]) for result in results.values()]
        groups = {}
        for group in ("I-A", "I-B"):
            items = [row for name, row in rows if name == group]
            total_opportunities = sum(row["denominator"] for row in items)
            passing_opportunities = sum(row["reference_passing_denominator"] for row in items)
            assert total_opportunities == 12
            detected = sum(row["detected"] for row in items)
            denied = sum(row["reference_outcome"] == "ASSERTION_FAILURE" for row in items)
            evaluated = sum(row["reference_outcome"] in ("PASS", "ASSERTION_FAILURE") for row in items)
            designated = sum(row["defects"][row["designated_defect"]]["detected"] for row in items)
            groups[group] = {"detected": detected, "original_denominator": 12,
                             "denominator": total_opportunities, "passing_reference_denominator": passing_opportunities,
                             "DDR": detected / total_opportunities,
                             "conditional_DDR": detected / passing_opportunities if passing_opportunities else None,
                             "frr_rejections": denied, "frr_evaluable": evaluated,
                             "designated": {"detected": designated, "denominator": len(items)},
                             "other": {"detected": detected - designated, "denominator": 5 * len(items)}}
        rejected = sum(row["frr_rejections"] for row in groups.values())
        evaluated = sum(row["frr_evaluable"] for row in groups.values())
        data[scenario] = {"groups": groups, "I_B_minus_I_A_pp": 100 * (groups["I-B"]["DDR"] - groups["I-A"]["DDR"]),
                          "FRR": rejected / evaluated, "frr_rejections": rejected,
                          "original_frr_denominator": 4, "frr_denominator": evaluated}
    return data


def experiment_two(metrics):
    grades, results = {}, {}
    vectors = load(T02 / "acceptance.json")
    bom, = [case for case in vectors if case["id"] == "A01"]
    assert bom["csv"].encode().startswith(BOM)
    for row in metrics:
        if row["experiment_id"] != "II":
            continue
        run_id, task = row["run_id"], row["task_id"]
        run_dir = RUNS / run_id
        snapshot = run_dir / "stage-2-files"
        solution, tests = snapshot / "solution.py", snapshot / "test_solution.py"
        original = load(run_dir / "grading.json")
        assert sha(solution) == row["final_sha256"]["solution.py"] and sha(tests) == row["final_sha256"]["test_solution.py"]
        baseline = acceptance(task, solution)
        assert case_signature(baseline) == case_signature(original["acceptance"])
        developer = suite(solution, tests)
        assert grading_signature(developer) == grading_signature(original["development"])
        added = suite(solution, BOUNDARY) if task == "T01" else None
        bom_result = next(case for case in baseline if case["case"] == "A01") if task == "T02" else None
        if added:
            assert added["outcome"] in ("PASS", "ASSERTION_FAILURE") and added["result"]["tests"] == 1
        if bom_result:
            assert bom_result["outcome"] == "OK"
        original_n = row["acceptance_tests_total"]
        original_pass = row["acceptance_tests_passed"]
        expanded_n = original_n + (1 if added else 0)
        expanded_pass = original_pass + (1 if added and added["outcome"] == "PASS" else 0)
        dev_rate = row["dev_tests_passed"] / row["dev_tests_total"]
        new_rate = (1 if added["outcome"] == "PASS" else 0) if added else None
        results[run_id] = {"task": task, "group": row["group_id"], "original_passed": original_pass,
                           "original_denominator": original_n, "original_APR": original_pass / original_n,
                           "supplemental_case": "P1-T01-R01-01" if added else None,
                           "supplemental_outcome": added["outcome"] if added else None,
                           "T02_original_bom_A01": bom_result["passed"] if bom_result else None,
                           "expanded_passed": expanded_pass, "expanded_denominator": expanded_n,
                           "expanded_APR": expanded_pass / expanded_n,
                           "original_verification_gap": dev_rate - original_pass / original_n,
                           "supplemental_verification_discrepancy": dev_rate - new_rate if added else None,
                           "expanded_verification_gap": dev_rate - expanded_pass / expanded_n,
                           "original_dev_tests_passed": row["dev_tests_passed"],
                           "original_dev_tests_total": row["dev_tests_total"],
                           "implementation_sha256": sha(solution), "generated_test_sha256": sha(tests)}
        grades[run_id] = {"original_acceptance_replay": baseline, "original_development_replay": developer,
                          "supplemental_acceptance": added, "T02_bom_original_vector": bom_result}
    groups = {}
    for group in ("A", "B", "C"):
        rows = [row for row in results.values() if row["group"] == group]
        assert len(rows) == 2
        groups[group] = {key: sum(row[key] for row in rows) for key in (
            "original_passed", "original_denominator", "expanded_passed", "expanded_denominator")}
    return grades, results, groups


def main():
    verify_frozen()
    assert sha(POLICY) == POLICY_SHA
    metrics_path = ROOT / "reports/metrics.json"
    metrics = load(metrics_path)
    assert len(metrics) == 10 and all(row["data_origin"] == "BENCHMARK" for row in metrics)
    oracle = oracle_checks()
    grades_i, results_i = experiment_one()
    grades_ii, results_ii, groups_ii = experiment_two(metrics)
    verify_frozen()
    replay = HERE / "offline-grading.json"
    save(replay, {"data_origin": ORIGIN, "policy_sha256": POLICY_SHA, "oracle": oracle,
                  "experiment_i": grades_i, "experiment_ii": grades_ii}, "x")
    results = {"data_origin": ORIGIN, "status": "POST_HOC_REPLAY_COMPLETED", "policy": load(POLICY),
               "policy_sha256": POLICY_SHA, "models_started": 0,
               "frozen_metrics_sha256": sha(metrics_path),
               "frozen_artifact_manifest_sha256": sha(ROOT / "reports/artifact-manifest-pilot.sha256"),
               "frozen_candidate_manifest_sha256": sha(ROOT / "manifests/candidate-assets-pilot.sha256"),
               "offline_grading": {"file": str(replay.relative_to(ROOT)), "sha256": sha(replay)},
               "oracle": {"boundary": oracle["supplemental_case"], "original_reference": oracle["original_reference"]["observed"],
                          "corrected_reference": oracle["corrected_reference"]["observed"],
                          "fixed_variants": {tag: item["target_failed_case_ids"] for tag, item in oracle["compatibility"].items()
                                             if tag != "reference"}},
               "experiment_i": {"runs": results_i, "scenarios": aggregated(results_i)},
               "experiment_ii": {"runs": results_ii, "groups": groups_ii}}
    save(ROOT / "reports/Phase-1.2-P1-Results.json", results, "x")
    print("POST_HOC_REPLAY_COMPLETED")


if __name__ == "__main__":
    main()
