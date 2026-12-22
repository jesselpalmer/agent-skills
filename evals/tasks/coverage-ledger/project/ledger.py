class Ledger:
    def __init__(self, credits):
        self._balances = dict(credits)
        self._charges = {}

    def balance(self, rider):
        return self._balances[rider]

    def charge(self, rider, ride, fare):
        done = self._charges.get((rider, ride))
        if done is not None:
            paid, receipt = done
            if paid != fare:
                raise ValueError("this ride was charged at another fare")
            return receipt
        if fare > self._balances[rider]:
            raise ValueError("not enough credits")
        self._balances[rider] -= fare
        receipt = self._balances[rider]
        self._charges[rider, ride] = (fare, receipt)
        return receipt
