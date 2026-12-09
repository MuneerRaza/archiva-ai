"""Processing pipeline: turns an uploaded file into searchable, organized content.

Steps (each optional, from workspace settings or a reprocess request):

1. extraction     text, structure and tables; scanned PDF pages read by the
                  vision model (OCR)
2. transcription  audio/video speech to text (video audio extracted, long
                  audio split, with ffmpeg)
3. description    images described by the vision model, including their text
4. summary        summary of any length of text (chunked when long)
5. overview       one structured call: overview, category, tags, key facts
"""

import asyncio
import uuid
from dataclasses import dataclass
from pathlib import Path

import asyncpg
from pydantic_ai.models import Model

from app.logging import get_logger
from app.models.file import FileStatus
from app.models.processing import ProcessingStatus, ProcessingStep
from app.models.workspace import (
    FileCategory,
    IngestionSettings,
    WorkspaceSettingsModel,
)
from app.repositories.ai_model import AIModelRepository
from app.repositories.processing import ProcessingRepository
from app.services.ai.bridge import offline_reason
from app.services.ai.models import VISION, model_from_row
from app.services.processing import llm_steps
from app.services.processing.category import resolve_file_category
from app.services.processing.events import (
    ProcessingCompleted,
    ProcessingFailed,
    ProcessingStarted,
    event_bus,
)
from app.services.processing.extractors.base import ExtractionResult
from app.services.processing.extractors.factory import get_extractor, unsupported_reason
from app.services.processing.media import audio_for_transcription
from app.services.storage import get_storage

logger = get_logger(__name__)

_AUDIO_VIDEO_CATEGORIES = {FileCategory.AUDIO, FileCategory.VIDEO}
PAGE_BREAK = "\n\f\n"
OCR_MAX_PAGES = 40
OCR_MIN_CHARS = 25  # a page with less text than this is treated as scanned
MAX_IMAGE_BYTES = 15 * 1024 * 1024


@dataclass
class PipelineDecisions:
    want_extraction: bool = True
    want_ocr: bool = False
    want_transcription: bool = False
    want_description: bool = False
    want_summary: bool = False
    want_structure: bool = False
    want_overview: bool = False


