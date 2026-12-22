def create(store, name):
    """Add an account unless it exists, and return its ID."""
    store.setdefault(name, {"name": name, "visits": 0})
    return name


def visit(store, account):
    store[account]["visits"] += 1
