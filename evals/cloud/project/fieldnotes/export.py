from pathlib import Path

TEMPLATE = Path(__file__).parent / "templates" / "Export.txt"


def export(title, notes):
    lines = "\n".join(f"- {note}" for note in notes)
    return TEMPLATE.read_text(encoding="utf-8").format(title=title, notes=lines)
