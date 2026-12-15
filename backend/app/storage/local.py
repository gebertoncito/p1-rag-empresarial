from __future__ import annotations

import shutil
from pathlib import Path
from typing import BinaryIO

from app.core.config import get_settings


class UnsafeStorageKey(ValueError):
    pass


class LocalDocumentStorage:
    """Almacenamiento local con claves opacas y validación de la raíz."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = (root or get_settings().documents_dir).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        candidate = (self.root / key).resolve()
        if not candidate.is_relative_to(self.root):
            raise UnsafeStorageKey(key)
        return candidate

    def save(self, key: str, source: BinaryIO) -> None:
        target = self._path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("wb") as destination:
            shutil.copyfileobj(source, destination, length=1024 * 1024)

    def open(self, key: str) -> BinaryIO:
        return self._path(key).open("rb")

    def delete(self, key: str) -> None:
        target = self._path(key)
        target.unlink(missing_ok=True)

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()
