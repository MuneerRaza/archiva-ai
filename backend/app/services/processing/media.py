"""Audio preparation for transcription, with ffmpeg.

Whisper-style APIs take at most 25 MB per request and only audio. So:
- video: take its audio track
- big audio: re-encode to mono 16 kHz 32 kbit/s MP3 (about 14 MB an hour)
- still too big: split into 20-minute parts, transcribed one by one
"""

from __future__ import annotations

import asyncio
import shutil
import tempfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from app.logging import get_logger

logger = get_logger(__name__)

API_LIMIT_BYTES = 24 * 1024 * 1024  # a little under the 25 MB API limit
SEGMENT_SECONDS = 20 * 60


class MediaError(Exception):
    pass


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


async def _ffmpeg(*args: str) -> None:
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args,
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
    )
    _, err = await proc.communicate()
    if proc.returncode != 0:
        raise MediaError(err.decode(errors="replace").strip()[:300] or "ffmpeg failed")


@asynccontextmanager
async def audio_for_transcription(path: Path, is_video: bool) -> AsyncIterator[list[Path]]:
    """Yield audio file(s), each under the API limit, ready to send for transcription."""
    if not is_video and path.stat().st_size <= API_LIMIT_BYTES:
        yield [path]
        return
    if not ffmpeg_available():
        kind = "Video" if is_video else "Audio over 24 MB"
        raise MediaError(f"{kind} needs ffmpeg on the server to be transcribed")

    with tempfile.TemporaryDirectory(prefix="archiva-audio-") as tmp:
        out = Path(tmp) / "audio.mp3"
        await _ffmpeg("-i", str(path), "-vn", "-ac", "1", "-ar", "16000", "-b:a", "32k", str(out))
        if out.stat().st_size <= API_LIMIT_BYTES:
            yield [out]
            return
        pattern = str(Path(tmp) / "part-%03d.mp3")
        await _ffmpeg(
            "-i", str(out), "-f", "segment", "-segment_time", str(SEGMENT_SECONDS), "-c", "copy", pattern,
        )
        parts = sorted(Path(tmp).glob("part-*.mp3"))
        logger.info("audio_split", parts=len(parts))
        yield parts
