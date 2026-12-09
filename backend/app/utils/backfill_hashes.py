"""Fill in content_hash for files uploaded before hashes were stored.

    uv run --frozen python -m app.utils.backfill_hashes
"""

import asyncio
import hashlib

import asyncpg

from app.config import settings
from app.services.storage import get_storage


async def main() -> None:
    conn = await asyncpg.connect(settings.database.url)
    storage = get_storage()
    rows = await conn.fetch("SELECT id, storage_key FROM files WHERE content_hash IS NULL")
    done = missing = 0
    for row in rows:
        try:
            async with storage.local_copy(row["storage_key"]) as path:
                digest = await asyncio.to_thread(lambda p=path: hashlib.sha256(p.read_bytes()).hexdigest())
        except Exception:
            missing += 1
            continue
        await conn.execute("UPDATE files SET content_hash = $2 WHERE id = $1", row["id"], digest)
        done += 1
    await conn.close()
    print(f"hashed {done} files, {missing} missing from storage")


if __name__ == "__main__":
    asyncio.run(main())
