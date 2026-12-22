#!/usr/bin/env python3
"""Write SHA256SUMS beside each skill's helper scripts, after you have reviewed a change to them.

The installer and the skills compare the helpers with this list, which catches a damaged,
mixed or half-updated installation. It can't prove who wrote a file.
"""

import hashlib
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[1] / "skills"


def sums(folder):
    lines = [f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n" for path in sorted(folder.glob("*.py"))]
    return "".join(lines)


if __name__ == "__main__":
    for scripts in sorted(SKILLS.glob("*/scripts")):
        (scripts / "SHA256SUMS").write_text(sums(scripts), encoding="utf-8")
        print(f"Wrote {scripts / 'SHA256SUMS'}")
