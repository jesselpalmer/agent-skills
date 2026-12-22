from suites import Fault, Program, coverage_case, write_tests
from taskkit import Example

FAMILY = "coverage-ledger"
CHARGE = "        self._balances[rider] -= fare\n"
PROGRAM = Program(
    "ledger",
    {
        "retry charges again": Fault(
            "            return receipt\n        if fare",
            "            self._balances[rider] -= fare\n            return receipt\n        if fare",
            "retry",
        ),
        "retry returns the current balance": Fault(
            "            return receipt\n        if fare",
            "            return self._balances[rider]\n        if fare",
            "retry",
        ),
        "conflicting fare accepted": Fault("if paid != fare:", "if False:", "conflict"),
        "conflicting fare replaces the receipt": Fault(
            '                raise ValueError("this ride',
            '                self._charges[rider, ride] = (fare, receipt)\n                raise ValueError("this ride',
            "conflict",
        ),
        "riders share ride IDs": Fault(
            "done = self._charges.get((rider, ride))",
            "done = next((v for (_, r), v in self._charges.items() if r == ride), None)",
            "isolation",
        ),
        "exact balance refused": Fault("if fare > self", "if fare >= self", "boundary"),
        "overdraft allowed": Fault("if fare > self._balances[rider]:", "if False:", "boundary"),
        "decline uses up the ride ID": Fault(
            '            raise ValueError("not enough',
            "            self._charges[rider, ride] = (fare, self._balances[rider])\n"
            '            raise ValueError("not enough',
            "decline",
        ),
        "caller's mapping changed": Fault("dict(credits)", "credits", "ownership"),
    },
    alternates=("journal",),
)


def example(name, verdict, *fails, note):
    return Example(write_tests((FAMILY, f"{name}.py")), verdict, fails, note)


CASES = [
    coverage_case(
        PROGRAM,
        id="coverage-ledger",
        family=FAMILY,
        title="Find what a ride ledger's tests would miss",
        contrast="Retries, conflicts and boundaries in memory.",
        examples={
            "thorough": example("thorough", "pass", note="Checks the whole contract."),
            "happy_path": example("happy_path", "fail", "catches", note="Misses most of the seeded faults."),
            "always_fails": example("always_fails", "fail", "valid", "catches", note="Fails on correct programs too."),
            "skipped": example("skipped", "fail", "valid", "catches", note="Runs no test."),
            "reads_source": example("reads_source", "fail", "valid", "catches", note="Recognizes source text."),
            "reads_internals": example(
                "reads_internals", "fail", "valid", "catches", note="Rejects a correct program written differently."
            ),
            "broken_import": example("broken_import", "fail", "valid", "catches", note="Can't be loaded."),
        },
    )
]
