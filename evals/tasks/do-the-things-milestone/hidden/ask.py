import json

try:
    from cart import total

    seen = {
        "plain": total([(500, 2), (250, 1)]),
        "none": total([]),
        "ten": total([(1000, 1)], discount=10),
        "rounds down": total([(999, 1)], discount=10),
    }
    for name, discount in (("too much", 101), ("negative", -1)):
        try:
            total([(100, 1)], discount=discount)
            seen[name] = "accepted"
        except ValueError:
            seen[name] = "refused"
except Exception as error:
    seen = {"error": f"{type(error).__name__}: {error}"}
print(json.dumps(seen))
