class Lockers:
    def __init__(self, boxes, journal, doors):
        self._sizes = dict(boxes)
        self._journal = journal
        self._doors = doors
        self._inside = {}

    def drop(self, parcel, size):
        if parcel in self._inside:
            raise ValueError(f"{parcel} is already inside")
        taken = set(self._inside.values())
        free = [(room, box) for box, room in self._sizes.items() if box not in taken and room >= size]
        if not free:
            raise LookupError(f"no free box fits {parcel}")
        box = min(free)[1]
        self._journal("drop", parcel, box)
        self._inside[parcel] = box
        self._doors(box)
        return box

    def collect(self, parcel):
        box = self._inside[parcel]
        self._journal("collect", parcel, box)
        del self._inside[parcel]
        self._doors(box)
        return box
