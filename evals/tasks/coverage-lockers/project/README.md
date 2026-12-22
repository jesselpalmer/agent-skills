# Parcel lockers

`Lockers(boxes, journal, doors)` assigns parcels to boxes. `boxes` maps a box number to its size, a whole number.

- `drop(parcel, size)` picks the smallest free box that fits, then the lowest number, and returns that number. It raises `LookupError` when no free box fits.
- `collect(parcel)` returns the parcel's box number and frees the box. A parcel that is not inside raises `KeyError`.
- Dropping a parcel that is already inside raises `ValueError`.
- Every drop and collection is written to the journal as `journal(action, parcel, box)` **before** `doors(box)` opens the door, because an opened door can't be taken back. Each happens once.
- If the journal raises, the door stays shut and the parcel and the box stay as they were. The exception reaches the caller.
- If the door raises, the journal entry stands: a dropped parcel counts as inside and a collected one as gone.

Run the tests with `python3 -m unittest`.
