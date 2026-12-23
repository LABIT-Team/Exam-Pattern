def success(data):
    return {"ok": True, "data": data}


def error(message):
    return {"ok": False, "error": message}
