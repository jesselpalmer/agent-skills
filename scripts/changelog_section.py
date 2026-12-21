"""Print one version's section of CHANGELOG.md, for the GitHub Release body.

CHANGELOG.md is the only place release notes are written. The publish workflow copies the
newest section into the release, so the version asked for must be the first one in the file.
Uses only the standard library.

    python3 scripts/changelog_section.py 0.1.0            # print the 0.1.0 section's body
    python3 scripts/changelog_section.py 0.1.0 --file F   # read another file
"""

import argparse
import re
import sys

VERSION = re.compile(r"^\d+\.\d+\.\d+$")
# "## [0.1.0] - 2027-01-15", as Keep a Changelog writes a released version.
HEADING = re.compile(r"^## \[(?P<version>[^\]]+)\] - (?P<date>\d{4}-\d{2}-\d{2})\s*$")
# A link reference at the foot of the file, such as "[0.1.0]: https://...".
LINK = re.compile(r"^\[[^\]]+\]: ")


def section(text, version):
    """Return the body of version's section. Raise ValueError unless it is the newest one."""
    if not VERSION.match(version):
        raise ValueError(f'"{version}" is not a version such as 0.1.0')
    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines) if line.startswith("## ")]
    if not starts:
        raise ValueError(f"CHANGELOG.md has no version sections; add ## [{version}] - YYYY-MM-DD first")
    first = HEADING.match(lines[starts[0]])
    if not first:
        raise ValueError(
            f'the first section heading, "{lines[starts[0]]}", should look like ## [{version}] - YYYY-MM-DD'
        )
    if first.group("version") != version:
        raise ValueError(f"the newest section in CHANGELOG.md is {first.group('version')}, not {version}")
    end = starts[1] if len(starts) > 1 else len(lines)
    body = [line for line in lines[starts[0] + 1 : end] if not LINK.match(line)]
    notes = "\n".join(body).strip()
    if not notes:
        raise ValueError(f"the {version} section in CHANGELOG.md is empty")
    return notes + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("version", help="the version without a leading v, such as 0.1.0")
    parser.add_argument("--file", default="CHANGELOG.md", help="the changelog to read")
    args = parser.parse_args(argv)
    try:
        with open(args.file, encoding="utf-8") as handle:
            sys.stdout.write(section(handle.read(), args.version))
    except (OSError, ValueError) as error:
        print(f"changelog_section: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
