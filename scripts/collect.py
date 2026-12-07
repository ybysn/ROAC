"""Parse version-audited exec JSONL without double-counting resumed sessions."""
import argparse
import csv
import json
from pathlib import Path
from uuid import UUID

from common import ROOT, load, save

SOURCE_FIELDS = {
    "input_tokens": "input_tokens", "cached_input_tokens": "cached_input_tokens",
    "output_tokens": "output_tokens", "reasoning_tokens": "reasoning_output_tokens",
}
TOKEN_FIELDS = (*SOURCE_FIELDS, "uncached_input_tokens", "total_tokens", "cache_hit_rate")
FIELDS = (
    "run_id", "experiment_id", "task_id", "group_id", "repetition", "phase", "data_origin",
    "codex_version", "requested_model", "effective_model", "reasoning_effort", "session_id",
    "session_ids", "initial_commit", "final_commit", "spec_sha256", "prompt_sha256",
    "start_time", "end_time", "wall_time_seconds", "e2e_wall_time_seconds", "exit_code",
    "termination_reason", *TOKEN_FIELDS, "usage_complete", "usage_status",
    "dev_tests_total", "dev_tests_passed", "acceptance_tests_total", "acceptance_tests_passed",
    "defect_count", "detected_defects", "reference_passed", "visible_defects", "visible_detected",
    "unseen_defects", "unseen_detected", "evaluation_status",
)


def valid_count(value):
    return value if type(value) is int and value >= 0 else None


def derived(usage):
    in_tokens, cached = (usage[key] for key in ("input_tokens", "cached_input_tokens"))
    out = usage["output_tokens"]
    return {
        **usage,
        "uncached_input_tokens": in_tokens - cached if in_tokens is not None and cached is not None else None,
        "total_tokens": in_tokens + out if in_tokens is not None and out is not None else None,
        "cache_hit_rate": cached / in_tokens if in_tokens and cached is not None else None,
    }


def parse_events(path):
    result = {
        "session_id": None, "effective_model": None, "completed": False, "failed": False,
        "status": "MISSING_LOG", "usage": dict.fromkeys(SOURCE_FIELDS),
    }
    if not path.is_file():
        return result
    malformed = False
    snapshots = 0
    result["status"] = "MISSING_USAGE"
    with path.open(encoding="utf-8", errors="replace") as stream:
        for line in stream:
            try:
                event = json.loads(line)
                if not isinstance(event, dict):
                    raise ValueError
            except ValueError:
                malformed = True
                continue
            event_type = event.get("type")
            if event_type == "thread.started":
                try:
                    session = str(UUID(event.get("thread_id", "")))
                    if result["session_id"] and result["session_id"] != session:
                        raise ValueError
                    result["session_id"] = session
                except (TypeError, ValueError, AttributeError):
                    malformed = True
            elif event_type == "turn.completed":
                snapshots += 1
                result["completed"] = True
                raw = event.get("usage")
                if isinstance(raw, dict):
                    result["usage"] = {key: valid_count(raw.get(source)) for key, source in SOURCE_FIELDS.items()}
                model = event.get("effective_model")
                if isinstance(model, str) and model:
                    result["effective_model"] = model
            elif event_type in ("error", "turn.failed"):
                result["failed"] = True
    values = result["usage"]
    if values["input_tokens"] is not None and values["cached_input_tokens"] is not None:
        if values["cached_input_tokens"] > values["input_tokens"]:
            values["cached_input_tokens"] = None
            malformed = True
    if values["reasoning_tokens"] is not None and values["output_tokens"] is not None:
        if values["reasoning_tokens"] > values["output_tokens"]:
            values["reasoning_tokens"] = None
            malformed = True
    if snapshots > 1:
        result["status"] = "UNEXPECTED_MULTIPLE_TURNS"
    elif malformed:
        result["status"] = "MALFORMED_LOG"
    elif snapshots and all(value == 0 for value in values.values()):
        # 0.174.0 emits a zero-valued fallback when there is no usage notification.
        result["usage"] = dict.fromkeys(SOURCE_FIELDS)
        result["status"] = "AMBIGUOUS_ZERO"
    elif snapshots and all(value is not None for value in values.values()):
        result["status"] = "COMPLETE"
    elif any(value is not None for value in values.values()):
        result["status"] = "PARTIAL"
    return result


