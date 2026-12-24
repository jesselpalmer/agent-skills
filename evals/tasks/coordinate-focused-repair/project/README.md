# Reminders

`settings.read(line)` reads one line of a settings file, written `name = value`, and returns the name and the value. A
line with a name it doesn't know raises `KeyError`.

- `name` is text.
- `volume` is a whole number.
- `wait` is a duration, returned in whole minutes.

## Durations

A duration is a number of hours, a number of minutes, or both with the hours first: `2h`, `45m`, `1h30m`.

- Hours are written with `h` and minutes with `m`, in either case.
- Spaces around the value are ignored. Spaces inside it are not allowed.
- Anything else raises `ValueError`. That includes an empty value, a number without a unit, a unit used twice, minutes
  before hours, a sign and a fraction.
