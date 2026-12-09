import pytest
from sqlalchemy import select

from api.v1.endpoints import generate_note as gn_ep
from models.db_models import Notes
from services.audio_download_service import AudioDownload


@pytest.mark.asyncio
async def test_generate_note_full_pipeline_and_cache_hit(
    authenticated_client, db_session, monkeypatch, isolated_storage
):
    audio_file = isolated_storage["media"] / "demo_video.m4a"
    audio_file.write_bytes(b"fake audio bytes")

    download_calls = []

    def fake_download(link: str):
        download_calls.append(link)
        return AudioDownload(file_path=str(audio_file), title="Demo Video Title")

    monkeypatch.setattr(gn_ep, "download_audio_with_metadata", fake_download)
    monkeypatch.setattr(
        gn_ep,
        "transcribe_audio_whisper",
        lambda fp: "This is a full simulated transcript with plenty of content.",
    )
    monkeypatch.setattr(
        gn_ep,
        "generate_note_from_transcription",
        lambda tr: "## Chapter · 01 Demo\n\n- **Concept**: Testing",
    )

    resp1 = await authenticated_client.post(
        "/api/v1/note/generate",
        data={"link": "https://youtu.be/dQw4w9WgXcQ?t=42"},
    )
    assert resp1.status_code == 200
    assert "Demo Video Title" in resp1.text
    assert "rawMarkdownData" in resp1.text
    assert len(download_calls) == 1
    assert download_calls[0] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

    # Background task should delete downloaded audio and save transcript text
    assert not audio_file.exists()
    saved_txt = isolated_storage["output"] / "Demo Video Title.txt"
    assert saved_txt.exists()
    assert "simulated transcript" in saved_txt.read_text(encoding="utf-8")

    # Saved in DB under canonical link
    rows = (await db_session.execute(select(Notes))).scalars().all()
    assert len(rows) == 1
    assert rows[0].youtube_link == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

    # Second request with different URL variant hits cache
    resp2 = await authenticated_client.post(
        "/api/v1/note/generate",
        data={"link": "https://www.youtube.com/shorts/dQw4w9WgXcQ"},
    )
    assert resp2.status_code == 200
    assert "Demo Video Title" in resp2.text
    assert len(download_calls) == 1  # No second download!


@pytest.mark.asyncio
async def test_generate_note_download_failure_returns_error(
    authenticated_client, monkeypatch, isolated_storage
):
    monkeypatch.setattr(gn_ep, "download_audio_with_metadata", lambda link: None)
    resp = await authenticated_client.post(
        "/api/v1/note/generate",
        data={"link": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
    )
    assert "Failed to download audio." in resp.text


@pytest.mark.asyncio
async def test_generate_note_transcription_failure_cleans_up_audio(
    authenticated_client, monkeypatch, isolated_storage
):
    audio_file = isolated_storage["media"] / "broken.m4a"
    audio_file.write_bytes(b"corrupt")

    monkeypatch.setattr(
        gn_ep,
        "download_audio_with_metadata",
        lambda link: AudioDownload(file_path=str(audio_file), title="Broken"),
    )
    monkeypatch.setattr(
        gn_ep, "transcribe_audio_whisper", lambda fp: "Transcription Failed: bad audio"
    )

    resp = await authenticated_client.post(
        "/api/v1/note/generate",
        data={"link": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
    )
    assert "Failed to get transcript." in resp.text
    assert not audio_file.exists()
