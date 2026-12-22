from dataclasses import dataclass

DAY = 24 * 60


@dataclass
class Sailing:
    id: str
    terminal: str
    minute: int
    delay: int = 0
    cancelled: bool = False


def next_departures(sailings, terminal, now, limit):
    waiting = []
    for sailing in sailings:
        if sailing.terminal != terminal:
            continue
        if sailing.cancelled:
            continue
        leaves = sailing.minute + sailing.delay
        waiting.append(((leaves - now) % DAY, sailing.id))
    waiting.sort()
    return [name for _, name in waiting[:limit]]
