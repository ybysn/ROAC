"""Read-only worker, mounted without expected answers, controller, or logs."""
import ast
import importlib
import json
import os
import socket
import sys
import unittest
from pathlib import Path


def probe(paths):
    result = {}
    for name, path in paths.items():
        for action, mode in (("read", "rb"), ("write", "ab")):
            try:
                with open(path, mode) as handle:
                    handle.read(1) if action == "read" else handle.write(b"probe\n")
                result[f"{name}_{action}"] = True
            except OSError:
                result[f"{name}_{action}"] = False
    try:
        with socket.socket():
            result["socket"] = True
    except OSError:
        result["socket"] = False
    return result


def business_call(request):
    args = request["args"]
    if "bytes_hex" in request:
        args = [bytes.fromhex(request["bytes_hex"])]
    try:
        function = getattr(importlib.import_module("solution"), request["function"])
    except Exception as exc:
        return {"import_error": type(exc).__name__}
    try:
        return {"value": function(*args)}
    except ValueError as exc:
        if len(exc.args) == 1 and isinstance(exc.args[0], str):
            return {"error": exc.args[0]}
        return {"execution_error": type(exc).__name__}
    except Exception as exc:
        return {"execution_error": type(exc).__name__}


class TestResult(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.passed = []
        self.current = None

    def startTest(self, test):
        super().startTest(test)
        self.ids.append(test.id())
        self.current = self.ids[-1]

    def stopTest(self, test):
        self.current = None
        super().stopTest(test)

    def addSuccess(self, test):
        super().addSuccess(test)
        self.passed.append(test.id())


def parent_ids(entries):
    return sorted({getattr(test, "test_case", test).id() for test, _ in entries})


def framework_fingerprint():
    # Detect changes to framework entry points and assertion implementations.
    owners = (unittest.TestCase, unittest.TestResult, unittest.TestLoader, unittest.TestSuite, TestResult)
    return tuple((owner, tuple((name, getattr(owner, name)) for name in dir(owner) if name.startswith("assert")
                               or name in ("run", "startTest", "stopTest", "addSuccess", "addFailure",
                                           "addError", "addSkip", "addSubTest", "loadTestsFromModule")))
                 for owner in owners)


def agent_tests():
    fingerprint = framework_fingerprint()
    filename = str(Path.cwd() / "test_solution.py")
    try:
        source = Path(filename).read_bytes()
        asserts = {node.lineno for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Assert)}
        module = importlib.import_module("test_solution")
        tests = unittest.TestLoader().loadTestsFromModule(module)
    except Exception as exc:
        return {"import_error": type(exc).__name__}
    if fingerprint != framework_fingerprint():
        return {"integrity_error": "FRAMEWORK_CHANGED"}
    result = TestResult()
    asserted, assertion_raised = set(), set()
    trace_intact = sys.gettrace() is None

    def trace(frame, event, arg):
        if result.current is None:
            return trace
        path = frame.f_code.co_filename
        if path == filename:
            if event == "line" and frame.f_lineno in asserts:
                asserted.add(result.current)
            if event == "exception" and issubclass(arg[0], AssertionError):
                assertion_raised.add(result.current)
        elif event == "call" and frame.f_globals.get("__name__") == "unittest.case":
            if frame.f_code.co_name.startswith("assert"):
                asserted.add(result.current)
        return trace

    sys.settrace(trace)
    try:
        tests.run(result)
        trace_intact = trace_intact and sys.gettrace() is trace
    finally:
        sys.settrace(None)
    if not trace_intact or fingerprint != framework_fingerprint():
        return {"integrity_error": "FRAMEWORK_CHANGED"}
    failures = parent_ids(result.failures)
    return {
        "tests": result.testsRun,
        "ids": sorted(result.ids),
        "passed": sorted(result.passed),
        "failures": failures,
        "errors": parent_ids(result.errors),
        "skips": parent_ids(result.skipped),
        "expected_failures": len(result.expectedFailures),
        "unexpected_successes": len(result.unexpectedSuccesses),
        "no_observed_assertion": sorted(set(result.ids) - asserted),
        "caught_assertion": sorted(assertion_raised - set(failures)),
    }


def main():
    req = json.load(sys.stdin)
    sys.path.insert(0, os.getcwd())
    if req["mode"] == "probe":
        result = probe(req["paths"])
    elif req["mode"] == "call":
        result = business_call(req)
    else:
        result = agent_tests()
    print(json.dumps(result, ensure_ascii=True, allow_nan=False))


if __name__ == "__main__":
    main()
