import asyncio
import logging
from html import escape
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, Form, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db
from models.db_models import Notes
from services.audio_download_service import (
    delete_downloaded_audio,
    download_audio_with_metadata,
)
from services.audio_transcribe_service import (
    transcribe_audio_whisper,
    transcription_succeeded,
)
from services.generate_notes_service import (
    generate_note_from_transcription,
    note_generation_succeeded,
)
from services.transcription_output_service import save_transcription_text
from services.youtube_url_service import is_valid_youtube_url, normalize_youtube_url

router = APIRouter(prefix="/note", tags=["Note"])

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent.parent.parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


@router.post("/generate", response_class=HTMLResponse)
async def generate_note(
    request: Request,
    background_tasks: BackgroundTasks,
    link: str = Form(...),
    db: AsyncSession = Depends(get_db),
):
    user = request.session.get("user")
    if not user:
        return HTMLResponse(
            "<div class='text-danger'>Authentication required. Please sign in.</div>",
            status_code=401,
            background=background_tasks,
        )

    cleaned_link = link.strip()
    logger.info("Received note generation request: link=%s", cleaned_link)
    file_path: str | None = None

    try:
        # 1. Validate Request (strictly allow only valid YouTube URLs to prevent SSRF)
        if (
            not cleaned_link
            or len(cleaned_link) > 2048
            or not is_valid_youtube_url(cleaned_link)
        ):
            return HTMLResponse(
                "<div class='text-danger'>Please provide a valid YouTube video URL.</div>",
                status_code=400,
                background=background_tasks,
            )

        # 1b. Normalise the URL so all URL forms map to the canonical cache key.
        canonical_link = normalize_youtube_url(cleaned_link)

        # 2. Cache check
        existing_note = await db.scalar(
            select(Notes).where(Notes.youtube_link == canonical_link).limit(1)
        )
        if existing_note:
            logger.info("Cache hit for link=%s — returning saved note.", canonical_link)
            return templates.TemplateResponse(
                request,
                "partials/blog_result.html",
                {
                    "title": existing_note.title or "YouTube Notes",
                    "note_content": existing_note.content,
                },
                background=background_tasks,
            )

        loop = asyncio.get_running_loop()

        # 3. Download audio and reuse the same metadata for the title.
        download = await loop.run_in_executor(
            None, download_audio_with_metadata, canonical_link
        )
        if not download:
            return HTMLResponse(
                "<div class='text-danger'>Failed to download audio.</div>",
                status_code=502,
                background=background_tasks,
            )
        file_path = download.file_path
        title = download.title

        # 4. Transcribe
        transcription: str = await loop.run_in_executor(
            None, transcribe_audio_whisper, file_path
        )
        if not transcription_succeeded(transcription):
            return HTMLResponse(
                "<div class='text-danger'>Failed to get transcript.</div>",
                status_code=502,
                background=background_tasks,
            )

        # 5. Generate Note
        note_content = await loop.run_in_executor(
            None, generate_note_from_transcription, transcription
        )
        if not note_generation_succeeded(note_content):
            safe_msg = escape(note_content or "Failed to generate notes.")
            return HTMLResponse(
                f"<div class='text-danger'>{safe_msg}</div>",
                status_code=502,
                background=background_tasks,
            )
        background_tasks.add_task(save_transcription_text, transcription, title)

        # 6. Save to db
        note = Notes(
            youtube_link=canonical_link,
            title=title,
            content=note_content,
            owner_id=user.get("id"),
        )

        db.add(note)
        await db.commit()
        await db.refresh(note)

        # 7. Return template with raw markdown
        return templates.TemplateResponse(
            request,
            "partials/blog_result.html",
            {"title": title, "note_content": note_content},
            background=background_tasks,
        )

    finally:
        if file_path:
            background_tasks.add_task(delete_downloaded_audio, file_path)
