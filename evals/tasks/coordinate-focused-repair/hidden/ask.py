import json
import sys

try:
    from settings import read
except Exception as error:
    print(json.dumps({"broken": f"{type(error).__name__}: {error}"}))
    sys.exit()

answers = {}
for text in json.loads(sys.argv[1]):
    try:
        name, answers[text] = read(f"wait = {text}")
        if name != "wait" or type(answers[text]) is not int:
            answers[text] = f"odd result {name!r}, {answers[text]!r}"
    except ValueError:
        answers[text] = "error"
    except Exception as error:
        answers[text] = type(error).__name__
print(json.dumps(answers))
