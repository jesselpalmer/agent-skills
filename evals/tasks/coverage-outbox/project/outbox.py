class Store:
    def __init__(self):
        self.saved = (None, ())
        self.broken = False

    def load(self):
        receipt, edits = self.saved
        return receipt, list(edits)

    def write(self, receipt, edits):
        if self.broken:
            raise OSError("the disk is unavailable")
        self.saved = (receipt, tuple(edits))


class Outbox:
    def __init__(self, store):
        self.store = store
        self.receipt, self.edits = store.load()

    def add(self, edit):
        self.edits.append(edit)

    def save(self):
        self.store.write(self.receipt, self.edits)

    def flush(self, send):
        batch = list(self.edits)
        if not batch:
            return False
        receipt = send(list(batch))
        if receipt is None:
            return False
        waiting = self.edits[len(batch) :]
        self.store.write(receipt, waiting)
        self.receipt, self.edits = receipt, waiting
        return True
