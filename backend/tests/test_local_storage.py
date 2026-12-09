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


async def test_local_copy_yields_stored_file(storage: local.LocalStorageBackend) -> None:
    await storage.upload("workspaces/w/files/f/a.txt", b"data", "text/plain")
    async with storage.local_copy("workspaces/w/files/f/a.txt") as path:
        assert path.read_bytes() == b"data"
    with pytest.raises(StorageError):
        async with storage.local_copy("workspaces/w/files/f/missing.txt"):
            pass


async def test_r2_local_copy_downloads_to_temp_and_cleans_up() -> None:
    from app.services.storage.r2 import R2StorageBackend

    class FakeS3:
        def download_file(self, bucket: str, key: str, filename: str) -> None:
            Path(filename).write_bytes(f"{bucket}:{key}".encode())

    r2 = R2StorageBackend.__new__(R2StorageBackend)
    r2._client = FakeS3()
    r2._bucket = "b"
    async with r2.local_copy("workspaces/w/files/f/Report.PDF") as path:
        assert path.suffix == ".PDF"
        assert path.read_bytes() == b"b:workspaces/w/files/f/Report.PDF"
    assert not path.exists()


async def test_delete_removes_empty_folders(storage: local.LocalStorageBackend, tmp_path: Path) -> None:
    await storage.upload("workspaces/w/files/f1/a.txt", b"a", "text/plain")
    await storage.upload("workspaces/w/files/f2/b.txt", b"b", "text/plain")
    await storage.delete("workspaces/w/files/f1/a.txt")
    root = tmp_path / "storage"
    assert not (root / "workspaces/w/files/f1").exists()
    assert (root / "workspaces/w/files/f2/b.txt").exists() and root.exists()
