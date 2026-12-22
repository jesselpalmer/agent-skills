"""A correct ledger that replays a list of charges instead of keeping running balances."""


class Ledger:
    def __init__(self, credits):
        self._opening = tuple(credits.items())
        self._journal = []

    def balance(self, rider):
        spent = sum(fare for who, _, fare, _ in self._journal if who == rider)
        return dict(self._opening)[rider] - spent

    def charge(self, rider, ride, fare):
        for who, what, paid, receipt in self._journal:
            if (who, what) == (rider, ride):
                if paid == fare:
                    return receipt
                raise ValueError(f"{ride} cost {paid}")
        left = self.balance(rider) - fare
        if left < 0:
            raise ValueError("balance too low")
        self._journal.append((rider, ride, fare, left))
        return left
