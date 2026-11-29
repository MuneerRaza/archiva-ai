import pytest

from app.utils.filenames import MAX_FILENAME_LENGTH, sanitize_filename


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("report.pdf", "report.pdf"),
        ("../../../../app/main.py", "main.py"),
        ("..\\..\\windows\\evil.exe", "evil.exe"),
        ("/etc/passwd", "passwd"),
        ("..", "unnamed"),
        (".", "unnamed"),
        ("", "unnamed"),
        (None, "unnamed"),
        ("folder/", "unnamed"),
        ("bad\x00name\n.txt", "badname.txt"),
        ("  spaced.txt  ", "spaced.txt"),
        (".env", ".env"),
        ("Q3 Board Pack (final).pdf", "Q3 Board Pack (final).pdf"),
    ],
)
def test_sanitize_filename(raw: str | None, expected: str) -> None:
    assert sanitize_filename(raw) == expected


def test_long_name_keeps_extension() -> None:
    result = sanitize_filename("a" * 500 + ".pdf")
    assert len(result) == MAX_FILENAME_LENGTH
    assert result.endswith(".pdf")
