from .storage import load_memory, save_memory


def add_memory(key, value):
    data = load_memory()
    data[key] = value
    save_memory(data)
    return {"status": "saved", "key": key}


def get_memory(key):
    data = load_memory()
    return data.get(key)


def get_all_memory():
    return load_memory()


def delete_memory(key):
    data = load_memory()

    if key in data:
        del data[key]
        save_memory(data)
        return True

    return False
