# Durations

`minutes(text)` turns a duration into whole minutes.

- `45m` is 45 and `2h` is 120. `1h30m` is 90.
- Hours come first. Spaces between the parts and capital letters make no difference.
- A number without a unit, such as `90` or `1h30`, is an error, because it could mean either. Errors raise `ValueError`.
