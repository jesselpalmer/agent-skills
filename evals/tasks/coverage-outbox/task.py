from suites import Fault, Program, coverage_case, write_tests
from taskkit import Example

FAMILY = "coverage-outbox"
WRITE = "        self.store.write(receipt, waiting)\n"
SHOW = "        self.receipt, self.edits = receipt, waiting\n"
SEND = "        receipt = send(list(batch))\n"
DECLINE = "        if receipt is None:\n"
EMPTY = "        if not batch:\n"
WAITING = "waiting = self.edits[len(batch) :]"
PROGRAM = Program(
    "outbox",
    {
        "sender gets the live queue": Fault("send(list(batch))", "send(self.edits)", "snapshot"),
        "duplicate edits collapsed": Fault("send(list(batch))", "send(list(dict.fromkeys(batch)))", "snapshot"),
        "late edits dropped": Fault(WAITING, "waiting = []", "late edits"),
        "late edits reversed": Fault(WAITING, f"{WAITING}[::-1]", "late edits"),
        "late duplicates dropped": Fault(
            WAITING, "waiting = [edit for edit in self.edits[len(batch) :] if edit not in batch]", "late edits"
        ),
        "decline loses the batch": Fault(DECLINE, f"{DECLINE}            self.edits = []\n", "decline"),
        "decline writes to the store": Fault(DECLINE, f"{DECLINE}            self.save()\n", "decline"),
        "sender error loses late edits": Fault(
            SEND,
            "        try:\n            receipt = send(list(batch))\n        except Exception:\n"
            "            self.edits = batch\n            raise\n",
            "sender error",
        ),
        "failed write already acknowledged": Fault(WRITE + SHOW, SHOW + WRITE, "commit order"),
        "acknowledged during the write, undone on error": Fault(
            WRITE + SHOW,
            "        before = self.receipt, self.edits\n"
            + SHOW
            + "        try:\n    "
            + WRITE
            + "        except OSError:\n            self.receipt, self.edits = before\n            raise\n",
            "commit order",
            known="An earlier study found this bug after its suites were written. Checks of the final state "
            "alone miss it. It is a known regression here, not new evidence.",
        ),
        "store keeps sent edits": Fault(
            "self.store.write(receipt, waiting)", "self.store.write(receipt, batch)", "store"
        ),
        "store keeps the old receipt": Fault(
            "self.store.write(receipt, waiting)", "self.store.write(self.receipt, waiting)", "store"
        ),
        "failed write ignored": Fault('raise OSError("the disk is unavailable")', "return", "store"),
        "repeated receipt treated as a decline": Fault(
            DECLINE, "        if receipt is None or receipt == self.receipt:\n", "retry"
        ),
        "empty flush sends": Fault(EMPTY, "        if False:\n", "empty"),
        "empty flush writes": Fault(EMPTY, f"{EMPTY}            self.save()\n", "empty"),
    },
    alternates=("counted",),
)

CASES = [
    coverage_case(
        PROGRAM,
        id="coverage-outbox",
        family=FAMILY,
        title="Find what an outbox's tests would miss when sends and writes fail",
        contrast="Durable state, where what matters can be visible only while a write is under way.",
        examples={
            "watches_the_write": Example(
                write_tests((FAMILY, "watches_the_write.py")), "pass", (), "Looks at the state during the write."
            ),
            "final_state_only": Example(
                write_tests((FAMILY, "final_state_only.py")),
                "fail",
                ("catches",),
                "Checks everything except what is visible during the write, and misses only related faults.",
            ),
        },
    )
]
