from app.config import StorageBackendType, settings
from app.services.storage.backend import StorageBackend

_storage: StorageBackend | None = None


def get_storage() -> StorageBackend:
    """The configured storage backend (one shared instance)."""
    global _storage
    if _storage is None:
        if settings.app.storage_backend == StorageBackendType.R2:
            from app.services.storage.r2 import R2StorageBackend
            _storage = R2StorageBackend()
        else:
            from app.services.storage.local import LocalStorageBackend
            _storage = LocalStorageBackend()
    return _storage
