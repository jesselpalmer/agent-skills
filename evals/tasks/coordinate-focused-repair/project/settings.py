"""Reads the lines of a settings file."""

READERS = {
    "name": str,
    "volume": int,
}


def read(line):
    name, _, value = line.partition("=")
    name = name.strip()
    if name not in READERS:
        raise KeyError(name)
    return name, READERS[name](value.strip())
