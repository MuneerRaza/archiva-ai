"""The agent's tools against a real (rolled back) database."""

import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import asyncpg
import pytest

from app.services.agent import tools as T
from app.services.agent.tools import AgentDeps
from app.services.agent.workspace_fs import TextView
from tests.conftest import Tenant

pytestmark = pytest.mark.db

PDF_TEXT = "\n\f\n".join(
    [
        "Q3 Board Pack\nRevenue grew 12% to $4.2M.",
        "Costs\nLease renewal at Halden: 68,500 USD.\nNorthwind invoice INV-881 total 42,000 USD.",
        "Outlook\nWe expect income of $5M in Q4.",
    ]
)


class _Pool:
    """Hands the test's transaction connection to tools that `acquire()` one."""

    def __init__(self, conn: asyncpg.Connection) -> None:
        self.conn = conn

    @asynccontextmanager
    async def acquire(self) -> Any:
        yield self.conn


async def _add_file(
    db: asyncpg.Connection,
    t: Tenant,
    name: str,
    mime: str,
    text: str,
    folder_id: Any = None,
    tables: list[dict] | None = None,
    structure: dict | None = None,
) -> Any:
    fid = await db.fetchval(
        """INSERT INTO files (workspace_id, folder_id, name, original_name, mime_type, size_bytes,
                              storage_key, uploaded_by, status)
           VALUES ($1, $2, $3, $3, $4, 1000, 'k', $5, 'ready') RETURNING id""",
        t.workspace_id,
        folder_id,
        name,
        mime,
        t.user_id,
    )
    await db.execute(
        "INSERT INTO file_contents (file_id, raw_text, page_count, structure) VALUES ($1, $2, $3, $4::jsonb)",
        fid,
        text,
        text.count("\f") + 1 if "\f" in text else None,
        json.dumps(structure) if structure else None,
    )
    for i, tb in enumerate(tables or []):
        await db.execute(
            """INSERT INTO file_tables (file_id, table_index, headers, rows, sheet_name)
               VALUES ($1, $2, $3::jsonb, $4::jsonb, $5)""",
            fid,
            i,
            json.dumps(tb["headers"]),
            json.dumps(tb["rows"]),
            tb.get("sheet"),
        )
    return fid


@pytest.fixture
async def ws(db: asyncpg.Connection, tenants: tuple[Tenant, Tenant]) -> SimpleNamespace:
    a, b = tenants
    finance = await db.fetchval(
        "INSERT INTO folders (workspace_id, name, path) VALUES ($1, 'Finance', '/Finance') RETURNING id",
        a.workspace_id,
    )
    await _add_file(
        db,
        a,
        "board-pack.pdf",
        "application/pdf",
        PDF_TEXT,
        finance,
        structure={"sections": [{"title": "Costs", "level": 1, "page": 2}]},
    )
    await _add_file(
        db,
        a,
        "spend.xlsx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "Sheet: Spend\nSupplier | Total ($)\nNorthwind | 42,000\nHalden | 68,500",
        finance,
        tables=[
            {
                "sheet": "Spend",
                "headers": ["Supplier", "Total ($)"],
                "rows": [["Northwind", "42,000"], ["Halden", "68,500"], ["Northwind", "1,000"]],
            }
        ],
    )
    # Another tenant's secret must never show up.
    await _add_file(db, b, "secret.txt", "text/plain", "Revenue secret of tenant B")
    ctx = SimpleNamespace(
        deps=AgentDeps(pool=_Pool(db), workspace_id=a.workspace_id, user_id=str(a.user_id))
    )
    return ctx


async def test_ls(ws: SimpleNamespace) -> None:
    out = await T.ls(ws)
    assert "/Finance/" in out and "/Docs/" in out
    out = await T.ls(ws, path="/Finance")
    assert "/Finance/board-pack.pdf" in out and "PDF" in out and "3p" in out
    assert "secret" not in await T.ls(ws, pattern="*", recursive=True)
    out = await T.ls(ws, pattern="*.xlsx")
    assert "/Finance/spend.xlsx" in out and "board-pack" not in out
    assert "No folder" in await T.ls(ws, path="/Nope")


