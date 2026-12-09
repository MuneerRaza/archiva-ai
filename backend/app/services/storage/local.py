import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote

import aiofiles

from app.config import settings
from app.exceptions import StorageError
from app.logging import get_logger
from app.services.storage.backend import StorageBackend
from app.services.storage.signing import make_query

logger = get_logger(__name__)

STORAGE_DIR = Path(settings.app.local_storage_path)


def _prune_empty_dirs(folder: Path, root: Path) -> None:
    """Remove now-empty parent folders of a deleted file, up to (not including) root."""
    while folder != root and folder.is_relative_to(root):
        try:
            folder.rmdir()  # only succeeds when empty
        except OSError:
            return
        folder = folder.parent


class LocalStorageBackend(StorageBackend):
    """Local filesystem storage backend for development."""

    def __init__(self) -> None:
        STORAGE_DIR.mkdir(parents=True, exist_ok=True)
        logger.info("local_storage_initialized", path=str(STORAGE_DIR))

    def _full_path(self, key: str) -> Path:
        return self.resolve_key(key)

    @staticmethod
    def resolve_key(key: str) -> Path:
        """Resolve a storage key to a path, refusing anything outside STORAGE_DIR."""
        root = STORAGE_DIR.resolve()
        path = (root / key).resolve()
        if not path.is_relative_to(root) or path == root:
            raise StorageError(f"Invalid storage key: {key}")
        return path

    async def upload(self, key: str, data: bytes, content_type: str) -> None:
        try:
            path = self._full_path(key)
            path.parent.mkdir(parents=True, exist_ok=True)
            async with aiofiles.open(path, "wb") as f:
                await f.write(data)
        except Exception as e:
            logger.exception("local_upload_failed", key=key)
            raise StorageError(f"Failed to upload file locally: {e}") from e

    async def generate_download_url(self, key: str, expires_in: int = 3600) -> str:
        path = self._full_path(key)
        if not await asyncio.to_thread(path.exists):
            raise StorageError(f"File not found: {key}")
        # Relative API path with an expiring signature; the storage route
        # checks it before serving the file.
        return f"/api/storage/local/{quote(key)}?{make_query(key, expires_in)}"

    @asynccontextmanager
    async def local_copy(self, key: str) -> AsyncIterator[Path]:
        path = self._full_path(key)
        if not await asyncio.to_thread(path.is_file):
            raise StorageError(f"File not found: {key}")
        yield path

    async def delete(self, key: str) -> None:
        try:
            path = self._full_path(key)
            if await asyncio.to_thread(path.exists):
                await asyncio.to_thread(path.unlink)
            await asyncio.to_thread(_prune_empty_dirs, path.parent, STORAGE_DIR.resolve())
        except Exception as e:
            logger.exception("local_delete_failed", key=key)
            raise StorageError(f"Failed to delete file locally: {e}") from e

    async def delete_many(self, keys: list[str]) -> None:
        for key in keys:
            await self.delete(key)
