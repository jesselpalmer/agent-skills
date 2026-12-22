import json

from journey import onboard

store, seen = {}, {}
try:
    seen["first"] = onboard(store, "Ana Diaz")
    seen["ids"] = sorted(store)
    seen["second"] = onboard(store, "Ana Diaz")
    seen["other"] = onboard(store, "Ben")
    seen["visits"] = store.get("ana-diaz", {}).get("visits")
except Exception as error:
    seen["error"] = f"{type(error).__name__}: {error}"
print(json.dumps(seen))
