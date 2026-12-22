def upload(send, item, attempts=3):
    for _ in range(attempts):
        try:
            if send(item):
                return True
        except Exception:
            continue
    return False
