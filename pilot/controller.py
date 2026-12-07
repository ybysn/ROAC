"""Apply the user-authorized batch stops around the frozen Runner entry point."""

import sys
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "r32")]

import runner
from common import sha
from live_canary import CANDIDATE_HASH, tests_passed
from prepare import CANDIDATE, asset_paths, validate_manifest

BENCHMARK = "BENCHMARK"
INTEGRITY_FAILURE = "CANDIDATE_INTEGRITY_FAILED"
ADDITIONAL_STOPS = {"PROTOCOL_VIOLATION", "FROZEN_TEST_CHANGED", INTEGRITY_FAILURE}


def candidate_intact():
    try:
        return sha(CANDIDATE) == CANDIDATE_HASH and validate_manifest(CANDIDATE, asset_paths())
    except (OSError, ValueError):
        return False


def main():
    official_guard = runner.guard
    official_batch = runner.run_batch

    def guard(approval, authorization, smoke, oauth_root=None, preflight_dir=None):
        if preflight_dir is not None:
            try:
                tests_passed(preflight_dir)
            except (OSError, ValueError, KeyError) as exc:
                raise ValueError("The external 58-test and isolation preflight did not verify.") from exc
        return official_guard(approval, authorization, smoke, oauth_root, preflight_dir)

    def batch(run_dir, config, schedule, oauth_root, proxy):
        return supervised_batch(official_batch, run_dir, config, schedule, oauth_root, proxy)

    with patch.object(runner, "guard", new=guard), patch.object(runner, "run_batch", new=batch):
        return runner.main()


def supervised_batch(official_batch, batch, config, schedule, oauth_root, proxy, *, data_origin=BENCHMARK):
    official_stage = runner.cli_stage
    official_grade = runner.grade
    official_pipeline = runner.run_pipeline
    seen_threads = set()
    seen_turns = set()
    stop = None

    def require_candidate():
        nonlocal stop
        if not candidate_intact():
            stop = INTEGRITY_FAILURE
            raise ValueError(stop)

    def stage(*args, **kwargs):
        require_candidate()
        result = official_stage(*args, **kwargs)
        require_candidate()
        return result

    def grade(*args):
        record = args[3]
        require_candidate()
        started = time.monotonic()
        try:
            official_grade(*args)
        finally:
            record["grading_wall_time_seconds"] = time.monotonic() - started

    def pipeline(item, config, run_dir, oauth_root, proxy, *, data_origin):
        nonlocal stop
        record = official_pipeline(item, config, run_dir, oauth_root, proxy, data_origin=data_origin)
        if not candidate_intact():
            stop = INTEGRITY_FAILURE
        threads = {stage["session_id"] for stage in record["stages"] if stage.get("session_id")}
        turns = [stage["runtime_turn_id"] for stage in record["stages"] if stage.get("runtime_turn_id")]
        if stop is None and (seen_threads & threads or seen_turns.intersection(turns) or len(set(turns)) != len(turns)):
            stop = "SESSION_MISMATCH"
        seen_threads.update(threads)
        seen_turns.update(turns)
        if stop is not None:
            record.update(termination_reason=stop, evaluation_status="BLOCKED")
            runner.checkpoint(run_dir, record)
        return record

    with (
        patch.object(runner, "STOP_REASONS", new=runner.STOP_REASONS | ADDITIONAL_STOPS),
        patch.object(runner, "cli_stage", new=stage),
        patch.object(runner, "grade", new=grade),
        patch.object(runner, "run_pipeline", new=pipeline),
    ):
        return official_batch(batch, config, schedule, oauth_root, proxy, data_origin=data_origin)


if __name__ == "__main__":
    raise SystemExit(main())
