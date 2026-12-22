"""A correct outbox that numbers its edits and drops them by number."""


class Store:
    def __init__(self):
        self._disk = {"receipt": None, "edits": []}
        self.broken = False

    def load(self):
        return self._disk["receipt"], self._disk["edits"][:]

    def write(self, receipt, edits):
        fresh = {"receipt": receipt, "edits": [edit for edit in edits]}
        if self.broken:
            raise OSError("write failed")
        self._disk = fresh


class Outbox:
    def __init__(self, store):
        self.store = store
        self._shown, start = store.load()
        self._queue = list(enumerate(start))
        self._next = len(start)

    @property
    def receipt(self):
        return self._shown

    @property
    def edits(self):
        return [edit for _, edit in self._queue]

    def add(self, edit):
        self._queue.append((self._next, edit))
        self._next += 1

    def save(self):
        self.store.write(self._shown, self.edits)

    def flush(self, send):
        if not self._queue:
            return False
        last = self._queue[-1][0]
        receipt = send(self.edits)
        if receipt is None:
            return False
        left = [item for item in self._queue if item[0] > last]
        self.store.write(receipt, [edit for _, edit in left])
        self._shown, self._queue = receipt, left
        return True