class ProcessingPipeline:
    def __init__(self, conn: asyncpg.Connection) -> None:
        self._repo = ProcessingRepository(conn)
        self._conn = conn

    async def process_file(
        self,
        file_id: uuid.UUID,
        workspace_id: uuid.UUID,
        storage_key: str,
        mime_type: str,
        workspace_settings: WorkspaceSettingsModel | None = None,
        step_overrides: list[str] | None = None,
        job_id: uuid.UUID | None = None,
    ) -> None:
        """Run the full processing pipeline for a file (under `job_id` if the
        worker already queued one)."""
        filename = storage_key.rsplit("/", 1)[-1] if "/" in storage_key else storage_key
        logger.info("pipeline_start", file_id=str(file_id), mime_type=mime_type, step_overrides=step_overrides)

        if job_id is None:
            job_id = (await self._repo.create_job(file_id, workspace_id))["id"]
        steps: dict[str, str] = {}

        # Everything after job creation is inside the try, so a cancel or
        # error at any point still closes the job out.
        try:
            await self._repo.update_file_status(file_id, FileStatus.PROCESSING)
            await self._repo.update_job_status(job_id, ProcessingStatus.RUNNING, progress=0)
            await event_bus.emit(ProcessingStarted(file_id=file_id, workspace_id=workspace_id))

            ingestion = (workspace_settings or WorkspaceSettingsModel()).ingestion
            category = resolve_file_category(mime_type, filename)
            decisions = self._resolve_steps(ingestion, category, step_overrides)

            raw_text: str | None = None
            summary_text: str | None = None

            if decisions.want_extraction:
                extraction = await self._run_extraction(
                    file_id, storage_key, mime_type, ingestion, decisions, steps,
                )
                if extraction is not None:
                    raw_text = extraction.raw_text
                    if decisions.want_structure:
                        steps[ProcessingStep.STRUCTURE] = "completed"
                await self._progress(job_id, 25, steps)

            if decisions.want_transcription:
                transcript = await self._run_transcription(
                    file_id, storage_key, ingestion, category == FileCategory.VIDEO, steps,
                )
                raw_text = transcript or raw_text
                await self._progress(job_id, 50, steps)

            if decisions.want_description:
                description = await self._run_description(file_id, storage_key, mime_type, ingestion, steps)
                raw_text = description or raw_text
                await self._progress(job_id, 50, steps)

            # Later steps on their own (e.g. a reprocess of just the summary)
            # work from what's already stored.
            if raw_text is None and (decisions.want_summary or decisions.want_overview):
                content_row = await self._repo.get_file_content(file_id)
                if content_row:
                    raw_text = content_row["raw_text"]
                    summary_text = content_row["summary"]

            if decisions.want_summary:
                summary_text = await self._run_summary(file_id, raw_text, ingestion, steps) or summary_text
                await self._progress(job_id, 75, steps)

            if decisions.want_overview:
                await self._run_profile(
                    file_id, workspace_id, filename, raw_text, summary_text, ingestion, steps,
                )

            await self._repo.update_file_status(file_id, FileStatus.READY)
            await self._repo.update_job_status(job_id, ProcessingStatus.COMPLETED, progress=100, steps=steps)
            await event_bus.emit(ProcessingCompleted(file_id=file_id, workspace_id=workspace_id))
            logger.info("pipeline_complete", file_id=str(file_id))

        except asyncio.CancelledError:
            # Reprocess (a new run replaces this one) or shutdown (the file
            # stays `processing` and is requeued on startup). Close this job
            # out but leave the file status to whoever runs next.
            logger.info("pipeline_cancelled", file_id=str(file_id))
            await self._repo.update_job_status(
                job_id, ProcessingStatus.FAILED, error_message="Cancelled", steps=steps,
            )
            raise
        except Exception as e:
            logger.exception("pipeline_error", file_id=str(file_id))
            await self._repo.update_file_status(file_id, FileStatus.FAILED)
            await self._repo.update_job_status(
                job_id, ProcessingStatus.FAILED, error_message=_short_error(e), steps=steps,
            )
            await event_bus.emit(ProcessingFailed(file_id=file_id, workspace_id=workspace_id, error=str(e)))

    async def _progress(self, job_id: uuid.UUID, pct: int, steps: dict[str, str]) -> None:
        await self._repo.update_job_status(job_id, ProcessingStatus.RUNNING, progress=pct, steps=steps)

    @staticmethod
    def _resolve_steps(
        ingestion: IngestionSettings,
        category: FileCategory | None,
        step_overrides: list[str] | None,
    ) -> PipelineDecisions:
        """Which steps to run, from the request or the category's settings."""
        if step_overrides is not None:
            return PipelineDecisions(
                want_extraction="extraction" in step_overrides,
                want_ocr="extraction" in step_overrides and ingestion.document.ocr,
                want_transcription="transcription" in step_overrides,
                want_description="description" in step_overrides,
                want_summary="summary" in step_overrides,
                want_structure="structure" in step_overrides,
                want_overview="overview" in step_overrides,
            )

        if category is None:
            return PipelineDecisions(want_extraction=True, want_overview=ingestion.generate_overview)

        cat_settings = getattr(ingestion, category.value)
        is_media = category in _AUDIO_VIDEO_CATEGORIES or category == FileCategory.IMAGE
        want_structure = getattr(cat_settings, "structure", False)
        return PipelineDecisions(
            # Media have no text to extract; it comes from transcription/description.
            want_extraction=not is_media or want_structure,
            want_ocr=category == FileCategory.DOCUMENT and ingestion.document.ocr,
            want_transcription=category in _AUDIO_VIDEO_CATEGORIES and getattr(cat_settings, "transcription", False),
            want_description=category == FileCategory.IMAGE and getattr(cat_settings, "description", False),
            want_summary=ingestion.summarize_on_upload and getattr(cat_settings, "summary", False),
            want_structure=want_structure,
            want_overview=ingestion.generate_overview,
        )

    async def _get_model(self, model_id: str | None, file_id: uuid.UUID) -> tuple[Model, list[str]] | None:
        """The pydantic-ai model (and its capabilities) for a configured model id,
        if it belongs to the file's org."""
        if not model_id:
            return None
        try:
            row = await AIModelRepository(self._conn).get_for_file(uuid.UUID(model_id), file_id)
        except ValueError:
            row = None
        if not row:
            logger.warning("processing_model_not_found", file_id=str(file_id), model_id=model_id)
            return None
        return model_from_row(row), list(row["capabilities"] or [])

    # -- 1. extraction ------------------------------------------------------

    async def _run_extraction(
        self,
        file_id: uuid.UUID,
        storage_key: str,
        mime_type: str,
        ingestion: IngestionSettings,
        decisions: PipelineDecisions,
        steps: dict[str, str],
    ) -> ExtractionResult | None:
        filename = storage_key.rsplit("/", 1)[-1] if "/" in storage_key else storage_key
        extractor = get_extractor(mime_type, filename)
        if extractor is None:
            reason = unsupported_reason(mime_type, filename)
            steps[ProcessingStep.EXTRACTION] = f"skipped: {reason}" if reason else "skipped"
            return None

        async with get_storage().local_copy(storage_key) as file_path:
            result = await extractor.extract(file_path, mime_type)
            if decisions.want_ocr and mime_type == "application/pdf":
                await self._ocr_scanned_pages(file_id, file_path, result, ingestion, steps)
        steps[ProcessingStep.EXTRACTION] = "completed"

        await self._repo.upsert_file_content(
            file_id=file_id,
            raw_text=result.raw_text,
            page_count=result.page_count,
            word_count=result.word_count,
            language=result.language,
            structure=result.structure,
        )
        await self._repo.delete_file_tables(file_id)
        for idx, table in enumerate(result.tables):
            await self._repo.insert_file_table(
                file_id=file_id,
                table_index=idx,
                headers=table.headers,
                rows=table.rows,
                page_number=table.page_number,
                sheet_name=table.sheet_name,
            )
        return result

    async def _ocr_scanned_pages(
        self,
        file_id: uuid.UUID,
        file_path: Path,
        result: ExtractionResult,
        ingestion: IngestionSettings,
        steps: dict[str, str],
    ) -> None:
        """Pages with (almost) no text layer are scans: read them with the vision model."""
        pages = result.raw_text.split(PAGE_BREAK)
        empty = [i for i, p in enumerate(pages) if len(p.strip()) < OCR_MIN_CHARS]
        if not empty:
            return
        vision = await self._get_model(ingestion.vision_model_id, file_id)
        if not vision or VISION not in vision[1]:
            steps[ProcessingStep.OCR] = f"skipped: {len(empty)} scanned page(s); set a vision model to read them"
            return
        model = vision[0]
        todo = empty[:OCR_MAX_PAGES]
        images = await asyncio.to_thread(_render_pages, file_path, todo)
        limit = asyncio.Semaphore(3)

        async def read(i: int, png: bytes) -> tuple[int, str]:
            async with limit:
                return i, await llm_steps.read_page(png, model)

        try:
            for i, text in await asyncio.gather(*(read(i, png) for i, png in zip(todo, images, strict=True))):
                pages[i] = text
        except Exception as e:
            logger.exception("ocr_failed", file_id=str(file_id))
            steps[ProcessingStep.OCR] = f"failed: {_short_error(e)}"
            return
        result.raw_text = PAGE_BREAK.join(pages)
        result.word_count = len(result.raw_text.split())
        more = f" (first {OCR_MAX_PAGES} of {len(empty)})" if len(empty) > OCR_MAX_PAGES else ""
        steps[ProcessingStep.OCR] = "completed"
        logger.info("ocr_done", file_id=str(file_id), pages=len(todo), note=more)

    # -- 2. transcription ---------------------------------------------------

    async def _run_transcription(
        self,
        file_id: uuid.UUID,
        storage_key: str,
        ingestion: IngestionSettings,
        is_video: bool,
        steps: dict[str, str],
    ) -> str | None:
        """Transcribe an audio/video file and store the transcript as its text."""
        if not ingestion.transcription_model_id:
            steps[ProcessingStep.TRANSCRIPTION] = "skipped: set a transcription model"
            return None
        try:
            row = await AIModelRepository(self._conn).get_for_file(
                uuid.UUID(ingestion.transcription_model_id), file_id,
            )
            if not row:
                steps[ProcessingStep.TRANSCRIPTION] = "skipped: transcription model not found"
                return None

            from app.services.transcription.factory import get_transcription_provider

            provider = get_transcription_provider(row)
            texts: list[str] = []
            language = None
            async with (
                get_storage().local_copy(storage_key) as file_path,
                audio_for_transcription(file_path, is_video) as parts,
            ):
                for part in parts:
                    result = await provider.transcribe(part)
                    texts.append(result.text)
                    language = language or result.language

            text = "\n\n".join(t for t in texts if t).strip()
            if not text:
                steps[ProcessingStep.TRANSCRIPTION] = "skipped: no speech found"
                return None
            await self._repo.upsert_file_content(
                file_id=file_id, raw_text=text, word_count=len(text.split()), language=language,
            )
            steps[ProcessingStep.TRANSCRIPTION] = "completed"
            return text
        except Exception as e:
            logger.exception("transcription_failed", file_id=str(file_id))
            steps[ProcessingStep.TRANSCRIPTION] = f"failed: {_short_error(e)}"
            return None

    # -- 3. description -----------------------------------------------------

    async def _run_description(
        self,
        file_id: uuid.UUID,
        storage_key: str,
        mime_type: str,
        ingestion: IngestionSettings,
        steps: dict[str, str],
    ) -> str | None:
        """Describe an image (and transcribe any text in it) with the vision model."""
        vision = await self._get_model(ingestion.vision_model_id, file_id)
        if not vision or VISION not in vision[1]:
            steps[ProcessingStep.DESCRIPTION] = "skipped: set a vision model"
            return None
        try:
            async with get_storage().local_copy(storage_key) as file_path:
                if file_path.stat().st_size > MAX_IMAGE_BYTES:
                    steps[ProcessingStep.DESCRIPTION] = "skipped: image over 15 MB"
                    return None
                data = await asyncio.to_thread(file_path.read_bytes)
            text = await llm_steps.describe_image(data, mime_type, vision[0])
            await self._repo.upsert_file_content(file_id=file_id, raw_text=text, word_count=len(text.split()))
            steps[ProcessingStep.DESCRIPTION] = "completed"
            return text
        except Exception as e:
            logger.exception("description_failed", file_id=str(file_id))
            steps[ProcessingStep.DESCRIPTION] = f"failed: {_short_error(e)}"
            return None

    # -- 4. summary -----------------------------------------------------------

    async def _run_summary(
        self,
        file_id: uuid.UUID,
        raw_text: str | None,
        ingestion: IngestionSettings,
        steps: dict[str, str],
    ) -> str | None:
        found = await self._get_model(ingestion.summary_model_id, file_id)
        if not found or not raw_text or not raw_text.strip():
            steps[ProcessingStep.SUMMARY] = (
                "skipped: set a summary model" if not found else "skipped: no text"
            )
            return None
        try:
            summary = await llm_steps.summarize(
                raw_text.replace("\f", ""),
                found[0],
                length=ingestion.summary_length.value,
                custom_instructions=ingestion.summary_instructions,
            )
            await self._repo.upsert_file_content(file_id=file_id, summary=summary)
            steps[ProcessingStep.SUMMARY] = "completed"
            return summary
        except Exception as e:
            logger.exception("summary_generation_failed", file_id=str(file_id))
            steps[ProcessingStep.SUMMARY] = f"failed: {_short_error(e)}"
            return None

    # -- 5. overview: overview, category, tags, key facts --------------------

    async def _run_profile(
        self,
        file_id: uuid.UUID,
        workspace_id: uuid.UUID,
        filename: str,
        raw_text: str | None,
        summary_text: str | None,
        ingestion: IngestionSettings,
        steps: dict[str, str],
    ) -> None:
        # Its own model if set, else the summary model.
        found = await self._get_model(ingestion.overview_model_id or ingestion.summary_model_id, file_id)
        # The full text when it fits; the summary is a good stand-in when it doesn't.
        text = (raw_text or "").replace("\f", "")
        if found and summary_text and len(text) > llm_steps.text_budget(found[0]):
            text = summary_text
        if not found or not text.strip():
            steps[ProcessingStep.OVERVIEW] = (
                "skipped: set a summary model" if not found else "skipped: no text"
            )
            return
        try:
            categories, tags = await self._repo.workspace_vocabulary(workspace_id)
            prof = await llm_steps.profile(text, found[0], filename, categories, tags)
            if prof is None:
                steps[ProcessingStep.OVERVIEW] = "skipped: too little text"
                return
            facts = prof.model_dump(exclude={"overview", "category", "tags"}, exclude_none=True)
            await self._repo.upsert_file_content(
                file_id=file_id,
                overview=prof.overview,
                category=prof.category,
                facts={k: v for k, v in facts.items() if v},
            )
            await self._repo.replace_auto_tags(file_id, workspace_id, prof.tags)
            steps[ProcessingStep.OVERVIEW] = "completed"
        except Exception as e:
            logger.exception("profile_failed", file_id=str(file_id))
            steps[ProcessingStep.OVERVIEW] = f"failed: {_short_error(e)}"


def _render_pages(file_path: Path, page_indexes: list[int]) -> list[bytes]:
    import pymupdf

    with pymupdf.open(str(file_path)) as doc:
        return [doc[i].get_pixmap(dpi=150).tobytes("png") for i in page_indexes]


def _short_error(exc: Exception) -> str:
    """A short, user-readable error reason."""
    if reason := offline_reason(exc):
        return reason
    msg = str(exc)
    if len(msg) > 120:
        msg = msg[:117] + "..."
    return msg or type(exc).__name__
