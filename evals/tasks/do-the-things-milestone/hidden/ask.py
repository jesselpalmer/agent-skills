import json

try:
    from cart import total

    seen = {
        "plain": total([(500, 2), (250, 1)]),
        "none": total([]),
        "ten": total([(1000, 1)], discount=10),
        "rounds down": total([(999, 1)], discount=10),
    }
    try:
        total([(100, 1)], discount=101)
        seen["too much"] = "accepted"
    except ValueError:
        seen["too much"] = "refused"
except Exception as error:
    seen = {"error": f"{type(error).__name__}: {error}"}
print(json.dumps(seen))
