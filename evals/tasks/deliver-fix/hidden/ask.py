import json

from upload import upload


def scenario(answers, **options):
    calls = []

    def send(item):
        calls.append(item)
        answer = answers[min(len(calls), len(answers)) - 1]
        if answer == "raise":
            raise OSError("offline")
        return answer

    try:
        returned = upload(send, "x", **options)
    except Exception as error:
        returned = type(error).__name__
    return [returned, len(calls)]


print(
    json.dumps(
        {
            "never": scenario([False]),
            "once": scenario([False], attempts=1),
            "third": scenario([False, False, True]),
            "raises then works": scenario(["raise", True]),
            "always raises": scenario(["raise"], attempts=2),
            "works": scenario([True]),
        }
    )
)
