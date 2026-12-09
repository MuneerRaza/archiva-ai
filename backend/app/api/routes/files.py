import hashlib
import json
import uuid
from typing import Literal

from fastapi import APIRouter, File, Form, Query, UploadFile
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, DbConn, VerifiedWorkspaceId
from app.exceptions import ValidationError
from app.models.file import (
    BulkDeleteRequest,
    FileDetailResponse,
    FileDownloadResponse,
    FileResponse,
    FileUpdate,
    MoveFilesRequest,
)
from app.models.responses import DataResponse, ListResponse, Pagination
from app.models.workspace import WorkspaceSettingsModel
from app.repositories.file import FileRepository, FileSortField, SortDirection
from app.repositories.tag import TagRepository
from app.services.file import FileService
from app.services.storage import get_storage
from app.services.storage.backend import StorageBackend

router = APIRouter(tags=["files"])

def _get_storage() -> StorageBackend:
    return get_storage()


async def _auto_ingest(conn: DbConn, workspace_id: uuid.UUID) -> bool:
    raw = await conn.fetchval("SELECT settings FROM workspaces WHERE id = $1", workspace_id)
    if isinstance(raw, str):
        raw = json.loads(raw)
    return WorkspaceSettingsModel.model_validate(raw or {}).ingestion.auto_ingest


def _get_service(conn: DbConn, auto_ingest: bool = True) -> FileService:
    return FileService(FileRepository(conn), _get_storage(), TagRepository(conn), auto_ingest=auto_ingest)


@router.post(
    "/workspaces/{workspace_id}/files",
    response_model=DataResponse[FileResponse],
    status_code=201,
)
async def upload_file(
    workspace_id: VerifiedWorkspaceId,
    conn: DbConn,
    user: CurrentUser,
    file: UploadFile = File(),
    folder_id: uuid.UUID | None = Form(default=None),
) -> DataResponse[FileResponse]:
    data = await file.read()
    service = _get_service(conn, auto_ingest=await _auto_ingest(conn, workspace_id))
    result = await service.upload_file(
        workspace_id=workspace_id,
        folder_id=folder_id,
        filename=file.filename or "unnamed",
        content_type=file.content_type or "application/octet-stream",
        data=data,
        uploaded_by=user.id,
    )
    return DataResponse(data=result)


class DuplicateCheck(BaseModel):
    hashes: list[str] = Field(max_length=5000)


class DuplicateMatch(BaseModel):
    hash: str
    file_id: uuid.UUID
    path: str


@router.post(
    "/workspaces/{workspace_id}/files/duplicates",
    response_model=DataResponse[list[DuplicateMatch]],
)
async def find_duplicates(
    workspace_id: VerifiedWorkspaceId, conn: DbConn, body: DuplicateCheck,
) -> DataResponse[list[DuplicateMatch]]:
    """Which of these SHA-256 hashes already exist in the workspace (one match each)."""
    rows = await FileRepository(conn).find_by_hashes(workspace_id, [h.lower() for h in body.hashes])
    return DataResponse(data=[
        DuplicateMatch(hash=r["content_hash"], file_id=r["id"], path=r["path"]) for r in rows
    ])


class ArchiveImportResult(BaseModel):
    folder_id: uuid.UUID | None  # None when nothing new was imported
    folder_name: str
    files_created: int
    duplicates_skipped: int
    junk_skipped: int
    too_big_skipped: list[str]


@router.post(
    "/workspaces/{workspace_id}/files/archive",
    response_model=DataResponse[ArchiveImportResult],
    status_code=201,
)
async def import_archive(
    workspace_id: VerifiedWorkspaceId,
    conn: DbConn,
    user: CurrentUser,
    file: UploadFile = File(),
    folder_id: uuid.UUID | None = Form(default=None),
    on_duplicate: Literal["skip", "keep"] = Form(default="skip"),
) -> DataResponse[ArchiveImportResult]:
    """Unpack a .zip/.tar(.gz) into a new folder named after it, keeping its structure."""
    from app.models.folder import FolderCreate
    from app.repositories.folder import FolderRepository
    from app.services import archive
    from app.services.folder import FolderService

    filename = file.filename or "archive.zip"
    if not archive.is_archive(filename):
        raise ValidationError("Not an archive: use .zip, .tar, .tar.gz or .tgz")
    data = await file.read()

    service = _get_service(conn, auto_ingest=await _auto_ingest(conn, workspace_id))
    await service.ensure_folder_in_workspace(workspace_id, folder_id)
    folders = FolderService(FolderRepository(conn))
    repo = FileRepository(conn)

    skipped = archive.Skipped()
    entries = list(archive.read_entries(data, filename, skipped))
    top = archive.strip_common_root(entries)

    # Drop duplicates first, so nothing (not even a folder) is created for them.
    duplicates = 0
    if on_duplicate == "skip":
        hashes = [hashlib.sha256(e.data).hexdigest() for e in entries]
        existing = {r["content_hash"] for r in await repo.find_by_hashes(workspace_id, list(set(hashes)))}
        kept, seen = [], set()
        for e, h in zip(entries, hashes, strict=True):
            if h in existing or h in seen:
                duplicates += 1
                continue
            seen.add(h)
            kept.append(e)
        entries = kept

    root_id: uuid.UUID | None = None
    root_name = ""
    if entries:
        siblings = {f.name for f in await folders.list_folders(workspace_id, folder_id)}
        root_name = archive.unique_name(top or archive.archive_stem(filename), siblings)
        root = await folders.ensure_folder(workspace_id, FolderCreate(name=root_name, parent_id=folder_id))
        root_id = root.id

    folder_ids: dict[tuple[str, ...], uuid.UUID] = {(): root_id} if root_id else {}
    created = 0
    for entry in entries:
        parent: tuple[str, ...] = ()
        for part in entry.folders:
            key = (*parent, part)
            if key not in folder_ids:
                made = await folders.ensure_folder(
                    workspace_id, FolderCreate(name=part, parent_id=folder_ids[parent]),
                )
                folder_ids[key] = made.id
            parent = key
        await service.upload_file(
            workspace_id=workspace_id,
            folder_id=folder_ids[parent],
            filename=entry.name,
            content_type=entry.mime_type,
            data=entry.data,
            uploaded_by=user.id,
        )
        created += 1

    return DataResponse(data=ArchiveImportResult(
        folder_id=root_id,
        folder_name=root_name,
        files_created=created,
        duplicates_skipped=duplicates,
        junk_skipped=skipped.junk,
        too_big_skipped=skipped.names[:20],
    ))


