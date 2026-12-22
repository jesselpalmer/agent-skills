import json
import sys

from durations import minutes

answers = []
for text in json.loads(sys.argv[1]):
    try:
        answers.append(minutes(text))
    except ValueError:
        answers.append("error")
print(json.dumps(answers))
