import pytest

from app.config import settings
from app.exceptions import ValidationError
from app.services.llm.url_guard import check_model_base_url


@pytest.fixture
def production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings.app, "allow_private_model_urls", False)


@pytest.mark.parametrize(
    "url",
    [
        "http://169.254.169.254/latest/meta-data",
        "http://localhost:5432",
        "http://127.0.0.1:11434",
        "http://10.0.0.5/v1",
        "http://192.168.1.10/v1",
        "http://[::1]:8000",
        "http://[::ffff:127.0.0.1]/",
        "http://0.0.0.0/",
        "file:///etc/passwd",
        "gopher://example.com",
        "not a url",
    ],
)
async def test_blocked_in_production(production: None, url: str) -> None:
    with pytest.raises(ValidationError):
        await check_model_base_url(url)


@pytest.mark.parametrize("url", ["", None, "https://api.openai.com/v1", "https://1.1.1.1/v1"])
async def test_public_allowed(production: None, url: str | None) -> None:
    await check_model_base_url(url)


async def test_private_allowed_when_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings.app, "allow_private_model_urls", True)
    await check_model_base_url("http://localhost:11434")
    with pytest.raises(ValidationError):
        await check_model_base_url("file:///etc/passwd")
