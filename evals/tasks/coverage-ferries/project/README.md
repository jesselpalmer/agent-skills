# Ferry departures

`next_departures(sailings, terminal, now, limit)` lists the IDs of the next sailings from one terminal.

- Each `Sailing` leaves every day at `minute` (0 to 1439, minutes after midnight) plus a `delay` of 0 to 120 minutes. A delay can carry it past midnight.
- `now` is the current minute of the day. A sailing leaving exactly now is still included, with no wait.
- Leave out other terminals and cancelled sailings.
- Order by the wait until the actual departure, then by ID. Then keep the first `limit`. A limit of 0 gives an empty list.
- The list and the sailings passed in are never changed.

Run the tests with `python3 -m unittest`.
