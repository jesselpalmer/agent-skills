import re


def minutes(text):
    text = text.strip()
    match = re.match(r"(?:(\d+)h)?(?:(\d+)m)?", text)
    if not text or not match.group():
        raise ValueError(f"not a duration: {text}")
    if text[-1].isdigit():
        raise ValueError(f"missing unit: {text}")
    hours, rest = match.groups(default="0")
    return int(hours) * 60 + int(rest)
