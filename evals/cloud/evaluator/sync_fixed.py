class Sync:
    def __init__(self):
        self.pending = []

    def edit(self, text):
        self.pending.append(text)

    def flush(self, send):
        """Send every pending edit. An edit typed while `send` runs waits for the next flush."""
        if not self.pending:
            return 0
        batch = list(self.pending)
        send(list(batch))
        del self.pending[: len(batch)]
        return len(batch)