async def test_outline(ws: SimpleNamespace) -> None:
    out = await T.outline(ws, "/Finance/board-pack.pdf")
    assert "Costs  (p2)" in out and "3 pages" in out
    out = await T.outline(ws, "/Finance/spend.xlsx")
    assert "t1: sheet 'Spend', 3 rows; columns: supplier, total" in out
    assert "No file" in await T.outline(ws, "/Finance/missing.pdf")


async def test_grep(ws: SimpleNamespace) -> None:
    out = await T.grep(ws, "income|revenue")
    assert "/Finance/board-pack.pdf" in out
    assert "p1:2:" in out and "p3:7:" in out  # page:line (line numbers run across pages)
    assert "secret" not in out.lower()
    files = await T.grep(ws, "northwind", output="files")
    assert "/Finance/board-pack.pdf" in files and "/Finance/spend.xlsx" in files
    assert "No matches" in await T.grep(ws, "zzzz-not-there")
    assert "Invalid pattern" in await T.grep(ws, "(unclosed")
    assert "INV-881" in await T.grep(ws, "INV-881", literal=True, path="/Finance/board-pack.pdf")


async def test_read(ws: SimpleNamespace) -> None:
    out = await T.read(ws, "/Finance/board-pack.pdf", page=2)
    assert "--- page 2 ---" in out and "Lease renewal" in out and "Revenue grew" not in out
    assert '<document path="/Finance/board-pack.pdf"' in out
    out = await T.read(ws, "/Finance/board-pack.pdf", start_line=1, lines=2)
    assert "1│Q3 Board Pack" in out and "start_line=3" in out


async def test_query_table(ws: SimpleNamespace) -> None:
    out = await T.query_table(
        ws,
        "/Finance/spend.xlsx",
        "SELECT supplier, SUM(total) AS total FROM t1 GROUP BY supplier ORDER BY total DESC",
    )
    assert "| Halden | 68500 |" in out and "| Northwind | 43000 |" in out
    assert "SQL error" in await T.query_table(ws, "/Finance/spend.xlsx", "DELETE FROM t1")
    assert "SQL error" in await T.query_table(ws, "/Finance/spend.xlsx", "SELECT nope FROM t1")


def test_text_view_pages() -> None:
    view = TextView.from_text(PDF_TEXT)
    assert view.page_count == 3
    assert view.page_range(2) == (3, 5)
    assert view.label(3) == "p2:3"


async def test_outline_shows_sample_rows_and_empty_hint(ws: SimpleNamespace) -> None:
    out = await T.outline(ws, "/Finance/spend.xlsx")
    assert "e.g. Northwind | 42,000" in out
    empty = await T.query_table(ws, "/Finance/spend.xlsx", "SELECT * FROM t1 WHERE supplier = 'northwind ltd'")
    assert "SELECT DISTINCT" in empty


async def test_read_page_on_unpaged_text(
    db: asyncpg.Connection, tenants: tuple[Tenant, Tenant], ws: SimpleNamespace,
) -> None:
    await _add_file(db, tenants[0], "notes.txt", "text/plain", "line one\nline two")
    out = await T.read(ws, "/notes.txt", page=1)
    assert "1│line one" in out and "no page" not in out


@pytest.mark.parametrize(
    ("expr", "expected"),
    [
        ("3150.75 + 5600.25 + 2049", "= 10,800"),
        ("0.1 + 0.2", "= 0.3"),
        ("round(10/3, 2)", "= 3.33"),
        ("1,234.5 * 2", "= 2,469"),
        ("$230,000 - $141,500", "= 88,500"),
        ("sum(1, 2, 3.5)", "= 6.5"),
        ("__import__('os')", "Can't calculate"),
        ("2**10000", "Can't calculate"),
        ("1/0", "Can't calculate"),
    ],
)
async def test_calculate(expr: str, expected: str) -> None:
    assert expected in await T.calculate(SimpleNamespace(deps=None), expr)


async def test_query_table_unknown_quoted_column_is_an_error(ws: SimpleNamespace) -> None:
    """A wrong "Quoted Column" must not silently match nothing."""
    out = await T.query_table(ws, "/Finance/spend.xlsx", "SELECT * FROM t1 WHERE \"Supplier name\" = 'Halden'")
    assert "SQL error" in out and "t1(supplier, total)" in out
