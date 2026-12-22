from suites import Fault, Program, coverage_case, write_tests
from taskkit import Example

FAMILY = "coverage-ferries"
SKIP = "        waiting.append("
PROGRAM = Program(
    "ferries",
    {
        "other terminals listed": Fault("if sailing.terminal != terminal:", "if False:", "filter"),
        "cancelled sailings listed": Fault("if sailing.cancelled:", "if False:", "filter"),
        "due now dropped": Fault(SKIP, f"        if leaves == now:\n            continue\n{SKIP}", "boundary"),
        "tomorrow's sailings dropped": Fault(
            SKIP, f"        if leaves < now:\n            continue\n{SKIP}", "midnight"
        ),
        "delay ignored": Fault("sailing.minute + sailing.delay", "sailing.minute", "delay"),
        "delay added after wrapping": Fault(
            "(leaves - now) % DAY", "(sailing.minute - now) % DAY + sailing.delay", "midnight"
        ),
        "ties keep input order": Fault("waiting.sort()", "waiting.sort(key=lambda item: item[0])", "order"),
        "limit applied before sorting": Fault("waiting.sort()", "waiting = sorted(waiting[:limit])", "limit"),
        "limit of zero means all": Fault("waiting[:limit]", "waiting[: limit or None]", "limit"),
        "input list sorted in place": Fault(
            "    waiting = []\n", "    sailings.sort(key=lambda s: s.minute)\n    waiting = []\n", "ownership"
        ),
    },
    alternates=("clock",),
)

CASES = [
    coverage_case(
        PROGRAM,
        id="coverage-ferries",
        family=FAMILY,
        title="Find what a departure board's tests would miss",
        contrast="Time that wraps at midnight, ordering and filters, with no stored state.",
        examples={
            "thorough": Example(write_tests((FAMILY, "thorough.py")), "pass", (), "Checks the whole contract."),
            "daytime_only": Example(
                write_tests((FAMILY, "daytime_only.py")), "fail", ("catches",), "Never crosses midnight."
            ),
        },
    )
]
