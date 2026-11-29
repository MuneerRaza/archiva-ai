"""One workspace must never read or change another workspace's data."""

import asyncpg
import pytest

from app.exceptions import NotFoundError
from app.models.file import FileUpdate
from app.repositories.agent import AgentRepository
from app.repositories.ai_model import AIModelRepository
from app.repositories.file import FileRepository
from app.repositories.folder import FolderRepository
from app.repositories.processing import ProcessingRepository
from app.repositories.tag import TagRepository
from app.services.file import FileService
from app.services.folder import FolderService
from tests.conftest import Tenant

pytestmark = pytest.mark.db


class _NoStorage:
    """Storage stub: records deletes, fails if anything is uploaded."""

    def __init__(self) -> None:
        self.deleted: list[str] = []

    async def upload(self, key: str, data: bytes, content_type: str) -> None:
        raise AssertionError("upload must not be reached")

    async def delete(self, key: str) -> None:
        self.deleted.append(key)

    async def delete_many(self, keys: list[str]) -> None:
        self.deleted.extend(keys)


async def test_tags_scoped(db: asyncpg.Connection, tenants: tuple[Tenant, Tenant]) -> None:
    a, b = tenants
    repo = TagRepository(db)

    # A can't read B's file tags
    assert await repo.get_file_tags(b.file_id, a.workspace_id) == []
    assert len(await repo.get_file_tags(a.file_id, a.workspace_id)) == 1

    # A can't tag B's file, or tag A's file with B's tag
    assert await repo.add_to_file(b.file_id, a.tag_id, a.workspace_id) is False
    assert await repo.add_to_file(a.file_id, b.tag_id, a.workspace_id) is False
    assert await repo.add_to_file(a.file_id, a.tag_id, a.workspace_id) is True

    # A can't untag B's file
    await repo.remove_from_file(b.file_id, b.tag_id, a.workspace_id)
    assert len(await repo.get_file_tags(b.file_id, b.workspace_id)) == 1


async def test_session_rename_scoped(db: asyncpg.Connection, tenants: tuple[Tenant, Tenant]) -> None:
    a, b = tenants
    repo = AgentRepository(db)
    assert await repo.update_session_title(b.session_id, a.workspace_id, "hacked") is None
    row = await repo.get_session(b.session_id, b.workspace_id)
    assert row["title"] == "orig"
    assert (await repo.update_session_title(a.session_id, a.workspace_id, "new"))["title"] == "new"


async def test_processing_status_scoped(db: asyncpg.Connection, tenants: tuple[Tenant, Tenant]) -> None:
    a, b = tenants
    repo = ProcessingRepository(db)
    assert await repo.get_job_by_file(b.file_id, a.workspace_id) is None
    assert await repo.get_job_by_file(a.file_id, a.workspace_id) is not None


async def test_models_scoped(db: asyncpg.Connection, tenants: tuple[Tenant, Tenant]) -> None:
    a, b = tenants
    repo = AIModelRepository(db)
    assert await repo.get_for_workspace(b.model_id, a.workspace_id) is None
    assert await repo.get_for_workspace(a.model_id, a.workspace_id) is not None
    assert await repo.get_for_file(b.model_id, a.file_id) is None
    assert await repo.get_for_file(a.model_id, a.file_id) is not None


async def test_file_cannot_use_foreign_folder(
    db: asyncpg.Connection, tenants: tuple[Tenant, Tenant]
) -> None:
    a, b = tenants
    service = FileService(FileRepository(db), _NoStorage(), auto_ingest=False)  # type: ignore[arg-type]

    with pytest.raises(NotFoundError):
        await service.upload_file(a.workspace_id, b.folder_id, "x.txt", "text/plain", b"x", str(a.user_id))
    with pytest.raises(NotFoundError):
        await service.update_file(a.workspace_id, a.file_id, FileUpdate(folder_id=b.folder_id))
    with pytest.raises(NotFoundError):
        await service.move_files(a.workspace_id, [a.file_id], b.folder_id)

    moved = await service.move_files(a.workspace_id, [a.file_id], None)
    assert moved == 1


async def test_folder_delete_only_touches_own_files(
    db: asyncpg.Connection, tenants: tuple[Tenant, Tenant]
) -> None:
    a, b = tenants
    # Simulate a stray cross-tenant reference: A's file pointing into B's folder.
    await db.execute("UPDATE files SET folder_id = $1 WHERE id = $2", b.folder_id, a.file_id)

    storage = _NoStorage()
    await FolderService(FolderRepository(db), storage).delete_folder(b.workspace_id, b.folder_id)  # type: ignore[arg-type]

    assert await db.fetchval("SELECT EXISTS(SELECT 1 FROM files WHERE id = $1)", a.file_id)
    assert not await db.fetchval("SELECT EXISTS(SELECT 1 FROM files WHERE id = $1)", b.file_id)
    assert storage.deleted == [f"workspaces/{b.workspace_id}/files/x/a.txt"]


async def test_folder_rename_leaves_similar_siblings(
    db: asyncpg.Connection, tenants: tuple[Tenant, Tenant]
) -> None:
    from app.models.folder import FolderCreate, FolderUpdate

    a, _ = tenants
    service = FolderService(FolderRepository(db))
    reports = await service.create_folder(a.workspace_id, FolderCreate(name="Reports"))
    await service.create_folder(a.workspace_id, FolderCreate(name="Q1", parent_id=reports.id))
    sibling = await service.create_folder(a.workspace_id, FolderCreate(name="Reports 2024"))
    await service.create_folder(a.workspace_id, FolderCreate(name="Q1", parent_id=sibling.id))
    pct = await service.create_folder(a.workspace_id, FolderCreate(name="R%"))
    await service.create_folder(a.workspace_id, FolderCreate(name="x", parent_id=pct.id))

    await service.rename_folder(a.workspace_id, reports.id, FolderUpdate(name="Old"))
    await service.rename_folder(a.workspace_id, pct.id, FolderUpdate(name="P"))

    paths = sorted(
        r["path"] for r in await db.fetch(
            "SELECT path FROM folders WHERE workspace_id = $1", a.workspace_id
        )
    )
    assert paths == ["/Docs", "/Old", "/Old/Q1", "/P", "/P/x", "/Reports 2024", "/Reports 2024/Q1"]


@pytest.mark.parametrize("bad", ["a/b", "a\\\\b", "..", "  ", "x\x00y"])
def test_folder_name_rejects_path_chars(bad: str) -> None:
    from pydantic import ValidationError as PydanticValidationError

    from app.models.folder import FolderCreate

    with pytest.raises(PydanticValidationError):
        FolderCreate(name=bad)
