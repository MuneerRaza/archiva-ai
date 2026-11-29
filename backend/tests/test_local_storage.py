from pathlib import Path

import pytest

from app.exceptions import StorageError
from app.services.storage import local


@pytest.fixture
def storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> local.LocalStorageBackend:
    monkeypatch.setattr(local, "STORAGE_DIR", tmp_path / "storage")
    return local.LocalStorageBackend()


async def test_upload_inside_root(storage: local.LocalStorageBackend, tmp_path: Path) -> None:
    await storage.upload("workspaces/w/files/f/a.txt", b"hi", "text/plain")
    assert (tmp_path / "storage/workspaces/w/files/f/a.txt").read_bytes() == b"hi"


@pytest.mark.parametrize(
    "key",
    ["../outside.txt", "workspaces/../../outside.txt", "/tmp/abs.txt", "", "."],
)
async def test_traversal_rejected(
    storage: local.LocalStorageBackend, tmp_path: Path, key: str
) -> None:
    with pytest.raises(StorageError):
        await storage.upload(key, b"x", "text/plain")
    assert not (tmp_path / "outside.txt").exists()


async def test_delete_traversal_rejected(storage: local.LocalStorageBackend, tmp_path: Path) -> None:
    victim = tmp_path / "victim.txt"
    victim.write_text("keep me")
    with pytest.raises(StorageError):
        await storage.delete("../victim.txt")
    assert victim.exists()
