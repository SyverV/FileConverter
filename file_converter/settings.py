"""The few choices the window remembers, in %LOCALAPPDATA%\\FileConverter\\settings.json."""
import json
import os

from . import APP_ID


def path():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, APP_ID, "settings.json")


def load(file=None):
    try:
        with open(file or path(), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(values, file=None):
    file = file or path()
    try:
        os.makedirs(os.path.dirname(file), exist_ok=True)
        tmp = file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(values, f, indent=2)
        os.replace(tmp, file)
    except OSError:
        pass
