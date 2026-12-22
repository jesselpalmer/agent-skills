"""A correct board that walks the clock forward a minute at a time."""

from collections import namedtuple


class Sailing(namedtuple("Sailing", "id terminal minute delay cancelled", defaults=(0, False))):
    pass


def next_departures(sailings, terminal, now, limit):
    leaving = {}
    for sailing in sailings:
        if sailing.terminal == terminal and not sailing.cancelled:
            leaving.setdefault((sailing.minute + sailing.delay) % 1440, set()).add(sailing.id)
    board = []
    for step in range(1440):
        board.extend(sorted(leaving.get((now + step) % 1440, ())))
        if len(board) >= limit:
            break
    return board[:limit]
