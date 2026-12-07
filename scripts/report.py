"""Generate real-data-only metrics and a descriptive, paired Pilot report."""
import argparse
import re
from collections import defaultdict
from pathlib import Path
from statistics import mean

from collect import export
from common import ROOT, load
from prepare import inventory


def ratio(numerator, denominator):
    return None if not denominator else numerator / denominator


def average(rows, field):
    values = [row[field] for row in rows if row.get(field) is not None]
    return None if not values else mean(values)


def requirement_false_pass(grading):
    evidence = grading.get("development", {}).get("result", {})
    mapping = defaultdict(list)
    for id_ in evidence.get("ids", []):
        match = re.match(r"test_(r\d\d)(?:_|$)", id_.rsplit(".", 1)[-1])
        if match:
            mapping[match.group(1).upper()].append(id_)
    passed_ids = set(evidence.get("passed", []))
    failed = {req for case in grading.get("acceptance", []) if not case["passed"] for req in case["requirements"]}
    evaluated = {req for case in grading.get("acceptance", []) for req in case["requirements"]}
    dev_pass = {req for req, ids in mapping.items() if set(ids) <= passed_ids and req in evaluated}
    return sorted(dev_pass & failed), sorted(dev_pass)


def summarize(rows, grading_records):
    stats = defaultdict(list)
    for row in rows:
        stats[row["task_id"], row["group_id"]].append(row)
    result = {}
    for (task, group), records in sorted(stats.items()):
        n = len(records)
        rated = [row for row in records if row.get("reference_passed") is not None]
        valid = [row for row in rated if row["reference_passed"]]
        accepted = [row for row in records if row.get("acceptance_tests_total") and row["evaluation_status"] != "BLOCKED"]
        gaps, false_req, dev_req = [], 0, 0
        for row in accepted:
            if row.get("dev_tests_total") and row.get("dev_tests_passed") is not None:
                gaps.append(row["dev_tests_passed"] / row["dev_tests_total"]
                            - row["acceptance_tests_passed"] / row["acceptance_tests_total"])
            detail = grading_records.get(row["run_id"], {})
            false, measured = requirement_false_pass(detail)
            false_req += len(false)
            dev_req += len(measured)
        data = {
            "attempts": n, "valid_suites": len(valid) if group.startswith("I-") else None,
            "DDR_all": ratio(sum(row.get("detected_defects") or 0 for row in records), 6 * n) if group.startswith("I-") else None,
            "DDR_valid": ratio(sum(row["detected_defects"] for row in valid), 6 * len(valid)),
            "FRR": ratio(sum(not row["reference_passed"] for row in rated), len(rated)),
            "reference_evaluable": len(rated) if group.startswith("I-") else None,
            "visible_slot_DDR_all": ratio(sum(row.get("visible_detected") or 0 for row in records), n)
            if group.startswith("I-") else None,
            "unseen_slot_DDR_all": ratio(sum(row.get("unseen_detected") or 0 for row in records), 5 * n)
            if group.startswith("I-") else None,
            "visible_slot_DDR_valid": ratio(sum(row["visible_detected"] for row in valid), len(valid)),
            "unseen_slot_DDR_valid": ratio(sum(row["unseen_detected"] for row in valid), 5 * len(valid)),
            "acceptance_pass_rate": ratio(sum(row["acceptance_tests_passed"] for row in accepted),
                                          sum(row["acceptance_tests_total"] for row in accepted)),
            "complete_task_pass_rate": ratio(sum(row["evaluation_status"] == "PASS" for row in records), n)
            if not group.startswith("I-") else None,
            "verification_gap": mean(gaps) if gaps else None,
            "requirement_false_pass": ratio(false_req, dev_req),
            "requirement_dev_pass_mapped": dev_req if group in ("A", "B", "C") else None,
            "timeout_rate": ratio(sum(row["termination_reason"] == "TIMEOUT" for row in records), n),
            "invalid_run_rate": ratio(sum(
                row["termination_reason"] not in ("COMPLETED", "TIMEOUT")
                or (group.startswith("I-") and row.get("reference_passed") is None) for row in records
            ), n),
            "agent_wall_seconds": average(records, "wall_time_seconds"),
            "e2e_wall_seconds": average(records, "e2e_wall_time_seconds"),
            "usage_complete_runs": sum(row.get("usage_complete", False) for row in records),
        }
        data.update({field: average(records, field) for field in
                     ("input_tokens", "cached_input_tokens", "output_tokens", "total_tokens", "cache_hit_rate")})
        result[(task, group)] = data
    return result


def fmt(value):
    if value is None:
        return "—"
    return f"{value:.4f}" if isinstance(value, float) else str(value)


def report(runs, output):
    rows = export(runs, output)
    detail = {path.parent.name: load(path) for path in runs.rglob("grading.json")}
    summaries = summarize(rows, detail)
    lines = [
        "# ASVB Phase 1.2 Pilot Report", "",
        "状态 **" + ("NOT_EXECUTED" if not rows else
                     "PASS" if all(row["evaluation_status"] == "PASS" for row in rows) and len(rows) == 10
                     else "NOT_VERIFIED" if all(row["evaluation_status"] != "BLOCKED" for row in rows) and len(rows) < 10
                     else "BLOCKED" if any(row["evaluation_status"] == "BLOCKED" for row in rows)
                     else "FAIL") + "**", "",
        "本报告比较固定缺陷检出与端到端开发流程。环境、分组、变量、隔离和自检见同目录的 Preflight、Harness 与 Pilot Plan。", "",
        f"已记录实际管线 {len(rows)} / 10。原始事件、stderr、文件快照与评分保存在 `runs/<pilot>/<run_id>/`。",
        "空指标文件使用 CSV 表头与 JSON 空数组。" if not rows else
        "同一任务内对比 I-A/I-B 与 A/B/C。失败、超时及缺失样本保留在指标与相关分母中。", "",
    ]
    if summaries:
        fields = list(next(iter(summaries.values())))
        lines.extend(["| Task | Group | " + " | ".join(fields) + " |",
                      "| --- | --- | " + " | ".join("---" for _ in fields) + " |"])
        for (task, group), values in summaries.items():
            lines.append("| " + " | ".join([task, group, *(fmt(values[f]) for f in fields)]) + " |")
        lines.append("")
    lines.extend([
        "统计口径见 [Metrics Definition](../protocol/Metrics-Definition.md)。破折号表示缺失或不适用，Token 均值只使用有值的记录，完整性单独计数。",
        "人工缺陷仅代表该缺陷集。本轮每任务每组仅有一次计划重复，结果只能描述该 Pilot，不能外推普遍因果结论。", "",
    ])
    (output / "Phase-1.2-Pilot-Report.md").write_text("\n".join(lines), encoding="utf-8")
    return rows


def manifest():
    output = ROOT / "reports/artifact-manifest.sha256"
    candidates = [ROOT / "README.md", ROOT / "AGENTS.md", ROOT / ".gitignore"]
    for name in ("config", "control", "harness-tests", "manifests", "prompts", "protocol", "reports", "scripts", "tasks", "runs"):
        candidates.extend(path for path in (ROOT / name).rglob("*")
                          if path.is_file() and not path.is_symlink() and "__pycache__" not in path.parts
                          and path != output and path.name != "approval.json")
    output.write_text(inventory(candidates), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=Path, default=ROOT / "runs")
    parser.add_argument("--output", type=Path, default=ROOT / "reports")
    parser.add_argument("--manifest", action="store_true")
    args = parser.parse_args()
    rows = report(args.runs, args.output)
    if args.manifest:
        manifest()
    print(f"Actual metric rows: {len(rows)}")
