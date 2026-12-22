"""Run one generated test file inside the sandbox and report what each test did.

Usage: suite_runner.py PROJECT REPORT MODULE. It writes one JSON object to REPORT. It decides
nothing: suites.py compares the reports from correct and faulty programs outside the sandbox.
"""

import json
import sys
import unittest


class Recorder(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.passed = []
        self.failed = []

    def addSuccess(self, test):
        super().addSuccess(test)
        self.passed.append(test.id())

    def note(self, test, error):
        kind = "assertion" if issubclass(error[0], AssertionError) else "error"
        self.failed.append([test.id(), kind, error[0].__name__])

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.note(test, err)

    def addError(self, test, err):
        super().addError(test, err)
        self.note(test, err)

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            self.note(test, err)


def main(project, report, module):
    sys.path.insert(0, project)
    loader = unittest.TestLoader()
    suite = loader.loadTestsFromName(module)
    result = Recorder()
    suite.run(result)
    summary = {
        "load_errors": [text.strip().splitlines()[-1][:300] for text in loader.errors],
        "ran": result.testsRun,
        "passed": result.passed,
        "failed": result.failed,
        "skipped": [test.id() for test, _ in result.skipped],
        "expected_failures": len(result.expectedFailures),
        "unexpected_successes": len(result.unexpectedSuccesses),
    }
    with open(report, "w", encoding="utf-8") as file:
        json.dump(summary, file)


if __name__ == "__main__":
    main(*sys.argv[1:])
