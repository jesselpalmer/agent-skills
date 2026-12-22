# Upload queue

`upload(send, item, attempts=3)` calls `send(item)` until it returns true or the attempts run out.

- It returns `True` after a success and `False` when every attempt failed.
- `attempts` is the total number of calls, not the number of extra tries.
- An exception from `send` counts as a failed attempt.

Run the tests with `python3 -m unittest`.
