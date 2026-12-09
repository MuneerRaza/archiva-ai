"""Import a .zip / .tar / .tar.gz / .tgz as a folder of files.

Safe by construction:
- entry paths are rebuilt from cleaned parts, so `../` or absolute paths
  can't escape the target folder
- only regular files are read (no links or devices)
- limits on entry count, per-file size and total unpacked size stop
  zip bombs before anything is decompressed
- system junk (__MACOSX, .DS_Store, Thumbs.db, hidden files) is skipped
"""

from __future__ import annotations

import io
import mimetypes
import tarfile
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from app.exceptions import ValidationError
from app.utils.filenames import sanitize_filename

ARCHIVE_SUFFIXES = (".zip", ".tar", ".tar.gz", ".tgz")
MAX_ARCHIVE_BYTES = 500 * 1024 * 1024
MAX_ENTRIES = 2000
MAX_TOTAL_BYTES = 2 * 1024 * 1024 * 1024
MAX_FILE_BYTES = 100 * 1024 * 1024
_JUNK = {".ds_store", "thumbs.db", "desktop.ini"}


def is_archive(filename: str) -> bool:
    return filename.lower().endswith(ARCHIVE_SUFFIXES)


def archive_stem(filename: str) -> str:
    name = filename
    for suffix in sorted(ARCHIVE_SUFFIXES, key=len, reverse=True):
        if name.lower().endswith(suffix):
            name = name[: -len(suffix)]
            break
    return sanitize_filename(name) or "archive"


@dataclass
class Entry:
    folders: list[str]  # folder names from the archive root down
    name: str
    data: bytes

    @property
    def mime_type(self) -> str:
        return mimetypes.guess_type(self.name)[0] or "application/octet-stream"


@dataclass
class Skipped:
    junk: int = 0
    too_big: int = 0
    names: list[str] = field(default_factory=list)


def _clean_parts(raw: str) -> list[str] | None:
    """Folder/file names from an entry path, or None if it should be skipped."""
    parts = [p for p in raw.replace("\\", "/").split("/") if p not in ("", ".", "..")]
    if not parts:
        return None
    if any(p.startswith(".") or p == "__MACOSX" for p in parts) or parts[-1].lower() in _JUNK:
        return None
    cleaned = [sanitize_filename(p) for p in parts]
    return cleaned if all(c != "unnamed" or p == "unnamed" for c, p in zip(cleaned, parts, strict=True)) else None


def read_entries(data: bytes, filename: str, skipped: Skipped) -> Iterator[Entry]:
    if len(data) > MAX_ARCHIVE_BYTES:
        raise ValidationError(f"Archive is over {MAX_ARCHIVE_BYTES // 1024 // 1024} MB")
    if filename.lower().endswith(".zip"):
        yield from _zip_entries(data, skipped)
    else:
        yield from _tar_entries(data, skipped)


def _check_totals(sizes: list[int]) -> None:
    if len(sizes) > MAX_ENTRIES:
        raise ValidationError(f"Archive has more than {MAX_ENTRIES} files")
    if sum(sizes) > MAX_TOTAL_BYTES:
        raise ValidationError("Archive unpacks to more than 2 GB")


def _zip_entries(data: bytes, skipped: Skipped) -> Iterator[Entry]:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ValidationError("Not a valid .zip file") from None
    with zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        _check_totals([i.file_size for i in infos])
        for info in infos:
            parts = _clean_parts(info.filename)
            if parts is None:
                skipped.junk += 1
                continue
            if info.file_size > MAX_FILE_BYTES:
                skipped.too_big += 1
                skipped.names.append(info.filename)
                continue
            with zf.open(info) as fh:
                # Don't trust the header: read at most the declared size + 1.
                content = fh.read(info.file_size + 1)
            if len(content) > info.file_size:
                raise ValidationError("Archive entry is larger than it claims; refusing it")
            yield Entry(folders=parts[:-1], name=parts[-1], data=content)


def _tar_entries(data: bytes, skipped: Skipped) -> Iterator[Entry]:
    try:
        tf = tarfile.open(fileobj=io.BytesIO(data), mode="r:*")
    except tarfile.TarError:
        raise ValidationError("Not a valid .tar archive") from None
    with tf:
        members = [m for m in tf.getmembers() if m.isfile()]
        _check_totals([m.size for m in members])
        for m in members:
            parts = _clean_parts(m.name)
            if parts is None:
                skipped.junk += 1
                continue
            if m.size > MAX_FILE_BYTES:
                skipped.too_big += 1
                skipped.names.append(m.name)
                continue
            fh = tf.extractfile(m)
            if fh is None:
                continue
            yield Entry(folders=parts[:-1], name=parts[-1], data=fh.read(m.size + 1)[: m.size])


def strip_common_root(entries: list[Entry]) -> str | None:
    """If every entry sits in one top folder (as when a folder is zipped), drop it
    from their paths and return its name, so we don't nest "X/X/..."."""
    tops = {e.folders[0] if e.folders else None for e in entries}
    if len(tops) != 1 or None in tops:
        return None
    for e in entries:
        e.folders = e.folders[1:]
    return tops.pop()


def unique_name(name: str, taken: set[str]) -> str:
    """'Q3 docs' -> 'Q3 docs (2)' if taken."""
    if name not in taken:
        return name
    stem, n = name, 2
    while f"{stem} ({n})" in taken:
        n += 1
    return f"{stem} ({n})"


def entry_path(entry: Entry) -> str:
    return str(PurePosixPath(*entry.folders, entry.name))
