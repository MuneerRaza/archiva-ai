import uuid
from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field


def _validate_folder_name(name: str) -> str:
    """Folder paths are stored as `/a/b/c`, so a name can't contain a slash."""
    name = name.strip()
    if not name or name in {".", ".."}:
        raise ValueError("Folder name can't be empty, '.' or '..'")
    if "/" in name or "\\" in name:
        raise ValueError("Folder name can't contain '/' or '\\'")
    if any(not ch.isprintable() for ch in name):
        raise ValueError("Folder name can't contain control characters")
    return name


FolderName = Annotated[str, Field(min_length=1, max_length=255), AfterValidator(_validate_folder_name)]


class FolderCreate(BaseModel):
    name: FolderName
    parent_id: uuid.UUID | None = None


class FolderUpdate(BaseModel):
    name: FolderName


class FolderResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    parent_id: uuid.UUID | None
    name: str
    path: str
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_row(cls, row: object) -> "FolderResponse":
        from asyncpg import Record  # noqa: TC002 — runtime cast

        r: Record = row  # type: ignore[assignment]
        return cls(
            id=r["id"],
            workspace_id=r["workspace_id"],
            parent_id=r["parent_id"],
            name=r["name"],
            path=r["path"],
            created_at=r["created_at"],
            updated_at=r["updated_at"],
        )
