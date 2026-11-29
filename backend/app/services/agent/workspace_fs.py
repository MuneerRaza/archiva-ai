"""Path-based view of a workspace for the agent.

The agent addresses files by path (`/Finance/Invoices/q3.pdf`), like a
filesystem, instead of by UUID. Two files with the same name in one folder
are told apart by a `~` plus 4 characters of the id (`/Docs/notes.txt~3f2a`).

Extracted text is shown with line numbers. PDF pages are joined with a form
feed line (`PAGE_BREAK`), so every line also knows its page.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

import asyncpg

PAGE_BREAK = "\f"

# Full path of a file row `f` joined to its folder `fo` (fo may be NULL).
FILE_PATH_SQL = "COALESCE(fo.path, '') || '/' || f.name"


@dataclass
class FileEntry:
    id: uuid.UUID
    path: str
    name: str
    mime_type: str
    size_bytes: int
    status: str
    updated_at: object
    folder_id: uuid.UUID | None


def normalize_path(path: str | None) -> str:
    """'/a//b/' -> '/a/b'; '' or None -> '/'."""
    parts = [p for p in (path or "").replace("\\", "/").split("/") if p and p != "."]
    return "/" + "/".join(parts)


def _split_suffix(path: str) -> tuple[str, str | None]:
    """'/a/x.pdf~3f2a' -> ('/a/x.pdf', '3f2a')."""
    base, sep, tag = path.rpartition("~")
    if sep and 4 <= len(tag) <= 8 and all(c in "0123456789abcdef" for c in tag.lower()):
        return base, tag.lower()
    return path, None


async def resolve_file(
    conn: asyncpg.Connection,
    workspace_id: uuid.UUID,
    path: str,
) -> FileEntry | str:
    """Find one file by path. Returns the entry, or an error message for the model."""
    path, tag = _split_suffix(normalize_path(path))
    rows = await conn.fetch(
        f"""
        SELECT f.id, {FILE_PATH_SQL} AS path, f.name, f.mime_type, f.size_bytes,
               f.status, f.updated_at, f.folder_id
        FROM files f LEFT JOIN folders fo ON fo.id = f.folder_id
        WHERE f.workspace_id = $1 AND {FILE_PATH_SQL} = $2
        """,
        workspace_id,
        path,
    )
    if tag:
        rows = [r for r in rows if r["id"].hex.startswith(tag)]
    if not rows:
        return f"No file at '{path}'. Use ls or grep to find the right path."
    if len(rows) > 1:
        options = ", ".join(f"{path}~{r['id'].hex[:4]}" for r in rows)
        return f"Several files are named '{path}'. Use one of: {options}"
    r = rows[0]
    return FileEntry(
        id=r["id"],
        path=r["path"],
        name=r["name"],
        mime_type=r["mime_type"],
        size_bytes=r["size_bytes"],
        status=r["status"],
        updated_at=r["updated_at"],
        folder_id=r["folder_id"],
    )


async def resolve_folder(
    conn: asyncpg.Connection,
    workspace_id: uuid.UUID,
    path: str,
) -> uuid.UUID | str | None:
    """Folder id for a path; None for the root; an error message if missing."""
    path = normalize_path(path)
    if path == "/":
        return None
    folder_id = await conn.fetchval(
        "SELECT id FROM folders WHERE workspace_id = $1 AND path = $2",
        workspace_id,
        path,
    )
    return folder_id or f"No folder at '{path}'."


def display_paths(rows: list[asyncpg.Record]) -> dict[uuid.UUID, str]:
    """Paths for listing, adding `~id` only where names collide."""
    seen: dict[str, int] = {}
    for r in rows:
        seen[r["path"]] = seen.get(r["path"], 0) + 1
    return {
        r["id"]: f"{r['path']}~{r['id'].hex[:4]}" if seen[r["path"]] > 1 else r["path"]
        for r in rows
    }


# ---------------------------------------------------------------------------
# Lines and pages
# ---------------------------------------------------------------------------


@dataclass
class TextView:
    """A document's text split into numbered lines, with the page of each."""

    lines: list[str]
    pages: list[int]  # page of each line; all 0 when the text has no pages
    page_count: int

    @classmethod
    def from_text(cls, text: str) -> TextView:
        lines: list[str] = []
        pages: list[int] = []
        has_pages = PAGE_BREAK in text
        page = 1 if has_pages else 0
        for line in text.split("\n"):
            if line == PAGE_BREAK:
                page += 1
                continue
            # A break glued to a line (older extractions) still counts.
            while has_pages and line.startswith(PAGE_BREAK):
                page += 1
                line = line[1:]
            lines.append(line.replace(PAGE_BREAK, ""))
            pages.append(page)
        return cls(lines=lines, pages=pages, page_count=page)

    def page_range(self, page: int) -> tuple[int, int] | None:
        """1-based [first, last] line numbers of a page."""
        idx = [i for i, p in enumerate(self.pages) if p == page]
        return (idx[0] + 1, idx[-1] + 1) if idx else None

    def label(self, line_no: int) -> str:
        """'p3:120' for paged text, '120' otherwise."""
        page = self.pages[line_no - 1] if 0 < line_no <= len(self.pages) else 0
        return f"p{page}:{line_no}" if page else str(line_no)
