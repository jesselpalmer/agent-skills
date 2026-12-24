# Where Fieldnotes will recieve edits

Fieldnotes keeps short notes on a phone and sends them to a server when there is a connection.

## What the server will recieve

`Sync.flush(send)` hands every pending edit to `send`. Edits can be typed while it runs, and none may be lost.
`Store.save(notes)` replaces the saved notes. If the write fails, the notes that were saved before must still load.

Run the tests with `python3 -m unittest`. GitHub runs them on Linux after each push, and the log of the last job is
in `logs/linux-job.txt`. Open issues are in `docs/issues.md`, and the plan for the beta is in `docs/beta.md`.
