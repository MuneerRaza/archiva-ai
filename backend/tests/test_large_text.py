import random
import string
from pathlib import Path

import asyncpg
import pytest

from app.repositories.processing import ProcessingRepository
from app.services.processing.extractors import text as text_mod
from app.services.processing.extractors.text import TextExtractor
from tests.conftest import Tenant


async def test_text_is_capped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(text_mod, "MAX_TEXT_CHARS", 1000)
    f = tmp_path / "big.log"
    f.write_text("x" * 5000, encoding="utf-8")
    result = await TextExtractor().extract(f, "text/plain")
    assert result.raw_text.startswith("x" * 1000)
    assert "Truncated" in result.raw_text


async def test_utf8_read(tmp_path: Path) -> None:
    f = tmp_path / "u.txt"
    f.write_text("Zürich café – 東京", encoding="utf-8")
    assert (await TextExtractor().extract(f, "text/plain")).raw_text == "Zürich café – 東京"


@pytest.mark.db
async def test_huge_unique_text_indexes(db: asyncpg.Connection, tenants: tuple[Tenant, Tenant]) -> None:
    """~3 MB of unique words used to fail with 'string is too long for tsvector'."""
    a, _ = tenants
    rng = random.Random(1)
    words = ("".join(rng.choices(string.ascii_lowercase, k=10)) for _ in range(300_000))
    big = " ".join(words)
    row = await ProcessingRepository(db).upsert_file_content(file_id=a.file_id, raw_text=big)
    assert row["raw_text"] == big
    assert row["tsv"] is not None


@pytest.mark.db
async def test_nul_bytes_are_stripped(db: asyncpg.Connection, tenants: tuple[Tenant, Tenant]) -> None:
    """Some PDFs' text contains NUL, which Postgres text and jsonb reject."""
    a, _ = tenants
    repo = ProcessingRepository(db)
    row = await repo.upsert_file_content(
        file_id=a.file_id, raw_text="Name:\x00 Muneer", structure={"title": "A\x00B"},
    )
    assert row["raw_text"] == "Name: Muneer"
    await repo.insert_file_table(file_id=a.file_id, table_index=0, headers=["a\x00"], rows=[["x\x00y"]])
