from app.services.processing.extractors.base import Extractor
from app.services.processing.extractors.text import TextExtractor

# Mime type prefixes/patterns → extractor classes
_TEXT_TYPES = {"text/", "application/json", "application/xml", "application/javascript"}
_CODE_EXTENSIONS = {
    ".py", ".js", ".ts", ".jsx", ".tsx", ".html", ".css", ".scss",
    ".md", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf",
    ".sh", ".bash", ".zsh", ".fish", ".rs", ".go", ".java",
    ".c", ".cpp", ".h", ".hpp", ".rb", ".php", ".swift", ".kt",
    ".sql", ".graphql", ".proto", ".env", ".gitignore", ".dockerfile",
}


_DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

# Old binary Office formats. python-docx/openpyxl can't read them.
_LEGACY_EXTENSIONS = {".doc": ".docx", ".xls": ".xlsx"}
_LEGACY_MIMES = {"application/msword": ".docx", "application/vnd.ms-excel": ".xlsx"}


def _suffix(filename: str) -> str:
    from pathlib import Path
    return Path(filename).suffix.lower() if filename else ""


def unsupported_reason(mime_type: str, filename: str = "") -> str | None:
    """A user-facing reason when a file can't be extracted, or None."""
    suffix = _suffix(filename)
    if suffix in (".csv", ".docx", ".xlsx", ".xlsm"):
        return None
    target = _LEGACY_EXTENSIONS.get(suffix) or _LEGACY_MIMES.get(mime_type)
    if target:
        return f"old binary Office format; save it as {target} to make it searchable"
    return None


def get_extractor(mime_type: str, filename: str = "") -> Extractor | None:
    suffix = _suffix(filename)

    # The extension decides first: browsers label files inconsistently
    # (Windows sends .csv as application/vnd.ms-excel).
    if suffix == ".csv":
        return TextExtractor()
    if suffix == ".docx":
        from app.services.processing.extractors.docx import DocxExtractor
        return DocxExtractor()
    if suffix in (".xlsx", ".xlsm"):
        from app.services.processing.extractors.spreadsheet import SpreadsheetExtractor
        return SpreadsheetExtractor()
    if unsupported_reason(mime_type, filename):
        return None

    # Text and code files
    for prefix in _TEXT_TYPES:
        if mime_type.startswith(prefix):
            return TextExtractor()
    if suffix in _CODE_EXTENSIONS:
        return TextExtractor()

    if mime_type == "application/pdf" or suffix == ".pdf":
        from app.services.processing.extractors.pdf import PDFExtractor
        return PDFExtractor()

    if mime_type == _DOCX_MIME:
        from app.services.processing.extractors.docx import DocxExtractor
        return DocxExtractor()

    if mime_type == _XLSX_MIME:
        from app.services.processing.extractors.spreadsheet import SpreadsheetExtractor
        return SpreadsheetExtractor()

    return None