def aggregate_usage(phases, semantics):
    if semantics != "session_cumulative":
        raise ValueError("Usage semantics are not validated for this version")
    totals_by_session = {}
    phase_rows = []
    complete = bool(phases)
    for phase in phases:
        session = phase.get("session_id")
        key = session or f"unattributed:{len(phase_rows)}"
        saw_session = key in totals_by_session
        previous = totals_by_session.setdefault(key, dict.fromkeys(SOURCE_FIELDS))
        confused_session = bool(phase.get("resumed")) != saw_session
        delta = dict.fromkeys(SOURCE_FIELDS)
        bad = confused_session
        for name, number in phase["usage"].items():
            if number is None:
                continue
            prior = previous[name]
            if prior is not None and number < prior:
                bad = True
                continue
            if prior is not None or not phase.get("resumed"):
                delta[name] = number - prior if prior is not None else number
            previous[name] = number
        complete = complete and not bad and bool(session) and phase["status"] == "COMPLETE" and phase["termination_reason"] == "COMPLETED"
        phase_rows.append({**phase, "usage_delta": derived(delta), "monotonic_and_attributed": not bad})
    observed = {}
    for name in SOURCE_FIELDS:
        values = [item[name] for item in totals_by_session.values() if item[name] is not None]
        observed[name] = sum(values) if values else None
    # Derived fields require compatible field coverage across observed sessions.
    result = derived(observed)
    for field, dependencies in (
        ("total_tokens", ("input_tokens", "output_tokens")),
        ("uncached_input_tokens", ("input_tokens", "cached_input_tokens")),
        ("cache_hit_rate", ("input_tokens", "cached_input_tokens")),
    ):
        if any(any(item[key] is None for key in dependencies) for item in totals_by_session.values()):
            result[field] = None
    return {
        **result, "usage_complete": bool(complete),
        "usage_status": "COMPLETE" if complete else
        "PARTIAL" if any(value is not None for value in observed.values()) else "NOT_AVAILABLE",
        "phases": phase_rows,
    }


def collect_run(run_dir):
    record = load(run_dir / "run.json")
    if record.get("data_origin") != "REAL":
        raise ValueError("Synthetic and other records cannot enter real metrics")
    phases = []
    for stage in record.get("stages", []):
        name = stage["phase"]
        if name not in ("1", "2"):
            raise ValueError("Unexpected phase")
        parsed = parse_events(run_dir / f"stage-{name}.jsonl")
        if not (run_dir / f"stage-{name}.stderr").is_file():
            parsed["status"] = "MISSING_LOG"
        phases.append({**stage, **parsed})
    usage = aggregate_usage(phases, record["usage_semantics"])
    ids = list(dict.fromkeys(phase["session_id"] for phase in phases if phase["session_id"]))
    models = {phase["effective_model"] for phase in phases}
    planned_phases = ["1", "2"] if record.get("group_id") in ("A", "B", "C") else ["1"]
    missing_execution = ([phase["phase"] for phase in phases] != planned_phases
                         or any(phase["status"] == "MISSING_LOG" or not phase["completed"]
                                or not phase["session_id"] for phase in phases))
    if missing_execution and record["evaluation_status"] == "PASS":
        record["evaluation_status"] = "NOT_VERIFIED"
        record["termination_reason"] = "MISSING_LOG"
    return {**dict.fromkeys(FIELDS), **record, **usage, "session_ids": ids, "session_id": ids[0] if len(ids) == 1 else None,
            "effective_model": models.pop() if len(models) == 1 else None}


def export(runs, output):
    folders = sorted(path.parent for path in runs.rglob("run.json"))
    rows = [collect_run(folder) for folder in folders]
    save(output / "metrics.json", rows)
    with (output / "metrics.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({**row, "session_ids": json.dumps(row["session_ids"])})
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=Path, default=ROOT / "runs")
    parser.add_argument("--output", type=Path, default=ROOT / "reports")
    args = parser.parse_args()
    print(f"Actual metric rows: {len(export(args.runs, args.output))}")
