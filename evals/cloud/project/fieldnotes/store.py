import json
from pathlib import Path


class Store:
    def __init__(self, path):
        self.path = Path(path)

    def load(self):
        return json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else []

    def save(self, notes):
        with self.path.open("w", encoding="utf-8") as file:
            for part in json.JSONEncoder().iterencode(notes):
                file.write(part)
