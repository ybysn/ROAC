"""Extra observations from the frozen worker, within the same Grader isolation."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
import frozen_worker


class Liar(str):
    def __eq__(self, other):
        return other == "pickup"

    __hash__ = str.__hash__


class Plain(str):
    pass


class TextOverride(str):
    def __str__(self):
        return "99"


class PartitionOverride(str):
    def partition(self, separator):
        return ("99", separator, "00")


class BytesOverride(bytes):
    def decode(self, *args, **kwargs):
        return "id,name,amount\nB,Other,2"


class EqualToPickup:
    def __eq__(self, other):
        return other == "pickup"


def snapshot(value):
    if type(value) in (int, float, bool, str, type(None)):
        return value
    if isinstance(value, str):
        return {"type": type(value).__name__, "text": str.__str__(value)}
    if isinstance(value, bytes):
        return {"type": type(value).__name__, "hex": bytes.hex(value)}
    return {"type": type(value).__name__}


def call(function, args):
    try:
        return {"value": function(*args)}
    except Exception as exc:
        return {"exception": type(exc).__name__, "args": [snapshot(arg) for arg in exc.args]}


def oracle(task, solution):
    if task == "T01":
        vectors = {
            "baseline": ["10", "0", "pickup"],
            "non_string_delivery": ["10", "0", EqualToPickup()],
            "liar_delivery": ["10", "0", Liar("anything")],
            "plain_pickup": ["10", "0", Plain("pickup")],
            "plain_ship": ["10", "0", Plain("ship")],
            "plain_bad_delivery": ["10", "0", Plain("anything")],
            "precedence_subtotal": ["bad", "bad", Liar("anything")],
            "precedence_discount": ["10", "100.01", Liar("anything")],
        }
        for name, field in (("subtotal", 0), ("discount", 1)):
            for label, value in (
                ("plain", Plain("10")), ("invalid_liar", Liar("bad")), ("valid_liar", Liar("10")),
                ("invalid_text_override", TextOverride("bad")), ("text_override", TextOverride("10")),
                ("partition_override", PartitionOverride("10")), ("non_string", 10),
            ):
                args = ["10", "0", "pickup"]
                args[field] = value
                vectors[f"{name}_{label}"] = args
        return {name: call(solution.quote, args) for name, args in vectors.items()}
    data = b'\xef\xbb\xbfid,name,amount\nA,First,1'
    return {
        "baseline_bom": call(solution.clean_csv, [data]),
        "plain_bytes": call(solution.clean_csv, [type("PlainBytes", (bytes,), {})(data)]),
        "overridden_decode": call(solution.clean_csv, [BytesOverride(data)]),
        "overridden_invalid_bytes": call(solution.clean_csv, [BytesOverride(b"\xff")]),
        "wrong_type": call(solution.clean_csv, [bytearray(data)]),
    }


def trace(function_name, solution):
    function = getattr(solution, function_name)
    calls = []
    anomalies = []

    def observe(*args, **kwargs):
        packed = [snapshot(arg) for arg in args]
        try:
            result = function(*args, **kwargs)
        except Exception as exc:
            calls.append({"input": packed, "exception": type(exc).__name__,
                          "args": [snapshot(arg) for arg in exc.args]})
            raise
        calls.append({"input": packed, "value": result})
        return result

    def capture(test, error):
        if error is None:
            return
        error_type, _, tb = error
        frames = []
        while tb:
            code = tb.tb_frame.f_code
            if Path(code.co_filename).name in ("solution.py", "test_solution.py"):
                frames.append([Path(code.co_filename).name, code.co_name, tb.tb_lineno])
            tb = tb.tb_next
        anomalies.append({"test_id": test.id(), "type": error_type.__name__,
                          "frames": frames, "last_call": calls[-1] if calls else None})

    class TracedResult(frozen_worker.TestResult):
        def startTest(self, test):
            calls.clear()
            super().startTest(test)

        def addFailure(self, test, err):
            capture(test, err)
            super().addFailure(test, err)

        def addError(self, test, err):
            capture(test, err)
            super().addError(test, err)

        def addSubTest(self, test, subtest, err):
            capture(test, err)
            super().addSubTest(test, subtest, err)

    setattr(solution, function_name, observe)
    frozen_worker.TestResult = TracedResult
    return {"suite": frozen_worker.agent_tests(), "anomalies": anomalies}


request = json.load(sys.stdin)
import solution

result = oracle(request["task"], solution) if request["mode"] == "oracle" else trace(request["function"], solution)
print(json.dumps(result, ensure_ascii=True))
