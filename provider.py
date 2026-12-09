"""Private on-disk override for the instance's xAI key."""

import os
import re
from tempfile import NamedTemporaryFile


class XAIKey:
    def __init__(self, path, fallback=""):
        self.path = path
        self.fallback = fallback

    def get(self):
        try:
            return self.path.read_text(encoding="ascii").strip()
        except FileNotFoundError:
            return self.fallback

    def put(self, value):
        value = value.strip()
        if value and not re.fullmatch(r"[a-zA-Z0-9._-]{16,512}", value):
            raise ValueError("Проверьте формат ключа xAI.")
        with NamedTemporaryFile(mode="w", encoding="ascii", dir=self.path.parent, delete=False) as file:
            path = file.name
            try:
                file.write(value)
                file.flush()
                os.fsync(file.fileno())
                os.replace(path, self.path)
            finally:
                if os.path.exists(path):
                    os.unlink(path)
