import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from app.api.routes import storage as storage_route
from app.exceptions import ArchivaError
from app.services.storage import local, signing


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, local.LocalStorageBackend]:
    monkeypatch.setattr(local, "STORAGE_DIR", tmp_path / "storage")
    app = FastAPI()

    @app.exception_handler(ArchivaError)
    async def _handler(request, exc: ArchivaError) -> JSONResponse:  # type: ignore[no-untyped-def]
        return JSONResponse(status_code=exc.status_code, content={"error": exc.message})

    app.include_router(storage_route.router, prefix="/api")
    return TestClient(app), local.LocalStorageBackend()


async def test_signed_link_works(setup: tuple[TestClient, local.LocalStorageBackend]) -> None:
    client, store = setup
    key = "workspaces/w/files/f/Q3 report.pdf"
    await store.upload(key, b"hello", "application/pdf")
    url = await store.generate_download_url(key)
    r = client.get(url)
    assert r.status_code == 200
    assert r.content == b"hello"


async def test_unsigned_or_tampered_links_rejected(
    setup: tuple[TestClient, local.LocalStorageBackend],
) -> None:
    client, store = setup
    await store.upload("workspaces/w/files/f/a.txt", b"secret", "text/plain")
    await store.upload("workspaces/w/files/g/b.txt", b"other", "text/plain")
    url = await store.generate_download_url("workspaces/w/files/f/a.txt")
    q = parse_qs(urlsplit(url).query)

    # No signature at all
    assert client.get("/api/storage/local/workspaces/w/files/f/a.txt").status_code in (404, 422)
    # Valid signature reused for another file
    other = f"/api/storage/local/workspaces/w/files/g/b.txt?expires={q['expires'][0]}&sig={q['sig'][0]}"
    assert client.get(other).status_code == 404
    # Expiry pushed forward
    later = url.replace(f"expires={q['expires'][0]}", f"expires={int(q['expires'][0]) + 9999}")
    assert client.get(later).status_code == 404


async def test_expired_link_rejected(setup: tuple[TestClient, local.LocalStorageBackend]) -> None:
    client, store = setup
    key = "workspaces/w/files/f/a.txt"
    await store.upload(key, b"x", "text/plain")
    past = int(time.time()) - 1
    url = f"/api/storage/local/{key}?expires={past}&sig={signing.sign(key, past)}"
    assert client.get(url).status_code == 404


def test_signed_traversal_still_rejected(setup: tuple[TestClient, local.LocalStorageBackend]) -> None:
    client, _ = setup
    key = "../../etc/passwd"
    exp = int(time.time()) + 60
    r = client.get(f"/api/storage/local/{key}?expires={exp}&sig={signing.sign(key, exp)}")
    assert r.status_code == 404
