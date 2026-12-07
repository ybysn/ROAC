"""Record exact business exceptions using the existing isolated Grader."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
import frozen_worker

errors = []


def capture(test, error):
    kind, value, traceback = error
    frames = []
    while traceback:
        frame = traceback.tb_frame
        path = Path(frame.f_code.co_filename).name
        entry = {"file": path, "function": frame.f_code.co_name, "line": traceback.tb_lineno}
        if path == "solution.py" and frame.f_code.co_name == "clean_csv":
            data = frame.f_locals.get("data")
            if isinstance(data, bytes):
                entry["input_hex"] = data.hex()
        frames.append(entry)
        traceback = traceback.tb_next
    errors.append({
        "test_id": test.id(), "exception_type": kind.__name__, "exception_args": list(value.args), "frames": frames,
    })


class DiagnosticResult(frozen_worker.TestResult):
    def addError(self, test, error):
        capture(test, error)
        super().addError(test, error)

    def addSubTest(self, test, subtest, error):
        if error is not None and not issubclass(error[0], test.failureException):
            capture(test, error)
        super().addSubTest(test, subtest, error)


def main():
    request = json.load(sys.stdin)
    if request["mode"] == "delivery":
        from solution import quote
        from test_solution import EqualToPickup

        try:
            result = {"value": quote("10", "0", EqualToPickup())}
        except ValueError as exc:
            result = {"exception_type": type(exc).__name__, "exception_args": list(exc.args)}
    else:
        frozen_worker.TestResult = DiagnosticResult
        result = {"suite": frozen_worker.agent_tests(), "errors": errors}
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
