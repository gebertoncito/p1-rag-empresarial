from __future__ import annotations

from io import BytesIO

import pytest

from app.storage.local import LocalDocumentStorage, UnsafeStorageKey


def test_local_storage_roundtrip(tmp_path) -> None:
    storage = LocalDocumentStorage(root=tmp_path)
    key = "documents/123/archivo.txt"

    storage.save(key, BytesIO(b"contenido de prueba"))

    assert storage.exists(key)
    with storage.open(key) as handle:
        assert handle.read() == b"contenido de prueba"

    storage.delete(key)
    assert not storage.exists(key)


def test_local_storage_rejects_path_traversal(tmp_path) -> None:
    storage = LocalDocumentStorage(root=tmp_path)

    with pytest.raises(UnsafeStorageKey):
        storage.save("../fuera.txt", BytesIO(b"x"))


def test_local_storage_delete_is_idempotent(tmp_path) -> None:
    storage = LocalDocumentStorage(root=tmp_path)
    storage.delete("documents/no-existe.txt")
    assert not storage.exists("documents/no-existe.txt")
