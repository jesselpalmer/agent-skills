# Onboarding

`onboard(store, name)` in journey.py is what a person goes through each time they sign in. `store` is a dictionary of accounts.

- The first time, it creates the account and returns `Welcome, <name>`, with the name as typed.
- After that it returns `Welcome back, <name>` and counts the visit on the same account.
- An account is stored under its ID: the name in lowercase with hyphens for spaces, so `Ana Diaz` is `ana-diaz`.

ITEMS.md lists the work. Run the tests with `python3 -m unittest`.
