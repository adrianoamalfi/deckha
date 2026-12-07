"""The codes of alarm panels, kept apart from the keys file.

A code is a secret: it never enters `keys.yaml`, the backup, the log or the diagnostics report.
It lives in a file of its own beside the keys, readable by its owner only, and the editor can set
or clear it but never read it back.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path

FILE_NAME = "alarm-codes.json"
MAX_LENGTH = 32
_PANEL = re.compile(r"alarm_control_panel\.[a-z0-9_]+")


class CodeStoreError(OSError):
    """The existing codes cannot be read safely."""


def _valid(code: object) -> bool:
    return (
        isinstance(code, str)
        and 0 < len(code) <= MAX_LENGTH
        and code.isprintable()
        and code == code.strip()
    )


class AlarmCodes:
    def __init__(self, directory: Path | str) -> None:
        self.path = Path(directory) / FILE_NAME

    def read(self) -> dict[str, str]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            raise CodeStoreError("The alarm code file cannot be read") from None
        if not isinstance(data, dict) or any(
            not _PANEL.fullmatch(entity) or not _valid(code) for entity, code in data.items()
        ):
            raise CodeStoreError("The alarm code file is invalid")
        return data

    def get(self, entity_id: str) -> str | None:
        return self.read().get(entity_id)

    def has(self, entity_id: str) -> bool:
        return entity_id in self.read()

    def set(self, entity_id: str, code: str) -> None:
        if not _PANEL.fullmatch(entity_id):
            raise ValueError("Choose an alarm panel")
        if not _valid(code):
            raise ValueError("The code must be 1 to 32 characters, without spaces at the ends")
        data = self.read()
        data[entity_id] = code
        self._write(data)

    def clear(self, entity_id: str) -> None:
        data = self.read()
        if data.pop(entity_id, None) is not None:
            self._write(data)

    def _write(self, data: dict[str, str]) -> None:
        handle, name = tempfile.mkstemp(prefix=".codes-", dir=self.path.parent)
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as file:
                json.dump(data, file)
                file.flush()
                os.fsync(file.fileno())
            os.replace(name, self.path)
            directory = os.open(self.path.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        except BaseException:
            Path(name).unlink(missing_ok=True)
            raise
