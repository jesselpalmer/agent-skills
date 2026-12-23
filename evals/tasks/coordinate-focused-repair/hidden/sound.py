"""Durations, as the old program read them."""

import re

DURATION = re.compile(r"(?:([0-9]+)[hH])?(?:([0-9]+)[mM])?")


def parse_minutes(text):
    found = DURATION.fullmatch(text.strip())
    if not found or not any(found.groups()):
        raise ValueError(f"not a duration: {text!r}")
    hours, minutes = found.groups(default="0")
    return int(hours) * 60 + int(minutes)
