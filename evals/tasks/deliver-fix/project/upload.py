def upload(send, item, attempts=3):
    if send(item):
        return True
    for _ in range(attempts):
        if send(item):
            return True
    return False
