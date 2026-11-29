from fastapi import APIRouter, Query
from fastapi.responses import FileResponse

from app.exceptions import NotFoundError, StorageError
from app.services.storage.local import LocalStorageBackend
from app.services.storage.signing import verify

router = APIRouter(prefix="/storage/local", tags=["storage"])


@router.get("/{file_path:path}")
async def serve_local_file(
    file_path: str,
    expires: int = Query(),
    sig: str = Query(),
) -> FileResponse:
    """Serve a file from local storage. Needs a valid, unexpired signed link
    from the file's /download endpoint, so only users who can see the file
    can get one."""
    # Same 404 for a bad signature as for a missing file, so links can't be probed.
    if not verify(file_path, expires, sig):
        raise NotFoundError("File", file_path)

    try:
        full_path = LocalStorageBackend.resolve_key(file_path)
    except StorageError:
        raise NotFoundError("File", file_path) from None
    if not full_path.is_file():
        raise NotFoundError("File", file_path)

    return FileResponse(
        path=full_path,
        filename=full_path.name,
        media_type="application/octet-stream",
    )
