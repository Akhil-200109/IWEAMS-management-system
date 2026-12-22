"""Reads settings from the .env file next to manage.py. Real environment variables win."""
import os


def load(path):
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(key.strip(), value)


def text(name, default=""):
    return os.environ.get(name, default).strip()


def flag(name, default=False):
    value = text(name)
    return value.lower() in {"1", "true", "yes", "on"} if value else default


def items(name):
    return [part.strip() for part in text(name).split(",") if part.strip()]
