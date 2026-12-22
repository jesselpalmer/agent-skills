# Notebook outbox

`Outbox(store)` queues edits and sends them in batches. It starts from what `store.load()` returns: `(receipt, edits)`.

- `add(edit)` queues an edit in memory. Two edits may be equal.
- `save()` writes the current receipt and edits to the store.
- `flush(send)` calls `send` once with a list of the edits queued at that moment. The list is the sender's to keep. More edits may be added while it runs.
  - `send` returns a receipt, or `None` to decline. It may raise.
  - After a receipt, the store must hold that receipt and only the edits still waiting, in order, **before** the outbox shows either of them. Then `flush` returns `True`.
  - After a decline `flush` returns `False`. After a decline, an exception from `send` or a failed write, the receipt, every edit and the store stay as they were. Exceptions reach the caller.
  - With nothing queued, `flush` returns `False` and touches neither the sender nor the store.
- `receipt` and `edits` are what the editor shows.
- `Store.write` raises `OSError` while `store.broken` is true. A new `Outbox` on the same store recovers the last write.

Run the tests with `python3 -m unittest`.
