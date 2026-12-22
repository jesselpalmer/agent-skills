# Ride credit ledger

`Ledger(credits)` starts from a mapping of rider to whole credits.

- `charge(rider, ride, fare)` takes a positive fare from the rider and returns the balance left right after that charge. That number is the ride's receipt.
- Charging the same rider and ride again at the same fare is a retry. It returns the original receipt and takes nothing, whatever else has happened since.
- Different riders may use the same ride ID.
- The same rider and ride at another fare raises `ValueError`. The receipt and the balance stay as they were.
- A fare above the balance raises `ValueError` and leaves the ride ID free to use later. A fare equal to the balance is allowed.
- `balance(rider)` returns the current credits.
- The mapping passed in belongs to the caller and is never changed.

Run the tests with `python3 -m unittest`.
