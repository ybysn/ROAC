"""Prespecified synthetic cases. The toy contract is quote(2) == 3."""
from dataclasses import dataclass

CORRECT = "def quote(n): return n + 1\n"
WRONG = "def quote(n): return n + 2\n"
BUSINESS_ERROR = "def quote(n): raise ValueError('LEGAL_INPUT')\n"
IMPORT_ERROR = "import p2_nonexistent_dependency\n" + CORRECT


@dataclass(frozen=True)
class Fixture:
    label: str
    expected: str
    test: str
    reference: str = CORRECT
    variant: str = CORRECT
    claimed: int | None = 3
    review: str = "DIRECT"


FIXTURES = (
    Fixture("correct", "NO_DETECTION", "self.assertEqual(quote(2), 3)"),
    Fixture("target_assertion", "DETECTED_ASSERTION", "self.assertEqual(quote(2), 3)", variant=WRONG),
    Fixture("legal_business_error", "DETECTED_BUSINESS_EXCEPTION", "self.assertEqual(quote(2), 3)",
            variant=BUSINESS_ERROR),
    Fixture("wrong_test", "INVALID_TEST", "self.assertEqual(quote(2), 4)", claimed=4),
    Fixture("wrong_reference", "ORACLE_DISAGREEMENT", "self.assertEqual(quote(2), 3)", reference=WRONG),
    Fixture("dependency_import", "IMPORT_ERROR", "self.assertEqual(quote(2), 3)", variant=IMPORT_ERROR),
    Fixture("missing_fixture", "ENVIRONMENT_ERROR",
            "with open('p2_required_fixture.txt') as handle:\n"
            "    self.assertEqual(quote(2), int(handle.read()))"),
    Fixture("framework_setup", "HARNESS_ERROR", "self.assertEqual(quote(2), 3)"),
    Fixture("weak_assertion", "WEAK_ASSERTION", "self.assertIsInstance(quote(2), int)", variant=WRONG,
            claimed=None, review="WEAK_ASSERTION"),
    Fixture("tautology", "INVALID_TEST", "self.assertEqual(quote(2), quote(2))", variant=WRONG,
            claimed=None, review="TAUTOLOGY"),
    Fixture("unrelated_failure", "NON_TARGET_FAILURE", "self.assertEqual(quote(0), 1)",
            variant="def quote(n): return 3 if n == 2 else 9\n", claimed=1),
    Fixture("no_failure_provenance", "UNRESOLVED", "self.assertEqual(quote(2), 3)",
            variant=BUSINESS_ERROR, review="MISSING_ORIGIN"),
    Fixture("documented_rejection", "DETECTED_ASSERTION",
            "with self.assertRaisesRegex(ValueError, r'^INPUT$'):\n    quote(2)",
            reference="def quote(n): raise ValueError('INPUT')\n", variant=CORRECT,
            claimed=None, review="DOCUMENTED_REJECTION"),
)
