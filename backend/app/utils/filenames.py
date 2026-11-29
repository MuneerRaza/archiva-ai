from pathlib import PurePath

MAX_FILENAME_LENGTH = 200


def sanitize_filename(name: str | None) -> str:
    """Reduce a client-supplied filename to a safe single path component.

    Drops any directory parts (``/`` or ``\\``), control characters, and the
    special names ``.`` and ``..``. Long names are trimmed but keep their
    extension.
    """
    if not name:
        return "unnamed"

    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    base = "".join(ch for ch in base if ch.isprintable()).strip()

    if base in {"", ".", ".."}:
        return "unnamed"

    if len(base) > MAX_FILENAME_LENGTH:
        suffix = PurePath(base).suffix
        if len(suffix) > 20:
            suffix = ""
        base = base[: MAX_FILENAME_LENGTH - len(suffix)] + suffix

    return base
