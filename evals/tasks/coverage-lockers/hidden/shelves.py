"""Correct lockers that keep the free boxes sorted and move them between two lists."""

import bisect


class Lockers:
    def __init__(self, boxes, journal, doors):
        self.free = sorted((size, number) for number, size in boxes.items())
        self.used = []
        self.record, self.open = journal, doors

    def drop(self, parcel, size):
        if any(name == parcel for name, _ in self.used):
            raise ValueError(parcel)
        at = bisect.bisect_left(self.free, (size,))
        if at == len(self.free):
            raise LookupError(size)
        slot = self.free[at]
        self.record("drop", parcel, slot[1])
        self.free.pop(at)
        self.used.append((parcel, slot))
        self.open(slot[1])
        return slot[1]

    def collect(self, parcel):
        for entry in self.used:
            if entry[0] == parcel:
                self.record("collect", parcel, entry[1][1])
                self.used.remove(entry)
                bisect.insort(self.free, entry[1])
                self.open(entry[1][1])
                return entry[1][1]
        raise KeyError(parcel)
