import pytest

from app.services.processing.extractors.docx import DocxExtractor
from app.services.processing.extractors.factory import get_extractor, unsupported_reason
from app.services.processing.extractors.pdf import PDFExtractor
from app.services.processing.extractors.spreadsheet import SpreadsheetExtractor
from app.services.processing.extractors.text import TextExtractor

XLS = "application/vnd.ms-excel"
DOC = "application/msword"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@pytest.mark.parametrize(
    ("mime", "name", "expected"),
    [
        (XLS, "export.csv", TextExtractor),            # Windows labels CSV as Excel
        ("text/csv", "export.csv", TextExtractor),
        (XLSX, "book.xlsx", SpreadsheetExtractor),
        ("application/octet-stream", "book.xlsx", SpreadsheetExtractor),
        ("application/octet-stream", "memo.docx", DocxExtractor),
        ("application/pdf", "a.pdf", PDFExtractor),
        ("text/plain", "notes.txt", TextExtractor),
        ("application/octet-stream", "main.py", TextExtractor),
        (XLS, "old.xls", None),
        (DOC, "old.doc", None),
        ("application/octet-stream", "old.doc", None),
        ("image/png", "x.png", None),
    ],
)
def test_routing(mime: str, name: str, expected: type | None) -> None:
    ext = get_extractor(mime, name)
    assert (type(ext) if ext else None) is expected


def test_legacy_reason() -> None:
    assert ".xlsx" in (unsupported_reason(XLS, "old.xls") or "")
    assert ".docx" in (unsupported_reason(DOC, "old.doc") or "")
    assert unsupported_reason(XLS, "export.csv") is None
