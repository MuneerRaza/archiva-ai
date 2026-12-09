"""Phase B ingestion: summaries of long text, file profiles, auto tags, media, OCR."""

import shutil
import subprocess
from pathlib import Path

import asyncpg
import pytest
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel

from app.repositories.processing import ProcessingRepository
from app.services.processing import llm_steps, media
from tests.conftest import Tenant


def _model(window: int = 32_000) -> FunctionModel:
    """Echoes how many 'Part' markers / chars it got, so tests can see what was sent."""

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        prompt = str(messages[-1].parts[-1].content)
        return ModelResponse(parts=[TextPart(f"<think>hidden</think>len={len(prompt)}")])

    return FunctionModel(respond, profile={"context_window": window})


async def test_short_text_one_call() -> None:
    out = await llm_steps.summarize("word " * 100, _model())
    assert out.startswith("len=") and "hidden" not in out  # thinking tags stripped


async def test_long_text_is_map_reduced() -> None:
    calls: list[str] = []

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        prompt = str(messages[-1].parts[-1].content)
        calls.append(prompt[:20])
        return ModelResponse(parts=[TextPart("notes")])

    model = FunctionModel(respond, profile={"context_window": 1000})  # budget = 2000 chars
    text = "\n\n".join(f"paragraph {i} " + "x" * 300 for i in range(100))  # ~31k chars
    await llm_steps.summarize(text, model)
    parts = [c for c in calls if c.startswith("Part ")]
    assert len(parts) == llm_steps.MAX_CHUNKS  # sampled down to the cap
    assert len(calls) == len(parts) + 1  # plus one reduce call


async def test_profile_normalizes_output() -> None:
    model = TestModel(custom_output_args={
        "overview": "An invoice.", "category": "finance", "document_type": "invoice",
        "tags": ["#Invoices", "Q3  2026", "invoices", "", "a", "b", "c", "d", "e"],
        "people": [f"p{i}" for i in range(15)],
    })
    p = await llm_steps.profile("Invoice INV-1 total 42 USD " * 3, model, "inv.pdf", ["Finance"], [])
    assert p is not None
    assert p.category == "Finance"
    hr = await llm_steps.profile("Policy text about leave and benefits " * 3,
                                 TestModel(custom_output_args={"overview": "x", "category": "HR", "tags": [],
                                                               "document_type": "policy"}), "p.docx", [], [])
    assert hr is not None and hr.category == "HR"
    assert p.tags == ["invoices", "q3 2026", "a", "b", "c", "d"]
    assert llm_steps._normalize_tag("#Service-Agreement") == "service agreement"
    assert len(p.people) == 10


async def test_profile_skips_tiny_text() -> None:
    assert await llm_steps.profile("hi", TestModel(), "x.txt", [], []) is None


@pytest.mark.db
async def test_auto_tags_keep_user_tags(db: asyncpg.Connection, tenants: tuple[Tenant, Tenant]) -> None:
    a, _ = tenants  # a.file_id already has the user tag "tag"
    repo = ProcessingRepository(db)
    await repo.replace_auto_tags(a.file_id, a.workspace_id, ["finance", "q3"])
    await repo.replace_auto_tags(a.file_id, a.workspace_id, ["finance", "invoice"])  # reprocess
    rows = await db.fetch(
        "SELECT t.name, ft.auto FROM file_tags ft JOIN tags t ON t.id = ft.tag_id WHERE ft.file_id = $1 ORDER BY t.name",
        a.file_id,
    )
    assert [(r["name"], r["auto"]) for r in rows] == [("finance", True), ("invoice", True), ("tag", False)]
    cats, tags = await repo.workspace_vocabulary(a.workspace_id)
    assert "finance" in tags


needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


@needs_ffmpeg
async def test_video_audio_extracted_and_split(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    video = tmp_path / "clip.mp4"
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=90",
         "-f", "lavfi", "-i", "color=c=black:s=64x64:d=90", "-shortest", str(video)],
        check=True,
    )
    async with media.audio_for_transcription(video, is_video=True) as parts:
        assert len(parts) == 1 and parts[0].suffix == ".mp3"
    # Force a split: tiny limit and 30 s segments.
    monkeypatch.setattr(media, "API_LIMIT_BYTES", 10_000)
    monkeypatch.setattr(media, "SEGMENT_SECONDS", 30)
    async with media.audio_for_transcription(video, is_video=True) as parts:
        assert len(parts) >= 3  # 90 s in 30 s parts (+ a tiny tail from encoder padding)
        tmp_dir = parts[0].parent
    assert not tmp_dir.exists()  # temp files cleaned up


async def test_small_audio_passes_through(tmp_path: Path) -> None:
    audio = tmp_path / "a.mp3"
    audio.write_bytes(b"x" * 100)
    async with media.audio_for_transcription(audio, is_video=False) as parts:
        assert parts == [audio]


async def test_ocr_fills_scanned_pages(tmp_path: Path) -> None:
    """A PDF whose page 2 is an image (no text layer) gets that page read by the vision model."""
    import pymupdf

    from app.models.workspace import IngestionSettings
    from app.services.processing.extractors.pdf import PDFExtractor
    from app.services.processing.pipeline import PAGE_BREAK, ProcessingPipeline

    pdf = tmp_path / "scan.pdf"
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Page one has a real text layer and plenty of words.")
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 200, 100), 0)
    pix.clear_with(255)
    doc.new_page().insert_image(pymupdf.Rect(72, 72, 272, 172), pixmap=pix)
    doc.save(pdf)

    result = await PDFExtractor().extract(pdf, "application/pdf")
    pipe = ProcessingPipeline.__new__(ProcessingPipeline)

    async def fake_model(model_id: str | None, file_id: object) -> tuple:
        def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
            return ModelResponse(parts=[TextPart("SCANNED TEXT FROM PAGE")])
        return FunctionModel(respond), ["vision"]

    pipe._get_model = fake_model  # type: ignore[method-assign]
    steps: dict[str, str] = {}
    await pipe._ocr_scanned_pages("f", pdf, result, IngestionSettings(vision_model_id="v"), steps)
    pages = result.raw_text.split(PAGE_BREAK)
    assert "real text layer" in pages[0] and pages[1] == "SCANNED TEXT FROM PAGE"
    assert steps == {"ocr": "completed"}


def test_summarize_on_upload_switch() -> None:
    from app.models.workspace import FileCategory, IngestionSettings
    from app.services.processing.pipeline import ProcessingPipeline

    decide = ProcessingPipeline._resolve_steps
    assert decide(IngestionSettings(summarize_on_upload=True), FileCategory.DOCUMENT, None).want_summary
    assert not decide(IngestionSettings(summarize_on_upload=False), FileCategory.DOCUMENT, None).want_summary
    # An explicit reprocess of the summary step still runs it.
    assert decide(IngestionSettings(), FileCategory.DOCUMENT, ["summary"]).want_summary


def test_old_settings_still_load() -> None:
    from app.models.workspace import IngestionSettings

    assert not IngestionSettings.model_validate({"reprocess_on_update": True}).summarize_on_upload
    assert IngestionSettings.model_validate({"summary_mode": "on_upload"}).summarize_on_upload
    assert not IngestionSettings.model_validate({"summary_mode": "off"}).summarize_on_upload
