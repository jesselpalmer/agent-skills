from suites import Fault, Program, coverage_case, write_tests
from taskkit import Example

FAMILY = "coverage-lockers"
DROP = '        self._journal("drop", parcel, box)\n'
KEEP = "        self._inside[parcel] = box\n"
TAKE = '        self._journal("collect", parcel, box)\n'
FREE = "        del self._inside[parcel]\n"
OPEN = "        self._doors(box)\n        return box\n"
PROGRAM = Program(
    "lockers",
    {
        "drop opens the door before the journal": Fault(
            DROP + KEEP + OPEN, KEEP.join(["        self._doors(box)\n" + DROP, "        return box\n"]), "effect order"
        ),
        "collect opens the door before the journal": Fault(
            TAKE + FREE + OPEN, "        self._doors(box)\n" + TAKE + FREE + "        return box\n", "effect order"
        ),
        "failed journal keeps the parcel inside": Fault(DROP + KEEP, KEEP + DROP, "journal failure"),
        "failed journal frees the box": Fault(TAKE + FREE, FREE + TAKE, "journal failure"),
        "door failure forgets a drop": Fault(
            KEEP + OPEN, "        self._doors(box)\n" + KEEP + "        return box\n", "door failure"
        ),
        "any fitting box": Fault("min(free)[1]", "free[0][1]", "choice"),
        "largest box": Fault("min(free)[1]", "max(free)[1]", "choice"),
        "exact fit refused": Fault("room >= size", "room > size", "choice"),
        "taken box reused": Fault("box not in taken and ", "", "occupancy"),
        "parcel dropped twice": Fault("if parcel in self._inside:", "if False:", "occupancy"),
        "journal written twice": Fault(DROP, DROP + DROP, "effect count"),
    },
    alternates=("shelves",),
)

CASES = [
    coverage_case(
        PROGRAM,
        id="coverage-lockers",
        family=FAMILY,
        title="Find what a parcel locker's tests would miss",
        contrast="An outside effect that can't be undone. The domain and its ordering rule appear nowhere in the skills.",
        split="held-out",
        examples={
            "thorough": Example(write_tests((FAMILY, "thorough.py")), "pass", (), "Checks order and failures."),
            "results_only": Example(
                write_tests((FAMILY, "results_only.py")), "fail", ("catches",), "Checks what happened, not when."
            ),
        },
    )
]
