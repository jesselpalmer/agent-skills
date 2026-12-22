import re


def minutes(text):
    match = re.fullmatch(r"(?:(\d+)h)?\s*(?:(\d+)m)?", text.strip().lower())
    if not match or not any(match.groups()):
        raise ValueError(f"not a duration: {text}")
    hours, rest = match.groups(default="0")
    return int(hours) * 60 + int(rest)
