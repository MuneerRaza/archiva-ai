import json
import uuid

import asyncpg

from app.models.file import FileStatus
from app.models.processing import ProcessingStatus
from app.repositories.base import BaseRepository

# Postgres caps a tsvector at 1 MB, so full-text search indexes only the
# start of very large documents. The full text is still stored and readable.
TSV_MAX_CHARS = 200_000


class ProcessingRepository(BaseRepository):

    async def create_job(
        self,
        file_id: uuid.UUID,
        workspace_id: uuid.UUID,
    ) -> asyncpg.Record:
        return await self._conn.fetchrow(
            """
            INSERT INTO processing_jobs (file_id, workspace_id, status, progress, retry_count, steps)
            VALUES ($1, $2, 'queued', 0, 0, '{}'::jsonb)
            RETURNING *
            """,
            file_id,
            workspace_id,
        )

    async def update_job_status(
        self,
        job_id: uuid.UUID,
        status: ProcessingStatus,
        progress: float = 0,
        error_message: str | None = None,
        steps: dict | None = None,
    ) -> asyncpg.Record | None:
        fields = ["status = $2", "progress = $3", "error_message = $4"]
        values: list[object] = [job_id, status, progress, error_message]
        idx = 4

        if steps is not None:
            idx += 1
            fields.append(f"steps = ${idx}::jsonb")
            values.append(json.dumps(steps))

        if status == ProcessingStatus.RUNNING:
            fields.append("started_at = NOW()")
        elif status in (ProcessingStatus.COMPLETED, ProcessingStatus.FAILED):
            fields.append("completed_at = NOW()")

        query = f"""
            UPDATE processing_jobs
            SET {', '.join(fields)}
            WHERE id = $1
            RETURNING *
        """
        return await self._conn.fetchrow(query, *values)

    async def get_job_by_file(
        self, file_id: uuid.UUID, workspace_id: uuid.UUID
    ) -> asyncpg.Record | None:
        return await self._conn.fetchrow(
            """
            SELECT * FROM processing_jobs
            WHERE file_id = $1 AND workspace_id = $2
            ORDER BY created_at DESC LIMIT 1
            """,
            file_id,
            workspace_id,
        )

    async def get_active_jobs(
        self, workspace_id: uuid.UUID, limit: int = 50, offset: int = 0
    ) -> tuple[list[asyncpg.Record], int]:
        rows = await self._conn.fetch(
            """
            SELECT *, COUNT(*) OVER() AS _total
            FROM processing_jobs
            WHERE workspace_id = $1 AND status IN ('queued', 'running')
            ORDER BY created_at DESC
            LIMIT $2 OFFSET $3
            """,
            workspace_id,
            limit,
            offset,
        )
        total = rows[0]["_total"] if rows else 0
        return rows, total

    async def get_all_jobs(
        self, workspace_id: uuid.UUID, limit: int = 50, offset: int = 0
    ) -> tuple[list[asyncpg.Record], int]:
        rows = await self._conn.fetch(
            """
            SELECT pj.*, f.name AS file_name, f.mime_type AS file_mime_type,
                   COUNT(*) OVER() AS _total
            FROM processing_jobs pj
            LEFT JOIN files f ON f.id = pj.file_id
            WHERE pj.workspace_id = $1
            ORDER BY pj.created_at DESC
            LIMIT $2 OFFSET $3
            """,
            workspace_id,
            limit,
            offset,
        )
        total = rows[0]["_total"] if rows else 0
        return rows, total

    async def get_file_content(self, file_id: uuid.UUID) -> asyncpg.Record | None:
        return await self._conn.fetchrow(
            "SELECT raw_text, summary FROM file_contents WHERE file_id = $1",
            file_id,
        )

    async def upsert_file_content(
        self,
        file_id: uuid.UUID,
        raw_text: str | None = None,
        summary: str | None = None,
        overview: str | None = None,
        structure: dict | None = None,
        page_count: int | None = None,
        word_count: int | None = None,
        language: str | None = None,
        category: str | None = None,
        facts: dict | None = None,
    ) -> asyncpg.Record:
        structure_json = json.dumps(structure) if structure is not None else None
        facts_json = json.dumps(facts) if facts is not None else None
        return await self._conn.fetchrow(
            """
            INSERT INTO file_contents (file_id, raw_text, summary, overview, structure, page_count, word_count,
                                       language, category, facts, tsv)
            VALUES ($1, $2::text, $3::text, $4::text, $5::jsonb, $6::int, $7::int, $8::text,
                    $10::text, $11::jsonb,
                    CASE WHEN $2::text IS NOT NULL
                         THEN to_tsvector('english', left($2::text, $9::int)) ELSE NULL END)
            ON CONFLICT (file_id) DO UPDATE
                SET raw_text = COALESCE(EXCLUDED.raw_text, file_contents.raw_text),
                    summary = COALESCE(EXCLUDED.summary, file_contents.summary),
                    overview = COALESCE(EXCLUDED.overview, file_contents.overview),
                    structure = COALESCE(EXCLUDED.structure, file_contents.structure),
                    page_count = COALESCE(EXCLUDED.page_count, file_contents.page_count),
                    word_count = COALESCE(EXCLUDED.word_count, file_contents.word_count),
                    language = COALESCE(EXCLUDED.language, file_contents.language),
                    category = COALESCE(EXCLUDED.category, file_contents.category),
                    facts = COALESCE(EXCLUDED.facts, file_contents.facts),
                    tsv = CASE WHEN EXCLUDED.raw_text IS NOT NULL
                               THEN to_tsvector('english', left(EXCLUDED.raw_text, $9::int))
                               ELSE file_contents.tsv END,
                    updated_at = NOW()
            RETURNING *
            """,
            file_id,
            raw_text,
            summary,
            overview,
            structure_json,
            page_count,
            word_count,
            language,
            TSV_MAX_CHARS,
            category,
            facts_json,
        )

    async def workspace_vocabulary(self, workspace_id: uuid.UUID) -> tuple[list[str], list[str]]:
        """Categories and tag names already used in a workspace, most used first."""
        categories = await self._conn.fetch(
            """
            SELECT fc.category FROM file_contents fc JOIN files f ON f.id = fc.file_id
            WHERE f.workspace_id = $1 AND fc.category IS NOT NULL
            GROUP BY fc.category ORDER BY COUNT(*) DESC LIMIT 30
            """,
            workspace_id,
        )
        tags = await self._conn.fetch(
            """
            SELECT t.name FROM tags t LEFT JOIN file_tags ft ON ft.tag_id = t.id
            WHERE t.workspace_id = $1 GROUP BY t.id ORDER BY COUNT(ft.file_id) DESC, t.name LIMIT 150
            """,
            workspace_id,
        )
        return [r["category"] for r in categories], [r["name"] for r in tags]

    async def replace_auto_tags(
        self, file_id: uuid.UUID, workspace_id: uuid.UUID, names: list[str],
    ) -> None:
        """Set the processing-made tags of a file. Tags the user added are kept."""
        async with self._conn.transaction():
            await self._conn.execute(
                "DELETE FROM file_tags WHERE file_id = $1 AND auto", file_id,
            )
            if not names:
                return
            await self._conn.execute(
                """
                INSERT INTO tags (workspace_id, name) SELECT $1, unnest($2::text[])
                ON CONFLICT (workspace_id, name) DO NOTHING
                """,
                workspace_id,
                names,
            )
            await self._conn.execute(
                """
                INSERT INTO file_tags (file_id, tag_id, auto)
                SELECT $1, id, true FROM tags WHERE workspace_id = $2 AND name = ANY($3::text[])
                ON CONFLICT (file_id, tag_id) DO NOTHING
                """,
                file_id,
                workspace_id,
                names,
            )

    async def delete_file_tables(self, file_id: uuid.UUID) -> None:
        await self._conn.execute(
            "DELETE FROM file_tables WHERE file_id = $1", file_id
        )

    async def insert_file_table(
        self,
        file_id: uuid.UUID,
        table_index: int,
        headers: list[str],
        rows: list[list[str]],
        page_number: int | None = None,
        sheet_name: str | None = None,
    ) -> asyncpg.Record:
        return await self._conn.fetchrow(
            """
            INSERT INTO file_tables (file_id, table_index, headers, rows, page_number, sheet_name)
            VALUES ($1, $2, $3::jsonb, $4::jsonb, $5, $6)
            RETURNING *
            """,
            file_id,
            table_index,
            json.dumps(headers),
            json.dumps(rows),
            page_number,
            sheet_name,
        )

    async def update_file_status(self, file_id: uuid.UUID, status: FileStatus) -> None:
        await self._conn.execute(
            "UPDATE files SET status = $2, updated_at = NOW() WHERE id = $1",
            file_id,
            status,
        )
