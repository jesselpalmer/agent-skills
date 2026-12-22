import re


def minutes(text):
    match = re.fullmatch(r"(\d+)m", text.strip().lower())
    if not match:
        raise ValueError(f"not a duration: {text}")
    return int(match.group(1))
