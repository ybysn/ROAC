"""Generate the twelve controlled variants and build the candidate asset inventory."""
import argparse
import random
from pathlib import Path

from common import ROOT, load, sha

CONFIG = ROOT / "config/experiment.json"
CANDIDATE = ROOT / "manifests/candidate-assets-pilot.sha256"
ORDER = ROOT / "manifests/pilot-order.json"


def plan(config):
    if (config["mode"], config["tasks"], config["repetitions"], config["concurrency"],
            config["max_measured_pipelines"]) != ("PILOT", ["T01", "T02"], 1, 1, 10):
        raise ValueError("Only the Phase 1.2 Pilot design is supported")
    groups = (("I", "I-A"), ("I", "I-B"), ("II", "A"), ("II", "B"), ("II", "C"))
    rows = [{"task_id": task, "experiment_id": experiment, "group_id": group, "repetition": 1}
            for task in config["tasks"] for experiment, group in groups]
    random.Random(config["seed"]).shuffle(rows)
    return [dict(row, run_id=f"{i:02d}-{row['task_id']}-{row['group_id']}")
            for i, row in enumerate(rows, 1)]


def materialize():
    for task in ("T01", "T02"):
        folder = ROOT / "control" / task
        reference = (folder / "reference.py").read_text(encoding="utf-8")
        for defect, (_, _, original, replacement) in load(folder / "defects.json").items():
            if reference.count(original) != 1 or original == replacement:
                raise ValueError(f"{task}/{defect}: expected exactly one edit")
            variant = reference.replace(original, replacement, 1).encode()
            path = folder / "defects" / f"{defect}.py"
            if path.exists():
                if path.read_bytes() != variant:
                    raise ValueError(f"Existing variant differs: {path}")
            else:
                with path.open("xb") as output:
                    output.write(variant)


def inventory(paths):
    return "".join(f"{sha(path)}  {path.relative_to(ROOT).as_posix()}\n" for path in sorted(paths))


def asset_paths():
    for directory in ("protocol", "tasks", "control", "prompts", "scripts", "harness-tests", "r2"):
        yield from (
            path for path in (ROOT / directory).rglob("*")
            if path.is_file() and "__pycache__" not in path.parts
        )
    yield CONFIG
    yield ORDER


def validate_manifest(path, assets=None):
    entries = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        expected, name = line.split("  ", 1)
        relative = Path(name)
        target = ROOT / relative
        if (relative.is_absolute() or ".." in relative.parts or name in entries or
                not target.is_file() or not target.resolve().is_relative_to(ROOT) or sha(target) != expected):
            return False
        entries[name] = expected
    return bool(entries) and (assets is None or set(entries) == {p.relative_to(ROOT).as_posix() for p in assets})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate", action="store_true", required=True)
    args = parser.parse_args()
    materialize()
    if load(ORDER) != plan(load(CONFIG)):
        parser.error("The frozen Pilot order does not match configuration.")
    CANDIDATE.write_text(inventory(asset_paths()), encoding="utf-8")
    print(f"Candidate asset manifest: {validate_manifest(CANDIDATE, asset_paths())}")
