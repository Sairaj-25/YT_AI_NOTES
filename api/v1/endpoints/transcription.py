import asyncio

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from pydantic import BaseModel, HttpUrl

from services.audio_download_service import delete_downloaded_audio, download_audio
from services.audio_transcribe_service import (
    transcribe_audio_whisper,
    transcription_succeeded,
)
from services.youtube_url_service import is_valid_youtube_url, normalize_youtube_url

router = APIRouter(prefix="/yt", tags=["YT Transcription"])


class YTRequest(BaseModel):
    link: HttpUrl


@router.post("/process")
async def process_video(
    request: Request,
    payload: YTRequest,
    background_tasks: BackgroundTasks,
):
    if not request.session.get("user"):
        raise HTTPException(status_code=401, detail="Authentication required")

    raw_link = str(payload.link)
    if not is_valid_youtube_url(raw_link):
        raise HTTPException(
            status_code=400, detail="Only valid YouTube video URLs are supported."
        )

    canonical_link = normalize_youtube_url(raw_link)
    file_path: str | None = None

    try:
        loop = asyncio.get_running_loop()
        file_path = await loop.run_in_executor(None, download_audio, canonical_link)

        if not file_path:
            raise HTTPException(status_code=400, detail="Audio download failed")

        transcript = await loop.run_in_executor(
            None, transcribe_audio_whisper, file_path
        )
        if not transcription_succeeded(transcript):
            raise HTTPException(status_code=502, detail="Audio transcription failed")

        return {"transcript": transcript}

    finally:
        if file_path:
            background_tasks.add_task(delete_downloaded_audio, file_path)
