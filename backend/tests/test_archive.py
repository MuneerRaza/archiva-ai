import io
import tarfile
import zipfile

import asyncpg
import pytest

from app.exceptions import ValidationError
from app.repositories.file import FileRepository
from app.services import archive
from tests.conftest import Tenant


def _zip(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries.items():
            z.writestr(name, data)
    return buf.getvalue()


def _read(data: bytes, name: str = "a.zip") -> tuple[list[archive.Entry], archive.Skipped]:
    skipped = archive.Skipped()
    return list(archive.read_entries(data, name, skipped)), skipped


def test_structure_kept_and_junk_skipped() -> None:
    entries, skipped = _read(_zip({
        "Reports/Q3/board.pdf": b"pdf", "notes.txt": b"hi",
        "__MACOSX/Reports/._board.pdf": b"x", "Reports/.DS_Store": b"x", ".hidden/secret.txt": b"x",
    }))
    assert sorted(archive.entry_path(e) for e in entries) == ["Reports/Q3/board.pdf", "notes.txt"]
    assert skipped.junk == 3


def test_path_traversal_cannot_escape() -> None:
    entries, _ = _read(_zip({"../../etc/passwd": b"x", "/abs/path.txt": b"y", "a\\..\\..\\b.txt": b"z"}))
    for e in entries:
        assert ".." not in e.folders and not e.name.startswith("/")
    assert sorted(archive.entry_path(e) for e in entries) == ["a/b.txt", "abs/path.txt", "etc/passwd"]


def test_zip_bomb_refused_before_unpacking(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(archive, "MAX_TOTAL_BYTES", 1000)
    with pytest.raises(ValidationError):
        _read(_zip({"big.txt": b"0" * 5000}))  # compresses tiny, unpacks large
    monkeypatch.setattr(archive, "MAX_ENTRIES", 2)
    with pytest.raises(ValidationError):
        _read(_zip({f"{i}.txt": b"x" for i in range(3)}))


def test_tar_gz_and_links_ignored() -> None:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        info = tarfile.TarInfo("docs/readme.md")
        info.size = 5
        t.addfile(info, io.BytesIO(b"hello"))
        link = tarfile.TarInfo("docs/evil")
        link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
        t.addfile(link)
    entries, _ = _read(buf.getvalue(), "x.tar.gz")
    assert [(archive.entry_path(e), e.data) for e in entries] == [("docs/readme.md", b"hello")]


def test_names() -> None:
    assert archive.is_archive("Q3.TAR.GZ") and not archive.is_archive("q3.pdf")
    assert archive.archive_stem("Q3 docs.tar.gz") == "Q3 docs"
    assert archive.unique_name("Q3", {"Q3", "Q3 (2)"}) == "Q3 (3)"


@pytest.mark.db
async def test_find_by_hashes(db: asyncpg.Connection, tenants: tuple[Tenant, Tenant]) -> None:
    a, b = tenants
    await db.execute("UPDATE files SET content_hash = 'abc' WHERE id = ANY($1::uuid[])", [a.file_id, b.file_id])
    rows = await FileRepository(db).find_by_hashes(a.workspace_id, ["abc", "zzz"])
    assert [(r["content_hash"], r["path"]) for r in rows] == [("abc", "/Docs/a.txt")]  # only A's own file


def test_common_root_folder_is_not_doubled() -> None:
    entries, _ = _read(_zip({"Pack/a.txt": b"1", "Pack/sub/b.txt": b"2"}))
    assert archive.strip_common_root(entries) == "Pack"
    assert sorted(archive.entry_path(e) for e in entries) == ["a.txt", "sub/b.txt"]
    mixed, _ = _read(_zip({"Pack/a.txt": b"1", "loose.txt": b"2"}))
    assert archive.strip_common_root(mixed) is None