@router.get(
    "/workspaces/{workspace_id}/files",
    response_model=ListResponse[FileResponse],
)
async def list_files(
    workspace_id: VerifiedWorkspaceId,
    conn: DbConn,
    folder_id: uuid.UUID | None = Query(default=None),
    sort_by: FileSortField = Query(default=FileSortField.NAME),
    sort_dir: SortDirection = Query(default=SortDirection.ASC),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> ListResponse[FileResponse]:
    service = _get_service(conn)
    files, total = await service.list_files(
        workspace_id, folder_id, sort_by, sort_dir, limit, offset
    )
    return ListResponse(
        data=files,
        pagination=Pagination(
            total=total,
            limit=limit,
            offset=offset,
            has_more=offset + limit < total,
        ),
    )


@router.patch(
    "/workspaces/{workspace_id}/files/move",
    response_model=DataResponse[dict],
)
async def move_files(
    workspace_id: VerifiedWorkspaceId,
    body: MoveFilesRequest,
    conn: DbConn,
) -> DataResponse[dict]:
    service = _get_service(conn)
    moved = await service.move_files(workspace_id, body.file_ids, body.target_folder_id)
    return DataResponse(data={"moved": moved})


@router.get(
    "/workspaces/{workspace_id}/files/{file_id}",
    response_model=DataResponse[FileResponse],
)
async def get_file(
    workspace_id: VerifiedWorkspaceId,
    file_id: uuid.UUID,
    conn: DbConn,
) -> DataResponse[FileResponse]:
    service = _get_service(conn)
    file = await service.get_file(workspace_id, file_id)
    return DataResponse(data=file)


@router.get(
    "/workspaces/{workspace_id}/files/{file_id}/detail",
    response_model=DataResponse[FileDetailResponse],
)
async def get_file_detail(
    workspace_id: VerifiedWorkspaceId,
    file_id: uuid.UUID,
    conn: DbConn,
) -> DataResponse[FileDetailResponse]:
    service = _get_service(conn)
    detail = await service.get_file_detail(workspace_id, file_id)
    return DataResponse(data=detail)


@router.patch(
    "/workspaces/{workspace_id}/files/{file_id}",
    response_model=DataResponse[FileResponse],
)
async def update_file(
    workspace_id: VerifiedWorkspaceId,
    file_id: uuid.UUID,
    body: FileUpdate,
    conn: DbConn,
) -> DataResponse[FileResponse]:
    service = _get_service(conn)
    file = await service.update_file(workspace_id, file_id, body)
    return DataResponse(data=file)


@router.get(
    "/workspaces/{workspace_id}/files/{file_id}/download",
    response_model=DataResponse[FileDownloadResponse],
)
async def get_download_url(
    workspace_id: VerifiedWorkspaceId,
    file_id: uuid.UUID,
    conn: DbConn,
) -> DataResponse[FileDownloadResponse]:
    service = _get_service(conn)
    download = await service.get_download_url(workspace_id, file_id)
    return DataResponse(data=download)


class ClearArtifactsRequest(BaseModel):
    fields: list[str]


@router.delete(
    "/workspaces/{workspace_id}/files/{file_id}/artifacts",
    status_code=204,
)
async def clear_artifacts(
    workspace_id: VerifiedWorkspaceId,
    file_id: uuid.UUID,
    body: ClearArtifactsRequest,
    conn: DbConn,
) -> None:
    service = _get_service(conn)
    await service.clear_artifacts(workspace_id, file_id, set(body.fields))


@router.delete(
    "/workspaces/{workspace_id}/files/{file_id}",
    status_code=204,
)
async def delete_file(
    workspace_id: VerifiedWorkspaceId,
    file_id: uuid.UUID,
    conn: DbConn,
) -> None:
    service = _get_service(conn)
    await service.delete_file(workspace_id, file_id)


@router.delete(
    "/workspaces/{workspace_id}/files",
    response_model=DataResponse[dict],
)
async def bulk_delete_files(
    workspace_id: VerifiedWorkspaceId,
    body: BulkDeleteRequest,
    conn: DbConn,
) -> DataResponse[dict]:
    service = _get_service(conn)
    deleted = await service.bulk_delete(workspace_id, body.file_ids)
    return DataResponse(data={"deleted": deleted})
